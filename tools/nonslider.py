#!/usr/bin/env python3
"""Walls the Knight can't cling to: terrain colliders on objects with a NonSlider component.
   python nonslider.py <romfs> <scene list>  -> romfs/text/nonslider.txt ("<scene> x0 y0 x1 y1" per collider path segment box)
Each scene is read lightly: only its GameObjects, Transforms, 2D colliders and NonSlider components are parsed (the
rest, mostly FSMs, is most of the scene's text). Parsing all of every scene took over an hour on some PCs."""
import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_room as BR
import build_objs as BO
X = BR.X

NS_GUIDS = [k for k, v in BO.SCRIPT_GUIDS.items() if v == 'NonSlider']
TRANSFORMS, COLLIDERS = {4, 224}, {58, 60, 61, 68}     # (Rect)Transform; Circle/Polygon/Box/Edge Collider2D
HEAD = re.compile(r'^--- !u!(\d+) &(-?\d+).*$', re.M)
GOREF = re.compile(r'^  m_GameObject: \{fileID: (-?\d+)\}', re.M)
FATHER = re.compile(r'^  m_Father: \{fileID: (-?\d+)\}', re.M)


def load_light(path):
    """the scene's objects that nonslider needs, or None when it has no NonSlider at all: the NonSlider components,
    the colliders of their objects, and the GameObjects and Transforms from those objects up to the scene root. Only
    those are parsed (YAML is the slow part); the rest is only searched for its references."""
    src = open(path, encoding='utf-8').read()
    if not any(g in src for g in NS_GUIDS): return None
    parts = HEAD.split(src)
    docs, ns, cols, go2tr, father = {}, [], [], {}, {}
    for i in range(1, len(parts), 3):
        cid, fid, body = int(parts[i]), int(parts[i + 1]), parts[i + 2]
        if cid == 1: docs[fid] = body
        elif cid in TRANSFORMS:
            docs[fid] = body
            g, f = GOREF.search(body), FATHER.search(body)
            if g: go2tr[int(g.group(1))] = fid
            father[fid] = int(f.group(1)) if f else 0
        elif cid in COLLIDERS:
            g = GOREF.search(body)
            if g: docs[fid] = body; cols.append((fid, int(g.group(1))))
        elif cid == 114 and any(g in body for g in NS_GUIDS):
            docs[fid] = body; ns.append(fid)
    objs = {}
    def parse(fid):
        if fid in objs or fid not in docs: return
        try: d = X.yaml.load(docs[fid], Loader=X.Loader)
        except Exception: return
        if d:
            (typ, val), = d.items()
            objs[fid] = (typ, val)
    for fid in ns: parse(fid)
    gids = {v['m_GameObject']['fileID'] for t, v in objs.values() if t == 'MonoBehaviour'}
    for fid, g in cols:
        if g in gids: parse(fid)
    for g in gids:
        t, seen = go2tr.get(g), set()
        while t and t not in seen:          # the object and its parents: names, positions, active flags
            seen.add(t); parse(t)
            tv = objs.get(t)
            if tv: parse(tv[1]['m_GameObject']['fileID'])
            t = father.get(t, 0)
    return objs


def main(romfs, lst):
    out = []
    rooms = open(lst).read().split()
    for i, r in enumerate(rooms):
        if i % 40 == 0: print(f'  {i}/{len(rooms)} scenes', flush=True)
        p = BR.scene_path(r)
        if not p: continue
        try:
            objs = load_light(p)
            if objs is None: continue
            sc = X.Scene(objs)
        except Exception as e: print('skip', r, e); continue
        ns = set()
        for k, (t, v) in sc.objs.items():
            if t == 'MonoBehaviour' and BO.classify_mb(v) == 'NonSlider': ns.add(v['m_GameObject']['fileID'])
        if not ns: continue
        try: cols = X.colliders(sc)
        except Exception as e:
            import traceback; traceback.print_exc(); print('skip', r); continue
        for c in cols:
            if c['gid'] not in ns or c['trigger'] or not c['active']: continue
            for pth in c['paths'] or []:
                n = len(pth)
                for j in range(n if c['type'] != 'EdgeCollider2D' else n - 1):
                    (x0, y0), (x1, y1) = pth[j], pth[(j + 1) % n]
                    if abs(x1 - x0) < 0.3:          # wall segments
                        out.append(f'{r} {min(x0,x1)-0.05:.2f} {min(y0,y1):.2f} {max(x0,x1)+0.05:.2f} {max(y0,y1):.2f}')
    open(f'{romfs}/text/nonslider.txt', 'w').write('\n'.join(out) + '\n')
    print(len(out), 'non-slider wall segments')

if __name__ == '__main__': main(sys.argv[1], sys.argv[2])
