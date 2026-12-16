"""Vancouver House: a triangle at the bottom, a quadrilateral at the top, and a loft between.

The batch build used forms.FORMS['twist'] with turn=40, which rotates the floor plate as it
rises. That is the wrong operation. Vancouver House does not rotate -- it *changes shape*. The
base is a triangle, squeezed by the Granville Bridge off-ramps it stands between, and the plate
grows outward on two sides as it rises until it is a full quadrilateral about a third of the
way up. Above that it is a straight prism to the roof. Rotating a constant plate through 40
degrees produces a sheared box, which is why REFERENCES-WANTED.md recorded that the batch model
"flares the right way but the twist is invisible": there was no twist to see.

What the photograph settled:

  01_Vancouver_House_01 (southwest elevation) is the whole answer. The right-hand edge of the
  tower leans outward from the base and goes vertical a little over a third of the way up; every
  floor above that is identical. Two surfaces, not a spiral.

A note on method, because the obvious measurement does not work here. The LiDAR is a surface
model: one height per ground cell, the top one. Masking it at a series of heights and reading
off the plan gives the same 51 x 48 m outline at 40 m as at 150 m -- not because the tower is
prismatic, but because the roof plate overhangs the base and the scan can only ever see the
roof. The overhang is invisible from above by construction. So:

  the roof plate     from the LiDAR, the >110 m mask traced and hulled: 7 points, 1,694 m2,
                     53.8 x 48.2 m. This is measured
  the base triangle  inscribed in that plate, apex at the ramp end, 526 m2, which is 31% of the
                     plate. This is from the photograph and the published floor count, not
                     measured, and it is the one number here that is a judgement
  the morph height   40% of the architectural height, from where the leaning edge goes vertical
                     in 01_..._01

The low mass running from u +30 to +64 in the LiDAR -- 40 m of it, under 40 m high -- is the
podium wrapping the ramps. It is the reason the base is a triangle and it is drawn here too.

REJECTED -- the tower is there but too distant or too obstructed to measure:
  01_..._07, _08   skyline views from across False Creek; the tower is under 200 px tall
"""
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import planlib as P

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

plan = P.load_plan('vancouver-house')
plate = [tuple(p) for p in plan['ring']]

H = 149.0                # architectural height, to the roof plate
MAST = 157.6             # the LiDAR peak, mechanical penthouse and mast
MORPH = 0.40             # where the leaning faces go vertical
N = 28                   # points per lofted ring

# The base triangle: apex at the +u end, where the ramps pinch it, and a base edge across the
# far end. Its corners are three of the roof plate's own corners, so the loft lands cleanly.
APEX = (26.91, -6.75)
BASE = [APEX, (-26.91, 2.33), (-22.97, -17.88)]

tri = P.resample_ring(BASE, N, start=APEX)
top = P.resample_ring(plate, N, start=APEX)

# --- the loft: triangle at the ground, full plate at MORPH. Stepped in slices rather than one
# taper, so the leaning faces read as the stack of floor plates they are.
SLICES = 9
for i in range(SLICES):
    a, b = i / SLICES, (i + 1) / SLICES
    ra = [(tri[k][0] + (top[k][0] - tri[k][0]) * a, tri[k][1] + (top[k][1] - tri[k][1]) * a)
          for k in range(N)]
    rb = [(tri[k][0] + (top[k][0] - tri[k][0]) * b, tri[k][1] + (top[k][1] - tri[k][1]) * b)
          for k in range(N)]
    P.taper(ra, rb, H * MORPH * a, H * MORPH * b, cap_top=False, name='flare')

# --- the prism above it
P.extrude(top, H * MORPH, H, cap_top=False, name='shaft')

# --- the roof: a parapet, then the mechanical penthouse and mast that make up the last 8.6 m
P.extrude(P.offset_ring(top, 0.6), H - 1.4, H + 1.2, name='parapet')
inner = [(u * 0.52, v * 0.52) for u, v in top]
P.extrude(inner, H, MAST - 3.0, name='plant')
bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.8, depth=4.0,
                                    location=(0.0, 0.0, MAST - 2.0))

# --- the podium that wraps the ramps, at the +u end and low
P.extrude([(30.0, -18.0), (62.0, -14.0), (62.0, 12.0), (30.0, 16.0)], 0.0, 22.0, name='podium')
P.extrude([(31.0, -14.0), (58.0, -11.0), (58.0, 9.0), (31.0, 12.0)], 22.0, 34.0, name='podium2')

ob = P.finish('vancouver-house')
print(f'  target 132 x 52 x {MAST} m   plate {plan["long_m"]} x {plan["short_m"]}, '
      f'base triangle 31% of it, morph completes at {H * MORPH:.0f} m')

cam = P.studio(ob, colour=(0.74, 0.70, 0.66, 1), res=(760, 1000))
out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/vh'
P.shoot(cam, out, {'southwest': (225, 10, 400), 'east': (110, 12, 400)}, 70.0)

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
