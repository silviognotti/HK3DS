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

# 3a. tools/build_worker.py: a tool's output (and that of the programs it starts) lands in its log and nowhere else,
#     a program reading its input gets nothing, and two tasks in a row each get their own arguments and environment
tool = os.path.join(tmp, 'tool.py')
with open(tool, 'w', encoding='utf-8', newline='\n') as f:
    f.write('import sys, os, subprocess\n'
            'print("out", sys.argv[1], os.environ.get("HK_XD", "-"))\n'
            'print("err", file=sys.stderr)\n'
            'r = subprocess.run([sys.executable, "-c", "import sys; print(\'child\', repr(sys.stdin.read()))"])\n'
            'sys.exit(int(sys.argv[2]))\n')
logs = [os.path.join(tmp, f'w{i}.log') for i in range(2)]
w = subprocess.Popen([sys.executable, os.path.join(T, 'build_worker.py')], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     text=True, env=env, cwd=T)
replies = []
for i, (lg, xd, rc) in enumerate(((logs[0], '2', 0), (logs[1], None, 3))):
    w.stdin.write(json.dumps({'script': tool, 'args': [f'task{i}', str(rc)], 'log': lg, 'env': {'HK_XD': xd}}) + '\n')
    w.stdin.flush(); replies.append(w.stdout.readline())
w.stdin.close(); w.wait(30)
got = [open(lg, encoding='utf-8').read().split() for lg in logs]
print('     worker replies', replies, 'logs', got)
check('worker: replies are clean', [json.loads(r)['rc'] for r in replies] == [0, 3], repr(replies))
check('worker: output, errors and a started program go to the log', sorted(got[0]) == sorted(['out', 'task0', '2', 'err', 'child', "''"]), repr(got[0]))
check('worker: the next task starts clean', sorted(got[1]) == sorted(['out', 'task1', '-', 'err', 'child', "''"]), repr(got[1]))

# 3b. the fast YAML loader (libyaml): the converters parse every scene of the game with it; the pure-Python one is
#     many times slower
try:
    r = subprocess.run([sys.executable, '-c', 'import yaml; print(hasattr(yaml, "CSafeLoader"))'], capture_output=True, text=True)
    check("PyYAML has its fast loader (libyaml)", r.stdout.strip() == 'True', r.stdout + r.stderr)
except Exception as e:
    check("PyYAML has its fast loader (libyaml)", False, repr(e))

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
# the Mac game: GOG's "Hollow Knight.app" (dragged in itself, or the folder it's in), Steam's hollow_knight.app, and the
# backslashes Terminal puts before spaces in a dragged path
app = os.path.join(tmp, 'Mac', 'Hollow Knight.app'); appdata = os.path.join(app, 'Contents', 'Resources', 'Data')
os.makedirs(appdata); open(os.path.join(appdata, 'globalgamemanagers'), 'wb').close()
check('data_folder from the Mac app', S.data_folder(app) == appdata)
check('data_folder from the folder holding the Mac app', S.data_folder(os.path.dirname(app)) == appdata)
if os.name != 'nt':
    check('data_folder from a path Terminal escaped', S.data_folder(app.replace(' ', '\\ ') + ' ') == appdata)
    check('clean_path undoes Terminal\'s escapes', S.clean_path(app.replace(' ', '\\ ')) == app)
import ssl, urllib.error
check('a missing certificate store is told apart (the Mac falls back to curl)',
      S.cert_error(urllib.error.URLError(ssl.SSLCertVerificationError(1, 'certificate verify failed')))
      and not S.cert_error(urllib.error.URLError('timed out')))
st = os.path.join(tmp, 'Steam', 'Hollow Knight', 'hollow_knight.app', 'Contents', 'Resources', 'Data')
os.makedirs(st); open(os.path.join(st, 'data.unity3d'), 'wb').close()
check('data_folder from Steam\'s Mac folder', S.data_folder(os.path.join(tmp, 'Steam', 'Hollow Knight')) == st)

