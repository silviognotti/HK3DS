#!/usr/bin/env python3
"""HK3DS: build the game from your own copy of Hollow Knight, start to finish, with one command. The same steps as
tools/build.sh, in Python, so it runs on Windows as well as on Linux and macOS (HK3DS Setup runs it for you).

  python tools/build.py          the standard version: romfs/, then hk3ds_std.romfs (the game data for the SD card),
                                 and with devkitPro, hk3ds.3dsx and hk3ds.cia (the code)
  python tools/build.py --hd     the HD version as well: romfs_hd/, then hk3ds_hd.romfs (and hk3ds_hd.cia)

Without devkitPro it builds the game data only: the code (the .cia) is the same for everyone, and each GitHub release
has it ready-made. It reads the game exports in $HKDATA (default: the hkdata folder next to this repository's folder,
or ./hkdata). Every step writes its own log in work/logs/; when a step fails, the build stops and names the step and
its log. Steps (and rooms) that finished are remembered in work/done/ (the same markers as tools/build.sh), so running
the same command again carries on from the step that failed.

Options:
  --hd             also build the HD version
  --check          only check the requirements and the exports, then stop
  --rooms FILE     convert only the rooms listed in FILE, one per line (default: tools/data/all_rooms.txt)
  --from STEP      forget STEP and every step after it, and run them again (see --list)
  --only STEP      run just STEP (again, if it was done)
  --no-compile     build the game data, but don't compile the .3dsx / .cia even with devkitPro
  --jobs N, -j N   convert N rooms at once (much faster on a PC with several cores; each needs 1-2 GB of memory)
  --hkdata DIR     the exports (instead of $HKDATA)
  --out DIR        where romfs/, romfs_hd/, work/ and the data files go (default: the repository)
  --no-workers     start a new Python for every tool (slower: by default a few stay running and take turns)
  --relink-hd      link into romfs_hd/ the files of romfs/ it doesn't have yet (after re-running standard steps on
                   an HD build: then run --hd --only hd_gamedata and --hd --only hd_compile)
  --list           list the steps
"""
import os, sys, re, json, shutil, subprocess, hashlib, threading, time
from concurrent.futures import ThreadPoolExecutor

STEPS = 'check index lookups objects rooms install pack particles tables gamedata text compile'.split()
HDSTEPS = 'hd_copy hd_rooms hd_objects hd_gamedata hd_text hd_compile'.split()
# for updates only (--only, with --rooms): a full build's rooms / hd_rooms steps already do what these do
UPDSTEPS = 'reobjects hd_reobjects layers hd_layers tkframes hd_tkframes sprites hd_sprites videos markers journal map tkblend porttext'.split()

T = os.path.dirname(os.path.abspath(__file__)).replace('\\', '/')
TOP = os.path.dirname(T)
PY = sys.executable
OPT = dict(hd=False, check=False, rooms=f'{T}/data/all_rooms.txt', frm='', only='', compile=True, jobs=1,
           hkdata=os.environ.get('HKDATA', ''), out=TOP, relink=False, workers=True)
OUT = R = RH = W = HKDATA = None
TERM = sys.stdout


_QUIET = {'t': time.time(), 'n': 0}       # when the last line went out, and how many "still working" lines since


def say(*a, end='\n'):
    print(*a, end=end, file=TERM, flush=True)
    _QUIET['t'] = time.time(); _QUIET['n'] = 0


def heartbeat():
    """every 10 minutes without a line on screen, one saying the build is still going: some parts of a step show no
    progress of their own, and on a slow PC one can take an hour (a frozen-looking window got closed and restarted)"""
    while True:
        time.sleep(30)
        q = _QUIET
        if time.time() - q['t'] >= 600 * (q['n'] + 1):
            q['n'] += 1
            print(f'    (still working: {int((time.time() - q["t"]) // 60)} minutes on this part so far)', file=TERM,
                  flush=True)


def usage_exit(msg):
    say(msg); sys.exit(2)


def parse(argv):
    i = 0
    def val():
        nonlocal i
        i += 1
        if i >= len(argv): usage_exit(f'{argv[i - 1]} needs a value (python tools/build.py --help)')
        return argv[i]
    while i < len(argv):
        a = argv[i]
        if a == '--hd': OPT['hd'] = True
        elif a == '--check': OPT['check'] = True
        elif a == '--rooms': OPT['rooms'] = os.path.abspath(val()).replace('\\', '/')
        elif a == '--from': OPT['frm'] = val()
        elif a == '--only': OPT['only'] = val()
        elif a == '--no-compile': OPT['compile'] = False
        elif a == '--jobs': OPT['jobs'] = val()
        elif a.startswith('-j'): OPT['jobs'] = a[2:] or val()
        elif a == '--hkdata': OPT['hkdata'] = val()
        elif a == '--out': OPT['out'] = val()
        elif a == '--relink-hd': OPT['relink'] = True
        elif a == '--no-workers': OPT['workers'] = False
        elif a == '--list':
            say('steps:', ' '.join(STEPS)); say('HD steps (--hd):', ' '.join(HDSTEPS))
            say('update steps (--only, with --rooms):', ' '.join(UPDSTEPS)); sys.exit(0)
        elif a in ('-h', '--help'): say(__doc__); sys.exit(0)
        else: usage_exit(f'unknown option {a} (python tools/build.py --help)')
        i += 1
    try:
        OPT['jobs'] = int(OPT['jobs']); assert OPT['jobs'] > 0
    except (ValueError, AssertionError):
        usage_exit('--jobs needs a number of rooms, like --jobs 4')


