#!/usr/bin/env python3
"""HK3DS Setup: builds HK3DS from your own copy of Hollow Knight and puts it on your 3DS's SD card.

It finds the game (Steam or GOG, or asks), exports it with AssetRipper, converts it with tools/build.py, gets the
game's code (the .cia, the same for everyone) from this version's GitHub release, and copies everything to the SD
card. HK3DS-Setup.exe runs this on Windows, setup/HK3DS-Setup-Mac.command on macOS; it also runs on Linux:

  python3 tools/hk3ds_setup.py [options]

It needs Python 3.9 or newer and ffmpeg with the Vorbis encoder (on a Mac: brew install ffmpeg-full). The Python packages the build uses are
installed by itself, into its own folder (a venv), the first time.

Options:
  --game DIR       the Hollow Knight folder (default: found through Steam or GOG)
  --work DIR       where the export and the build go (about 25 GB; default: asked, then remembered)
  --std / --hd / --both   which versions to build (default: asked; HD is for the New 3DS family)
  --jobs N         rooms converted at once (default: from your CPU cores and memory)
  --sd DIR         the SD card (default: found by its "Nintendo 3DS" folder), or --no-sd to skip copying
  --yes            take every default without asking
  --rebuild        build everything again from the export (keeps the export)
  --reexport       export the game again too
  --prepare        only get the Python packages ready, then stop
Everything is remembered: run it again after a failure, a closed window or a restart, and it carries on.
"""
import os, sys, re, json, time, shutil, socket, zipfile, subprocess, threading, platform, urllib.request, urllib.parse
import traceback

REPO = 'silviognotti/HK3DS'
AR_VERSION = '2.0.0'
STEAM_APP = '367520'
GOG_ID = '1308320804'
TOOLS = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.dirname(TOOLS)
IS_WIN = os.name == 'nt'
IS_MAC = sys.platform == 'darwin'
PACKAGES = (('numpy', 'numpy'), ('PIL', 'Pillow'), ('yaml', 'PyYAML'), ('cryptography', 'cryptography'))
TITLE_IDS = {'std': '000400000F4C3D00', 'hd': '000400000F4C3E00'}
DATAFILE = {'std': 'hk3ds_std.romfs', 'hd': 'hk3ds_hd.romfs'}
CIA = {'std': 'hk3ds.cia', 'hd': 'hk3ds_hd.cia'}
NEED_GB = {'std': 20, 'hd': 25}
LOG = [None]
ARGS = {}


def home():
    """where the setup keeps its settings and its tools (AssetRipper, ffmpeg): HK3DS_HOME (set by HK3DS-Setup.exe and
    HK3DS-Setup-Mac.command), else %LOCALAPPDATA%/HK3DS, ~/Library/Application Support/HK3DS or ~/.local/share/hk3ds"""
    h = os.environ.get('HK3DS_HOME')
    if not h:
        if IS_WIN and os.environ.get('LOCALAPPDATA'): h = os.path.join(os.environ['LOCALAPPDATA'], 'HK3DS')
        elif IS_MAC: h = os.path.expanduser('~/Library/Application Support/HK3DS')
        else: h = os.path.expanduser('~/.local/share/hk3ds')
    os.makedirs(h, exist_ok=True)
    return h


# ---------------------------------------------------------------------------------------------------------------
# output: on screen and into <work>/setup.log
def out(*a, end='\n'):
    s = ' '.join(str(x) for x in a)
    print(s, end=end, flush=True)
    if LOG[0]:
        LOG[0].write(s.replace('\r', '') + ('\n' if end == '\n' else ''))
        LOG[0].flush()


def section(n, total, title):
    out(); out(f'[{n}/{total}] {title}'); out('-' * (len(title) + 6))


def ask(question, default=''):
    if ARGS.get('yes'):
        out(f'{question} {default}'); return default
    try:
        a = input(f'{question} ' + (f'[{default}] ' if default else '')).strip().strip('"').strip("'").strip()
    except EOFError:
        a = ''
    if LOG[0]: LOG[0].write(f'{question} -> {a or default}\n')
    return a or default


def yes(question, default=True):
    a = ask(question + (' [Y/n]' if default else ' [y/N]'), '').lower()
    return default if not a else a.startswith('y')


def die(msg):
    out(); out('STOPPED: ' + msg)
    out('Fix that and run HK3DS Setup again: it carries on from where it stopped.')
    sys.exit(1)


def gb(n): return f'{n / 1e9:.1f} GB'


def free_space(path):
    p = os.path.abspath(path)
    while not os.path.exists(p):
        q = os.path.dirname(p)
        if q == p: return 0             # a drive that isn't there (E:\ once the build moved to F:, issue #38)
        p = q
    try: return shutil.disk_usage(p).free
    except OSError: return 0


_CAFFEINE = []


def keep_awake(on=True):
    """no sleep while a build runs for hours (Windows; the screen can still turn off)"""
    if IS_WIN:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x00000001 if on else 0))
    elif IS_MAC and on and shutil.which('caffeinate') and not _CAFFEINE:
        _CAFFEINE.append(subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())]))


def ensure_packages(argv):
    """the Python packages the build uses (HK3DS-Setup.exe's own Python has them). Where they're missing, a venv in the
    setup's folder gets them, and the setup starts again inside it: nothing is installed into the system's Python."""
    import importlib.util
    if sys.version_info < (3, 9):
        die(f'HK3DS needs Python 3.9 or newer (this is {sys.version.split()[0]}): get it from python.org')
    missing = [pkg for mod, pkg in PACKAGES if importlib.util.find_spec(mod) is None]
    if not missing: return
    venv = os.path.join(home(), 'venv')
    if os.path.realpath(sys.prefix) != os.path.realpath(venv):
        vpy = os.path.join(venv, 'Scripts', 'python.exe') if IS_WIN else os.path.join(venv, 'bin', 'python3')
        if not os.path.isfile(vpy):
            print(f'Setting up the Python packages the build uses, once ({", ".join(missing)})...', flush=True)
            if subprocess.run([sys.executable, '-m', 'venv', venv]).returncode != 0 or not os.path.isfile(vpy):
                die('could not make a Python environment for the packages (on Debian or Ubuntu: sudo apt install python3-venv)')
        sys.exit(subprocess.run([vpy, os.path.abspath(__file__), *argv]).returncode)
    r = subprocess.run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', '-q', *missing])
    if r.returncode != 0: die('could not install the Python packages ' + ', '.join(missing) + ' (see above)')


