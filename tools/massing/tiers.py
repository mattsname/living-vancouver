"""Turn the roof surface over one footprint into a stack of tiers.

The bake today gives a footprint one height. It takes the 80th percentile of the height-above-
ground cells inside the footprint (the 92nd for anything under 350 m2), unless Overture states a
height, in which case Overture wins outright. One number, one prism, whatever shape the roof is.

That is right for the house stock and wrong for downtown, and wrong in both directions:

  Park Place, 666 Burrard.  Overture says 25.045 m. The LiDAR says 20 m over 187 cells and
    140 m over 423 -- a 35-storey tower standing on a low podium. Overture wins, so the city
    draws a 2,831 m2 box 25 m tall where a 140 m tower should be.
  Cathedral Place, 925 West Georgia.  Overture says 116.4 m and the roof reads 55 to 121 over
    four distinct shoulders. One prism at 116 squares off a tower that steps twice and finishes
    in a chateau roof.

A tier is a height the roof actually sits at, and the region at or above it. Tiers nest by
construction -- everything at or above 140 m is also at or above 20 -- so the stack extrudes as
prisms, each starting at the tier below it and ending at its own level, and comes out closed.

The clustering is one-dimensional and deliberately plain. Sort the roof heights, split wherever
there is a gap wider than GAP, and keep a group only if it covers MIN_AREA of ground and sits
MIN_STEP clear of its neighbour. A mean-shift or a Gaussian mixture was tried on paper and buys
nothing: roof heights are not a mixture of anything, they are a handful of flat planes with
noise, and the question "is there a gap here" is the whole of it.

What this does not try to guess, and flags instead:

  overhangs   where the surface spills well past the footprint. A cantilevered floor plate is
              real geometry, but inferring its outline from a 2 m surface means inventing the
              wall it hangs off. Reported, not built.
  rebuilt     where a 'New Building' permit was issued in 2022 or later. The cloud was flown in
              2022, so the surface may predate the building that is there now.
"""
import numpy as np
import rasterio.features
import shapely

GAP = 6.0            # m of empty height between groups before they are separate tiers
MIN_STEP = 5.0       # m a tier has to stand clear of the one below it to be worth a tier
MIN_AREA = 20.0      # m2 of ground, as asked: anything smaller is a vent, a lift head or noise
MIN_CELLS = 5        # at 2 m a 20 m2 tier is 5 cells; fewer than that is not a plane whatever
                     # the resolution, so this one stays a count and not an area
# Douglas-Peucker on a traced outline. 2.5 m, the same tolerance bake.py uses for its mid LOD,
# and it has to be this large: the outline comes off a 2 m grid as a staircase, and a staircase
# of 2 m treads departs from its own diagonal by up to 1.41 m, so anything under that keeps
# every step. Measured on Park Place's tower tier, which traces as 91 vertices:
#
#   tolerance   vertices   area error
#        1.2m         65        0.0%     the staircase, intact. Walls read as corrugated iron.
#        2.0m         12        1.1%
#        2.5m          8        0.5%     the tower, as the eight-sided thing it is
#        3.0m          7        2.9%     a corner goes
#
# A morphological close before simplifying was tried and buys nothing the tolerance does not.
SIMPLIFY = 2.5
COLLAR_IN = 3.0      # m: the ring the overhang is measured in starts here, clear of the wall
COLLAR_OUT = 9.0     # m: and ends here, which is further than a floor plate cantilevers
OVERHANG = 40.0      # m2 in that ring before it is worth reporting, or OVERHANG_FRAC of the
OVERHANG_FRAC = 0.12 # footprint, whichever is larger -- a big building has a big ring
FLOOR = 2.5          # m above ground before a cell counts as roof at all
SLOPE_RING = 3.0     # m: a terrace that vanishes when eroded this far is a slope, not a step


def cluster(h, cells_per_m2):
    """Tier levels, lowest first, from the roof heights inside one footprint.

    `h` is a flat array of heights above ground; `cells_per_m2` converts a group's cell count
    into ground area. Returns a list of (level, cut, area):

      level  metres above ground to extrude this tier to -- where its roof plane sits
      cut    metres above ground at which this tier's ground starts -- the threshold whose
             at-or-above region is the tier's outline
      area   m2 of ground the group's own cells cover

    Two numbers rather than one because they answer different questions and a single percentile
    cannot answer both. `level` has to be robust to what stands on a roof: the 80th percentile
    of the group keeps the plane and leaves the lift overrun, the mast and the window-washing
    rig above it. `cut` has to be robust to what hangs below: a parapet, a sloped reveal and a
    cell that straddles the edge all read a few metres low, so the threshold belongs in the
    empty gap under the group, not at the group's own foot.

    Deriving both from one percentile is what the first attempt did and it fails on a flat roof
    with noise over it. Park Place's plateau reads 135 to 153; taking the 95th gives 143 and
    then asking for everything at or above 143 keeps a third of the plateau, so the tower came
    out 280 m2 at the top instead of 1,692.
    """
    if len(h) < MIN_CELLS:
        return []
    s = np.sort(h)
    # split at every gap wider than GAP
    idx = np.flatnonzero(np.diff(s) > GAP) + 1
    groups = np.split(s, idx)
    out = []
    low = FLOOR
    for g in groups:
        if len(g) >= MIN_CELLS and len(g) / cells_per_m2 >= MIN_AREA:
            # the cut sits in the middle of the empty band under the group
            out.append((float(np.percentile(g, 80)), (low + float(g[0])) / 2,
                        len(g) / cells_per_m2))
        low = float(g[-1])
    if not out:
        return []
    # merge anything that ended up within MIN_STEP of its neighbour, keeping the taller level
    merged = [out[0]]
    for lvl, cut, area in out[1:]:
        if lvl - merged[-1][0] < MIN_STEP:
            merged[-1] = (lvl, merged[-1][1], merged[-1][2] + area)
        else:
            merged.append((lvl, cut, area))
    return merged