def setup_paths():
    global OUT, R, RH, W, HKDATA
    OUT = os.path.abspath(OPT['out']).replace('\\', '/')
    R, RH, W = f'{OUT}/romfs', f'{OUT}/romfs_hd', f'{OUT}/work'
    h = OPT['hkdata']
    if not h:
        h = f'{TOP}/../hkdata' if os.path.isdir(f'{TOP}/../hkdata') else f'{TOP}/hkdata'
    HKDATA = os.path.abspath(h).replace('\\', '/')
    for d in ('logs', 'done', 'obj', 'rooms'): os.makedirs(f'{W}/{d}', exist_ok=True)
    for d in ('rooms', 'text/es', 'gfx', 'music', 'sfx'): os.makedirs(f'{R}/{d}', exist_ok=True)


def child_env(**extra):
    """the tools' environment: the exports, UTF-8 text, and on Windows tools/winfix (Linux-style text files and paths)"""
    e = dict(os.environ)
    e['HKDATA'] = HKDATA
    e['PYTHONUTF8'] = '1'
    e['PYTHONIOENCODING'] = 'utf-8'
    e['PYTHONHASHSEED'] = '0'          # the same files every build (some tables are written in set order)
    e.pop('PYTHONHOME', None)
    if os.name == 'nt':
        e['PYTHONPATH'] = os.pathsep.join([f'{T}/winfix'] + ([e['PYTHONPATH']] if e.get('PYTHONPATH') else []))
    if e.get('DEVKITPRO'):
        e['PATH'] = os.pathsep.join([f"{e['DEVKITPRO']}/tools/bin", f"{e.get('DEVKITARM', e['DEVKITPRO'] + '/devkitARM')}/bin", e['PATH']])
    e.update(extra)
    return e


ENV = None


def run(log, cmd, cwd=None, env=None):
    """cmd (a list) with its output into log; True if it worked"""
    log.flush()
    try:
        return subprocess.run([str(c) for c in cmd], cwd=cwd or T, env=env or ENV, stdout=log, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL).returncode == 0
    except OSError as e:
        log.write(f'could not run {cmd[0]}: {e}\n'); return False