def version():
    with open(os.path.join(TOP, 'source', 'version.h'), encoding='utf-8') as f:
        return re.search(r'HK3DS_VERSION\s+"([^"]+)"', f.read()).group(1)


def vtuple(v): return tuple(int(x) for x in re.findall(r'\d+', v))


# ---------------------------------------------------------------------------------------------------------------
# downloads
def archive_ok(path, name=None):
    """is this a whole .zip / .tar.xz (by name: path's own, or the name it will have)? A download cut short, or a web
    page an antivirus or a proxy put in its place, isn't (issue #20)"""
    try:
        if (name or path).endswith('.tar.xz'):
            import tarfile
            with tarfile.open(path, 'r:xz') as tf: return bool(tf.getmembers())
        with zipfile.ZipFile(path) as zf: return zf.testzip() is None
    except Exception:
        return False


USE_CURL = False     # Python couldn't check certificates (python.org's Python on a Mac): downloads go through curl


def cert_error(e):
    """a download that failed because Python has no certificates to check the site's with: python.org's Python for
    macOS brings none until its "Install Certificates" step has been run (CERTIFICATE_VERIFY_FAILED, unable to get
    local issuer certificate; reported on Reddit)"""
    import ssl
    return isinstance(getattr(e, 'reason', e), ssl.SSLCertVerificationError) or 'CERTIFICATE_VERIFY_FAILED' in str(e)


def fetch(url, tmp, what):
    """url -> tmp, with a percentage on screen; (size the server gave or 0, bytes written). Through curl once Python
    couldn't check certificates (macOS's curl uses the system's own)"""
    if USE_CURL:
        print(f'  {what}:')
        subprocess.run(['curl', '-fL', '--retry', '2', '--progress-bar', '-A', 'HK3DS-Setup', '-o', tmp, url], check=True)
        return 0, os.path.getsize(tmp)
    req = urllib.request.Request(url, headers={'User-Agent': 'HK3DS-Setup'})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, 'wb') as f:
        total = int(r.headers.get('Content-Length') or 0); done = 0; last = -1
        while True:
            b = r.read(1 << 20)
            if not b: break
            f.write(b); done += len(b)
            pc = done * 100 // total if total else -1
            if pc != last:
                last = pc
                print(f'\r  {what}: ' + (f'{pc}% of {total / 1e6:.0f} MB' if total else f'{done / 1e6:.0f} MB'),
                      end='', flush=True)
    print()
    return total, done


def download(url, dest, what, tries=3):
    """url -> dest, tried up to three times. Python doesn't notice a connection that closes early (it just ends the
    file), so the size is checked against the server's, and a .zip / .tar.xz is opened and checked whole."""
    global USE_CURL
    tmp = dest + '.part'
    err = ''
    attempt = 0
    while attempt < tries:
        attempt += 1
        if attempt > 1:
            out(f'  {what}: {err}; trying again ({attempt} of {tries})')
            time.sleep(5 * (attempt - 1))
        try:
            total, done = fetch(url, tmp, what)
        except Exception as e:
            print()
            if os.path.exists(tmp): os.remove(tmp)
            err = f'could not download {url}: {e}'
            if not USE_CURL and cert_error(e) and not IS_WIN and shutil.which('curl'):
                out("  Python can't check the site's certificate (python.org's Python on a Mac needs its \"Install "
                    "Certificates\" step): downloading with curl instead")
                USE_CURL = True; attempt -= 1          # (not counted as a try)
                continue
            if getattr(e, 'code', 0) == 404: break          # not there: trying again won't help
            continue
        if total and done != total:
            err = f'the download stopped early ({done / 1e6:.1f} of {total / 1e6:.1f} MB)'
        elif dest.endswith(('.zip', '.tar.xz')) and not archive_ok(tmp, dest):
            with open(tmp, 'rb') as f: head = f.read(512).lstrip().lower()
            err = ('what came back was a web page, not the file (a firewall, an antivirus or a proxy may be blocking '
                   'github.com downloads)' if head.startswith((b'<', b'<!doctype')) else 'the download was damaged')
        else:
            os.replace(tmp, dest)
            out(f'  {what}: downloaded')
            return
        os.remove(tmp)
    raise RuntimeError(err)


def has_vorbis(ff):
    """does this ffmpeg have the Vorbis encoder the music needs (libvorbis)? Homebrew's plain ffmpeg doesn't, since
    2026 (brew install ffmpeg-full has it)"""
    try:
        r = subprocess.run([ff, '-hide_banner', '-encoders'], capture_output=True, text=True, timeout=60)
        return 'libvorbis' in r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return False


