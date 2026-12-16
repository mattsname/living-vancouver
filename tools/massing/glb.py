"""A small glTF binary writer, for the massing merged per tile.

The city renders from its own tile format (tools/bake/codec.py, LBT2) and that is what the
engine loads, so the glTF is the interchange copy: something to open in a viewer, measure, diff
against the current bake, or hand to Blender. Both come out of the same arrays, so the triangle
counts in the report are the same geometry either way.

Compressed by quantisation rather than by Draco. Positions go out as normalised int16 relative
to the tile's own centre, declared with KHR_mesh_quantization -- which is exactly how the engine
already stores them, so the glTF is a faithful copy of what is drawn rather than a float
rounding of it -- and the whole .glb is then gzipped. Draco would be smaller again and needs a
native encoder this repo does not have; one more dependency to shave a file nobody streams.

Each building keeps its identity as a vertex attribute:

  _BUILDING_ID   unsigned short, an index into the `buildings` list in the asset's extras
  _TIER          unsigned byte, which tier of that building the vertex belongs to

so selection survives the round trip and a viewer can colour by building. The id is an index
rather than the Overture UUID because a vertex attribute cannot hold a string; the extras list
maps it back.
"""
import gzip
import json
import struct

import numpy as np

COMPONENT = {'f4': 5126, 'u2': 5123, 'u1': 5121, 'u4': 5125, 'i2': 5122, 'i1': 5120}
TYPE = {1: 'SCALAR', 2: 'VEC2', 3: 'VEC3', 4: 'VEC4'}


class Glb:
    def __init__(self, scale):
        """`scale` is metres per quantised unit, e.g. 1/16."""
        self.scale = scale
        self.bin = bytearray()
        self.views = []
        self.accessors = []
        self.meshes = []
        self.materials = []

    def _view(self, data, target=None):
        pad = -len(self.bin) % 4
        self.bin += b'\0' * pad
        off = len(self.bin)
        self.bin += data
        v = dict(buffer=0, byteOffset=off, byteLength=len(data))
        if target:
            v['target'] = target
        self.views.append(v)
        return len(self.views) - 1

    def _acc(self, arr, target, normalized=False):
        a = np.ascontiguousarray(arr)
        n = a.shape[0]
        cols = a.shape[1] if a.ndim > 1 else 1
        view = self._view(a.tobytes(), target)
        d = dict(bufferView=view, componentType=COMPONENT[a.dtype.str[1:]], count=int(n),
                 type=TYPE[cols])
        if normalized:
            d['normalized'] = True
        flat = a.reshape(n, cols)
        d['min'] = [float(v) for v in flat.min(axis=0)]
        d['max'] = [float(v) for v in flat.max(axis=0)]
        self.accessors.append(d)
        return len(self.accessors) - 1

    def material(self, name, rgb, metallic=0.0, rough=0.8):
        self.materials.append(dict(
            name=name, doubleSided=True,
            pbrMetallicRoughness=dict(
                baseColorFactor=[rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 1.0],
                metallicFactor=metallic, roughnessFactor=rough)))
        return len(self.materials) - 1

    def primitive(self, pos_i2, ids_u2, tier_u1, idx, material):
        """One draw call: quantised positions, per-vertex building id and tier, triangles."""
        idx = np.asarray(idx)
        idx = idx.astype('u2') if idx.max(initial=0) < 65536 else idx.astype('u4')
        return dict(
            attributes={'POSITION': self._acc(pos_i2, 34962, normalized=True),
                        '_BUILDING_ID': self._acc(ids_u2, 34962),
                        '_TIER': self._acc(tier_u1, 34962)},
            indices=self._acc(idx, 34963), mode=4, material=material)

    def write(self, path, primitives, buildings, name='massing'):
        """Pack and gzip. `buildings` goes into asset.extras, indexed by _BUILDING_ID."""
        self.meshes = [dict(name=name, primitives=primitives)]
        doc = dict(
            asset=dict(version='2.0', generator='living-vancouver tools/massing',
                       extras=dict(buildings=buildings, quantization_scale=self.scale)),
            extensionsUsed=['KHR_mesh_quantization'],
            extensionsRequired=['KHR_mesh_quantization'],
            scene=0,
            # POSITION is normalised int16, so the node scales it back to metres: a unit of
            # 32767 is 32767 * scale metres from the tile centre.
            scenes=[dict(nodes=[0])],
            nodes=[dict(mesh=0, scale=[32767 * self.scale] * 3)],
            meshes=self.meshes,
            materials=self.materials or [dict(name='default')],
            accessors=self.accessors,
            bufferViews=self.views,
            buffers=[dict(byteLength=len(self.bin))])
        js = json.dumps(doc, separators=(',', ':')).encode()
        js += b' ' * (-len(js) % 4)
        binc = bytes(self.bin) + b'\0' * (-len(self.bin) % 4)
        out = (struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(binc))
               + struct.pack('<II', len(js), 0x4E4F534A) + js
               + struct.pack('<II', len(binc), 0x004E4942) + binc)
        with gzip.open(path, 'wb', compresslevel=9) as f:
            f.write(out)
        return len(out), len(gzip.compress(out, 9))
