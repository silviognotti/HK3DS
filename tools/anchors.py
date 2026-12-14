#!/usr/bin/env python3
"""Anchors (bake_scene.py, issue #28) into a room's .obj: the parallax factor "pf" of the baked layer each live root
object sits on, so it scrolls with its backing art. <anchor dir>/<Room>.anc is {"<root ordinal>": F}, ordinals counting
the .obj's root objects (parent -1) in order, which is data/uoroots/<Room>.txt's order. Rewritten in place (a .obj
the HD build links to stays linked); a room whose bake found no anchors loses any it had.
Usage: anchors.py <romfs>/rooms <anchor dir> Room [Room ...]"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from merge_obj_update import load_obj, save_obj

def apply(obj_path, anc_path):
    if not os.path.isfile(obj_path): return None
    anc = {}
    if os.path.isfile(anc_path):
        with open(anc_path, encoding='utf-8') as f: anc = {int(k): float(v) for k, v in json.load(f).items()}
    t = load_obj(obj_path)
    n = 0; changed = False
    for o in t['objects']:
        if o.get('p', -1) != -1: continue
        want = anc.get(n); n += 1
        if want is None:
            if 'pf' in o: del o['pf']; changed = True
        elif o.get('pf') != want:
            o['pf'] = want; changed = True
    if changed: save_obj(obj_path, t)
    return len(anc), changed

if __name__ == '__main__':
    rd, ad = sys.argv[1], sys.argv[2]
    for room in sys.argv[3:]:
        r = apply(os.path.join(rd, room + '.obj'), os.path.join(ad, room + '.anc'))
        if r: print(room, 'anchors', r[0], 'changed' if r[1] else 'as before', flush=True)