def ffmpeg_dir():
    """a folder holding an ffmpeg with the Vorbis encoder: the one on PATH, Homebrew's ffmpeg-full, else (Windows) a
    copy downloaded once into the setup's folder"""
    cands = [shutil.which('ffmpeg')] + [f'{b}/opt/ffmpeg-full/bin/ffmpeg' for b in ('/opt/homebrew', '/usr/local')]
    for ff in cands:
        if ff and os.path.isfile(ff) and has_vorbis(ff): return os.path.dirname(ff)
    if not IS_WIN:
        if IS_MAC:
            die('HK3DS needs ffmpeg with the Vorbis encoder (for the music): brew install ffmpeg-full (with Homebrew, '
                'from brew.sh), then run this again. (Homebrew\'s plain "ffmpeg" no longer has it.)')
        die('HK3DS needs ffmpeg with the Vorbis encoder (for the music): sudo apt install ffmpeg, then run this again.')
    d = os.path.join(home(), 'bin', 'ffmpeg')
    exe = os.path.join(d, 'ffmpeg.exe')
    if os.path.isfile(exe): return d
    os.makedirs(d, exist_ok=True)
    z = os.path.join(d, 'ffmpeg.zip')
    for url in ('https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip',
                'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'):
        try:
            download(url, z, 'ffmpeg (sound and music conversion)'); break
        except RuntimeError as e:
            out('  ' + str(e))
    else:
        die('could not download ffmpeg. Put ffmpeg.exe in ' + d + ' yourself (from ffmpeg.org) and run this again.')
    with zipfile.ZipFile(z) as zf:
        m = next((n for n in zf.namelist() if n.lower().endswith('/bin/ffmpeg.exe')), None)
        if not m: die('the ffmpeg download has no ffmpeg.exe in it')
        with zf.open(m) as s, open(exe + '.part', 'wb') as t: shutil.copyfileobj(s, t)
    os.replace(exe + '.part', exe)          # (a window closed halfway leaves no half an ffmpeg.exe)
    os.remove(z)
    return d


def assetripper():
    """AssetRipper's program, downloaded once from its GitHub release"""
    d = os.path.join(home(), 'bin', f'AssetRipper-{AR_VERSION}')
    arm = platform.machine().lower() in ('arm64', 'aarch64')
    # 2.0.0's builds: .zip for Windows, .tar.xz for macOS and Linux (an Apple Silicon Mac falls back to the Intel build)
    system = 'win' if IS_WIN else 'mac' if IS_MAC else 'linux'
    archs = (['arm64', 'x64'] if IS_WIN or IS_MAC else ['arm64']) if arm else ['x64']
    names = [f'AssetRipper_{system}_{a}{e}' for a in archs for e in ('.tar.xz', '.zip')]
    if IS_WIN: names = [n for n in names if n.endswith('.zip')]
    def find():
        if not os.path.isdir(d): return None
        cands = []
        for top, _, files in os.walk(d):
            for f in files:
                fl = f.lower()
                if fl.startswith('assetripper') and (fl.endswith('.exe') if IS_WIN else fl in ('assetripper.gui.free', 'assetripper')):
                    cands.append(os.path.join(top, f))
        cands.sort(key=lambda p: ('gui.free' not in p.lower(), len(p)))
        return cands[0] if cands else None
    exe = find()
    if exe: return exe
    os.makedirs(d, exist_ok=True)
    for name in names:
        z = os.path.join(d, name)
        try:
            download(f'https://github.com/AssetRipper/AssetRipper/releases/download/{AR_VERSION}/{name}', z,
                     f'AssetRipper {AR_VERSION} (exports the game)')
            break
        except RuntimeError as e:
            out('  ' + str(e))
    else:
        die(f'could not download AssetRipper {AR_VERSION} for this system ({", ".join(names)})')
    if z.endswith('.tar.xz'):
        import tarfile
        with tarfile.open(z, 'r:xz') as tf:           # (keeps the programs' file modes)
            try: tf.extractall(d, filter='data')
            except TypeError: tf.extractall(d)
    elif not IS_WIN and shutil.which('unzip'):
        subprocess.run(['unzip', '-q', '-o', z, '-d', d], check=True)
    else:
        with zipfile.ZipFile(z) as zf: zf.extractall(d)
    os.remove(z)
    exe = find()
    if not exe: die(f'the AssetRipper download has no program in it ({d})')
    if not IS_WIN:
        os.chmod(exe, 0o755)
    if IS_MAC:          # a program downloaded by a script carries no quarantine flag, but clear it anyway
        subprocess.run(['xattr', '-dr', 'com.apple.quarantine', d], stderr=subprocess.DEVNULL)
    return exe


# ---------------------------------------------------------------------------------------------------------------
# finding the game
def clean_path(p):
    """a path typed or dragged into the window: quotes around it (Windows, iTerm), and the backslashes macOS's Terminal
    puts before spaces and other characters when a file is dragged in ("/Applications/Hollow\\ Knight.app")"""
    p = (p or '').strip()
    if len(p) > 1 and p[0] == p[-1] and p[0] in '"\'': p = p[1:-1]
    if not IS_WIN: p = re.sub(r'\\(.)', r'\1', p)
    return os.path.abspath(os.path.expanduser(p)) if p else ''


def data_folder(game):
    """the game's Unity data folder, from the install folder, the data folder itself, the exe, or on a Mac the app
    (Hollow Knight.app: Contents/Resources/Data) or the folder it's in. GOG's Mac game is "Hollow Knight.app", Steam's
    hollow_knight.app in a Hollow Knight folder"""
    game = clean_path(game)
    if not game: return None
    if os.path.isfile(game): game = os.path.dirname(game)
    cands = [game, os.path.join(game, 'hollow_knight_Data'), os.path.join(game, 'Hollow Knight_Data'),
             os.path.join(game, 'Contents', 'Resources', 'Data')]
    try:
        cands += [os.path.join(game, a, 'Contents', 'Resources', 'Data') for a in sorted(os.listdir(game))
                  if a.lower().endswith('.app') and 'hollow' in a.lower()]
    except OSError:
        pass
    for c in cands:
        if os.path.isfile(os.path.join(c, 'globalgamemanagers')) or os.path.isfile(os.path.join(c, 'data.unity3d')):
            return c
    return None


