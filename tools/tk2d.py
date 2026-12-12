# tk2d sprite collection + animation library reader.
import functools, os, math
from hkcommon import *

@functools.lru_cache(None)
def load_collection(prefab):
    objs = load_yaml_docs(prefab)
    for t, v in objs.values():
        if t == 'MonoBehaviour' and 'spriteDefinitions' in v:
            sprites = []
            for sd in v['spriteDefinitions']:
                pos = [(f(p['x']), f(p['y'])) for p in (sd.get('positions') or [])]
                uvs = [(f(p['x']), f(p['y'])) for p in (sd.get('uvs') or [])]
                cv = [(f(p['x']), f(p['y'])) for p in (sd.get('colliderVertices') or [])]
                pc = [[(f(p['x']), f(p['y'])) for p in (pg.get('points') or [])] for pg in (sd.get('polygonCollider2D') or []) if isinstance(pg, dict)]
                sprites.append(dict(name=sd.get('name'), pos=pos, uvs=uvs, flipped=int(sd.get('flipped') or 0),
                                    mat=int(sd.get('materialId') or 0),
                                    coltype=int(sd.get('colliderType') or 0), colverts=cv,   # 0 unset, 1 none, 2 box: [centre, half extents], 3 mesh
                                    phys=int(sd.get('physicsEngine') or 0), poly2d=pc))      # physicsEngine 1 = Physics2D; mesh outlines for it
            texs = [x.get('guid') for x in (v.get('textures') or [])]
            return dict(name=v.get('spriteCollectionName'), sprites=sprites, textures=texs, prefab=prefab)
    return None

def collection_by_guid(guid):
    p = metamap('GameObject').get(guid)
    return load_collection(p) if p else None

@functools.lru_cache(None)
def load_library(prefab):
    objs = load_yaml_docs(prefab)
    for t, v in objs.values():
        if t == 'MonoBehaviour' and 'clips' in v:
            clips = {}
            for c in v['clips']:
                fr = [(x['spriteCollection'].get('guid'), int(x['spriteId']), int(x.get('triggerEvent') or 0)) for x in (c.get('frames') or [])]
                clips[c['name']] = dict(fps=f(c.get('fps', 12)), loopStart=int(c.get('loopStart') or 0),
                                        wrap=int(c.get('wrapMode') or 0), frames=fr)
            return clips
    return None

def knight_atlas(coll):
    """The Knight's atlas: the one his collection links to when the export has it (AssetRipper 2's .meta files: a
    4096x4096 atlas0_<n> whose number changes between exports), else the texture dump's atlas0_325, which older exports
    didn't link. Taking atlas0_325 from an export that does link it cut his frames out of some other atlas."""
    g = coll['textures'][0] if coll['textures'] else None
    return metamap('Texture2D').get(g) or knight_atlas_dump()

def collection_texture(coll, idx=0):
    if coll['name'] == 'Knight': return knight_atlas(coll)
    g = coll['textures'][idx] if idx < len(coll['textures']) else None
    return texture_path(g) if g else None

def render_sprite(img, spr):
    """Crop a tk2d sprite out of atlas `img` (PIL). Returns (PIL image upright, x0, y1 in units)."""
    from PIL import Image
    W, H = img.size
    us = [u for u, v in spr['uvs']]; vs = [v for u, v in spr['uvs']]
    u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
    box = (round(u0 * W), round((1 - v1) * H), round(u1 * W), round((1 - v0) * H))
    c = img.crop(box)
    if spr['flipped']:
        c = c.transpose(Image.Transpose.TRANSVERSE)
    xs = [p[0] for p in spr['pos']]; ys = [p[1] for p in spr['pos']]
    return c, min(xs), max(ys), max(xs) - min(xs), max(ys) - min(ys)

