"""Fairmont Hotel Vancouver: a stepped block under a steep copper chateau roof.

The second attempt. The batch build used forms.FORMS['chateau'] with roof=0.32, which put a
lumpy hipped roof over the whole 80 x 78 m footprint and pushed four turrets up through it as
spikes. It was deleted rather than committed. The error was not the turrets -- it was that the
roof does not sit on the footprint. It sits on a tower that is a third of the footprint's area.

The LiDAR says so plainly. Masked by height, inside the one Overture polygon:

    > 45 m    53 x 77 m    the main block, roof about 55 m
    > 75 m    26 x 57 m    the tower, cornice about 80 m
    > 95 m    10 x 23 m    the chateau roof's upper slopes and its ridge

Three rectangles, each about half the area of the one below, and the height histogram is just
as clear: peaks at 10-30 (the low wings), 50-60 (the block), 70-90 (the tower), and two lonely
cells at 110-120, which are the lantern.

Measured off 06_Fairmont_Hotel_Vancouver_05, scaling on the 112.2 m LiDAR peak:

  low wings            ~22 m   the Howe Street end of the block, five or six storeys
  main block cornice   ~55 m   ten storeys; matches the LiDAR's p50 of 54.9 exactly
  tower cornice        ~80 m   a crenellated parapet, not a flat edge
  roof eaves           ~81 m
  roof apex           ~104 m   so the roof alone is a fifth of the building's height
  lantern top         ~112 m   matches the 112.2 peak

What the photographs settled, and the file that settled it:

  the roof is hipped, not pyramidal   06_..._05 -- a short ridge runs back from the apex. The
                                      LiDAR agrees: the >95 m mask is 23 m long and 10 wide,
                                      which is a ridge, not a point
  turrets stand at the tower corners  06_..._05 -- they rise from the cornice and carry their
                                      own small steep caps. They are beside the roof, not
                                      through it, which is what the first attempt got wrong
  a row of gabled dormers at the eave 06_..._05
  a square lantern at the apex        06_..._05
  the block steps back twice          06_..._05 -- wings, then block, then tower

06_..._12 is a turret against a glass reflection; it confirms the turret caps are steep cones
rather than domes, and nothing else. 06_..._07 looks down on the roofs of Cathedral Place and
the hotel together and was used to confirm the ridge runs along the long axis.

REJECTED -- interiors, no massing information:
  06_..._08, _09, _11   the lobby
  06_..._10             a facade reflected in a neighbour's glass; the building is inside out
"""
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import planlib as P

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

plan = P.load_plan('hotel-vancouver')
ring = [tuple(p) for p in plan['ring']]

WING = 22.0                      # the low end of the block
BLOCK_Z = 55.0                   # the main cornice
BLOCK_X, BLOCK_L, BLOCK_W = -8.0, 53.0, 77.0
TOWER_X, TOWER_Y = -8.0, -2.3
TOWER_L, TOWER_W = 26.0, 57.0
TOWER_Z = 80.0                   # the tower's crenellated parapet
EAVES = 81.0
APEX = 103.5
RIDGE_L = 23.0
LANTERN = 112.2


def rect(cx, cy, l, w):
    hl, hw = l / 2, w / 2
    return [(cx - hl, cy - hw), (cx + hl, cy - hw), (cx + hl, cy + hw), (cx - hl, cy + hw)]


# --- the low wings, on the real outline
P.extrude(ring, 0.0, WING, cap_top=False, name='wings')
P.cornice(ring, WING, WING + 1.6, out=0.8)

# --- the main block
blk = rect(BLOCK_X, 0.0, BLOCK_L, BLOCK_W)
P.extrude(blk, 0.0, BLOCK_Z, cap_top=False, name='block')
P.cornice(blk, BLOCK_Z, BLOCK_Z + 2.0, out=1.1)

# --- the tower
twr = rect(TOWER_X, TOWER_Y, TOWER_L, TOWER_W)
P.extrude(twr, BLOCK_Z, TOWER_Z, cap_top=False, name='tower')
P.cornice(twr, TOWER_Z, TOWER_Z + 1.8, out=1.2)

# --- the chateau roof: a steep hip, lofted from the eaves to a short ridge.
# Rise 22.5 m over a 14.5 m run is about 57 degrees, which is what the photograph shows.
eave = rect(TOWER_X, TOWER_Y, TOWER_L + 3.0, TOWER_W + 3.0)
ridge = rect(TOWER_X, TOWER_Y, 0.9, RIDGE_L)
P.taper(eave, ridge, EAVES, APEX, cap_top=True, name='roof')
P.taper(rect(TOWER_X, TOWER_Y, TOWER_L + 3.0, TOWER_W + 3.0),
        rect(TOWER_X, TOWER_Y, TOWER_L + 1.0, TOWER_W + 1.0),
        EAVES - 1.2, EAVES, cap_top=False, name='eave')

# --- the lantern at the apex
P.extrude(rect(TOWER_X, TOWER_Y, 5.0, 5.0), APEX - 1.0, LANTERN - 3.0, name='lantern')
P.taper(rect(TOWER_X, TOWER_Y, 5.6, 5.6), rect(TOWER_X, TOWER_Y, 0.4, 0.4),
        LANTERN - 3.0, LANTERN, name='lantern-cap')

# --- the corner turrets. They stand on the tower's corners and carry their own caps; the
# previous build had them rising from the footprint's corners, 25 m out, which is why they
# punched through the roof instead of flanking it.
for sx in (-1, 1):
    for sy in (-1, 1):
        tx = TOWER_X + sx * (TOWER_L / 2 - 0.4)
        ty = TOWER_Y + sy * (TOWER_W / 2 - 0.4)
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=2.2, depth=TOWER_Z - 62.0,
                                            location=(tx, ty, (62.0 + TOWER_Z) / 2))
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=2.6, depth=1.4,
                                            location=(tx, ty, TOWER_Z + 0.7))
        bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=2.4, radius2=0.15, depth=9.0,
                                        location=(tx, ty, TOWER_Z + 5.9))

# --- gabled dormers along the two long eaves. TOWER_L is the X dimension and TOWER_W the Y,
# and the tower is 26 x 57: the long faces are the ones at +-X, so the dormers step in Y.
# Stepping them in X put all ten on the two 26 m ends, crowded five to a face.
for sx in (-1, 1):
    for k in range(7):
        dx = TOWER_X + sx * (TOWER_L / 2 + 0.4)
        dy = TOWER_Y + (k - 3) * 6.4
        P.extrude(rect(dx, dy, 3.0, 3.4), EAVES, EAVES + 4.2, cap_top=False, name='dormer')
        P.taper(rect(dx, dy, 3.0, 3.4), rect(dx, dy, 3.0, 0.5),
                EAVES + 4.2, EAVES + 6.6, name='dormer-cap')

ob = P.finish('hotel-vancouver')
print(f'  target {plan["long_m"]} x {plan["short_m"]} x {LANTERN} m  (LiDAR {plan["heights"]})')

cam = P.studio(ob, colour=(0.76, 0.74, 0.70, 1), res=(820, 980))
out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/hv'
P.shoot(cam, out, {'street': (115, 14, 270), 'roof': (205, 34, 180)}, 55.0)

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