def steam_libraries():
    roots = []
    if IS_WIN:
        import winreg
        for hive, key, val in ((winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 'SteamPath'),
                               (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath'),
                               (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Valve\Steam', 'InstallPath')):
            try:
                with winreg.OpenKey(hive, key) as k: roots.append(winreg.QueryValueEx(k, val)[0])
            except OSError:
                pass
        roots += [r'C:\Program Files (x86)\Steam', r'C:\Program Files\Steam']
    else:
        roots += [os.path.expanduser(p) for p in ('~/.steam/steam', '~/.local/share/Steam',
                                                  '~/.var/app/com.valvesoftware.Steam/.local/share/Steam',
                                                  '~/Library/Application Support/Steam')]
    libs = []
    for r in roots:
        if not os.path.isdir(r): continue
        libs.append(r)
        vdf = os.path.join(r, 'steamapps', 'libraryfolders.vdf')
        try:
            with open(vdf, encoding='utf-8', errors='replace') as f:
                libs += [p.replace('\\\\', '\\') for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
        except OSError:
            pass
    seen, res = set(), []
    for l in libs:
        k = os.path.normcase(os.path.abspath(l))
        if k not in seen and os.path.isdir(l): seen.add(k); res.append(l)
    return res


def find_game():
    found = []
    for lib in steam_libraries():
        sa = os.path.join(lib, 'steamapps')
        dirs = []
        try:
            with open(os.path.join(sa, f'appmanifest_{STEAM_APP}.acf'), encoding='utf-8', errors='replace') as f:
                m = re.search(r'"installdir"\s+"([^"]+)"', f.read())
                if m: dirs.append(os.path.join(sa, 'common', m.group(1)))
        except OSError:
            pass
        dirs.append(os.path.join(sa, 'common', 'Hollow Knight'))
        for d in dirs:
            if data_folder(d): found.append(('Steam', d))
    if IS_WIN:
        import winreg
        for key in (rf'SOFTWARE\WOW6432Node\GOG.com\Games\{GOG_ID}', rf'SOFTWARE\GOG.com\Games\{GOG_ID}'):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                    d = winreg.QueryValueEx(k, 'path')[0]
                    if data_folder(d): found.append(('GOG', d))
            except OSError:
                pass
        for d in (r'C:\GOG Games\Hollow Knight', r'C:\Program Files (x86)\GOG Galaxy\Games\Hollow Knight'):
            if data_folder(d): found.append(('GOG', d))
    if IS_MAC:          # GOG (Galaxy or its installer) puts the app in Applications
        for top in ('/Applications', os.path.expanduser('~/Applications'), '/Applications/Games'):
            try: apps = sorted(os.listdir(top))
            except OSError: continue
            for a in apps:      # the app, or a folder holding it (GOG: /Applications/Hollow Knight/Hollow Knight.app)
                if 'hollow' in a.lower() and data_folder(os.path.join(top, a)):
                    found.append(('Applications', os.path.join(top, a)))
    seen, res = set(), []
    for src, d in found:
        k = os.path.normcase(os.path.abspath(d))
        if k not in seen: seen.add(k); res.append((src, d))
    return res


def choose_game(cfg):
    if ARGS.get('game'):
        if not data_folder(ARGS['game']): die(f"no Hollow Knight in {ARGS['game']} (there's no hollow_knight_Data in it)")
        return clean_path(ARGS['game'])
    if cfg.get('game') and data_folder(cfg['game']):
        out(f"Hollow Knight: {cfg['game']}"); return cfg['game']
    found = find_game()
    if len(found) == 1:
        out(f'Found Hollow Knight ({found[0][0]}): {found[0][1]}'); return found[0][1]
    if found:
        for i, (src, d) in enumerate(found, 1): out(f'  {i}. {d} ({src})')
        a = ask('Which one?', '1')
        if a.isdigit() and 1 <= int(a) <= len(found): return found[int(a) - 1][1]
    out("Couldn't find Hollow Knight by itself (Steam and GOG installs are found automatically).")
    while True:
        if IS_MAC: a = ask('Drag Hollow Knight (the app, or the folder it\'s in) into this window and press Enter:')
        else: a = ask('Drag the Hollow Knight folder into this window (or type its path) and press Enter:')
        if not a and ARGS.get('yes'): die('no Hollow Knight folder (--game)')
        if data_folder(a): return clean_path(a)
        if IS_MAC: out("  That isn't Hollow Knight: drag the Hollow Knight app itself (in Applications for GOG; for Steam,"
                       " Steam > Hollow Knight > Manage > Browse local files).")
        else: out("  That isn't the Hollow Knight folder: it should hold hollow_knight.exe and hollow_knight_Data.")


# ---------------------------------------------------------------------------------------------------------------
def fixed_drives():
    if not IS_WIN: return []
    import ctypes, string
    mask = ctypes.windll.kernel32.GetLogicalDrives(); res = []
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i) and ctypes.windll.kernel32.GetDriveTypeW(f'{letter}:\\') == 3:     # DRIVE_FIXED
            try: res.append((letter + ':\\', shutil.disk_usage(f'{letter}:\\').free))
            except OSError: pass
    return res


def work_usable(w):
    """the folder exists, or can be made: its drive is there (issue #38: setup.json kept E:/HK3DS after the build moved
    to F:, and making the folder on a drive that's gone crashed the setup)"""
    if os.path.isdir(w): return True
    try:
        os.makedirs(w, exist_ok=True); return True
    except OSError:
        return False


def choose_work(cfg, need):
    if ARGS.get('work'):
        w = os.path.abspath(ARGS['work'])
        if not work_usable(w): die(f"can't use {w} for the build (is its drive connected?)")
        return w
    old = cfg.get('work')
    if old and os.path.isdir(old): return old
    if IS_WIN:
        drives = sorted(fixed_drives(), key=lambda d: -d[1])
        default = os.path.join(drives[0][0] if drives else 'C:\\', 'HK3DS')
    else:
        default = os.path.expanduser('~/HK3DS')
    if old and os.path.isdir(os.path.splitdrive(os.path.abspath(old))[0] + os.sep if IS_WIN else os.path.dirname(old)):
        default = old           # its drive is there: offer the same folder (deleted, or the setup stopped before making it)
    if old:
        out(f"The build folder from last time ({old}) isn't there any more (moved, or its drive isn't connected).")
        out('Choose where it is now, or a new folder (the build starts over in a new one).')
    out(f'The export and the build need a folder with about {need} GB free. A short path is best (like C:\\HK3DS).')
    while True:
        w = os.path.abspath(ask('Folder for the build:', default))
        if not work_usable(w):
            out(f"  Can't make {w} (is that drive connected?)"); continue
        if ' ' in w and IS_WIN and not yes(f'  {w} has spaces in it. Use it anyway?', False): continue
        f = free_space(w)
        if f < need * 1e9 and not yes(f'  Only {gb(f)} free there (about {need} GB needed). Use it anyway?', False): continue
        return w


def auto_jobs():
    n = os.cpu_count() or 2
    ram = 0
    try:
        if IS_WIN:
            import ctypes
            class MS(ctypes.Structure):
                _fields_ = [('len', ctypes.c_ulong), ('load', ctypes.c_ulong), ('total', ctypes.c_ulonglong),
                            ('avail', ctypes.c_ulonglong), ('tp', ctypes.c_ulonglong), ('ap', ctypes.c_ulonglong),
                            ('tv', ctypes.c_ulonglong), ('av', ctypes.c_ulonglong), ('ext', ctypes.c_ulonglong)]
            m = MS(); m.len = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)); ram = m.total
        else:
            ram = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES')
    except Exception:
        pass
    by_ram = int((ram / 1e9 - 3) // 2) if ram else 2      # 1-2 GB a room, and some left for Windows
    return max(1, min(n - 1 if n > 2 else n, by_ram, 8)), n, ram


# ---------------------------------------------------------------------------------------------------------------
def post(port, path, value):
    """one AssetRipper command (it answers when the work is done)"""
    data = urllib.parse.urlencode({'Path': value}).encode()
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    opener = urllib.request.build_opener(NoRedirect)
    try:
        opener.open(urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=data), timeout=6 * 3600)
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303): raise