# 4b. download(): a file cut short, or a web page in place of a .zip, is caught and tried again, not used (issue #20)
try:
    import threading, http.server, zipfile, io
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, 'w') as z: z.writestr('ffmpeg/bin/ffmpeg.exe', os.urandom(200000))
    import tarfile
    tb = io.BytesIO()
    with tarfile.open(fileobj=tb, mode='w:xz') as tf:
        ti = tarfile.TarInfo('AssetRipper/AssetRipper.GUI.Free'); data = os.urandom(50000); ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))
    ZIP, TXZ, hits = zb.getvalue(), tb.getvalue(), {}
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            hits[self.path] = hits.get(self.path, 0) + 1
            body = {'/good.zip': ZIP, '/good.tar.xz': TXZ, '/page.zip': b'<!DOCTYPE html><html>blocked</html>'}.get(self.path)
            if self.path == '/flaky.zip':
                if hits[self.path] == 1:       # the first time: the connection drops partway
                    self.send_response(200); self.send_header('Content-Length', str(len(ZIP))); self.end_headers()
                    self.wfile.write(ZIP[:3000]); self.wfile.flush(); self.connection.shutdown(2); return
                body = ZIP
            if body is None: self.send_response(404); self.end_headers(); return
            self.send_response(200); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{srv.server_address[1]}'
    real_sleep = S.time.sleep; S.time.sleep = lambda s: None       # (no waits between tries; put back below)
    def get(name):
        dest = os.path.join(tmp, 'dl_' + name)
        try: S.download(f'{base}/{name}', dest, name); return S.archive_ok(dest)
        except RuntimeError as e: return str(e)
    check('download: a whole file', get('good.zip') is True)
    check('download: a whole .tar.xz (macOS and Linux AssetRipper)', get('good.tar.xz') is True)
    check('download: a dropped connection is tried again', get('flaky.zip') is True and hits.get('/flaky.zip') == 2)
    r = get('page.zip')
    check('download: a web page in place of the file is refused', isinstance(r, str) and 'web page' in r, repr(r))
    S.time.sleep = real_sleep
    srv.shutdown()
except Exception as e:
    check('download', False, repr(e))
finally:
    import time as _t
    if _t.sleep.__name__ == '<lambda>': _t.sleep = real_sleep

# an update that bakes some rooms' art again: the steps, and the rooms list build.py gets (--rooms)
try:
    full, std, hds = S.update_steps('1.2.1', '1.2.2')
    rl = S.update_rooms_file(tempfile.mkdtemp())
    with open(rl, encoding='utf-8') as f: n = sum(1 for l in f if l.strip())
    check('update 1.2.1 -> 1.2.2: layers and hd_layers, for the listed rooms', not full and std == ['layers'] and hds == ['hd_layers'] and n == len(S.UPDATE_ROOMS['relayer']) > 0, f'{std} {hds} {n}')
    # two versions with their own room lists: each step gets its own list, not both
    full, std, hds = S.update_steps('1.2.1', '1.2.4')
    rl, rt = S.update_rooms_file(tempfile.mkdtemp(), 'layers'), S.update_rooms_file(tempfile.mkdtemp(), 'hd_tkframes')
    ro = S.update_rooms_file(tempfile.mkdtemp(), 'reobjects')
    with open(rl, encoding='utf-8') as f: nl = [l.strip() for l in f if l.strip()]
    with open(rt, encoding='utf-8') as f: nt = [l.strip() for l in f if l.strip()]
    with open(ro, encoding='utf-8') as f: no = [l.strip() for l in f if l.strip()]
    check('update 1.2.1 -> 1.2.4: layers, tkframes and reobjects, each for its own rooms, objects before art',
          not full and std.index('reobjects') < std.index('layers') < std.index('tkframes') and hds.index('hd_reobjects') < hds.index('hd_layers')
          and len(nl) == len(S.UPDATE_ROOMS['relayer']) and len(nt) == len(S.UPDATE_ROOMS['tkframes']) and nt[0] == '_Knight' and 'Crossroads_49' in nt
          and 'Fungus2_06' in no and 'Crossroads_49' not in no and len(no) < len(nl),
          f'{std} {hds} {len(nl)} {len(nt)} {len(no)}')
    # every step an update names is one build.py --only knows
    import importlib.util
    spec = importlib.util.spec_from_file_location('hk3ds_build', os.path.join(os.path.dirname(S.__file__), 'build.py'))
    B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
    full, std, hds = S.update_steps('1.0.0', S.version())
    bad = [st for st in std + hds if st != 'relink' and (st not in B.UPDSTEPS + B.STEPS + B.HDSTEPS or not callable(getattr(B, f'step_{st}', None)))]
    check('update steps: every one exists in build.py', not bad, repr(bad))
    full, std, hds = S.update_steps('1.2.4', '1.2.5')
    ro = S.update_rooms_file(tempfile.mkdtemp(), 'reobjects')
    with open(ro, encoding='utf-8') as f: no = [l.strip() for l in f if l.strip()]
    check('update 1.2.4 -> 1.2.5: objects then art for the grouped rooms, the shade markers and the Journal',
          std == ['reobjects', 'layers', 'markers', 'journal'] and hds == ['hd_reobjects', 'hd_layers'] and 'Ruins1_24' in no,
          f'{std} {hds} {no}')
    full, std, hds = S.update_steps('1.2.5', '1.2.6')
    check('update 1.2.5 -> 1.2.6: the Resting Grounds monument room exported again', std == ['reobjects'] and hds == ['hd_reobjects'], f'{std} {hds}')
    full, std, hds = S.update_steps('1.2.6', '1.2.7')
    check('update 1.2.6 -> 1.2.7: the tram stations exported again (their floor)', std == ['reobjects'] and hds == ['hd_reobjects'], f'{std} {hds}')
    full, std, hds = S.update_steps('1.2.7', '1.2.8')
    check('update 1.2.7 -> 1.2.8: Uumuu\'s room exported again, the map with the markers\' art, the sprites that add light, the port\'s text',
          std == ['reobjects', 'map', 'tkblend', 'porttext'] and hds == ['hd_reobjects'], f'{std} {hds}')