class Worker:
    """a tools/build_worker.py: one Python that runs tool after tool (no start-up, no re-imports of numpy & co)"""
    RECYCLE = 200                                     # a fresh one after this many tools (memory)

    def __init__(self):
        self.p = subprocess.Popen([PY, f'{T}/build_worker.py'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, env=ENV, cwd=T, text=True, encoding='utf-8')
        self.n = 0

    def run(self, log, script, args, env):
        """the tool's exit code == 0, or None if the worker itself died"""
        log.flush()
        diff = {}
        if env is not None:
            diff = {k: v for k, v in env.items() if ENV.get(k) != v}
            diff.update({k: None for k in ENV if k not in env})
        try:
            self.p.stdin.write(json.dumps({'script': script, 'args': [str(a) for a in args], 'log': log.name,
                                           'env': diff}) + '\n')
            self.p.stdin.flush()
            line = self.p.stdout.readline()
        except (OSError, ValueError):
            line = ''
        if not line: return None
        self.n += 1
        return json.loads(line)['rc'] == 0

    def close(self):
        try:
            self.p.stdin.close(); self.p.wait(30)
        except Exception:
            self.p.kill()


_WORKERS = {}                                         # thread id -> Worker
_WLOCK = threading.Lock()


def close_workers():
    with _WLOCK:
        for w in _WORKERS.values(): w.close()
        _WORKERS.clear()


def py(log, script, *args, env=None):
    path = script if os.path.isabs(script) else f'{T}/{script}'
    if OPT['workers']:
        tid = threading.get_ident()
        with _WLOCK:
            w = _WORKERS.get(tid)
            if w and w.n >= Worker.RECYCLE: w.close(); w = None
            if not w: w = _WORKERS[tid] = Worker()
        ok = w.run(log, path, args, env)
        if ok is not None: return ok
        with _WLOCK: _WORKERS.pop(tid, None)          # the worker died (a crash, not a tool's error): this tool again,
        log.write(f'(the build worker stopped: {os.path.basename(script)} again on its own)\n')    # in its own Python
    return run(log, [PY, path, *args], env=env)


def stage(what):
    """a line on screen for a part of a step that shows no progress of its own (so a long one doesn't look stuck)"""
    say(f'  {what}...')
    return True


def lookup(name):
    p = f'{HKDATA}/lookups/{name}'
    return p if os.path.isfile(p) else f'{T}/data/{name}'


def is_done(s): return os.path.exists(f'{W}/done/{s}')
def done_mark(s): open(f'{W}/done/{s}', 'w').close()


def forget(s):
    shutil.rmtree(f'{W}/done/{s}.rooms', ignore_errors=True)
    if os.path.exists(f'{W}/done/{s}'): os.remove(f'{W}/done/{s}')


def rooms_list():
    with open(OPT['rooms'], encoding='utf-8') as f:
        return [l.strip() for l in f if l.strip()]


def rm(p):
    if os.path.isdir(p) and not os.path.islink(p):
        def onerr(fn, path, exc):
            os.chmod(path, 0o666); fn(path)
        shutil.rmtree(p, onerror=onerr)
    elif os.path.lexists(p):
        os.remove(p)


def cp(src, dst):
    """cp src dst: the bytes, into dst (an existing dst is written over in place, as cp does: in an HD build, the
    romfs_hd link of a romfs file gets the new bytes too)"""
    shutil.copyfile(src, dst)


LINK_FALLBACK = [False]


def link_tree(src, dst):
    """cp -al src/. dst/ without replacing anything: dst gets hard links to the files it doesn't have (copies where the
    drive has no hard links, as FAT32 and exFAT drives don't)"""
    n = 0
    for top, dirs, files in os.walk(src):
        rel = os.path.relpath(top, src)
        d = dst if rel == '.' else os.path.join(dst, rel)
        os.makedirs(d, exist_ok=True)
        for f in files:
            t = os.path.join(d, f)
            if os.path.lexists(t): continue
            s = os.path.join(top, f)
            try:
                os.link(s, t)
            except OSError:
                if not LINK_FALLBACK[0]:
                    LINK_FALLBACK[0] = True
                    say('  (this drive has no hard links: romfs_hd is a full copy, and takes as much space as romfs)')
                shutil.copy2(s, t)
            n += 1
    return n


def version():
    with open(f'{TOP}/source/version.h', encoding='utf-8') as f:
        return re.search(r'HK3DS_VERSION\s+"([^"]+)"', f.read()).group(1)


# ---------------------------------------------------------------------------------------------------------------
def run_rooms(step, log, fn):
    """fn(room, log) for every room not done yet in step (one marker per room, so a long step that stops halfway
    carries on from the room it stopped at). --jobs: that many rooms at once, each with its own log
    (work/logs/<step>/<room>.log)"""
    rooms = rooms_list(); tot = len(rooms)
    dd = f'{W}/done/{step}.rooms'; ld = f'{W}/logs/{step}'
    os.makedirs(dd, exist_ok=True); os.makedirs(ld, exist_ok=True)
    todo = [r for r in rooms if not os.path.exists(f'{dd}/{r}')]
    progress = [tot - len(todo)]
    lock = threading.Lock()

    def show(r):
        say(f'\r  {progress[0]:4d}/{tot}  {r[:50]:<50}', end='')

    def attempt(r, lg):
        """fn, tried up to 3 times: a failure that goes away by itself (a file Windows or an antivirus holds for a moment,
        memory short for a moment) shouldn't stop a build of hours"""
        for i in range(3):
            if fn(r, lg): return True
            if i < 2:
                lg.write(f'room {r} failed (try {i + 1} of 3): trying again\n'); lg.flush()
                time.sleep(5 * (i + 1))
        return False

    if OPT['jobs'] <= 1:
        for r in todo:
            show(r)
            log.write(f'== {r}\n')
            if not attempt(r, log):
                log.write(f'room {r} failed\n'); say(f'\n  room {r} failed'); return False
            open(f'{dd}/{r}', 'w').close(); progress[0] += 1
    else:
        failed = []

        def one(r):
            if failed: return
            with lock: show(r)
            open(f'{ld}/{r}.log', 'w').close()
            with open(f'{ld}/{r}.log', 'a', encoding='utf-8', newline='\n') as rl:
                ok = attempt(r, rl)
            with lock:
                if ok:
                    open(f'{dd}/{r}', 'w').close(); progress[0] += 1
                else:
                    failed.append(r)
        with ThreadPoolExecutor(OPT['jobs']) as ex:
            list(ex.map(one, todo))
        if failed:
            r = failed[0]
            log.write(f'== {r}\n')
            with open(f'{ld}/{r}.log', encoding='utf-8', errors='replace') as f: log.write(f.read())
            log.write(f'room {r} failed\n'); say(f'\n  room {r} failed'); return False
    say(f'\r  {tot:4d}/{tot}  {"rooms done":<50}')
    return True


# ---------------------------------------------------------------------------------------------------------------
def step_check(log):
    bad = []
    def ok(what): say(f'  {what:<34} ok')
    def no(what, how): say(f'  {what:<34} MISSING: {how}'); bad.append(what)
    say('Checking the requirements')
    if sys.version_info >= (3, 8): ok('Python 3.8+')
    else: no('Python 3.8+', 'install Python 3.8 or newer')
    for mod, pkg in (('numpy', 'numpy'), ('PIL', 'Pillow'), ('yaml', 'PyYAML'), ('cryptography', 'cryptography')):
        if subprocess.run([PY, '-c', f'import {mod}'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            ok(f'Python package {pkg}')
        else:
            no(f'Python package {pkg}', f'"{PY}" -m pip install {pkg}')
    ff = shutil.which('ffmpeg', path=ENV['PATH'])
    if not ff: no('ffmpeg', 'install ffmpeg (sound and music) and put it on your PATH (in WSL: the apt one, not the snap)')
    elif 'libvorbis' not in subprocess.run([ff, '-hide_banner', '-encoders'], capture_output=True, text=True).stdout:
        no('ffmpeg with libvorbis', "this ffmpeg can't encode the music (Vorbis): on a Mac, brew install ffmpeg-full")
    else: ok('ffmpeg')
    say(f'Checking the exports in {HKDATA}')
    for d in ('ex/Scenes', 'ex/GameObject', 'ex/MonoBehaviour', 'ex/Texture2D', 'ex/Sprite', 'ex/AudioClip', 'ex/Font',
              'ex/Resources/languages', 'hs/Texture2D', 'Assembly-CSharp'):
        p = f'{HKDATA}/{d}'
        if os.path.isdir(p) and any(os.scandir(p)): ok(f'{d}/')
        else: no(f'{d}/', "see README.md, 'Export the game'")
    try: natlas = len([f for f in os.listdir(f'{HKDATA}/hs/Texture2D') if f.startswith('atlas') and f.endswith('.png')])
    except OSError: natlas = 0
    if natlas >= 50: ok(f'hs/Texture2D/atlas*.png ({natlas})')
    else: no('hs/Texture2D/atlas*.png', "the texture dump's atlases: export the Primary Content again (README.md)")
    if OPT['compile']:
        if have_devkitpro():
            ok('devkitPro (compiles the code)')
            for t in ('makerom', 'bannertool'):
                if shutil.which(t, path=ENV['PATH']): ok(f'{t} (for the .cia)')
                else: say(f'  {t + " (for the .cia)":<34} not found: you get the .3dsx only (README.md says where to get it)')
        else:
            say(f'  {"devkitPro":<34} not here: the game data only (the .cia is ready-made in each GitHub release)')
    return not bad


def have_devkitpro():
    dk = ENV.get('DEVKITARM') or (ENV.get('DEVKITPRO', '') + '/devkitARM')
    return bool(ENV.get('DEVKITPRO')) and bool(shutil.which('make', path=ENV['PATH'])) and \
        (os.path.isfile(f'{dk}/bin/arm-none-eabi-gcc') or os.path.isfile(f'{dk}/bin/arm-none-eabi-gcc.exe'))


def step_index(log):
    # indexes of the export the converters read (written into $HKDATA), and the caches the converters would otherwise
    # make on first use, made here once
    return py(log, 'index_export.py') and py(log, 'alpha_cache.py') and py(log, 'match_textures.py', '--all') and \
        run(log, [PY, '-c', "import hkcommon as H, uanim\n"
                            "for f in ('AudioClip', 'GameObject', 'Material', 'MonoBehaviour', 'Sprite', 'Texture2D'): print(f, len(H.metamap(f)))\n"
                            "uanim.index()"])


def lookups_sum():
    L = f'{HKDATA}/lookups'
    if not os.path.isdir(L): return ''
    h = hashlib.sha1()
    for n in sorted(os.listdir(L)):
        p = f'{L}/{n}'
        if os.path.isfile(p):
            with open(p, 'rb') as f: h.update(f.read())
    return h.hexdigest()


def step_lookups(log):
    # the tables that go by asset guids, made from this export (AssetRipper gives assets new guids every export, issue
    # #6): music and ambience cues, FSM templates, lit / additive materials, a few sprites -> $HKDATA/lookups/
    old = lookups_sum()
    if not py(log, 'make_lookups.py'): return False
    if old and old != lookups_sum() and is_done('objects'):
        say('  the lookup tables changed: run the build again with --from objects to convert the rooms with them')
    elif not old and is_done('objects'):
        say('  rooms converted before this step existed: --from objects converts them with this export\'s tables')
    log.flush()
    try:
        with open(f'{W}/logs/lookups.log', encoding='utf-8', errors='replace') as f:
            if any(l.startswith('WARNING') for l in f):
                say('  some tables are incomplete: see the WARNING lines in work/logs/lookups.log')
    except OSError:
        pass
    return True


def step_objects(log):
    # every room's live objects: enemies, NPCs, interactables, their state machines and the prefabs they spawn; and
    # the Knight's own (build_knight.py)
    return py(log, 'build_knight.py', f'{W}/obj') and \
        run_rooms('objects', log, lambda r, l: py(l, 'build_objs.py', f'{W}/obj', r))


def step_rooms(log):
    # collision, exits, entities and the baked parallax art of every room (the slowest step)
    return run_rooms('rooms', log, lambda r, l: py(l, 'build_room.py', f'{W}/rooms', r))


def install_one(r, log):
    """tools/install_rooms.sh for one room, without the exit linking (done once after)"""
    B = f'{W}/rooms'; RR = f'{R}/rooms'
    if os.path.isfile(f'{B}/{r}.room') and not py(log, 'patch_room_audio.py', B, r): return False
    for ext in ('.room', '.lyr', '_ents.spr', '_enemies.spr'):
        if os.path.isfile(f'{B}/{r}{ext}'): cp(f'{B}/{r}{ext}', f'{RR}/{r}{ext}')
    if os.path.isfile(f'{RR}/{r}.lyr') and not py(log, 'lyr_v2.py', f'{RR}/{r}.lyr'): return False
    for ext in ('.room', '.lyr', '_ents.spr', '_enemies.spr'):
        if os.path.isfile(f'{RR}/{r}{ext}') and not py(log, 'zwrap.py', f'{RR}/{r}{ext}'): return False
    # invisible tiles dropped, one-colour tiles drawn as rectangles (the Old 3DS's tile cache holds a screen of them)
    if os.path.isfile(f'{RR}/{r}.lyr') and not py(log, 'lyr_solidify.py', f'{RR}/{r}.lyr'): return False
    if not (py(log, 'camlocks.py', RR, r) and py(log, 'masks.py', RR, r)): return False
    if os.path.isfile(f'{RR}/{r}_msk.spr') and not py(log, 'zwrap.py', f'{RR}/{r}_msk.spr'): return False
    return True


def step_install(log):
    # into romfs/rooms: HKL2 layers, zlib wrapping, camera locks, secret masks; then link every exit to its room
    os.makedirs(f'{R}/rooms', exist_ok=True)
    return run_rooms('install', log, install_one) and stage('linking every exit to its room') and \
        py(log, 'fill_gate_targets.py', f'{R}/rooms', f'{W}/rooms') and \
        stage('marking the exits the game hides') and py(log, 'patch_gate_conditions.py', f'{R}/rooms', *rooms_list())


def pack_one(r, log):
    """objects and sprites, then the particle systems and the per-frame collider tables"""
    if not py(log, 'pack_objs.py', f'{W}/obj', R, r): return False
    if os.path.isfile(f'{R}/rooms/{r}_objs.spr') and not py(log, 'zwrap.py', f'{R}/rooms/{r}_objs.spr'): return False
    # pack_objs.py writes a fresh <Room>.obj: these two have to run again after it, every time
    if not py(log, 'obj_particles.py', R, r): return False
    if os.path.isfile(f'{R}/rooms/{r}.obj') and not py(log, 'tk_colliders.py', f'{R}/rooms/{r}.obj'): return False
    # the live objects' anchors the room's bake found (bake_scene.py anchors)
    if os.path.isfile(f'{W}/rooms/{r}.anc') and not py(log, 'anchors.py', f'{R}/rooms', f'{W}/rooms', r): return False
    return True


def same_file(a, b):
    try: return os.path.samefile(a, b)
    except OSError: return False


def hd_sync(r, exts=('.obj', '_pto.spr')):
    """romfs_hd/ takes these files of a room from romfs/ again where it has its own copy (a drive without hard links)"""
    for e in exts:
        s, d = f'{R}/rooms/{r}{e}', f'{RH}/rooms/{r}{e}'
        if not os.path.isfile(s) or same_file(s, d): continue
        rm(d)
        try: os.link(s, d)
        except OSError: cp(s, d)


def reobjects_one(r, log):
    """update: a room's live objects exported and packed again (rooms whose scenery became objects: the waterfalls)"""
    return py(log, 'build_objs.py', f'{W}/obj', r) and pack_one(r, log)


def hd_reobjects_one(r, log):
    hd_sync(r)
    return py(log, 'pack_objs_hd.py', R, RH, r)


def step_reobjects(log): return run_rooms('reobjects', log, reobjects_one)
def step_hd_reobjects(log): return run_rooms('hd_reobjects', log, hd_reobjects_one)


def step_pack(log):
    os.makedirs(f'{R}/sfx', exist_ok=True)
    log.write('== _Knight\n')
    return stage("the Knight's objects") and pack_one('_Knight', log) and run_rooms('pack', log, pack_one)


def step_particles(log):
    # the rooms' own particle systems (<Room>.ptc) and the area particles (_zones.ptc)
    return run_rooms('particles', log, lambda r, l: py(l, 'particles.py', f'{R}/rooms', r)) and \
        stage('the area particles') and py(log, 'particles.py', '--zones', R)


def tables_one(r, log):
    """the room's per-frame tk2d collider tables again (tools/tk_colliders.py: pack_one makes them too; this step
    brings an older build's up to date without packing the objects again). The HD build shares the .obj: where it's a
    copy (drives without hard links), the copy is refreshed."""
    o = f'{R}/rooms/{r}.obj'
    if not os.path.isfile(o): return True
    if not py(log, 'tk_colliders.py', o): return False
    h = f'{RH}/rooms/{r}.obj'
    if os.path.isfile(h) and not os.path.samefile(o, h): cp(o, h)
    return True


def step_tables(log): return run_rooms('tables', log, tables_one)


def step_gamedata(log):
    G, X = f'{R}/gfx', f'{R}/text'
    for d in (G, X, f'{R}/music'): os.makedirs(d, exist_ok=True)
    langs = f'{HKDATA}/ex/Resources/languages'
    ok = (stage('sprites: the Knight, the enemies, the HUD') and py(log, 'build_sprites.py', G, 'knight', 'enemies', 'hud')
          and stage('menus, icons, map and journal')
          and py(log, 'build_ui.py', G) and py(log, 'build_ui.py', G, 'dialog')
          and py(log, 'build_icons.py', G) and py(log, 'build_areas.py', G) and py(log, 'build_stagmenu.py', G)
          and py(log, 'build_map.py', R) and py(log, 'build_journal.py', R)
          and py(log, 'build_vignette.py', R) and py(log, 'build_herolight.py', R, OPT['rooms'])
          and stage('text') and all(py(log, 'text_sheets.py', langs, X, l) for l in ('EN', 'ES', 'FR', 'DE', 'IT', 'PT', 'RU'))
          and py(log, 'port_text.py', X)
          and stage('room tables') and py(log, 'darkness.py', R, OPT['rooms']) and py(log, 'nonslider.py', R, OPT['rooms'])
          and py(log, 'shade_markers.py', R, OPT['rooms'])
          and py(log, 'pantheons.py', R) and py(log, 'gg_doors.py', R)
          and py(log, 'additive.py', f'{X}/additive.txt') and py(log, 'area_titles.py', f'{X}/area_titles.txt')
          and py(log, 'tk_blend.py', f'{X}/tk_blend.txt'))
    if not ok: return False
    cp(f'{T}/data/gg_statues.txt', f'{X}/gg_statues.txt')
    cp(lookup('music_cues.txt'), f'{X}/music_cues.txt')
    cp(lookup('native_prefabs.txt'), f'{X}/native_prefabs.txt')
    return (stage('music (the longest part of this step)') and py(log, 'build_music.py', f'{R}/music')
            and stage('cinematics') and py(log, 'build_video.py', R)
            and stage('sound effects') and py(log, 'code_sfx.py', R, f'{TOP}/source')
            and py(log, 'zwrap.py', *[f'{G}/{n}.spr' for n in ('knight', 'enemies', 'hud', 'ui', 'dialog', 'font_text',
                                                               'font_menu', 'font_big', 'stagmenu', 'font_text_ru',
                                                               'font_menu_ru', 'font_big_ru')
                                      if os.path.isfile(f'{G}/{n}.spr')]))


FONT_SHEETS = ('font_text', 'font_menu', 'font_big', 'font_text_ru', 'font_menu_ru', 'font_big_ru')


def step_text(log):
    """every language's text and the fonts (gamedata makes them too: this step brings an older build's up to date
    without the rest of gamedata). An HD build's text folder gets the new files; where its files are copies (drives
    without hard links) the changed ones are copied again."""
    X, G = f'{R}/text', f'{R}/gfx'
    langs = f'{HKDATA}/ex/Resources/languages'
    ok = (stage('text in every language') and all(py(log, 'text_sheets.py', langs, X, l) for l in ('EN', 'ES', 'FR', 'DE', 'IT', 'PT', 'RU'))
          and py(log, 'port_text.py', X) and stage('fonts') and py(log, 'build_ui.py', G, 'fonts')
          and py(log, 'zwrap.py', *[f'{G}/{n}.spr' for n in FONT_SHEETS if os.path.isfile(f'{G}/{n}.spr')]))
    if ok and os.path.isdir(f'{RH}/text'):
        for top, _, files in os.walk(X):
            d = os.path.join(f'{RH}/text', os.path.relpath(top, X)); os.makedirs(d, exist_ok=True)
            for f in files:
                s, t = os.path.join(top, f), os.path.join(d, f)
                if not os.path.exists(t) or not os.path.samefile(s, t): cp(s, t)
    return ok


def step_hd_text(log):
    """the HD fonts again (hd_gamedata makes them too)"""
    return (stage('HD fonts') and py(log, 'build_ui_hd.py', R, RH, 'fonts')
            and py(log, 'zwrap.py', *[f'{RH}/gfx/{n}.spr' for n in FONT_SHEETS if os.path.isfile(f'{RH}/gfx/{n}.spr')]))


def pack_data(log, folder, name):
    """the game data file (SD:/3ds/hk3ds/<name>): folder as one RomFS image, with the version the code checks"""
    v = f'{folder}/text/version.txt'
    if os.path.lexists(v): os.remove(v)       # (a fresh file: in romfs_hd it's a link to romfs's)
    with open(v, 'w', encoding='utf-8', newline='\n') as f: f.write(version() + '\n')
    say(f'  packing {name}')
    return py(log, 'mkromfs.py', folder, f'{OUT}/{name}')


def compile_code(log, hd):
    """the .3dsx and the .cia with devkitPro (make, make cia); without it, nothing: the release has the .cia"""
    if not OPT['compile']:
        say('  (--no-compile: the code is skipped)'); return True
    if not have_devkitpro():
        say('  no devkitPro here: the code (.cia) comes ready-made from the GitHub release'); return True
    say('  compiling the code')
    hdarg = ['HD=1'] if hd else []
    if not (py(log, 'make_icons.py', TOP) and run(log, ['make', *hdarg], cwd=TOP)): return False
    if shutil.which('makerom', path=ENV['PATH']) and shutil.which('bannertool', path=ENV['PATH']):
        return run(log, ['make', *hdarg, 'cia'], cwd=TOP)
    return True


def step_compile(log):
    return pack_data(log, R, 'hk3ds_std.romfs') and compile_code(log, False)


# HD: romfs_hd/ starts as a hard-linked copy of romfs/; these steps replace files in it with twice-the-detail ones
def step_hd_copy(log):
    rm(RH)
    link_tree(R, RH)
    return True


def hd_room(r, log):
    """the room's art again at twice the detail, in a copy of its standard build (collision and exits stay)"""
    os.makedirs(f'{W}/rooms_hd', exist_ok=True)
    if not os.path.isfile(f'{W}/rooms/{r}.room'): return True        # boss and other add-on scenes have no art of their own
    cp(f'{W}/rooms/{r}.room', f'{W}/rooms_hd/{r}.room')
    if not py(log, 'rebake_layers.py', f'{W}/rooms_hd', r, env=child_env(HK_XD='2')): return False
    L = f'{W}/rooms_hd/{r}.lyr'
    if not os.path.isfile(L): return True
    if not (py(log, 'lyr_v2.py', L) and py(log, 'zwrap.py', L) and py(log, 'lyr_solidify.py', L)): return False
    rm(f'{RH}/rooms/{r}.lyr'); cp(L, f'{RH}/rooms/{r}.lyr')
    # the anchors this bake found, into the HD .obj (the standard one's, where it's a link: the same anchors)
    if os.path.isfile(f'{W}/rooms_hd/{r}.anc') and os.path.isfile(f'{RH}/rooms/{r}.obj') and \
            not py(log, 'anchors.py', f'{RH}/rooms', f'{W}/rooms_hd', r): return False
    return True


def step_hd_rooms(log): return run_rooms('hd_rooms', log, hd_room)


def layers_one(r, log):
    """the room's art layers baked again and installed (its collision, exits and entities stay as they are)"""
    if not os.path.isfile(f'{W}/rooms/{r}.room'): return True
    if not py(log, 'rebake_layers.py', f'{W}/rooms', r): return False
    L, RL = f'{W}/rooms/{r}.lyr', f'{R}/rooms/{r}.lyr'
    if not os.path.isfile(L): return True
    rm(RL); cp(L, RL)
    return py(log, 'lyr_v2.py', RL) and py(log, 'zwrap.py', RL) and py(log, 'lyr_solidify.py', RL) and \
        (not os.path.isfile(f'{W}/rooms/{r}.anc') or py(log, 'anchors.py', f'{R}/rooms', f'{W}/rooms', r))


def tkframes_one(rr, r, log):
    """tk_colliders.py again on the room's .obj: its collider tables, and which frame each animator that doesn't play by
    itself shows until something plays it"""
    p = f'{rr}/rooms/{r}.obj'
    return not os.path.isfile(p) or py(log, 'tk_colliders.py', p)


def step_sprites(log):
    """update: the enemies' sheet again (the Geo coins, Gathering Swarm's bug...), without the rest of gamedata"""
    d = f'{W}/sprites'; os.makedirs(d, exist_ok=True)
    if not (stage('sprites: the enemies') and py(log, 'build_sprites.py', d, 'enemies') and py(log, 'zwrap.py', f'{d}/enemies.spr')):
        return False
    rm(f'{R}/gfx/enemies.spr'); cp(f'{d}/enemies.spr', f'{R}/gfx/enemies.spr')
    return True


def step_markers(log):
    """update: where the shade appears in each room (romfs/text/shade_markers.txt; the HD build gets it too)"""
    if not (stage('shade markers') and py(log, 'shade_markers.py', R, f'{T}/data/all_rooms.txt')): return False
    s, t = f'{R}/text/shade_markers.txt', f'{RH}/text/shade_markers.txt'
    if os.path.isdir(f'{RH}/text') and not (os.path.exists(t) and os.path.samefile(s, t)): cp(s, t)
    return True


def step_journal(log):
    """update: the Hunter's Journal's portraits and list icons again (the HD build uses the same ones)"""
    if not (stage("the Hunter's Journal") and py(log, 'build_journal.py', R)): return False
    if os.path.isdir(f'{RH}/gfx'):
        pairs = [(f'{R}/gfx/journal_icons.spr', f'{RH}/gfx/journal_icons.spr')]
        os.makedirs(f'{RH}/gfx/journal', exist_ok=True)
        pairs += [(f'{R}/gfx/journal/{n}', f'{RH}/gfx/journal/{n}') for n in os.listdir(f'{R}/gfx/journal')]
        for a, b in pairs:
            if not (os.path.exists(b) and os.path.samefile(a, b)): cp(a, b)
    return True


def step_map(log):
    """update: the map's drawings and pins again, with the map markers' art (gfx/markers.spr, new in v1.2.8); the HD build
    uses the same files"""
    if not (stage('the map') and py(log, 'build_map.py', R)): return False
    if os.path.isdir(f'{RH}/gfx') and os.path.isdir(f'{RH}/text'):
        for a, b in ((f'{R}/gfx/map.spr', f'{RH}/gfx/map.spr'), (f'{R}/gfx/markers.spr', f'{RH}/gfx/markers.spr'),
                     (f'{R}/text/map.txt', f'{RH}/text/map.txt')):
            if not (os.path.exists(b) and os.path.samefile(a, b)): cp(a, b)
    return True


def step_tkblend(log):
    """update: which tk2d sprites add light (romfs/text/tk_blend.txt, new in v1.2.8: the focus lines, the spells' and bosses'
    bursts, splashes); the HD build reads the same file"""
    if not (stage('sprites that add light') and py(log, 'tk_blend.py', f'{R}/text/tk_blend.txt')): return False
    s, t = f'{R}/text/tk_blend.txt', f'{RH}/text/tk_blend.txt'
    if os.path.isdir(f'{RH}/text') and not (os.path.exists(t) and os.path.samefile(s, t)): cp(s, t)
    return True


def step_porttext(log):
    """update: the port's own lines in every language again (romfs/text/<lang>/_port.txt: a new option's name); the HD
    build reads the same files"""
    if not (stage("the port's own text") and py(log, 'port_text.py', f'{R}/text')): return False
    if os.path.isdir(f'{RH}/text'):
        for d in os.listdir(f'{R}/text'):
            s, t = f'{R}/text/{d}/_port.txt', f'{RH}/text/{d}/_port.txt'
            if os.path.isfile(s) and os.path.isdir(f'{RH}/text/{d}') and not (os.path.exists(t) and os.path.samefile(s, t)): cp(s, t)
    return True


def step_videos(log):
    """update: the game's cinematics (romfs/video, their sound in romfs/music); the HD build links them"""
    return stage('cinematics') and py(log, 'build_video.py', R)


def step_hd_sprites(log):
    """the same for the HD build"""
    d = f'{W}/hd_sprites'; os.makedirs(d, exist_ok=True)
    if not (stage('HD sprites: the enemies') and py(log, 'build_sprites.py', d, 'enemies', env=child_env(HK_XD='2'))
            and py(log, 'spr_to_rgba4.py', f'{d}/enemies.spr') and py(log, 'zwrap.py', f'{d}/enemies.spr')): return False
    rm(f'{RH}/gfx/enemies.spr'); cp(f'{d}/enemies.spr', f'{RH}/gfx/enemies.spr')
    return True


def step_layers(log): return run_rooms('layers', log, layers_one)        # update: the rooms in --rooms
def step_tkframes(log): return run_rooms('tkframes', log, lambda r, l: tkframes_one(R, r, l))
def step_hd_tkframes(log):      # the HD build's .obj is a link to the standard one where links work, else a copy
    return run_rooms('hd_tkframes', log, lambda r, l: tkframes_one(RH, r, l))
def step_hd_layers(log): return run_rooms('hd_layers', log, hd_room)     # the same for the HD art
def step_hd_objects(log): return run_rooms('hd_objects', log, lambda r, l: py(l, 'pack_objs_hd.py', R, RH, r))


def step_hd_gamedata(log):
    d = f'{W}/hd_sprites'; os.makedirs(d, exist_ok=True)
    if not (stage('HD sprites') and py(log, 'build_sprites.py', d, 'knight', 'enemies', env=child_env(HK_XD='2'))
            and py(log, 'spr_to_rgba4.py', f'{d}/knight.spr', f'{d}/enemies.spr')
            and py(log, 'zwrap.py', f'{d}/knight.spr', f'{d}/enemies.spr')): return False
    for f in ('knight', 'enemies'):
        rm(f'{RH}/gfx/{f}.spr'); cp(f'{d}/{f}.spr', f'{RH}/gfx/{f}.spr')
    return stage('HD menus') and py(log, 'build_ui_hd.py', R, RH) and \
        py(log, 'zwrap.py', *[f'{RH}/gfx/{n}.spr' for n in ('hud', 'ui', 'dialog', 'font_text', 'font_menu', 'font_big',
                                                             'font_text_ru', 'font_menu_ru', 'font_big_ru')
                              if os.path.isfile(f'{RH}/gfx/{n}.spr')])


def step_hd_compile(log):
    return pack_data(log, RH, 'hk3ds_hd.romfs') and compile_code(log, True)


# ---------------------------------------------------------------------------------------------------------------
def fail(what, logp=None):
    say(); say(f'FAILED: {what}')
    if logp:
        say(f'  log: {logp}'); say('  its last lines:')
        try:
            with open(logp, encoding='utf-8', errors='replace') as f: lines = f.read().splitlines()[-15:]
            for l in lines: say('    ' + l)
        except OSError:
            pass
    say(); say('Fix that and run the same command again: it carries on from there.')
    sys.exit(1)


def main(argv):
    global ENV
    parse(argv)
    setup_paths()
    ENV = child_env()
    if not os.path.isfile(OPT['rooms']): usage_exit(f"no rooms list {OPT['rooms']}")
    if OPT['relink']:
        if not os.path.isdir(RH): usage_exit('no romfs_hd/ yet: build the HD version first (--hd)')
        say(f'linked {link_tree(R, RH)} new files of romfs/ into romfs_hd/'); return 0
    every = STEPS + (HDSTEPS if OPT['hd'] else [])
    for s in (OPT['frm'], OPT['only']):
        if s and s not in STEPS + HDSTEPS + (UPDSTEPS if s == OPT['only'] else []): usage_exit(f"no step '{s}' (python tools/build.py --list)")
    if OPT['frm']:
        on = False
        for s in every:
            on = on or s == OPT['frm']
            if on: forget(s)
    if OPT['only']:
        forget(OPT['only']); every = [OPT['only']]
    nrooms = len(rooms_list())
    say(f"HK3DS build: exports in {HKDATA}, rooms from {OPT['rooms']} ({nrooms}), {OPT['jobs']} at a time")
    threading.Thread(target=heartbeat, daemon=True).start()
    if OUT != TOP: say(f'  output in {OUT}')
    if not step_check(None): fail("requirements: install what's marked MISSING above")
    if OPT['check']:
        say('All requirements found.'); return 0
    for s in every:
        if s == 'check': continue
        if is_done(s):
            say(f'== {s} (done before)'); continue
        say(f'== {s}')
        logp = f'{W}/logs/{s}.log'
        t0 = time.time()
        jobs = OPT['jobs']
        for tries in range(2):                         # a failed step once more by itself, one room at a time (less
            open(logp, 'w').close()                     # memory), as a restart by hand would; the rooms it finished stay
            with open(logp, 'a', encoding='utf-8', newline='\n') as log:     # (appended to: the workers append too)
                try:
                    ok = globals()[f'step_{s}'](log)
                except Exception as e:                  # a bug in this script: into the log, and stop like a failed step
                    import traceback
                    traceback.print_exc(file=log); ok = False
                finally:
                    close_workers()
            if ok or tries: break
            shutil.copyfile(logp, f'{W}/logs/{s}.failed.log')
            say(f'  that failed (its log: work/logs/{s}.failed.log): trying the step once more, one room at a time')
            OPT['jobs'] = 1
        OPT['jobs'] = jobs
        if not ok: fail(f"step '{s}'", logp)
        done_mark(s)
        m = int(time.time() - t0) // 60
        if m: say(f'   ({m // 60} h {m % 60} min)' if m >= 60 else f'   ({m} min)')
    say(); say('Done.')
    if os.path.isfile(f'{OUT}/hk3ds_std.romfs'):
        say("On your SD card (README.md, 'Installing'):")
        say(f'  SD:/3ds/hk3ds/hk3ds_std.romfs     <- {OUT}/hk3ds_std.romfs  (the game data)')
        if OUT == TOP and os.path.isfile(f'{TOP}/hk3ds.3dsx'): say(f'  SD:/3ds/hk3ds/hk3ds.3dsx          <- {TOP}/hk3ds.3dsx       (for the Homebrew Launcher)')
        if OUT == TOP and os.path.isfile(f'{TOP}/hk3ds.cia'): say(f'  install with FBI                    {TOP}/hk3ds.cia')
    if OPT['hd'] and os.path.isfile(f'{OUT}/hk3ds_hd.romfs'):
        say(f'  SD:/3ds/hk3ds/hk3ds_hd.romfs      <- {OUT}/hk3ds_hd.romfs   (the HD game data)')
        if OUT == TOP and os.path.isfile(f'{TOP}/hk3ds_hd.cia'): say(f'  install with FBI                    {TOP}/hk3ds_hd.cia')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