def ticking(what, fn):
    """fn() with a clock on screen"""
    t0 = time.time(); stop = threading.Event()
    def tick():
        while not stop.wait(1):
            m, s = divmod(int(time.time() - t0), 60)
            print(f'\r  {what}... {m}:{s:02d}', end='', flush=True)
    th = threading.Thread(target=tick, daemon=True); th.start()
    try:
        fn()
    finally:
        stop.set(); th.join()
        m, s = divmod(int(time.time() - t0), 60)
        print(f'\r  {what}... {m}:{s:02d}', flush=True)
        if LOG[0]: LOG[0].write(f'  {what}: {m}:{s:02d}\n')


def export_game(game, work):
    data = data_folder(game)
    hk = os.path.join(work, 'hkdata')
    ex = os.path.join(work, 'export')
    if os.path.isdir(ex): shutil.rmtree(ex)            # an export that stopped halfway
    proj, cont = os.path.join(ex, 'project'), os.path.join(ex, 'content')
    os.makedirs(ex)
    exe = assetripper()
    s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
    arlog = open(os.path.join(ex, 'assetripper_console.txt'), 'w', encoding='utf-8', errors='replace')
    flags = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
    proc = subprocess.Popen([exe, '--port', str(port), '--headless', '--log-path', os.path.join(ex, 'assetripper.log')],
                            cwd=os.path.dirname(exe), stdout=arlog, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=flags)
    try:
        for _ in range(180):
            if proc.poll() is not None: die(f'AssetRipper stopped on its own: see {ex}/assetripper_console.txt')
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{port}/', timeout=5).close(); break
            except Exception:
                time.sleep(1)
        else:
            die(f'AssetRipper did not start: see {ex}/assetripper_console.txt')
        ticking('Loading the game', lambda: post(port, '/LoadFolder', data))
        ticking('Exporting the Unity project (the scenes, objects and scripts)', lambda: post(port, '/Export/UnityProject', proj))
        ticking('Exporting the textures', lambda: post(port, '/Export/PrimaryContent', cont))
    finally:
        proc.terminate()
        try: proc.wait(30)
        except subprocess.TimeoutExpired: proc.kill()
        arlog.close()
    assets = os.path.join(proj, 'ExportedProject', 'Assets')
    tex = os.path.join(cont, 'Texture2D')
    if not os.path.isdir(os.path.join(assets, 'Scenes')):
        die(f'the export has no scenes ({assets}). AssetRipper\'s log: {ex}/assetripper.log')
    if not os.path.isdir(tex):          # (wherever this AssetRipper put it)
        tex = next((t for t, _, fs in os.walk(cont) if os.path.basename(t) == 'Texture2D' and any(f.endswith('.png') for f in fs)), tex)
    natlas = len([f for f in os.listdir(tex) if f.startswith('atlas') and f.endswith('.png')]) if os.path.isdir(tex) else 0
    if natlas < 50:
        if LOG[0]:                      # what the export does hold, for the report
            for t, ds, fs in os.walk(cont):
                if t.count(os.sep) - cont.count(os.sep) < 2: LOG[0].write(f'  {t}: {len(ds)} folders, {len(fs)} files\n')
        die(f"the texture export ({tex}) has {natlas} atlases: the export went wrong. Please report it with setup.log")
    out(f'  {natlas} texture atlases exported')
    out('  arranging the export')
    new = hk + '.new'
    if os.path.isdir(new): shutil.rmtree(new)
    os.makedirs(os.path.join(new, 'hs'))
    shutil.move(assets, os.path.join(new, 'ex'))
    shutil.copytree(os.path.join(new, 'ex', 'Scripts', 'Assembly-CSharp'), os.path.join(new, 'Assembly-CSharp'))
    shutil.move(tex, os.path.join(new, 'hs', 'Texture2D'))
    shutil.rmtree(ex)
    if os.path.isdir(hk): shutil.rmtree(hk)
    os.replace(new, hk)
    with open(os.path.join(hk, 'hk3ds_export.json'), 'w', encoding='utf-8') as f:
        json.dump({'game': game, 'assetripper': AR_VERSION, 'date': time.strftime('%Y-%m-%d %H:%M')}, f)


