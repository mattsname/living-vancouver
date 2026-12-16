"""Hotel Europe: Gastown's flatiron. The plan is the building.

This one is built from its real Overture outline rather than a parametric wedge, because the
wedge *is* what people recognise -- 18.4 m across the back, tapering 46 m to a rounded prow at
the Powell and Alexander fork. Any hand-fitted approximation of that is strictly worse than the
polygon the bake already holds. See footprint.py.

What the photographs settled, and the file that settled it:

  six storeys over a tall ground floor   29_Hotel_Europe_07 -- the floor band at street level is
                                         roughly 1.6 storeys and is glazed shopfront, not brick
  a heavy cornice that oversails hard    29_Hotel_Europe_07 -- it projects about a metre and
                                         sweeps unbroken around the prow, which is the single
                                         strongest line in the silhouette
  the cornice is deepest over the prow   29_Hotel_Europe_07, _10 -- it swells where it turns
  a bay-window stack on the nose         29_Hotel_Europe_07 -- full height, pale against the
                                         brick. Too fine to model at 600 m; a shallow pilaster
                                         strip stands in for it
  a canopy over the shopfronts           29_Hotel_Europe_07 -- continuous, at about 4.5 m

Heights are the LiDAR's: p50 21.2 m to the main roof, 24.8 m at the peak, which is the cornice
swell over the prow. So the brick body stops at 20 and the last 4.8 m is all cornice and
parapet -- a fifth of the height, which is why leaving it off makes the building look wrong.

REJECTED -- no massing information:
  29_Hotel_Europe_08  the lobby, interior
  29_Hotel_Europe_05  a Gastown streetscape; the hotel is a sliver at the far end
  29_Hotel_Europe_11  dusk, heavily backlit, the roofline is not readable
"""
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import planlib as P

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

plan = P.load_plan('hotel-europe')
ring = [tuple(p) for p in plan['ring']]

BODY = 20.0              # brick, to the underside of the cornice
CORNICE = 23.2           # and the top of it
PARAPET = 24.4
GROUND = 6.4             # the glazed shopfront storey
CANOPY = 4.5

# --- the shopfront storey, set back a little so the brick above reads as overhanging
P.extrude(P.offset_ring(ring, -0.5), 0.0, GROUND, cap_top=False, name='ground')

# --- the brick body
P.extrude(ring, GROUND - 0.1, BODY, cap_top=False, name='body')

# --- the canopy over the shopfronts. Thin, and barely proud of the wall: at a metre and a half
# it stopped being a canopy and became a plinth the building stood on.
P.extrude(P.offset_ring(ring, 0.8), CANOPY, CANOPY + 0.35, name='canopy')

# --- the cornice, and the parapet it carries
P.cornice(ring, BODY, CORNICE, out=1.15)
P.extrude(P.offset_ring(ring, 0.35), CORNICE, PARAPET, name='parapet')

# --- the prow needs nothing added. The polygon already rounds the nose over four short
# segments, and two attempts at modelling the cornice's swell over it -- a stacked pair of
# cylinders, then a single capped one -- both read as a blob sitting on the parapet rather than
# as part of the cornice. The swell is what puts the LiDAR peak at 24.8 against a 21.8 p90, so
# it is real; it is just smaller than the error in drawing it. The parapet carries the height
# instead and the wedge carries the recognition.

ob = P.finish('hotel-europe')
print(f'  target {plan["long_m"]} x {plan["short_m"]} x 24.8 m  (LiDAR {plan["heights"]})')

cam = P.studio(ob, colour=(0.60, 0.42, 0.33, 1))
out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/he'
P.shoot(cam, out, {'prow': (115, 12, 78), 'side': (190, 16, 85)}, 12.0)

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