_AC = None
def match_texture_for(coll, idx=0):
    """Find the hksprites texture matching a tk2d collection's UV layout (for textures with no .meta)."""
    global _AC
    import pickle, numpy as np
    if _AC is None: _AC = pickle.load(open(f'{ROOT}/hs_alpha4.pkl', 'rb'))
    rects = []
    for s in coll['sprites']:
        if s['mat'] != idx or not s['uvs']: continue
        us = [u for u, v in s['uvs']]; vs = [v for u, v in s['uvs']]
        rects.append((min(us), min(vs), max(us), max(vs)))
    best = None; cands = []
    for p, (w, h, a) in _AC.items():
        if not os.path.basename(p).startswith('atlas'): continue
        ins = []; cover = np.zeros_like(a)
        for (u0, v0, u1, v1) in rects:
            x0 = int(u0 * w / 4); x1 = int(u1 * w / 4) + 1; y0 = int((1 - v1) * h / 4); y1 = int((1 - v0) * h / 4) + 1
            sub = a[y0:y1, x0:x1]
            if sub.size: ins.append(sub.mean())
            cover[y0:y1, x0:x1] = True
        if not ins: continue
        ring = []
        for (u0, v0, u1, v1) in rects[:400]:
            x0 = int(u0 * w / 4) - 1; x1 = int(u1 * w / 4) + 1; y0 = int((1 - v1) * h / 4) - 1; y1 = int((1 - v0) * h / 4) + 1
            if y0 >= 0: ring.append(a[y0, max(0, x0):x1].mean())
            if y1 < a.shape[0]: ring.append(a[y1, max(0, x0):x1].mean())
            if x0 >= 0: ring.append(a[max(0, y0):y1, x0].mean())
            if x1 < a.shape[1]: ring.append(a[max(0, y0):y1, x1].mean())
        sc = np.mean(ins) - (a[~cover].mean() if (~cover).any() else 0) - 0.7 * (np.mean(ring) if ring else 0)
        cands.append((sc, p))
        if best is None or sc > best[0]: best = (sc, p)
    cands.sort(reverse=True); print('    top:', [(round(c[0], 3), os.path.basename(c[1])) for c in cands[:4]])
    return best

# collections the export doesn't link to a texture, whose atlas the matcher scores just under the 0.3 it trusts on its
# own: their atlases in the texture dump, by size and pixels (atlas0_<n> in the export this was built from: the number
# changes with the game's version and the export). Each was verified by eye (frames rendered from the atlas): these had
# been left blank (1x1 frames): the Mantis Warriors were invisible, the Collector too...
_tex_pixels = {('Dialogue Cln', 0): (512, 512, '1028d9beb56eed1a'),          # atlas0_317, score 0.24
               ('Mantis_v02', 0): (512, 512, '464eae3cc81159bc'),            # atlas0_245, 0.286
               ('Collector Cln', 0): (4096, 4096, 'e35d426c9d6be1d3'),       # atlas0_288, 0.282
               ('Kings Guard Cln', 0): (1024, 1024, '8ba98089a364735b'),     # atlas0_104, 0.300 (Kingsmoulds)
               ('Abyss Tendrils Cln', 0): (2048, 4096, 'dec9719d2d1cc924'),  # atlas0_143, 0.223
               ('Waterways Crank', 0): (1024, 1024, '2ace29d4442ed214'),     # atlas0_113, 0.229
               ('Debris', 0): (2048, 2048, '831db42a0e0641ae'),              # atlas0_160, 0.254 (breakable poles)
               ('UI Journal Cln', 0): (1024, 2048, '035b1f7d01daf094')}      # atlas0_322, 0.289 (the journal's quill)
_tex_override = {}
def collection_texture(coll, idx=0):
    if coll['name'] == 'Knight': return knight_atlas(coll)
    g = coll['textures'][idx] if idx < len(coll['textures']) else None
    p = texture_path(g) if g else None
    if p: return p
    key = (coll['name'], idx)
    if key not in _tex_override and key in _tex_pixels:
        _tex_override[key] = hs_by_pixels(*_tex_pixels[key])
        if not _tex_override[key]: del _tex_override[key]          # (another game version's art: the matcher's best)
    if key not in _tex_override:
        b = match_texture_for(coll, idx)
        _tex_override[key] = b[1] if b and (b[0] > 0.3 or (key in _tex_pixels and b[0] > 0.2)) else None
        print('  matched texture for', coll['name'], idx, '->', os.path.basename(b[1]) if b else None, round(b[0], 3) if b else None)
    return _tex_override[key]