# ---------------------------------------------------------------------------------------------------------------
def run_build(work, args, ffdir):
    """tools/build.py, its progress on screen (and in setup.log)"""
    env = dict(os.environ)
    env['PATH'] = ffdir + os.pathsep + env.get('PATH', '')
    env['PYTHONUNBUFFERED'] = '1'
    cmd = [sys.executable, os.path.join(TOOLS, 'build.py'), '--out', work, '--hkdata', os.path.join(work, 'hkdata'),
           '--no-compile', *args]
    if LOG[0]: LOG[0].write('$ ' + ' '.join(cmd) + '\n')
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, cwd=TOP)
    line = b''
    while True:
        b = p.stdout.read1(4096) if hasattr(p.stdout, 'read1') else p.stdout.read(1)
        if not b: break
        sys.stdout.write(b.decode('utf-8', 'replace')); sys.stdout.flush()
        if LOG[0]:
            line += b
            *full, line = re.split(rb'[\r\n]', line)
            for l in full:
                if l.strip(): LOG[0].write(l.decode('utf-8', 'replace') + '\n')
            LOG[0].flush()
    return p.wait() == 0


def update_steps(old, new):
    """tools/data/update_steps.txt: the steps to run again to bring a build made by version old up to new"""
    std, hd, full = [], [], False
    UPDATE_ROOMS.clear()
    with open(os.path.join(TOOLS, 'data', 'update_steps.txt'), encoding='utf-8') as f:
        for l in f:
            l = l.split('#')[0].split()
            if not l: continue
            v = vtuple(l[0])
            if not (vtuple(old) < v <= vtuple(new)): continue
            parts = ' '.join(l[1:]).split('|')
            if parts[0].strip() == 'all': full = True
            std += [s for s in parts[0].split() if s not in ('-', 'all')]
            if len(parts) > 1: hd += [s for s in parts[1].split() if s != '-']
            # the room-limited steps redo only the rooms in their list: layers / hd_layers tools/data/relayer/<version>.txt,
            # tkframes / hd_tkframes tools/data/tkframes/<version>.txt, reobjects / hd_reobjects tools/data/reobjects/...
            for st, lst in ROOM_STEPS.items():
                rl = os.path.join(TOOLS, 'data', lst, f'{l[0]}.txt')
                if os.path.isfile(rl) and st in l:
                    with open(rl, encoding='utf-8') as g:
                        UPDATE_ROOMS.setdefault(lst, set()).update(r.strip() for r in g if r.strip())
    order = 'index lookups objects reobjects rooms install layers pack tkframes particles tables gamedata sprites videos markers journal map tkblend porttext text compile relink hd_copy hd_rooms hd_reobjects hd_layers hd_objects hd_tkframes hd_gamedata hd_sprites hd_text hd_compile'.split()
    return full, sorted(set(std), key=order.index), sorted(set(hd), key=order.index)
UPDATE_ROOMS = {}         # per room list (relayer, tkframes): the rooms the update's room-limited steps redo
ROOM_STEPS = {'layers': 'relayer', 'hd_layers': 'relayer', 'tkframes': 'tkframes', 'hd_tkframes': 'tkframes',
              'reobjects': 'reobjects', 'hd_reobjects': 'reobjects'}


def update_rooms_file(work, step='layers'):
    """the rooms the update's step redoes, as a rooms list for build.py --rooms (in the build's order)"""
    lst = ROOM_STEPS.get(step, 'relayer'); want = UPDATE_ROOMS.get(lst, set())
    with open(os.path.join(TOOLS, 'data', 'all_rooms.txt'), encoding='utf-8') as f:
        every = [r.strip() for r in f if r.strip()]
    rooms = sorted(want - set(every)) + [r for r in every if r in want]      # _Knight (the Knight's own objects) first
    p = os.path.join(work, 'work', f'update_rooms_{lst}.txt')
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f: f.write('\n'.join(rooms) + '\n')
    return p


def build(cfg, work, variants, jobs, ffdir):
    ver = version()
    hd = 'hd' in variants
    common = ['--jobs', str(jobs)] + (['--hd'] if hd else [])
    built = cfg.get('built')
    if built and built != ver and not ARGS.get('rebuild'):
        full, std, hds = update_steps(built, ver)
        if full:
            out(f'Version {ver} changes the conversion itself: everything is built again (the export is kept).')
            ARGS['rebuild'] = True
        elif not std and not hds:
            out(f'Your game data from v{built} is still right for v{ver}: only the new code (.cia) is needed.')
        else:
            out(f'Updating your v{built} build to v{ver}: ' + ' '.join(std + (hds if hd else [])))
            if std: std.append('compile')
            if hd and (std or hds): hds = ['relink'] + [s for s in hds if s != 'relink'] + ['hd_compile']
            for s in std + (hds if hd else []):
                if s == 'relink':
                    ok = run_build(work, ['--relink-hd'], ffdir)
                elif s in ROOM_STEPS:
                    ok = run_build(work, ['--only', s, '--jobs', str(jobs), '--rooms', update_rooms_file(work, s)] + (['--hd'] if s.startswith('hd_') else []), ffdir)
                else:
                    ok = run_build(work, ['--only', s, '--jobs', str(jobs)] + (['--hd'] if s.startswith('hd_') else []), ffdir)
                if not ok: die(f'the update step {s} failed (its log: {work}/work/logs/{s}.log)')
    if ARGS.get('rebuild'):
        if not run_build(work, ['--from', 'index'] + common, ffdir): die('the build failed (see above)')
    elif not run_build(work, common, ffdir):
        die(f'the build failed: the lines above say which step and its log (in {work}/work/logs)')
    cfg['built'] = ver


def get_cias(work, variants):
    ver = version()
    o = os.path.join(work, 'out', f'v{ver}')
    os.makedirs(o, exist_ok=True)
    for v in variants:
        dest = os.path.join(o, CIA[v])
        if os.path.isfile(dest): continue
        try:
            download(f'https://github.com/{REPO}/releases/download/v{ver}/{CIA[v]}', dest, f'{CIA[v]} (the game\'s code, v{ver})')
        except RuntimeError as e:
            out('  ' + str(e))
            die(f"v{ver}'s {CIA[v]} isn't on GitHub (github.com/{REPO}/releases). Try again later, or build it with devkitPro.")
    return o


