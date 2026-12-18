#!/usr/bin/env python3
"""Where the shade appears: the rooms' "Shade Marker" objects (issue: the shade stuck in walls and boss arenas).
   python shade_markers.py <romfs> <scene list>  -> romfs/text/shade_markers.txt ("<scene> x y offX offY specialType")
When the Knight dies, his death FSM (Hero Death Anim, "Set Shade") puts the shade at the Shade Marker closest to him,
plus that marker's "Spawn Offset" (X, Y; Special Type 0 normal, 1 Snail Lake, 2 in a jar). The markers are only a tag
and that FSM, so the export left them out and the shade appeared where the Knight fell: inside a boss arena, on a
platform that falls away, in a wall the death knocked him into.
Each scene is read lightly, like nonslider.py: only the tagged objects, their FSMs and their Transforms up to the root."""
import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_room as BR
X = BR.X

TRANSFORMS = {4, 224}
HEAD = re.compile(r'^--- !u!(\d+) &(-?\d+).*$', re.M)
GOREF = re.compile(r'^  m_GameObject: \{fileID: (-?\d+)\}', re.M)
FATHER = re.compile(r'^  m_Father: \{fileID: (-?\d+)\}', re.M)
TAG = 'm_TagString: Shade Marker'


def var(body, kind, name, default=0.0):
    """a PlayMaker variable's value, read from the FSM's YAML text"""
    i = body.find(f'{kind}:')
    if i < 0: return default
    m = re.search(r'- useVariable: \d+\n\s+name: ' + re.escape(name) + r'\n(?:\s+\w+:.*\n)*?\s+value: (-?[\d.eE+-]+)', body[i:])
    try: return float(m.group(1)) if m else default
    except ValueError: return default


def load_light(path):
    src = open(path, encoding='utf-8').read()
    if TAG not in src: return None
    parts = HEAD.split(src)
    docs, markers, go2tr, father, fsms = {}, [], {}, {}, {}
    for i in range(1, len(parts), 3):
        cid, fid, body = int(parts[i]), int(parts[i + 1]), parts[i + 2]
        if cid == 1:
            docs[fid] = body
            if TAG in body: markers.append(fid)
        elif cid in TRANSFORMS:
            docs[fid] = body
            g, f = GOREF.search(body), FATHER.search(body)
            if g: go2tr[int(g.group(1))] = fid
            father[fid] = int(f.group(1)) if f else 0
        elif cid == 114 and 'name: Special Type' in body:
            g = GOREF.search(body)
            if g: fsms[int(g.group(1))] = body
    objs = {}
    def parse(fid):
        if fid in objs or fid not in docs: return
        try: d = X.yaml.load(docs[fid], Loader=X.Loader)
        except Exception: return
        if d:
            (typ, val), = d.items()
            objs[fid] = (typ, val)
    for g in markers:
        parse(g)
        t, seen = go2tr.get(g), set()
        while t and t not in seen:          # the object and its parents: positions and active flags
            seen.add(t); parse(t)
            tv = objs.get(t)
            if tv: parse(tv[1]['m_GameObject']['fileID'])
            t = father.get(t, 0)
    return objs, markers, fsms, go2tr


def active(objs, go2tr, g):
    t = go2tr.get(g)
    while t:
        tv = objs.get(t)
        if not tv: return True
        gv = objs.get(tv[1]['m_GameObject']['fileID'])
        if gv and not int(gv[1].get('m_IsActive', 1)): return False
        t = (tv[1].get('m_Father') or {}).get('fileID', 0)
    return True


def main(romfs, lst):
    out = []
    rooms = open(lst).read().split()
    for i, r in enumerate(rooms):
        if i % 40 == 0: print(f'  {i}/{len(rooms)} scenes', flush=True)
        p = BR.scene_path(r)
        if not p: continue
        try:
            got = load_light(p)
            if got is None: continue
            objs, markers, fsms, go2tr = got
            sc = X.Scene(objs)
        except Exception as e: print('skip', r, e); continue
        for g in markers:
            t = go2tr.get(g)
            if not t or not active(objs, go2tr, g): continue
            try: W = sc.world(t)
            except Exception: continue
            body = fsms.get(g, '')
            ox, oy = var(body, 'floatVariables', 'X'), var(body, 'floatVariables', 'Y')
            st = int(var(body, 'intVariables', 'Special Type'))
            out.append(f"{r} {W['x']:.3f} {W['y']:.3f} {ox:.3f} {oy:.3f} {st}")
    os.makedirs(f'{romfs}/text', exist_ok=True)
    open(f'{romfs}/text/shade_markers.txt', 'w').write('\n'.join(out) + '\n')
    print(len(out), 'shade markers in', len({l.split()[0] for l in out}), 'rooms')


if __name__ == '__main__': main(sys.argv[1], sys.argv[2])
