"""777 Hornby: an office tower on a retail podium, not a 75 m slab.

LANDMARKS.md listed this as "a plain rectangular tower; a box is the correct answer" and left
it alone. The shape judgement was right and the conclusion was wrong, because the box the bake
draws is not a box of the tower -- it is a box of the whole Overture polygon, 74.6 x 35.8 m,
extruded to the polygon's peak of 76.4 m. That is a 75 m long slab standing where a 36 m square
tower stands on a low podium.

The LiDAR splits it in one line. Masked by height inside the polygon:

    >10 m   598 cells, u -40..+34     the podium, the full footprint
    >20 m   282 cells, u  -2..+34     the tower, and it does not move again
    >60 m   282 cells, u  -2..+34     same cells
    >70 m   132 cells, u  +7..+29

The height histogram is two clean peaks and nothing between them: 316 cells at 10-20 m and 282
at 60-80 m. So a 14 m podium filling the block, and a 36 x 34 m tower on the +u half of it.
Half the polygon has nothing above 20 m on it at all.

No photograph was used. The archive folder for this landmark is
`10_777_Hornby_and_CF_Pacific_Centre` and every image in it is the shopping centre: mall
interiors, the Apple store, a payphone, the Granville and Pender entrances. The one general
view that shows a tower, `10_..._01_street_level_A_Street_Scene_in_Downtown_Vancouver_496`, is
the Pacific Centre north block at Granville and Robson with the Microsoft signage on it -- a
different building, one block east. Nothing in the folder shows 777 Hornby.

That is fine here. What was wrong with this building was its massing, and the massing is
measured. The character is a plain curtain-walled tower of its decade and nothing in the
reference set would change a line of it.

REJECTED -- all of 10_..._02 through _12: shopping centre interiors and entrances.
"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import planlib as P

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

plan = P.load_plan('777-hornby')
ring = [tuple(p) for p in plan['ring']]

PODIUM = 14.0
TWR_X, TWR_Y = 16.4, 1.0
TWR_L, TWR_W = 36.0, 34.0
TWR_Z = 74.0
TOP = 76.4               # the LiDAR peak: parapet and rooftop plant


def rect(cx, cy, l, w):
    hl, hw = l / 2, w / 2
    return [(cx - hl, cy - hw), (cx + hl, cy - hw), (cx + hl, cy + hw), (cx - hl, cy + hw)]


# --- the podium, on the real outline
P.extrude(P.offset_ring(ring, -0.6), 0.0, 6.0, cap_top=False, name='retail')
P.extrude(ring, 5.8, PODIUM, cap_top=False, name='podium')
P.cornice(ring, PODIUM, PODIUM + 1.4, out=1.0)

# --- the tower
twr = rect(TWR_X, TWR_Y, TWR_L, TWR_W)
P.extrude(twr, PODIUM, TWR_Z, cap_top=False, name='tower')

# mullion piers: at 600 m these are the only thing that stops a curtain wall reading as a
# blank slab, and they cost 4 triangles each
for i in range(len(twr)):
    (ax, ay), (bx, by) = twr[i], twr[(i + 1) % len(twr)]
    L = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
    n = max(2, int(L // 6))
    for k in range(1, n):
        t = k / n
        px, py = ax + (bx - ax) * t, ay + (by - ay) * t
        nx, ny = (by - ay) / L, -(bx - ax) / L
        P.extrude([(px + nx * 0.4 - ny * 0.5, py + ny * 0.4 + nx * 0.5),
                   (px + nx * 0.4 + ny * 0.5, py + ny * 0.4 - nx * 0.5),
                   (px - nx * 0.3 + ny * 0.5, py - ny * 0.3 - nx * 0.5),
                   (px - nx * 0.3 - ny * 0.5, py - ny * 0.3 + nx * 0.5)],
                  PODIUM, TWR_Z, cap_top=False, cap_bottom=False, name='pier')

# --- parapet and the plant room that carries the peak
P.cornice(twr, TWR_Z, TWR_Z + 1.2, out=0.6)
P.extrude(rect(TWR_X, TWR_Y, TWR_L * 0.5, TWR_W * 0.5), TWR_Z, TOP, name='plant')

ob = P.finish('777-hornby')
print(f'  target {plan["long_m"]} x {plan["short_m"]} x {TOP} m  (LiDAR {plan["heights"]}); '
      f'podium {PODIUM} m over the full block, tower {TWR_L} x {TWR_W} on half of it')

cam = P.studio(ob, colour=(0.62, 0.64, 0.67, 1), res=(760, 940))
out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/777'
P.shoot(cam, out, {'street': (205, 12, 215), 'along': (295, 10, 205)}, 34.0)

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