# ---------------------------------------------------------------------------------------------------------------
def sd_cards():
    if IS_WIN:
        import ctypes, string
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        roots = [f'{c}:\\' for i, c in enumerate(string.ascii_uppercase) if mask & (1 << i) and c not in 'AB']
    else:
        roots = []
        for base in ('/Volumes', '/media', f'/media/{os.environ.get("USER", "")}', f'/run/media/{os.environ.get("USER", "")}', '/mnt'):
            try: roots += [os.path.join(base, d) for d in os.listdir(base)]
            except OSError: pass
    res = []
    for r in roots:
        try:
            if os.path.isdir(os.path.join(r, 'Nintendo 3DS')): res.append(r)
        except OSError:
            pass
    return res


def choose_sd():
    if ARGS.get('no_sd'): return None
    if ARGS.get('sd'):
        return ARGS['sd'] if os.path.isdir(ARGS['sd']) else die(f"no SD card at {ARGS['sd']}")
    while True:
        cards = sd_cards()
        if len(cards) == 1:
            out(f'Found the 3DS SD card: {cards[0]}'); return cards[0]
        if cards:
            for i, c in enumerate(cards, 1): out(f'  {i}. {c}')
            a = ask('Which one is the 3DS SD card?', '1')
            if a.isdigit() and 1 <= int(a) <= len(cards): return cards[int(a) - 1]
            continue
        if ARGS.get('yes'):
            out('No 3DS SD card found (a drive with a "Nintendo 3DS" folder): skipped.'); return None
        a = ask('Put the 3DS SD card in this PC (it has a "Nintendo 3DS" folder) and press Enter, or type S to skip, or the '
                'card\'s drive (like E:):', '')
        if a.lower() == 's': return None
        if a:
            r = a if not (IS_WIN and len(a) <= 2) else a[0] + ':\\'
            if os.path.isdir(r): return r
            out(f'  {r} not found')


def copy_progress(src, dst, what):
    tmp = dst + '.part'
    total = os.path.getsize(src); done = 0; last = -1
    with open(src, 'rb') as s, open(tmp, 'wb') as d:
        while True:
            b = s.read(8 << 20)
            if not b: break
            d.write(b); done += len(b)
            pc = done * 100 // max(total, 1)
            if pc != last:
                last = pc; print(f'\r  {what}: {pc}%', end='', flush=True)
        d.flush(); os.fsync(d.fileno())
    os.replace(tmp, dst)
    print(); out(f'  {what}: copied')


def to_sd(sd, work, cias, variants):
    need = sum(os.path.getsize(os.path.join(work, DATAFILE[v])) + os.path.getsize(os.path.join(cias, CIA[v])) for v in variants)
    have = shutil.disk_usage(sd).free
    for v in variants:
        old = os.path.join(sd, '3ds', 'hk3ds', DATAFILE[v])
        if os.path.isfile(old): have += os.path.getsize(old)
    if have < need: die(f'the SD card has {gb(have)} free; HK3DS needs {gb(need)}. Make room and run this again.')
    os.makedirs(os.path.join(sd, '3ds', 'hk3ds'), exist_ok=True)
    os.makedirs(os.path.join(sd, 'cias'), exist_ok=True)
    for v in variants:
        copy_progress(os.path.join(work, DATAFILE[v]), os.path.join(sd, '3ds', 'hk3ds', DATAFILE[v]), f'{DATAFILE[v]} (game data)')
        copy_progress(os.path.join(cias, CIA[v]), os.path.join(sd, 'cias', CIA[v]), CIA[v])
    if not os.path.isfile(os.path.join(sd, '3ds', 'dspfirm.cdc')):
        out('Note: the card has no 3ds/dspfirm.cdc, so the game will have no sound or music. Run DSP1 once on the 3DS')
        out('(from the Homebrew Launcher) to make it.')
    # leftovers that would run instead of the new install: an old code patch for Luma, an old data patch
    stale = []
    for v in variants:
        for p in (os.path.join(sd, 'luma', 'titles', TITLE_IDS[v]), os.path.join(sd, '3ds', 'hk3ds', 'patch', v)):
            if os.path.isdir(p): stale.append(p)
    if stale:
        out('Old HK3DS update files are on the card. Luma would load the old code instead of the new install:')
        for p in stale: out('  ' + p)
        if yes('Set them aside (renamed to .old, not deleted)?', True):
            for p in stale:
                t = p + '.old'
                if os.path.exists(t): shutil.rmtree(t)
                os.replace(p, t); out(f'  {p} -> {t}')


# ---------------------------------------------------------------------------------------------------------------
def parse(argv):
    i = 0
    while i < len(argv):
        a = argv[i]
        def val():
            nonlocal i
            i += 1
            if i >= len(argv): die(f'{a} needs a value')
            return argv[i]
        if a == '--game': ARGS['game'] = val()
        elif a == '--work': ARGS['work'] = val()
        elif a in ('--std', '--hd', '--both'): ARGS['variants'] = {'--std': ['std'], '--hd': ['hd'], '--both': ['std', 'hd']}[a]
        elif a == '--jobs': ARGS['jobs'] = int(val())
        elif a == '--sd': ARGS['sd'] = val()
        elif a == '--no-sd': ARGS['no_sd'] = True
        elif a == '--yes': ARGS['yes'] = True
        elif a == '--prepare': ARGS['prepare'] = True
        elif a == '--rebuild': ARGS['rebuild'] = True
        elif a == '--reexport': ARGS['reexport'] = True; ARGS['rebuild'] = True
        elif a in ('-h', '--help'): print(__doc__); sys.exit(0)
        else: die(f'unknown option {a} (--help lists them)')
        i += 1


