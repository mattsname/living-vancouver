"""What a building is faced in, and what colour it is.

Two separate questions, answered from different places.

**Class** is one of glass, concrete, brick, metal, other. It chooses which facade the shader
draws -- the window spacing, the floor height, how reflective the glazing is -- and it maps onto
the palette the shader already has (web/src/engine/buildings.ts, `st`), so nothing in the
renderer has to learn a new material. The order of evidence:

  1. OSM `building:material` / `building:facade:material`, where somebody has surveyed it.
  2. Overture's class and subtype, which carry use rather than material, but a church is
     masonry and a hangar is metal often enough to beat a guess.
  3. The bake's own style(), which picks from neighbourhood, height and footprint area. It is
     a good guess -- the skyline really is glass point towers on concrete podiums -- and it is
     what the city is baked with today, so falling back to it changes nothing where there is
     nothing better to say.

**Colour** is measured, not guessed:

  walls   OSM `building:colour`, when tagged. Rarely is.
  roofs   the median of the orthophoto inside the footprint, eroded clear of the parapet.

Roof colour is the one that earns its keep. The shader gives every roof in a style the same two
or three greys, so a block of downtown reads as one material from above -- and from above is
most of what a camera over a city sees. The orthophoto knows that Christ Church Cathedral has a
dark slate roof, Park Place's podium is pale gravel and the tower's mechanical deck is white.

No photo textures. A colour is three bytes per building, carried on the vertex, and the facade
shader keeps drawing the floor lines and window bands it already draws.
"""
import re

# the shader's palette, by index, from web/src/engine/buildings.ts
STY = {k: i for i, k in enumerate(
    ['wood', 'brick', 'brownstone', 'stone', 'concrete', 'glass', 'industrial', 'civic',
     'structure', 'modern'])}

# the five classes the trial asked for, and the shader style each one draws as
CLASS_STY = {'glass': 'glass', 'concrete': 'concrete', 'brick': 'brick',
             'metal': 'industrial', 'other': 'stone'}

# OSM material values, as they are actually spelled in Vancouver
OSM_MATERIAL = {
    'glass': 'glass', 'mirror': 'glass', 'glass_curtain_wall': 'glass',
    'concrete': 'concrete', 'reinforced_concrete': 'concrete', 'precast_concrete': 'concrete',
    'cement': 'concrete', 'plaster': 'concrete', 'stucco': 'concrete',
    'brick': 'brick', 'brickwork': 'brick', 'bricks': 'brick', 'red_brick': 'brick',
    'metal': 'metal', 'steel': 'metal', 'aluminium': 'metal', 'aluminum': 'metal',
    'metal_sheet': 'metal', 'corrugated_iron': 'metal', 'zinc': 'metal', 'copper': 'metal',
    'stone': 'other', 'sandstone': 'other', 'granite': 'other', 'limestone': 'other',
    'marble': 'other', 'wood': 'other', 'timber': 'other', 'tile': 'other',
}

# Overture's class, where it implies a facade. Use is not material, but these hold up in
# Vancouver: a hangar or a works yard is metal-clad, an office tower downtown is glazed.
OVERTURE_CLASS = {
    'hangar': 'metal', 'warehouse': 'metal', 'industrial': 'metal', 'factory': 'metal',
    'shed': 'metal', 'storage_tank': 'metal', 'silo': 'metal',
    'church': 'other', 'cathedral': 'other', 'chapel': 'other', 'synagogue': 'other',
    'temple': 'other', 'mosque': 'other', 'monument': 'other',
    'parking': 'concrete', 'garage': 'concrete', 'garages': 'concrete',
}

# the bake's style() names, mapped into the five classes, so a fallback still reports a class
STYLE_CLASS = {'wood': 'other', 'brick': 'brick', 'brownstone': 'brick', 'stone': 'other',
               'concrete': 'concrete', 'glass': 'glass', 'industrial': 'metal',
               'civic': 'other', 'structure': 'metal', 'modern': 'concrete'}

