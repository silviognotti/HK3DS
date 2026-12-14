#!/usr/bin/env python3
"""The game's cinematics (issue #33) for the 3DS: each video of <hkdata>/ex/VideoClip at 400 px across, 24 frames a
second, as JPEG frames in one file (romfs/video/<Name>.hkv), and its sound as Ogg Vorbis (romfs/music/video_<Name>.ogg,
played as music). Which room or scene plays which video goes in romfs/video/videos.txt.

.hkv:  "HKV1", u16 width, u16 height, f32 fps, u32 frames, then u32 offsets[frames + 1] (from the start of the file),
       then the frames (baseline JPEG, 4:2:0).

The game names its videos through CinematicVideoReference assets (ex/MonoBehaviour/<Name>.asset): the clip, and for
some a separate sound (AudioClip) instead of the clip's own. A scene's CinematicPlayer, or the opening's and the endings'
sequences, point at those assets; videos.txt has "<scene> <Name> [<Name>...]" for each scene that does.
   python build_video.py <romfs> [Name ...]       (needs ffmpeg with libvorbis, like build_music.py)"""
import sys, os, re, glob, struct, subprocess, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hkcommon import EX, metamap

W, H, FPS, QUALITY = 400, 240, 24, 4         # ffmpeg's mjpeg qscale: 2 best .. 31 worst
AUDIO_RATE = 32000

def ffmpeg():
    return os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'

def ref_assets():
    """{video name: (clip path, separate sound path or None)} from the CinematicVideoReference assets"""
    clips = metamap('VideoClip'); sounds = metamap('AudioClip'); out = {}
    for p in sorted(glob.glob(f'{EX}/MonoBehaviour/*.asset')):
        try: txt = open(p, encoding='utf-8', errors='replace').read(4000)
        except OSError: continue
        m = re.search(r'embeddedVideoClip: \{fileID: \d+, guid: ([0-9a-f]+)', txt)
        if not m: continue
        clip = clips.get(m.group(1))
        if not clip or not os.path.isfile(clip): continue
        a = re.search(r'\n  audio: \{fileID: \d+, guid: ([0-9a-f]+)', txt)
        snd = sounds.get(a.group(1)) if a else None
        out[os.path.basename(p)[:-6]] = (clip, snd if snd and os.path.isfile(snd) else None)
    return out

def scene_videos(names):
    """[(scene, [video names in the order the scene references them])]: scenes whose objects point at the assets"""
    guid = {}
    for n in names:
        m = f'{EX}/MonoBehaviour/{n}.asset.meta'
        try: g = re.search(r'guid: ([0-9a-f]+)', open(m).read(2000))
        except OSError: g = None
        if g: guid[g.group(1)] = n
    if not guid: return []
    pat = re.compile(r'guid: (' + '|'.join(guid) + r')')
    out = []
    for p in sorted(glob.glob(f'{EX}/Scenes/**/*.unity', recursive=True)):
        try: txt = open(p, encoding='utf-8', errors='replace').read()
        except OSError: continue
        found = []
        for m in pat.finditer(txt):
            n = guid[m.group(1)]
            if n not in found: found.append(n)
        if found: out.append((os.path.basename(p)[:-6], found))
    return out

def has_audio(path):
    r = subprocess.run([ffmpeg(), '-hide_banner', '-i', path], capture_output=True, text=True)
    return re.search(r'Stream #\S+: Audio', r.stderr) is not None

def convert(name, clip, snd, romfs, tmp):
    fr = os.path.join(tmp, name); os.makedirs(fr, exist_ok=True)
    # inside the 400 x 240 screen in proportion (even sizes), 24 frames a second, baseline 4:2:0 JPEG (the Watcher's
    # telescope is nearly square: 266 x 240)
    vf = f'fps={FPS},scale={W}:{H}:force_original_aspect_ratio=decrease:flags=area,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuvj420p'
    subprocess.run([ffmpeg(), '-v', 'error', '-y', '-i', clip, '-vf', vf,
                    '-q:v', str(QUALITY), os.path.join(fr, '%05d.jpg')], check=True)
    files = sorted(glob.glob(os.path.join(fr, '*.jpg')))
    if not files: raise RuntimeError(f'{name}: no frames')
    from PIL import Image
    w, h = Image.open(files[0]).size
    out = os.path.join(romfs, 'video', name + '.hkv')
    data = [open(f, 'rb').read() for f in files]
    off = 16 + 4 * (len(data) + 1); offs = []
    for d in data: offs.append(off); off += len(d)
    offs.append(off)
    with open(out + '.tmp', 'wb') as f:
        f.write(b'HKV1' + struct.pack('<HHfI', w, h, float(FPS), len(data)))
        f.write(struct.pack(f'<{len(offs)}I', *offs))
        for d in data: f.write(d)
    os.replace(out + '.tmp', out)
    shutil.rmtree(fr, ignore_errors=True)
    # the sound: the asset's own AudioClip if it has one, else the clip's track
    src = snd or (clip if has_audio(clip) else None)
    ogg = os.path.join(romfs, 'music', f'video_{name}.ogg')
    if src:
        subprocess.run([ffmpeg(), '-v', 'error', '-y', '-i', src, '-vn', '-ac', '2', '-ar', str(AUDIO_RATE), '-c:a', 'libvorbis',
                        '-q:a', '3', ogg + '.tmp.ogg'], check=True)
        os.replace(ogg + '.tmp.ogg', ogg)
    elif os.path.exists(ogg): os.remove(ogg)
    return len(data), w, h, os.path.getsize(out), bool(src)

if __name__ == '__main__':
    romfs = sys.argv[1]; only = set(sys.argv[2:])
    os.makedirs(os.path.join(romfs, 'video'), exist_ok=True); os.makedirs(os.path.join(romfs, 'music'), exist_ok=True)
    refs = ref_assets()
    if not refs: print('no videos in this export (ex/VideoClip, ex/MonoBehaviour/*.asset)'); sys.exit(0)
    tmp = tempfile.mkdtemp(prefix='hkv')
    try:
        tot = done = 0
        for name, (clip, snd) in sorted(refs.items()):
            if only and name not in only: continue
            n, w, h, size, au = convert(name, clip, snd, romfs, tmp)
            tot += size; done += 1
            print(f'{name}: {n} frames {w}x{h}, {size // 1024} KB{", sound" if au else ""}', flush=True)
        with open(os.path.join(romfs, 'video', 'videos.txt'), 'w', encoding='utf-8') as f:
            for scene, names in scene_videos(sorted(refs)): f.write(scene + ' ' + ' '.join(names) + '\n')
        print(f'{done} videos, {tot // (1024 * 1024)} MB')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
