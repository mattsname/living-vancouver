#!/usr/bin/env python3
"""Crowd density and flow from a video, as aggregate numbers only.

  crowd_from_video.py VIDEO --start "2026-12-19T14:31:19-07:00" [--seconds 60]
                      [--anchor anchor.json] [--db work/crowd/crowd.db] [--heatmap out.png]

What it does NOT do, on purpose: it never stores a frame, a face, or a crop. Frames are
sampled to a temp directory, reduced to a coarse grid of counts, and deleted before exit --
including when it fails. The heatmap it writes is the grid rendered on its own, not drawn
over the photograph, so the output cannot show a person even by accident.

What the numbers are worth: this is a person DETECTOR (YOLO), not a crowd-density regressor.
On a dense crowd at distance it undercounts badly, because it needs to resolve each body.
Treat a cell value as "detected people", a lower bound, not "people". Research density models
(CSRNet, DM-Count) do better on exactly this case, but none of them install from pip with
weights, which is why this uses what it uses.
"""
import argparse, datetime, json, os, shutil, sqlite3, subprocess, sys, tempfile, time

FFMPEG = os.path.expanduser('~/bin/ffmpeg')
GRID_W, GRID_H = 9, 16          # 720x1280 -> 80x80 px cells
SHOT_CUT = 0.55                 # histogram correlation below this starts a new shot
# Median optical-flow magnitude above this means the camera moved too much to use the frame.
# Calibrated for frames two seconds apart, NOT adjacent ones: a handheld phone resting on a
# balcony rail drifts 7-10 px over two seconds even when it feels still. The first value tried
# here was 6, which rejected 27 of 30 frames and left only shots of water and sky.
PAN_PX = 28.0
CLOSEUP_FRAC = 0.40             # a person taller than this fraction of frame = close-up


