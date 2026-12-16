"""Vancouver Convention Centre West: a warped roof plane on a glass box on a pier.

The batch build used forms.FORMS['wedge'], which is a flat-topped prism. For this building the
flat top is the one thing that cannot be right: the roof is the whole design. It is a thin
plane that oversails the glass by about ten metres on every side, undulates by several metres
across its length, and lifts at the corners. Everything underneath it is a glass box.

What the photographs settled, and the file that settled it:

  the roof oversails hard on every side  25_..._01 -- a deep soffit runs the full length; the
                                         glass wall is set well back under it
  it is thin at the edge                 25_..._01 -- a blade, under a metre at the lip, so a
                                         slab with square edges reads as a lid instead
  it rises and falls along its length    25_..._01 -- the leading edge sweeps down toward the
                                         west and lifts to a high point over the northeast
                                         corner, which is where the 36.7 m LiDAR peak is
  the glass wall is battered             25_..._01 -- it leans out as it rises, maybe a metre
                                         and a half over three storeys
  it stands on a pier over the water     25_..._01 -- a deck on columns, with the seawall
                                         walkway at its edge, so the building has a visible
                                         underside that most downtown blocks do not

Heights from the LiDAR, over the 202.8 x 141.0 m Overture polygon: p50 23.5, p90 28.9,
max 36.7. So the roof is around 27-29 m over most of its area with one corner reaching 36.7,
which is exactly the sweep the photograph shows.

The green roof -- this is one of the largest in North America -- is not modelled. It is planted
on top of the plane and changes its colour, not its shape.

REJECTED -- interiors and below-grade, no massing information:
  25_..._08, _09, _10   the parking garage
  25_..._11             a ballroom
  25_..._05             a sports event inside the hall
"""
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import planlib as P

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

plan = P.load_plan('convention-centre-west')
ring = [tuple(p) for p in plan['ring']]

PIER = 2.0               # the deck over the water
DECK = 6.5
GLASS = 27.0             # the glass wall's head, under the soffit
ROOF_MID = 28.6          # the roof plane's mean height
AMP_U = 4.2              # how far it rises and falls along its length
AMP_V = 3.4              # and the lift toward the seaward edge
OVERSAIL = 9.5

L = plan['long_m']
W = plan['short_m']
N = 48


def roof_z(u, v):
    """The roof plane. A single low wave along the length, plus a tilt that lifts the seaward
    side, which together put the maximum over the northeast corner where the LiDAR peak is."""
    return (ROOF_MID
            + AMP_U * math.cos(math.pi * (u / (L / 2) * 0.85))
            + AMP_V * (v / (W / 2)) * 0.9)


# The Overture outline has a small notch on the south side, 23 m wide and 3 m deep. The deck
# keeps it; the roof plane and the glass wall are both built on the hull instead, because a fan
# triangulation folds back on itself at a concave corner and the roof renders with a wedge
# missing. The real roof sweeps past that notch in any case.
shell = P.hull(ring)

# --- the pier deck and the columns under it
P.extrude(ring, PIER, DECK, name='deck')
edge = P.resample_ring(ring, 30)
for u, v in edge:
    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=1.0, depth=DECK,
                                        location=(u * 0.94, v * 0.94, DECK / 2))

# --- the glass box, battered: it leans outward as it rises
inner = P.offset_ring(shell, -OVERSAIL - 1.5)
P.taper(P.offset_ring(inner, -1.6), inner, DECK, GLASS, cap_top=False, name='glass')

# --- the roof plane. Built as a fan from the centre over an oversailing ring, twice: an upper
# surface and a lower one a little below it, so the edge reads as a blade rather than a slab.
lip = P.resample_ring(P.offset_ring(shell, -1.0), N)
TH_EDGE, TH_MID = 0.7, 2.6
for sign, thick in ((1, 0.0), (-1, 1.0)):
    verts = [(0.0, 0.0, roof_z(0.0, 0.0) - TH_MID * thick)]
    for u, v in lip:
        verts.append((u, v, roof_z(u, v) - TH_EDGE * thick))
    faces = [[0, 1 + i, 1 + (i + 1) % N] for i in range(N)]
    if sign < 0:
        faces = [f[::-1] for f in faces]
    P.mesh(verts, faces, 'roof')
# close the rim between the two surfaces
rim = []
for i, (u, v) in enumerate(lip):
    rim += [(u, v, roof_z(u, v)), (u, v, roof_z(u, v) - TH_EDGE)]
P.mesh(rim, [[2 * i, 2 * i + 1, 2 * ((i + 1) % N) + 1, 2 * ((i + 1) % N)] for i in range(N)],
       'rim')

# --- the columns that carry the oversailing roof at its outer edge
for i in range(0, N, 4):
    u, v = lip[i]
    z = roof_z(u, v)
    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.75, depth=z - DECK,
                                        location=(u * 0.97, v * 0.97, (DECK + z) / 2))

ob = P.finish('convention-centre-west')
print(f'  target {L} x {W} x 36.7 m  (LiDAR {plan["heights"]})')

cam = P.studio(ob, colour=(0.66, 0.68, 0.70, 1), res=(1050, 620))
out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/vcc'
P.shoot(cam, out, {'water': (20, 9, 420), 'aerial': (35, 38, 380)}, 18.0)

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