def _trace(mask, transform, fp):
    """The outline of a boolean region, simplified and clipped to the footprint."""
    parts = []
    for geom, v in rasterio.features.shapes(mask.astype('u1'), mask=mask, transform=transform,
                                            connectivity=4):
        if not v:
            continue
        p = shapely.geometry.shape(geom)
        if p.area < MIN_AREA:
            continue
        # simplify before the clip, so the footprint's own edge survives as the outline. The
        # 2 m grid steps in and out by a metre along a wall that is actually straight, and
        # clipping first then simplifying rounds the building's corners off instead.
        p = p.simplify(SIMPLIFY)
        if p.is_empty or not p.is_valid:
            p = p.buffer(0)
        p = shapely.intersection(p, fp)
        for q in (p.geoms if hasattr(p, 'geoms') else [p]):
            if q.geom_type == 'Polygon' and q.area >= MIN_AREA:
                parts.append(q if q.is_valid else q.buffer(0))
    return [p for p in parts if not p.is_empty and p.geom_type == 'Polygon']


def tiers_for(fp, hag, canopy, transform, mask=None, others=None):
    """Every tier under one footprint.

    Returns a list of dicts, lowest first:
      level   metres above ground at the tier's roof
      area    m2 of ground the tier covers
      parts   list of Polygons, the tier's outline clipped to the footprint
    and a dict of flags: overhang_m2, max_height, cells.
    """
    from surface import roof_mask, rasterize_footprint
    if mask is None:
        mask = rasterize_footprint(fp, transform, hag.shape)
    roof = roof_mask(hag, canopy, FLOOR)
    inside = roof & mask
    flags = dict(cells=int(inside.sum()), max_height=0.0, overhang_m2=0.0)
    if not inside.any():
        return [], flags
    h = hag[inside]
    flags['max_height'] = float(h.max())
    # From the transform, not a constant. The rasters are 2 m, but a patch built from class 6
    # LAS points is whatever resolution it was asked for, and MIN_AREA is in square metres --
    # hard-coding 4 m2 a cell would make every area threshold wrong by the square of the
    # resolution ratio the moment a finer grid turned up.
    cell_m2 = abs(transform.a * transform.e)
    cells_per_m2 = 1 / cell_m2
    levels = cluster(h, cells_per_m2)

    # Surface that belongs to this building but falls outside its footprint: a cantilever, a
    # canopy, or simply a footprint drawn tighter than the building.
    #
    # Measured in a ring from COLLAR_IN to COLLAR_OUT metres outside the wall, with every other
    # footprint cut out of it. Two things had to be taken out of this test before it said
    # anything:
    #
    #   the neighbours.  Downtown blocks are built party wall to party wall, so a plain collar
    #     is mostly next door's roof, and all six buildings in the trial block reported 200-300
    #     m2 of overhang -- each of them measuring its neighbour.
    #   the fringe.  A 2 m grid puts a wall's own return in the cell straddling it, so every
    #     building has a one-cell halo of roof outside its footprint. On a 500 m2 building that
    #     is 180 m2 of pure rasterisation slop, which is why the median over a downtown tile was
    #     142 m2 and 97% of buildings came back flagged. Starting the ring 3 m out drops it.
    #
    # What is left is surface standing clear of the wall, over ground nobody has a footprint
    # for. Vegetation is already out, via roof_mask.
    grow = shapely.buffer(fp, COLLAR_OUT)
    ring = shapely.difference(grow, shapely.buffer(fp, COLLAR_IN))
    if others is not None and not shapely.is_empty(others):
        ring = shapely.difference(ring, others)
    collar = (rasterize_footprint(ring, transform, hag.shape) & ~mask
              if not ring.is_empty else np.zeros_like(mask))
    if levels and collar.any():
        near = roof & collar & (hag > levels[0][0] - MIN_STEP)
        flags['overhang_m2'] = float(near.sum() * cell_m2)

    out = []
    for lvl, cut, area in levels:
        # everything at or above this tier's cut, which is why the stack nests
        reg = inside & (hag >= cut)
        if reg.sum() < MIN_CELLS:
            continue
        parts = _trace(reg, transform, fp)
        if not parts:
            continue
        out.append(dict(level=lvl, area=area, parts=parts))
    # The lowest tier should be the whole footprint: a wall stands under every part of a roof,
    # and tracing the lowest region can lose the strip the cloud had no return over (an awning,
    # a light well, a cell shadowed by the tower next door).
    if out:
        out[0]['parts'] = [fp if fp.is_valid else fp.buffer(0)]
    return _drop_slopes(out), flags