except Exception as e:
    check('update steps', False, repr(e))

# 5. (Windows, or HK3DS_SMOKE_DOWNLOADS=1) the downloads: ffmpeg with the Vorbis encoder build_music.py uses, and
#    AssetRipper started the way export_game() starts it, answering its web commands
if os.name == 'nt' or os.environ.get('HK3DS_SMOKE_DOWNLOADS'):
    import shutil, socket, time, urllib.request
    try:
        ff = os.path.join(S.ffmpeg_dir(), 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')
        ogg = os.path.join(tmp, 'tone.ogg')
        r = subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1', '-ar', '32000',
                            '-ac', '2', '-c:a', 'libvorbis', '-q:a', '2', ogg], capture_output=True, text=True)
        check('ffmpeg encodes Vorbis (the music)', r.returncode == 0 and os.path.getsize(ogg) > 1000, r.stderr[-500:])
        pcm = os.path.join(tmp, 'tone.pcm')
        r = subprocess.run([ff, '-v', 'error', '-y', '-i', ogg, '-ac', '1', '-ar', '22050', '-f', 's16le', pcm], capture_output=True, text=True)
        check('ffmpeg decodes to PCM (the sounds)', r.returncode == 0 and os.path.getsize(pcm) > 40000, r.stderr[-500:])
    except BaseException as e:
        check('ffmpeg download', False, repr(e))
    try:
        exe = S.assetripper(); print('     AssetRipper:', exe)
        sk = socket.socket(); sk.bind(('127.0.0.1', 0)); port = sk.getsockname()[1]; sk.close()
        logf = open(os.path.join(tmp, 'ar.txt'), 'w')
        p = subprocess.Popen([exe, '--port', str(port), '--headless', '--log-path', os.path.join(tmp, 'ar.log')],
                             cwd=os.path.dirname(exe), stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        up = False
        for _ in range(120):
            try: urllib.request.urlopen(f'http://127.0.0.1:{port}/', timeout=5).close(); up = True; break
            except Exception: time.sleep(1)
        check('AssetRipper starts headless and serves its page', up, open(os.path.join(tmp, 'ar.txt')).read()[-800:])
        if up:
            empty = os.path.join(tmp, 'no game'); os.makedirs(empty)
            try:
                S.post(port, '/LoadFolder', empty); S.post(port, '/Export/PrimaryContent', os.path.join(tmp, 'ar out'))
                check('AssetRipper answers LoadFolder and Export', True)
            except Exception as e:
                check('AssetRipper answers LoadFolder and Export', False, repr(e))
        p.terminate(); p.wait(30); logf.close()
    except BaseException as e:
        check('AssetRipper download', False, repr(e))

print()
print(f'{len(fails)} failed' if fails else 'all passed')
sys.exit(1 if fails else 0)
