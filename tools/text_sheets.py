#!/usr/bin/env python3
"""Hollow Knight's language sheets -> romfs/text/<Sheet>.txt (English) and romfs/text/<lang>/<Sheet>.txt (es, fr, de,
it, pt, ru) for the 3DS dialogue system.
The game's Resources/languages/<LANG>_<Sheet>.txt are base64 AES-ECB encrypted XML (<entry name="KEY">text</entry>).
   python text_sheets.py <languages dir> <romfs/text> [LANG]
Text is single-byte: the Latin languages in Latin-1 (7-bit ASCII plus the letters in LATIN1 below), Russian in
Windows-1251 (ASCII plus the Cyrillic in CYRILLIC below). The bitmap fonts have glyphs for exactly those
(tools/build_ui.py: font_*.spr for Latin-1, font_*_ru.spr for Windows-1251); anything else becomes its nearest ASCII.
Output: one 'KEY<TAB>text' line per entry, pages separated by '\\f' (<page>), line breaks as '\\n' (<br>)."""
import sys, os, re, base64, html, glob, unicodedata

KEY = b'UKu52ePUBwetZ9wNX88o54dnfKRu0T1l'
LANGS = ('EN', 'ES', 'FR', 'DE', 'IT', 'PT', 'RU')     # the order of the game's language option (source/lang.h)

def decrypt(raw):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    dec = Cipher(algorithms.AES(KEY), modes.ECB()).decryptor()
    d = dec.update(base64.b64decode(raw)) + dec.finalize()
    return d[:-d[-1]].decode('utf-8')

ASCII = {'\u2018': "'", '\u2019': "'", '\u201a': ',', '\u201c': '"', '\u201d': '"', '\u201e': '"', '\u2026': '...',
         '\u2013': '-', '\u2014': '-', '\u00a0': ' ', '\u202f': ' ', '\u200b': '', '\u0153': 'oe', '\u0152': 'OE',
         '\u00ab': '"', '\u00bb': '"', '\u2039': '<', '\u203a': '>', '\u300a': '"', '\u300b': '"', '\u00ae': '(R)',
         '\u00df': 'ss'}

# the Latin-1 characters the Latin fonts carry: every letter Spanish, French, German, Italian and Portuguese use, the
# Spanish marks and the guillemets
LATIN1 = ('\u00a1\u00ab\u00ae\u00bb\u00bf' + ''.join(chr(c) for c in range(0xc0, 0x100) if c not in (0xd7, 0xf7)))
# the Windows-1251 characters the Russian fonts carry: the Cyrillic alphabet with Yo, and the guillemets
CYRILLIC = '\u00ab\u00bb\u0401\u0451' + ''.join(chr(c) for c in range(0x410, 0x450))

def charset(lang):
    """(characters kept as they are, the file encoding) for a language"""
    if lang == 'EN': return '', 'latin-1'
    if lang == 'RU': return CYRILLIC, 'cp1251'
    return LATIN1, 'latin-1'

def font_chars(cyr=False):
    """(byte, character) pairs a font needs: printable ASCII and the language family's own letters"""
    keep, enc = (CYRILLIC, 'cp1251') if cyr else (LATIN1, 'latin-1')
    return [(c, chr(c)) for c in range(32, 127)] + sorted((ch.encode(enc)[0], ch) for ch in keep)

def plain(c):
    """a character the fonts don't have: its ASCII stand-in, or the letter without its accent, or '?'"""
    if c in ASCII: return ASCII[c]
    base = ''.join(x for x in unicodedata.normalize('NFD', c) if not unicodedata.combining(x))
    if base and all(32 <= ord(x) < 127 for x in base): return base
    return '?'

def clean(t, keep=''):
    t = html.unescape(t)
    t = t.replace('<page>', '\f').replace('<br>', '\n').replace('<hpage>', '\f')
    t = re.sub(r'</?(?:i|b|size[^>]*|color[^>]*|font[^>]*|line-height[^>]*|voffset[^>]*|cspace[^>]*|align[^>]*)>', '', t)
    t = ''.join(c if (32 <= ord(c) < 127 or c in '\f\n' or c in keep) else plain(c) for c in t)
    return t.replace('\r', '').replace('\t', ' ').strip()

def convert(src_dir, out_dir, lang='EN'):
    keep, enc = charset(lang)
    if lang != 'EN': out_dir = os.path.join(out_dir, lang.lower())
    os.makedirs(out_dir, exist_ok=True)
    n = 0
    for p in sorted(glob.glob(f'{src_dir}/{lang}_*.txt')):
        sheet = os.path.basename(p)[len(lang) + 1:-4]
        raw = open(p, 'rb').read()
        try: xml = decrypt(raw)
        except Exception: xml = raw.decode('utf-8', 'replace')
        lines = []
        for k, v in re.findall(r'<entry name="([^"]+)">(.*?)</entry>', xml, re.S):
            v = clean(v, keep).replace('\\', '/').replace('\n', '\\n').replace('\f', '\\f')
            lines.append(f'{k}\t{v}')
        open(f'{out_dir}/{sheet}.txt', 'wb').write(('\n'.join(lines) + '\n').encode(enc))
        n += len(lines)
    return n

if __name__ == '__main__':
    print(convert(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else 'EN'), 'entries')