def selftest():
    """The three readings this has to get right, from synthetic surfaces. No pytest in this
    repo, so run it directly:  python tools/massing/tiers.py

    Each case is a 2 m grid of heights, which is what the real thing is handed.
    """
    import sys
    from rasterio.transform import Affine
    ok = True

    def case(name, hag, fp, bottom, top, most):
        """Assert the bottom and the top, and a ceiling on how many tiers come between.

        Deliberately not an exact list. What matters is that the stack starts and finishes in
        the right place and does not fragment; which intermediate shoulders a particular
        surface earns is a judgement the slope test makes on the geometry in front of it, and
        pinning it exactly would make this a change detector rather than a test.
        """
        nonlocal ok
        T = Affine(2, 0, 0, 0, -2, hag.shape[0] * 2)
        ts, _ = tiers_for(fp, hag, np.zeros_like(hag), T)
        got = [round(t['level']) for t in ts]
        good = (bool(got) and abs(got[0] - bottom) <= 3 and abs(got[-1] - top) <= 3
                and len(got) <= most)
        ok = ok and good
        print(f'  {"ok  " if good else "FAIL"} {name}: {got} '
              f'(wanted {bottom}..{top} in at most {most} tiers)')

    n = 40
    fp = shapely.box(10, 10, 70, 70)

    # a tower on a podium: the whole footprint at 20 m, the middle at 140 with noise over it
    h = np.full((n, n), np.nan, 'f4')
    h[5:35, 5:35] = 20.0
    h[12:28, 12:28] = 140.0
    h[14:16, 14:16] = 152.0                      # a lift overrun, which must not set the level
    case('tower on a podium', h, fp, 20, 140, 2)

    # A chamfered crown: a continuous slope from 90 to 140 in six 10 m steps, each one a single
    # 2 m ring. Six groups go in. Drawn as six prisms that is a wedding cake, so the slope test
    # has to collapse them -- but not to nothing: a 50 m chamfer spreading 12 m horizontally is
    # fairly described by one intermediate shoulder, and the ring widens as it descends until
    # one of them survives the erosion. Three is right. Six would be the bug.
    h = np.full((n, n), np.nan, 'f4')
    h[5:35, 5:35] = 20.0
    for k, lvl in enumerate([90, 100, 110, 120, 130, 140]):
        h[12 + k:28 - k, 12 + k:28 - k] = lvl
    case('a chamfer is not a staircase', h, fp, 20, 140, 3)

    # a flat shed: one tier, and the level is the roof not the parapet
    h = np.full((n, n), np.nan, 'f4')
    h[5:35, 5:35] = 8.0
    case('a flat shed', h, fp, 8, 8, 1)

    print('selftest:', 'ok' if ok else 'FAILED')
    sys.exit(0 if ok else 1)


def _drop_slopes(out):
    """Throw away the tiers that are a sloping wall rather than a step.

    A tier is only worth drawing if it leaves a terrace -- its own ground minus the ground the
    tier above stands on. Measuring that terrace by area alone is not enough, because a tapered
    or chamfered tower leaves a terrace at every level: Park Place's crown ramps from 90 m to
    140 m over four cells of 2 m grid and so clusters into five groups, each leaving a ring of
    80 to 130 m2. Drawn as five prisms that is a wedding cake where the building has one slope.

    The ring is the tell. Erode the terrace by SLOPE_RING; a genuine setback -- a podium roof, a
    low wing, a plant deck -- has something left in the middle, and a ring 4 m wide has nothing.
    So Park Place comes out as what it is, a 140 m tower on a 19 m podium, and Cathedral Place
    keeps the low wing and the shoulder its tower actually steps back from.

    The topmost tier is always kept: it is the roof, and there is no tier above it to compare to.
    """
    if len(out) < 2:
        return out
    keep = [out[-1]]
    for t in reversed(out[:-1]):
        above = shapely.union_all([p for u in keep for p in u['parts']])
        terrace = shapely.difference(shapely.union_all(t['parts']), above)
        if terrace.is_empty or terrace.area < MIN_AREA:
            continue
        if shapely.buffer(terrace, -SLOPE_RING).is_empty:
            continue
        keep.insert(0, t)
    return keep


if __name__ == '__main__':
    selftest()
