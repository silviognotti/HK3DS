#!/usr/bin/env python3
"""The game data file (a RomFS image) from a folder, as devkitPro's mkromfs3ds makes it, in Python: no devkitPro needed.

    python3 tools/mkromfs.py <folder> <out.romfs>
    python3 tools/mkromfs.py --check <out.romfs> [<folder>]     every file found through the hash tables, as libctru looks
                                                                them up (and, given the folder, compared with it)

The layout is mkromfs3ds's (devkitPro/3dstools src/romfs.cpp): a 0x28-byte header, the directory hash table and
metadata, the file hash table and metadata, then the file data, every part 4-byte aligned. Entries are in name order
(mkromfs3ds takes the order readdir gives), so the same folder always gives the same file. Hidden entries (a leading
'.') are left out, as there. File data is streamed: a 2 GB image never sits in memory.
"""
import os, struct, sys

NONE = 0xFFFFFFFF


def hash_len(n):
    """Nintendo's 'smallest prime-ish >= n' (calcHashTableLen)."""
    c = max(n, 3)
    if c < 19:
        return c | 1 if n >= 3 else 3
    while any(c % p == 0 for p in (2, 3, 5, 7, 11, 13, 17)):
        c += 1
    return c


def utf16_units(name):
    b = name.encode('utf-16-le', 'surrogatepass')
    return list(struct.unpack('<%dH' % (len(b) // 2), b)), b


def name_hash(parent_off, units, total):
    h = parent_off ^ 123456789
    for u in units:
        h = ((h >> 5) | (h << 27)) & 0xFFFFFFFF
        h ^= u
    return h % total


class Dir:
    def __init__(self, name, parent):
        self.name, self.parent = name, parent
        self.units, self.raw = utf16_units(name) if name else ([], b'')
        self.dirs, self.files = [], []
        self.off = 0; self.next_hash = NONE


class File:
    def __init__(self, name, parent, path, size):
        self.name, self.parent, self.path, self.size = name, parent, path, size
        self.units, self.raw = utf16_units(name)
        self.off = 0; self.next_hash = NONE; self.data_off = 0


def scan(folder):
    root = Dir('', None); root.parent = root
    dirs, files = [root], []

    def walk(d, path):
        with os.scandir(path) as it:
            entries = sorted((e for e in it if not e.name.startswith('.')), key=lambda e: e.name)
        for e in entries:
            if e.is_dir(follow_symlinks=True):
                c = Dir(e.name, d); d.dirs.append(c); dirs.append(c)
                walk(c, e.path)
            else:
                f = File(e.name, d, e.path, e.stat().st_size); d.files.append(f); files.append(f)
    walk(root, folder)
    return root, dirs, files


def layout(dirs, files):
    off = 0
    for d in dirs:
        d.off = off; off = (off + 0x18 + len(d.raw) + 3) & ~3
    dir_meta = off
    off = 0
    for f in files:
        f.off = off; off = (off + 0x20 + len(f.raw) + 3) & ~3
    file_meta = off
    data = 0
    for f in files:
        f.data_off = data; data = (data + f.size + 3) & ~3
    dh, fh = hash_len(len(dirs)), hash_len(len(files))
    dtab, ftab = [NONE] * dh, [NONE] * fh
    for d in dirs:
        k = name_hash(d.parent.off, d.units, dh); d.next_hash = dtab[k]; dtab[k] = d.off
    for f in files:
        k = name_hash(f.parent.off, f.units, fh); f.next_hash = ftab[k]; ftab[k] = f.off
    return dir_meta, file_meta, dtab, ftab


def build(folder, out, progress=None):
    root, dirs, files = scan(folder)
    dir_meta, file_meta, dtab, ftab = layout(dirs, files)
    first = lambda xs: xs[0].off if xs else NONE
    sib = {}
    for d in dirs:
        for lst in (d.dirs, d.files):
            for a, b in zip(lst, lst[1:]): sib[id(a)] = b.off
    hdr, counter = [0x28], 0x28
    for size in (len(dtab) * 4, dir_meta, len(ftab) * 4, file_meta):
        hdr += [counter, size]; counter += size
    hdr.append(counter)                                  # the file data's offset
    total = sum(f.size for f in files)
    tmp = out + '.part'
    with open(tmp, 'wb') as o:
        o.write(struct.pack('<10I', *hdr))
        o.write(struct.pack('<%dI' % len(dtab), *dtab))
        for d in dirs:
            o.write(struct.pack('<6I', d.parent.off, sib.get(id(d), NONE), first(d.dirs), first(d.files), d.next_hash, len(d.raw)))
            o.write(d.raw); o.write(b'\0' * (-o.tell() & 3))
        o.write(struct.pack('<%dI' % len(ftab), *ftab))
        for f in files:
            o.write(struct.pack('<2I2Q2I', f.parent.off, sib.get(id(f), NONE), f.data_off, f.size, f.next_hash, len(f.raw)))
            o.write(f.raw); o.write(b'\0' * (-o.tell() & 3))
        done = 0
        for f in files:
            with open(f.path, 'rb') as src:
                left = f.size
                while left:
                    chunk = src.read(min(left, 1 << 22))
                    if not chunk: raise OSError(f'{f.path} got shorter while it was read')
                    o.write(chunk); left -= len(chunk); done += len(chunk)
            o.write(b'\0' * (-o.tell() & 3))
            if progress: progress(done, total)
    os.replace(tmp, out)
    return len(dirs), len(files), total


def check(image, folder=None):
    """Every file looked up through the hash tables as libctru's romfs driver does; with a folder, compared to it."""
    with open(image, 'rb') as f:
        h = struct.unpack('<10I', f.read(0x28))
        _, dh_off, dh_len, dm_off, dm_len, fh_off, fh_len, fm_off, fm_len, data_off = h
        f.seek(dh_off); dtab = struct.unpack('<%dI' % (dh_len // 4), f.read(dh_len))
        f.seek(dm_off); dmeta = f.read(dm_len)
        f.seek(fh_off); ftab = struct.unpack('<%dI' % (fh_len // 4), f.read(fh_len))
        f.seek(fm_off); fmeta = f.read(fm_len)

        def find_dir(parent, name):
            units, raw = utf16_units(name)
            o = dtab[name_hash(parent, units, len(dtab))]
            while o != NONE:
                p, _, _, _, nxt, nl = struct.unpack_from('<6I', dmeta, o)
                if p == parent and dmeta[o + 0x18:o + 0x18 + nl] == raw: return o
                o = nxt
            return None

        def find_file(parent, name):
            units, raw = utf16_units(name)
            o = ftab[name_hash(parent, units, len(ftab))]
            while o != NONE:
                p, _, doff, dsize, nxt, nl = struct.unpack_from('<2I2Q2I', fmeta, o)
                if p == parent and fmeta[o + 0x20:o + 0x20 + nl] == raw: return doff, dsize
                o = nxt
            return None

        # every file the metadata lists, by walking the tree from the root through the sibling chains
        listed = []
        def walk(doff, path):
            _, _, sub, fil, _, _ = struct.unpack_from('<6I', dmeta, doff)
            while fil != NONE:
                _, sib, _, _, _, nl = struct.unpack_from('<2I2Q2I', fmeta, fil)
                listed.append(path + fmeta[fil + 0x20:fil + 0x20 + nl].decode('utf-16-le')); fil = sib
            while sub != NONE:
                _, sib, _, _, _, nl = struct.unpack_from('<6I', dmeta, sub)
                walk(sub, path + dmeta[sub + 0x18:sub + 0x18 + nl].decode('utf-16-le') + '/'); sub = sib
        walk(0, '')
        bad = 0
        for rel in listed:
            *ds, name = rel.split('/')
            d = 0
            for part in ds:
                d = find_dir(d, part)
                if d is None: break
            hit = None if d is None else find_file(d, name)
            if hit is None:
                print('not found through the hash tables:', rel); bad += 1; continue
            if folder:
                src = os.path.join(folder, *rel.split('/'))
                if not os.path.isfile(src) or os.path.getsize(src) != hit[1]:
                    print('size differs from the folder:', rel); bad += 1; continue
                f.seek(data_off + hit[0])
                with open(src, 'rb') as s:
                    left = hit[1]
                    while left:
                        n = min(left, 1 << 22)
                        if f.read(n) != s.read(n): print('contents differ:', rel); bad += 1; break
                        left -= n
        if folder:
            on_disk = set()
            for top, dn, fn in os.walk(folder):
                dn[:] = [x for x in dn if not x.startswith('.')]
                for x in fn:
                    if not x.startswith('.'):
                        on_disk.add(os.path.relpath(os.path.join(top, x), folder).replace(os.sep, '/'))
            missing = on_disk - set(listed)
            for m in sorted(missing)[:20]: print('missing from the image:', m)
            bad += len(missing)
        print(f'{len(listed)} files, {bad} problems')
        return bad == 0


if __name__ == '__main__':
    a = sys.argv[1:]
    if a and a[0] == '--check':
        sys.exit(0 if check(a[1], a[2] if len(a) > 2 else None) else 1)
    if len(a) != 2:
        sys.exit(__doc__)
    last = [-1]
    def prog(done, total):
        pc = done * 100 // max(total, 1)
        if pc != last[0]:
            last[0] = pc; print(f'\r  {pc:3d}%', end='', flush=True)
    nd, nf, total = build(a[0], a[1], prog)
    print(f'\r{a[1]}: {nf} files in {nd} folders, {total / 1048576:.0f} MB')
