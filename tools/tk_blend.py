#!/usr/bin/env python3
"""tk2d sprites drawn on a brightening material (UI/BlendModes/Screen, LinearDodge, additive shaders) -> romfs/text/tk_blend.txt
tk2d puts each sprite definition's own material on the renderer, so whether a tk2d sprite adds light depends on the
sprite, not on the object. Without this the port drew them blended as ordinary sprites: their black backgrounds showed
as dark smoke (the Knight's focus lines, soul totem and spell effects). One line per animation clip whose frames are
on such a material ("lib8:Clip", lib8 = the library's guid's first 8 characters, as the sprite sheets name clips) and
one per still sprite ("tk:coll8:id").
   python tk_blend.py <out file>"""
import sys, os, re, functools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hkcommon import grep, load_yaml_docs, metamap

BRIGHT = ('additive', 'screen', 'lineardodge', 'add)', 'glow')

@functools.lru_cache(None)
def shader_bright(mat_guid):
    p = metamap('Material').get(mat_guid)
    if not p or not os.path.exists(p): return False
    m = re.search(r'm_Shader: \{fileID: (\d+), guid: (\w+)', open(p, errors='ignore').read())
    if not m: return False
    sp = metamap('Shader').get(m.group(2))
    if not sp or not os.path.exists(sp): return False
    n = re.search(r'Shader "([^"]+)"', open(sp, errors='ignore').read())
    name = (n.group(1) if n else os.path.basename(sp)).lower().replace(' ', '')
    return any(k in name for k in BRIGHT)

def main(out):
    colls = {}           # collection guid -> per sprite id: on a brightening material
    gomap = metamap('GameObject'); rev = {v: k for k, v in gomap.items()}
    for p in grep('spriteDefinitions:', ['.prefab']):
        g = rev.get(p)
        if not g: continue
        for t, v in load_yaml_docs(p).values():
            if t != 'MonoBehaviour' or 'spriteDefinitions' not in v: continue
            mats = [m.get('guid') if isinstance(m, dict) else None for m in (v.get('materials') or [])]
            bright = [bool(m) and shader_bright(m) for m in mats]
            if not any(bright): break
            colls[g] = [0 <= int(sd.get('materialId') or 0) < len(bright) and bright[int(sd.get('materialId') or 0)]
                        for sd in v['spriteDefinitions']]
            break
    lines = []
    for g, flags in sorted(colls.items()):
        lines += [f'tk:{g[:8]}:{i}' for i, b in enumerate(flags) if b]
    nclips = 0
    for p in grep('spriteCollection:', ['.prefab']):
        g = rev.get(p)
        if not g: continue
        for t, v in load_yaml_docs(p).values():
            if t != 'MonoBehaviour' or 'clips' not in v: continue
            for c in v.get('clips') or []:
                fr = [(x.get('spriteCollection', {}).get('guid'), int(x.get('spriteId') or 0)) for x in (c.get('frames') or [])]
                hits = [cg in colls and 0 <= sid < len(colls[cg]) and colls[cg][sid] for cg, sid in fr]
                if hits and sum(hits) * 2 > len(hits):        # (most of its frames)
                    lines.append(f'{g[:8]}:{c.get("name")}'); nclips += 1
            break
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    open(out, 'w').write('\n'.join(sorted(set(lines))) + '\n')
    print(len(colls), 'collections with brightening materials,', nclips, 'clips,', len(lines) - nclips, 'still sprites')

if __name__ == '__main__':
    main(sys.argv[1])