def sample(video, outdir, seconds, every=2):
    """1 frame every `every` seconds, as jpegs, via ffmpeg."""
    cmd = [FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-i', video]
    if seconds:
        cmd += ['-t', str(seconds)]
    cmd += ['-vf', f'fps=1/{every}', os.path.join(outdir, 'f_%04d.jpg')]
    subprocess.run(cmd, check=True)
    return sorted(os.path.join(outdir, f) for f in os.listdir(outdir) if f.endswith('.jpg'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('video')
    ap.add_argument('--start', required=True, help='wall clock of the first frame, ISO 8601 with offset')
    ap.add_argument('--seconds', type=int, default=0, help='only process the first N seconds')
    ap.add_argument('--every', type=int, default=2)
    ap.add_argument('--anchor', default=None)
    ap.add_argument('--db', default='work/crowd/crowd.db')
    ap.add_argument('--heatmap', default=None, help='write one frame\'s density grid as a png')
    ap.add_argument('--model', default='yolo11n.pt')
    ap.add_argument('--conf', type=float, default=0.10,
                    help='detector confidence. 0.25 misses most of a distant crowd; '
                         '0.05 roughly doubles the count and starts inventing people')
    ap.add_argument('--imgsz', type=int, default=640,
                    help='640 beats 1280 and 1920 here -- upscaling past native hurts')
    a = ap.parse_args()

    import cv2, numpy as np
    from ultralytics import YOLO

    t0 = time.time()
    start = datetime.datetime.fromisoformat(a.start)
    anchor = json.load(open(a.anchor)) if a.anchor else None
    tmp = tempfile.mkdtemp(prefix='crowd_')
    try:
        frames = sample(a.video, tmp, a.seconds, a.every)
        print(f'{len(frames)} frames sampled, 1 every {a.every}s', flush=True)
        model = YOLO(a.model)
        print(f'model {a.model} loaded ({time.time()-t0:.1f}s)', flush=True)

        db = sqlite3.connect(a.db)
        db.executescript("""
          create table if not exists crowd_observation(
            ts_est text, ts_confidence text, source_type text, source_ref text,
            shot_id int, frame_idx int, n_detected int, grid_w int, grid_h int,
            density_grid_json text, flow_json text, skipped int, skip_reason text,
            camera_anchor_json text);""")

        prev_hist = prev_gray = None
        shot = 0
        rows = 0
        heat_written = False
        for i, fp in enumerate(frames):
            img = cv2.imread(fp)
            if img is None:
                continue
            h, w = img.shape[:2]
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            hist = cv2.calcHist([gray], [0], None, [64], [0, 256])
            cv2.normalize(hist, hist)

            # --- shot grouping -------------------------------------------------
            if prev_hist is not None:
                corr = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL))
                if corr < SHOT_CUT:
                    shot += 1
            prev_hist = hist

            # --- is the camera moving? ----------------------------------------
            skip, reason, flow_cells = 0, None, None
            if prev_gray is not None:
                fl = cv2.calcOpticalFlowFarneback(prev_gray, gray, None,
                                                  0.5, 3, 21, 3, 5, 1.2, 0)
                mag = np.linalg.norm(fl, axis=2)
                if float(np.median(mag)) > PAN_PX:
                    skip, reason = 1, f'pan (median flow {np.median(mag):.1f}px)'
                ch, cw = h // GRID_H, w // GRID_W
                flow_cells = [[[round(float(fl[r*ch:(r+1)*ch, c*cw:(c+1)*cw, 0].mean()), 2),
                                round(float(fl[r*ch:(r+1)*ch, c*cw:(c+1)*cw, 1].mean()), 2)]
                               for c in range(GRID_W)] for r in range(GRID_H)]
            prev_gray = gray

            # --- detect people -------------------------------------------------
            grid = [[0] * GRID_W for _ in range(GRID_H)]
            n = 0
            if not skip:
                res = model.predict(img, classes=[0], conf=a.conf, imgsz=a.imgsz, verbose=False)[0]
                boxes = res.boxes.xyxy.cpu().numpy() if res.boxes is not None else []
                tallest = 0.0
                for x1, y1, x2, y2 in boxes:
                    tallest = max(tallest, (y2 - y1) / h)
                    fx, fy = (x1 + x2) / 2, y2          # foot point, not centre
                    c = min(GRID_W - 1, max(0, int(fx / w * GRID_W)))
                    r = min(GRID_H - 1, max(0, int(fy / h * GRID_H)))
                    grid[r][c] += 1
                    n += 1
                if tallest > CLOSEUP_FRAC:
                    skip, reason = 1, f'close-up (tallest person {tallest:.0%} of frame)'

            ts = start + datetime.timedelta(seconds=i * a.every)
            db.execute('insert into crowd_observation values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (ts.isoformat(), 'derived from file start time + frame index',
                        'own-video', os.path.basename(a.video), shot, i, n, GRID_W, GRID_H,
                        json.dumps(grid), json.dumps(flow_cells), skip, reason,
                        json.dumps(anchor) if anchor else None))
            rows += 1
            print(f'  frame {i:3d} t={ts.strftime("%H:%M:%S")} shot={shot} '
                  f'people={n:3d}{"  SKIPPED: " + reason if skip else ""}', flush=True)

            if a.heatmap and not heat_written and not skip and n > 0:
                g = np.array(grid, dtype=np.float32)
                g = (g / max(g.max(), 1) * 255).astype('uint8')
                big = cv2.resize(g, (GRID_W * 60, GRID_H * 60), interpolation=cv2.INTER_NEAREST)
                heat = cv2.applyColorMap(big, cv2.COLORMAP_INFERNO)
                for r in range(GRID_H + 1):
                    cv2.line(heat, (0, r * 60), (GRID_W * 60, r * 60), (60, 60, 60), 1)
                for c in range(GRID_W + 1):
                    cv2.line(heat, (c * 60, 0), (c * 60, GRID_H * 60), (60, 60, 60), 1)
                cv2.putText(heat, f'{ts.strftime("%H:%M:%S")}  {n} detected',
                            (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
                cv2.imwrite(a.heatmap, heat)
                heat_written = True
                print(f'  -> heatmap written to {a.heatmap} (grid only, no image data)', flush=True)

        db.commit()
        db.close()
        print(f'\n{rows} rows -> {a.db}   elapsed {time.time()-t0:.1f}s', flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        print('sampled frames deleted', flush=True)


if __name__ == '__main__':
    main()