def main(argv):
    parse(argv)
    ensure_packages(argv)
    if ARGS.get('prepare'):
        print(f'HK3DS Setup v{version()}: Python {sys.version.split()[0]} and its packages are ready ({sys.executable})')
        return 0
    if IS_WIN:      # no "There is no disk in the drive" boxes while looking through card readers
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.SetErrorMode(0x0001 | 0x8000)
        # No Quick Edit in the window: with it, a click in the window starts a selection, and Windows holds every
        # program writing to the window until a key is pressed, so an hours-long build looks frozen. (Text can still be
        # selected from the window's menu: Edit > Mark.)
        try:
            h, mode = k32.GetStdHandle(-10), ctypes.c_uint32()
            if k32.GetConsoleMode(h, ctypes.byref(mode)):
                k32.SetConsoleMode(h, (mode.value & ~0x0040) | 0x0080)
        except Exception:
            pass
    ver = version()
    print(f'HK3DS Setup, v{ver}')
    print('Builds HK3DS from your own copy of Hollow Knight and puts it on your 3DS SD card.')
    print('The first time takes a few hours (most of it is converting the 480 rooms); it carries on where it stopped')
    print('if the window is closed. Nothing of the game leaves this PC.')
    cfgp = os.path.join(home(), 'setup.json')
    try:
        with open(cfgp, encoding='utf-8') as f: cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {}
    def save():
        with open(cfgp, 'w', encoding='utf-8') as f: json.dump(cfg, f, indent=1)

    section(1, 5, 'Hollow Knight and the build folder')
    cfg['game'] = choose_game(cfg)
    if ARGS.get('variants'):
        variants = ARGS['variants']
    elif cfg.get('variants'):
        variants = cfg['variants']
    else:
        out('Which versions?  1. Standard (every 3DS and 2DS)   2. HD (New 3DS / New 2DS XL only)   3. Both')
        variants = {'1': ['std'], '2': ['hd'], '3': ['std', 'hd']}.get(ask('Choose 1, 2 or 3:', '3'), ['std', 'hd'])
    cfg['variants'] = variants
    if 'hd' in variants and 'std' not in variants: variants = ['std', 'hd']   # HD is built on top of the standard data
    need = NEED_GB['hd' if 'hd' in variants else 'std']
    work = choose_work(cfg, need)
    os.makedirs(work, exist_ok=True)
    cfg['work'] = work; save()
    LOG[0] = open(os.path.join(work, 'setup.log'), 'a', encoding='utf-8')
    LOG[0].write(f'\n==== HK3DS Setup v{ver}, {time.strftime("%Y-%m-%d %H:%M")}, Python {sys.version.split()[0]}, '
                 f'{sys.platform}\n    game {cfg["game"]}\n    work {work}\n')
    jobs, ncpu, ram = auto_jobs()
    jobs = ARGS.get('jobs') or jobs
    out(f'Build folder: {work}  ({gb(free_space(work))} free)')
    out(f'Versions: {" and ".join({"std": "Standard", "hd": "HD"}[v] for v in cfg["variants"])}.  '
        f'Rooms at once: {jobs} ({ncpu} CPU threads, {gb(ram) if ram else "? GB"} memory)')

    section(2, 5, 'Tools')
    ffdir = ffmpeg_dir()
    out(f'  ffmpeg: {ffdir}')

    keep_awake(True)
    section(3, 5, 'Exporting the game with AssetRipper')
    hk = os.path.join(work, 'hkdata')
    parts = ('ex/Scenes', 'ex/GameObject', 'ex/MonoBehaviour', 'ex/Texture2D', 'ex/Sprite', 'ex/AudioClip', 'ex/Font',
             'ex/Resources/languages', 'hs/Texture2D', 'Assembly-CSharp')
    lost = [d for d in parts if not os.path.isdir(os.path.join(hk, d))]
    if os.path.isfile(os.path.join(hk, 'hk3ds_export.json')) and lost and not ARGS.get('reexport'):
        out(f'  the export is incomplete (no {lost[0]}): exporting again')
        ARGS['reexport'] = True
    if os.path.isfile(os.path.join(hk, 'hk3ds_export.json')) and not ARGS.get('reexport'):
        out('  done before (--reexport does it again)')
    else:
        if free_space(work) < need * 1e9:
            out(f'  Warning: {gb(free_space(work))} free in {work}; the export and the build need about {need} GB.')
        out('  AssetRipper reads the game and writes it out as files: about 10 to 30 minutes.')
        export_game(cfg['game'], work)
        cfg.pop('built', None); ARGS['rebuild'] = True; save()

    section(4, 5, 'Building HK3DS (the long part: a few hours the first time)')
    build(cfg, work, variants, jobs, ffdir)
    save()
    cias = get_cias(work, cfg['variants'])
    keep_awake(False)

    section(5, 5, 'The SD card')
    sd = choose_sd()
    if sd:
        to_sd(sd, work, cias, [v for v in cfg['variants']])
    out()
    out('Done!')
    if not sd:
        out('Copy these to the 3DS SD card yourself:')
        for v in cfg['variants']:
            out(f'  {os.path.join(work, DATAFILE[v])}  ->  SD:/3ds/hk3ds/{DATAFILE[v]}')
            out(f'  {os.path.join(cias, CIA[v])}  ->  SD:/cias/{CIA[v]}')
    out('On the 3DS: open FBI -> SD -> cias, choose ' + ' and '.join(CIA[v] for v in cfg['variants']) +
        ', then "Install and delete CIA". HK3DS is then on the HOME Menu.')
    if 'hd' in cfg['variants']: out('(The HD version runs only on the New 3DS, New 3DS XL and New 2DS XL.)')
    out(f'Your files stay in {work}: run HK3DS Setup again for a new version, and it only redoes what changed.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        out(); out('Stopped. Run HK3DS Setup again to carry on.'); sys.exit(1)
    except SystemExit:
        raise
    except Exception as e:
        tb = traceback.format_exc()
        if LOG[0]: LOG[0].write(tb)
        print(tb)
        out(f'Something went wrong: {e}')
        out(f'Please report it at github.com/{REPO}/issues with the file setup.log from the build folder.')
        sys.exit(1)
