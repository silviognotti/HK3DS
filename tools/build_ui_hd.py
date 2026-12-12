#!/usr/bin/env python3
"""HD fonts, HUD, dialogue box and title screen for the HD (800x240) build:  python build_ui_hd.py <romfs> <romfs_hd>
Builds <romfs_hd>/gfx/font_menu.spr, font_big.spr, font_text.spr (and the Russian font_*_ru.spr), hud.spr, dialog.spr and
ui.spr at twice the texels across
(HK_XD=2), in the standard sheets' formats, and checks each has the standard sheet's animation and image names.
romfs_hd starts as hard links to romfs, so each old file is removed before writing (never write through a link)."""
import os, sys, zlib, struct
os.environ['HK_XD'] = '2'
#   python build_ui_hd.py <romfs> <romfs_hd> fonts    only the fonts
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_ui as U
import build_sprites as BS
from pack_objs_hd import sheet_names

def wrap(path):
    d = open(path, 'rb').read()
    if d[:4] != b'HKZ1': open(path, 'wb').write(b'HKZ1' + struct.pack('<I', len(d)) + zlib.compress(d, 9))

def main(src, dst, fonts_only=False):
    assert BS.XD == 2
    ru = [x[0] for x in U.FONTS_RU]
    jobs = [(name, (lambda ttf, size, glow, tr, cyr: lambda o: U.build_font(o, ttf, size, glow=glow, tracking=tr, cyr=cyr))(
                U.font_file(ttf), size, glow, tr, name in ru))
            for name, ttf, size, glow, tr in U.FONTS + U.FONTS_RU if U.font_file(ttf) and os.path.exists(f'{src}/gfx/{name}')]
    if not fonts_only: jobs += [('hud.spr', BS.build_hud),
            ('dialog.spr', U.build_dialog),
            ('ui.spr', U.build_ui)]
    bad = []
    for name, fn in jobs:
        out = f'{dst}/gfx/{name}'
        if os.path.exists(out): os.remove(out)
        fn(out); wrap(out)
        a0, n0 = sheet_names(f'{src}/gfx/{name}'); a1, n1 = sheet_names(out)
        miss = (a0 - a1) | (n0 - n1)
        print(name, 'HD', os.path.getsize(out) // 1024, 'KB', 'MISSING %s' % sorted(miss)[:5] if miss else 'all names')
        if miss:      # keep the standard sheet
            os.remove(out); os.link(f'{src}/gfx/{name}', out); bad.append(name)
    return bad

if __name__ == '__main__':
    bad = main(sys.argv[1], sys.argv[2], sys.argv[3:] == ['fonts'])     # fonts: only the fonts (build.py's hd_text step)
    if bad: print('standard sheets kept for', bad); sys.exit(1)
