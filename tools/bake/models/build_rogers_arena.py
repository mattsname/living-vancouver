"""Rogers Arena: a shallow dome on a louvred drum -- and the tower that shares its polygon.

The batch build specified this at 98 m. Rogers Arena is about 40. The 98 is a residential tower
standing on the arena's own podium at the northwest corner, inside the same Overture footprint,
and the LiDAR separates the two cleanly:

    the arena        3,022 cells, u -67..+88, v -58..+57, roof p90 36.0, max 40.5
    the tower          405 cells, u -76..-30, v +15..+63, p50 86.2, p90 95.4, max 98.3

85% of the footprint is between 20 and 40 m. The 70-100 m cluster is 11% of it in one corner.
Taking the polygon's peak as the building's height -- which is what SPEC did -- would have put
a 98 m arena on Expo Boulevard. Third time this has come up: the Marine Building (143 m was the
neighbour's glass tower), the library (94 m was the office tower), now this.

The tower is modelled too, as a plain box, because `replaces` suppresses the Overture footprint
for the whole polygon. Leave it out and a 95 m tower disappears from the city -- the fix for
one error would quietly cause another.

What the photographs settled, and the file that settled it:

  a very shallow segmental roof       18_Rogers_Arena_11 -- a low arc, nothing like a hemisphere.
                                      It rises about 8 m over a 110 m span
  a louvred drum under it             18_..._11 -- horizontal banding all the way round, above
                                      a continuous glazed concourse
  raking struts leaning outward       18_..._11 -- they stand off the drum and carry the eave
  a taller square entrance block      18_..._11, _12 -- flat-topped, at the east corner, with
                                      the signage on it. It clears the drum but not the dome
  the whole thing on a podium         18_..._11 -- a concrete plinth over a parking level, with
                                      the entry plaza on top of it

REJECTED -- statues and plaza furniture, no massing information:
  18_..._04 (Roger Neilson), _06 (Luc Bourdon memorial), _07 (Rick Hansen), _09 (banners)
  18_..._03  an e-sports event inside the bowl
"""
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import planlib as P

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)

plan = P.load_plan('rogers-arena')
ring = [tuple(p) for p in plan['ring']]

PODIUM = 10.0
DRUM_X, DRUM_Y = 10.0, 0.0
DRUM_A, DRUM_B = 74.0, 56.0
DRUM_Z = 31.5            # the louvred drum's head, where the roof springs
CROWN = 40.5             # the dome's crown, the arena's true peak
ENTRY_X, ENTRY_Y = 72.0, -14.0

TWR_X, TWR_Y = -53.0, 39.0
TWR_L, TWR_W = 44.0, 46.0
TWR_Z = 95.4


def ellipse(cx, cy, a, b, n=40):
    return [(cx + a * math.cos(2 * math.pi * i / n), cy + b * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def rect(cx, cy, l, w):
    hl, hw = l / 2, w / 2
    return [(cx - hl, cy - hw), (cx + hl, cy - hw), (cx + hl, cy + hw), (cx - hl, cy + hw)]


# --- the podium, on the real outline
P.extrude(ring, 0.0, PODIUM, cap_top=False, name='podium')
P.cornice(ring, PODIUM, PODIUM + 1.2, out=1.0)

# --- the concourse and the louvred drum above it
drum = ellipse(DRUM_X, DRUM_Y, DRUM_A, DRUM_B)
P.extrude(P.offset_ring(drum, -2.0), PODIUM, 20.0, cap_top=False, name='concourse')
P.extrude(drum, 19.5, DRUM_Z, cap_top=False, name='drum')

# --- the dome. A segmental cap, 9 m of rise over a 148 m span, built as rings rather than a
# hemisphere: in _11 the roof is almost flat and a hemisphere here would be 74 m tall.
RINGS = 5
prev = drum
for i in range(1, RINGS + 1):
    t = i / RINGS
    k = math.cos(t * math.pi / 2) ** 0.55
    cur = ellipse(DRUM_X, DRUM_Y, DRUM_A * k, DRUM_B * k)
    P.taper(prev, cur, DRUM_Z + (CROWN - DRUM_Z) * ((i - 1) / RINGS) ** 1.6,
            DRUM_Z + (CROWN - DRUM_Z) * t ** 1.6, cap_top=(i == RINGS), name='dome')
    prev = cur

# --- the banded fascia. The raking struts in _11 lean outward from the concourse to the eave,
# and an attempt at modelling them as tilted cylinders produced sticks poking out at 45 degrees
# -- the rotation has to be built from the strut's own direction vector, not from the plan
# angle. They are about 0.6 m across on a 148 m drum and invisible at the distance this is
# looked at, so the banding they sit in front of carries the facade instead.
for z0, z1 in ((20.5, 22.0), (24.0, 25.5), (27.5, 29.0)):
    P.extrude(P.offset_ring(drum, 0.7), z0, z1, name='band')
P.taper(P.offset_ring(drum, 2.2), drum, 19.0, 20.5, cap_top=False, name='eave')

# --- the entrance block at the east corner
P.extrude(rect(ENTRY_X, ENTRY_Y, 34.0, 44.0), PODIUM, 36.0, cap_top=False, name='entry')
P.cornice(rect(ENTRY_X, ENTRY_Y, 34.0, 44.0), 36.0, 37.6, out=0.9)

# --- the neighbouring tower, which shares this polygon and would vanish without this
P.extrude(rect(TWR_X, TWR_Y, TWR_L, TWR_W), PODIUM, TWR_Z, cap_top=False, name='tower')
P.cornice(rect(TWR_X, TWR_Y, TWR_L, TWR_W), TWR_Z, TWR_Z + 1.5, out=0.8)
P.extrude(rect(TWR_X, TWR_Y, TWR_L * 0.45, TWR_W * 0.45), TWR_Z, TWR_Z + 3.0, name='plant')

ob = P.finish('rogers-arena')
print(f'  target {plan["long_m"]} x {plan["short_m"]}; arena crown {CROWN} m, '
      f'tower {TWR_Z} m  (polygon peak {plan["heights"]["max"]} is the tower, not the arena)')

cam = P.studio(ob, colour=(0.68, 0.69, 0.70, 1), res=(1000, 680))
out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/ra'
P.shoot(cam, out, {'street': (200, 12, 390), 'aerial': (215, 40, 340)}, 26.0)

blend = sys.argv[sys.argv.index('--') + 2] if len(sys.argv) > sys.argv.index('--') + 2 else ''
if blend:
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    print(f'  saved {blend}')