CSS = {'white': (255, 255, 255), 'black': (24, 24, 24), 'grey': (128, 128, 128),
       'gray': (128, 128, 128), 'silver': (192, 192, 192), 'red': (178, 44, 36),
       'maroon': (120, 36, 32), 'brown': (124, 84, 56), 'tan': (198, 170, 128),
       'beige': (214, 202, 172), 'cream': (232, 224, 200), 'yellow': (214, 186, 92),
       'orange': (200, 124, 52), 'green': (72, 102, 66), 'olive': (108, 108, 62),
       'blue': (62, 86, 124), 'navy': (40, 52, 88), 'teal': (56, 104, 104),
       'turquoise': (86, 154, 154), 'sandstone': (206, 184, 146), 'terracotta': (176, 96, 64),
       'copper': (150, 108, 76), 'bronze': (138, 104, 60), 'gold': (196, 160, 72)}
HEX = re.compile(r'^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$')


def parse_colour(v):
    """An OSM colour value as (r, g, b), or None if it is not one we understand."""
    if not v:
        return None
    v = v.strip().lower()
    if v in CSS:
        return CSS[v]
    m = HEX.match(v)
    if not m:
        # "light grey", "dark red" and friends: take the colour word and shift it
        parts = v.replace('-', ' ').split()
        base = next((CSS[p] for p in parts if p in CSS), None)
        if base is None:
            return None
        if 'light' in parts or 'pale' in parts:
            return tuple(min(255, int(c + (255 - c) * 0.45)) for c in base)
        if 'dark' in parts or 'deep' in parts:
            return tuple(int(c * 0.6) for c in base)
        return base
    s = m.group(1)
    if len(s) == 3:
        s = ''.join(c * 2 for c in s)
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def classify(osm_tags, overture_class, overture_subtype, height, area):
    """The material class, and which of the three sources decided it."""
    t = osm_tags or {}
    for k in ('building:material', 'building:facade:material', 'material'):
        got = OSM_MATERIAL.get((t.get(k) or '').strip().lower())
        if got:
            return got, f'osm:{k}'
    for v in (overture_class, overture_subtype):
        got = OVERTURE_CLASS.get((v or '').strip().lower())
        if got:
            return got, 'overture:class'
    return fallback_class(height, area), 'bake:style'


def wall_colour(osm_tags):
    """The facade colour, if OSM states one."""
    t = osm_tags or {}
    for k in ('building:colour', 'building:color', 'colour', 'color'):
        c = parse_colour(t.get(k))
        if c:
            return c
    return None


def roof_colour_tag(osm_tags):
    """The roof colour, if OSM states one. Preferred over the orthophoto where it exists:
    a surveyor looked at the roof, and the imagery is four years older than the point cloud."""
    t = osm_tags or {}
    for k in ('roof:colour', 'roof:color'):
        c = parse_colour(t.get(k))
        if c:
            return c
    return None


def style_index(cls):
    """The shader style a class draws as."""
    return STY[CLASS_STY[cls]]


def fallback_class(height, area, downtown=True):
    """The class to assume when nothing has been surveyed, from height and footprint.

    A flattened, deterministic reading of bake.py's style(). The bake rolls a per-building
    random and picks between two or three plausible materials with it, which is the right thing
    for a skyline nobody has surveyed and the wrong thing for a registry row that has to say
    what it decided and why. Here the likeliest branch is taken outright and the registry
    records the source as 'bake:style', so a reader knows it is a guess.

    Take the height from the tiers, not from what the city is built with now. Park Place is a
    glass tower; the bake believes it is 25 m tall because Overture says so, and asking the
    guess about a 25 m building gets back a wooden one.
    """
    if height > 70:
        return 'glass'
    if height > 28:
        return 'glass' if downtown else 'concrete'
    if height < 14.5 and area < 420:
        return 'other'                 # the house stock, which the shader draws as wood frame
    if area > 1800 and height < 13:
        return 'metal'                 # single-storey sheds over half an acre are clad in it
    return 'concrete'
