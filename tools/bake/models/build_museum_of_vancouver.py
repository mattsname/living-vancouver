"""Museum of Vancouver and the H R MacMillan Space Centre: a conical hat on a ring of columns.

One Overture polygon, 89 x 89 m, holding two things: a long low museum wing and the circular
Space Centre pavilion whose roof is the reason anyone looks. LANDMARKS.md had this as "low
enough that it reads as a shape only from close in", which is true of the wing and not of the
roof -- it is 26 m of white cone on a flat point in Vanier Park with nothing near it.

The LiDAR, masked by height, finds the pavilion inside the polygon:

    > 6 m    the whole site, u -38..+50
    >12 m    u -18..+48      the wing roof included
    >16 m    u -17..+22      the clerestory drum: about 40 m across
    >20 m    u  -3..+15      the cone
    >24 m    u  +4..+13, v 0..+9    the oculus, centred near u +8, v +4

So the pavilion sits at roughly (+6, +3) in model coordinates and the wing runs off to +u.

What the photographs settled, and the file that settled it:

  a conical roof, straight-sided     08_..._11 -- it is a cone, not a dome, and the slope is
                                     constant from eave to the flare at the top
  a wide overhanging eave            08_..._11 -- a deep soffit oversails the glass by several
                                     metres all the way round, carried on tapered columns
  a clerestory band under the cone   08_..._11 -- continuous glazing between the eave and the
                                     roof, which is what makes the cone look like it floats
  the apex flares the wrong way      08_..._11 -- the cone pinches in, then sweeps back out
                                     into a small open drum. That reversal is the whole roof;
                                     a plain cone misses it
  tapered columns, not a wall        08_..._11 -- the ground floor is set well back behind them

08_..._09 is tagged `proposed rendering` and was not used. 08_..._08 is the Crab sculpture in
the forecourt -- a landmark in its own right, and about 5 m across, which is below the size
anything gets modelled at here.

The model comes out 70 m along its long axis against the polygon's 89. That is deliberate.
The building really does fill the block -- mask the LiDAR at 6.5 m and the built area is 4,836
of the polygon's 4,824 square metres, so there is no forecourt to trim -- but the wing wraps
the pavilion, and extruding all of it buries the cone in a slab and loses the columns. The
wing is clipped back instead, which costs 19 m of a low wing nobody looks at and keeps the one
shape anybody recognises.

REJECTED -- gallery interiors, no massing information:
  08_..._01 (the 1950s gallery), _03 (1900s-1920s gateway), _04 (1930s-1940s), _02 (a display
  case of diamonds)
"""
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import planlib as P

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

plan = P.load_plan('museum-of-vancouver')
ring = P.hull([tuple(p) for p in plan['ring']])

CX, CY = 6.0, 3.0        # the pavilion's centre
WING = 7.6               # the museum wing's roof, low enough that the hat clears it
COL = 8.0                # the column tops, where the eave sits
EAVE_R = 23.0
EAVE_Z = 10.4
CLER_R = 17.5            # the clerestory drum
CLER_Z = 13.2
CONE_Z = 22.0            # where the cone pinches in
NECK_R = 3.2
TOP_Z = 26.4             # the oculus rim, and the LiDAR peak


def circle(cx, cy, r, n=36):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


# --- the museum wing. Clipped off the pavilion: the hull of this polygon spans u -38..+52 and
# the pavilion covers u -17..+29, so extruding the whole hull buries the cone in a slab and
# loses the columns entirely. Clipping the wing to u >= 4 leaves the pavilion standing clear
# on the plaza side and attached to the wing on the other, which is what _11 shows.
# (Clipping a convex ring by a half-plane stays convex, so the caps stay well-formed.)
wing = [(max(u, 4.0), v) for u, v in ring]
P.extrude(wing, 0.0, WING, cap_top=False, name='wing')
P.cornice(wing, WING, WING + 1.0, out=0.9)
# the taller part, at the far end -- the LiDAR's >16 m mask sits away from the cone
P.extrude([(u * 0.5 + 24, v * 0.5) for u, v in wing], WING, 15.0, cap_top=False, name='wing-upper')
P.cornice([(u * 0.5 + 24, v * 0.5) for u, v in wing], 15.0, 16.0, out=0.8)

# --- the pavilion: tapered columns, a glazed wall set well back behind them
P.taper(circle(CX, CY, CLER_R - 1.0), circle(CX, CY, CLER_R - 2.5), 0.0, COL,
        cap_top=False, name='pavilion-wall')
for i in range(16):
    a = 2 * math.pi * i / 16
    bpy.ops.mesh.primitive_cone_add(vertices=6, radius1=1.5, radius2=0.9, depth=COL,
                                    location=(CX + (EAVE_R - 2.5) * math.cos(a),
                                              CY + (EAVE_R - 2.5) * math.sin(a), COL / 2))

# --- the eave: a wide disc with a deep soffit, oversailing the columns
P.taper(circle(CX, CY, EAVE_R - 3.0), circle(CX, CY, EAVE_R), COL, EAVE_Z - 1.1,
        cap_top=False, name='soffit')
P.extrude(circle(CX, CY, EAVE_R), EAVE_Z - 1.1, EAVE_Z, name='eave')

# --- the clerestory drum
P.taper(circle(CX, CY, EAVE_R - 4.0), circle(CX, CY, CLER_R), EAVE_Z, EAVE_Z + 0.6,
        cap_top=False, name='step')
P.extrude(circle(CX, CY, CLER_R), EAVE_Z + 0.6, CLER_Z, cap_top=False, name='clerestory')

# --- the cone, then the reverse flare into the oculus. The flare is modelled in three rings
# because the profile changes sign: it narrows to the neck and then opens out again.
P.taper(circle(CX, CY, CLER_R + 1.2), circle(CX, CY, NECK_R + 2.2), CLER_Z, CONE_Z,
        cap_top=False, name='cone')
P.taper(circle(CX, CY, NECK_R + 2.2), circle(CX, CY, NECK_R), CONE_Z, CONE_Z + 1.6,
        cap_top=False, name='neck')
P.taper(circle(CX, CY, NECK_R), circle(CX, CY, NECK_R + 2.0), CONE_Z + 1.6, TOP_Z - 0.8,
        cap_top=False, name='flare')
P.extrude(circle(CX, CY, NECK_R + 2.0), TOP_Z - 0.8, TOP_Z, name='oculus')

ob = P.finish('museum-of-vancouver')
print(f'  target {plan["long_m"]} x {plan["short_m"]} x {TOP_Z} m  (LiDAR {plan["heights"]})')

cam = P.studio(ob, colour=(0.86, 0.85, 0.82, 1), res=(960, 700))
out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/mov'
P.shoot(cam, out, {'street': (200, 11, 185), 'aerial': (215, 34, 165)}, 13.0)

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
