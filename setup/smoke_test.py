#!/usr/bin/env python3
"""Checks, on Windows, the parts of the setup and the build that differ from Linux, without any game files (they must
never be on GitHub). .github/workflows/setup-test.yml runs it on GitHub's Windows machines with the private Python
that HK3DS-Setup.exe installed:
  - tools/winfix: text files with '\n' line ends, '/' in paths from os.path, glob and os.walk, in a child Python
    started the way tools/build.py starts the tools;
  - tools/build.py --check (no exports: it must name them as missing and stop with 1);
  - tools/mkromfs.py: a data file packed and every file found again (--check);
  - hk3ds_setup.py's Windows code: drives, memory, Steam/GOG lookup, SD card search (none of it may crash).
    python setup/smoke_test.py <repository folder>"""
import os, sys, subprocess, tempfile, json, random

TOP = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), '..'))
T = os.path.join(TOP, 'tools')
fails = []


def check(what, ok, detail=''):
    print(('ok   ' if ok else 'FAIL ') + what + (f'  ({detail})' if detail and not ok else ''), flush=True)
    if not ok: fails.append(what)


def child_env():
    sys.path.insert(0, T)
    import build
    build.OPT['hkdata'] = tempfile.mkdtemp()
    build.OPT['out'] = tempfile.mkdtemp()
    build.setup_paths()
    return build.child_env()


tmp = tempfile.mkdtemp(prefix='hk3ds smoke ')        # (a space in the path, as user folders often have)
env = child_env()

# 1. winfix in a child Python, as build.py starts the tools
probe = os.path.join(tmp, 'probe.py')
with open(probe, 'w', encoding='utf-8', newline='\n') as f:
    f.write(r'''
import os, sys, glob, json
d = sys.argv[1]
os.makedirs(os.path.join(d, 'a', 'b'), exist_ok=True)
open(os.path.join(d, 'a', 'b', 'x.txt'), 'w').write('one\ntwo\n')
with open(os.path.join(d, 'a', 'y.txt'), 'w') as f: print('three', file=f)
open(os.path.join(d, 'a', 'b', 'z.txt'), 'w', encoding='utf-8').write('cuatro ñ\n')
res = {
  'join': os.path.join(d, 'a', 'b'),
  'abspath': os.path.abspath('.'),
  'relpath': os.path.relpath(os.path.join(d, 'a', 'b', 'x.txt'), d),
  'glob': sorted(glob.glob(d + '/a/*/*.txt')),
  'walk': sorted(r for r, _, _ in os.walk(d)),
  'cwd': os.getcwd(),
  'encoding': sys.flags.utf8_mode,
}
print(json.dumps(res))
''')
r = subprocess.run([sys.executable, probe, tmp], env=env, capture_output=True, text=True, encoding='utf-8')
check('child Python runs with tools/winfix', r.returncode == 0, r.stderr[-500:])
if r.returncode == 0:
    res = json.loads(r.stdout.strip().splitlines()[-1])
    print('    ', res)
    check('os.path.join gives /', '\\' not in res['join'])
    check('os.path.abspath gives /', '\\' not in res['abspath'])
    check('os.path.relpath gives a/b/x.txt', res['relpath'] == 'a/b/x.txt', res['relpath'])
    check('glob gives /', res['glob'] and all('\\' not in p for p in res['glob']), str(res['glob']))
    check('os.walk gives /', all('\\' not in p for p in res['walk']), str(res['walk']))
    check('os.getcwd gives /', '\\' not in res['cwd'])
    check('UTF-8 mode', res['encoding'] == 1)
    b = open(os.path.join(tmp, 'a', 'b', 'x.txt'), 'rb').read()
    check("text files end lines with \\n", b == b'one\ntwo\n', repr(b))
    b = open(os.path.join(tmp, 'a', 'y.txt'), 'rb').read()
    check("print(file=) ends lines with \\n", b == b'three\n', repr(b))
    b = open(os.path.join(tmp, 'a', 'b', 'z.txt'), 'rb').read()
    check('UTF-8 text', b == 'cuatro ñ\n'.encode('utf-8'), repr(b))

# 2. build.py --check without exports
r = subprocess.run([sys.executable, os.path.join(T, 'build.py'), '--check', '--hkdata', os.path.join(tmp, 'nothing'),
                    '--out', os.path.join(tmp, 'out')], capture_output=True, text=True, encoding='utf-8', env=env)
print(r.stdout[-1500:], r.stderr[-1500:])
check('build.py --check stops with 1 when the exports are missing', r.returncode == 1)
check('build.py --check finds the Python packages', 'MISSING: ' not in ''.join(l for l in r.stdout.splitlines(True) if 'package' in l))
check('build.py --check names the missing exports', 'ex/Scenes/' in r.stdout and 'MISSING' in r.stdout)

# 3. mkromfs.py: pack and check a folder with nested files
src = os.path.join(tmp, 'romfs')
rnd = random.Random(1)
names = []
for i in range(60):
    p = os.path.join(src, f'd{i % 5}', f'sub{i % 3}', f'file_{i}.bin' if i % 4 else f'Text_{i}.txt')
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f: f.write(bytes(rnd.randrange(256) for _ in range(rnd.randrange(0, 5000))))
    names.append(p)
img = os.path.join(tmp, 'test.romfs')
r = subprocess.run([sys.executable, os.path.join(T, 'mkromfs.py'), src, img], env=env, capture_output=True, text=True)
check('mkromfs.py packs', r.returncode == 0 and os.path.isfile(img), r.stdout[-500:] + r.stderr[-500:])
r = subprocess.run([sys.executable, os.path.join(T, 'mkromfs.py'), '--check', img, src], env=env, capture_output=True, text=True)
check('mkromfs.py --check finds every file', r.returncode == 0, r.stdout[-800:] + r.stderr[-800:])

# 4. the setup's Windows code
sys.path.insert(0, T)
import hk3ds_setup as S
try:
    print('     drives', S.fixed_drives()); check('fixed_drives', True)
except Exception as e:
    check('fixed_drives', False, repr(e))
try:
    print('     jobs, cpus, memory', S.auto_jobs()); check('auto_jobs', S.auto_jobs()[0] >= 1)
except Exception as e:
    check('auto_jobs', False, repr(e))
try:
    print('     steam libraries', S.steam_libraries(), 'games', S.find_game()); check('find_game', True)
except Exception as e:
    check('find_game', False, repr(e))
try:
    print('     sd cards', S.sd_cards()); check('sd_cards', True)
except Exception as e:
    check('sd_cards', False, repr(e))
try:
    S.keep_awake(True); S.keep_awake(False); check('keep_awake', True)
except Exception as e:
    check('keep_awake', False, repr(e))
check('version', bool(S.version()))
fake = os.path.join(tmp, 'Hollow Knight', 'hollow_knight_Data')
os.makedirs(fake); open(os.path.join(fake, 'globalgamemanagers'), 'wb').close()
check('data_folder from the install folder', S.data_folder(os.path.dirname(fake)) == fake)
check('data_folder from a dragged, quoted path', S.data_folder('"' + os.path.dirname(fake) + '"') == fake)

print()
print(f'{len(fails)} failed' if fails else 'all passed')
sys.exit(1 if fails else 0)
