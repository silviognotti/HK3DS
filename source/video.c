// The game's cinematics (video.h; tools/build_video.py makes the files)
#include "video.h"
#include "gfx.h"
#include "audio.h"
#include <citro2d.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef __HOST__
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_JPEG
#define STBI_NO_STDIO
#include "stb_image.h"
#else
#include <turbojpeg.h>
#endif

#define TEX_W 512
#define TEX_H 256

static struct {
    bool on;
    FILE *f;
    int w, h, n, shown;
    float fps, t;
    u32 *off;
    u8 *jpg; size_t jpgCap;
    u8 *rgb;
    C3D_Tex tex; bool texOk;
    Tex3DS_SubTexture sub;
    char music[32];             // the music that played before, resumed after
    void (*done)(void *); void *arg;
    bool skipped;
} V;

static int mort[64];

const char *video_for_scene(const char *scene) {
    static char line[160];
    FILE *f = fopen("romfs:/video/videos.txt", "rb");
    if (!f) return NULL;
    size_t sl = strlen(scene);
    while (fgets(line, sizeof line, f)) {
        if (!strncmp(line, scene, sl) && line[sl] == ' ') {
            fclose(f);
            char *e = line + strlen(line); while (e > line && (e[-1] == '\n' || e[-1] == '\r')) *--e = 0;
            return line + sl + 1;
        }
    }
    fclose(f);
    return NULL;
}

bool video_active(void) { return V.on; }

static void close_video(void) {
    if (V.f) fclose(V.f);
    V.f = NULL;
    free(V.off); V.off = NULL;
    free(V.jpg); V.jpg = NULL; V.jpgCap = 0;
    free(V.rgb); V.rgb = NULL;
    if (V.texOk) C3D_TexDelete(&V.tex);
    V.texOk = false;
}

// frame i: JPEG -> RGB -> the texture's 8x8 tiles (Morton order inside, top row first: tools/texpack.py), RGB565
static bool show_frame(int i) {
    u32 a = V.off[i], b = V.off[i + 1];
    if (b <= a || b - a > 4 << 20) return false;
    size_t n = b - a;
    if (n > V.jpgCap) { u8 *p = realloc(V.jpg, n); if (!p) return false; V.jpg = p; V.jpgCap = n; }
    if (fseek(V.f, (long)a, SEEK_SET) != 0 || fread(V.jpg, 1, n, V.f) != n) return false;
#ifdef __HOST__
    int w, h, c;
    u8 *px = stbi_load_from_memory(V.jpg, (int)n, &w, &h, &c, 3);
    if (!px) return false;
    if (w != V.w || h != V.h) { stbi_image_free(px); return false; }
    memcpy(V.rgb, px, (size_t)w * h * 3); stbi_image_free(px);
#else
    static tjhandle tj;
    if (!tj) tj = tjInitDecompress();
    if (!tj || tjDecompress2(tj, V.jpg, (unsigned long)n, V.rgb, V.w, V.w * 3, V.h, TJPF_RGB, TJFLAG_FASTDCT | TJFLAG_FASTUPSAMPLE) != 0) return false;
#endif
    u16 *d = V.tex.data;
    for (int y = 0; y < V.h; y++) {
        const u8 *s = V.rgb + (size_t)y * V.w * 3;
        int ty = (y >> 3) * (TEX_W >> 3), my = (y & 7);
        for (int x = 0; x < V.w; x++, s += 3)
            d[(ty + (x >> 3)) * 64 + mort[(my << 3) | (x & 7)]] = (u16)(((s[0] >> 3) << 11) | ((s[1] >> 2) << 5) | (s[2] >> 3));
    }
    GSPGPU_FlushDataCache(V.tex.data, V.tex.size);
    return true;
}

bool video_play(const char *name, void (*done)(void *), void *arg) {
    if (V.on || !name || !name[0]) return false;
    char path[96]; snprintf(path, sizeof path, "romfs:/video/%s.hkv", name);
    FILE *f = fopen(path, "rb");
    if (!f) { hk_log("video %s: not in this build", name); return false; }
    u8 hd[16];
    if (fread(hd, 1, 16, f) != 16 || memcmp(hd, "HKV1", 4)) { fclose(f); return false; }
    memset(&V, 0, sizeof V);
    V.f = f;
    V.w = hd[4] | hd[5] << 8; V.h = hd[6] | hd[7] << 8; memcpy(&V.fps, hd + 8, 4);
    V.n = (int)(hd[12] | hd[13] << 8 | hd[14] << 16 | (u32)hd[15] << 24);
    if (V.w <= 0 || V.w > TEX_W || V.h <= 0 || V.h > TEX_H || V.n <= 0 || V.n > 100000 || !(V.fps > 0)) { close_video(); return false; }
    V.off = malloc((V.n + 1) * 4); V.rgb = malloc((size_t)V.w * V.h * 3);
    if (!V.off || !V.rgb || fread(V.off, 4, V.n + 1, f) != (size_t)V.n + 1) { close_video(); return false; }
    V.texOk = C3D_TexInit(&V.tex, TEX_W, TEX_H, GPU_RGB565);
    if (!V.texOk) { extern bool sfx_free_memory(void); while (!V.texOk && sfx_free_memory()) V.texOk = C3D_TexInit(&V.tex, TEX_W, TEX_H, GPU_RGB565); }
    if (!V.texOk) { hk_log("video %s: no memory for its texture", name); close_video(); return false; }
    memset(V.tex.data, 0, V.tex.size);
    C3D_TexSetFilter(&V.tex, GPU_LINEAR, GPU_LINEAR); C3D_TexSetWrap(&V.tex, GPU_CLAMP_TO_EDGE, GPU_CLAMP_TO_EDGE);
    V.sub.width = V.w; V.sub.height = V.h; V.sub.left = 0; V.sub.right = V.w / (float)TEX_W;
    V.sub.top = 1.0f; V.sub.bottom = 1.0f - V.h / (float)TEX_H;
    for (int y = 0; y < 8; y++) for (int x = 0; x < 8; x++)
        mort[(y << 3) | x] = (x & 1) | ((y & 1) << 1) | ((x & 2) << 1) | ((y & 2) << 2) | ((x & 4) << 2) | ((y & 4) << 3);
    V.shown = -1; V.done = done; V.arg = arg; V.on = true;
    const char *m = audio_stream_name(0); snprintf(V.music, sizeof V.music, "%s", m ? m : "");
    char snd[40]; snprintf(snd, sizeof snd, "video_%s", name);
    audio_stop_stream(1, 0.3f);                 // the room's ambience
    audio_play_stream(0, snd, false, 0);        // the video's sound (none: its music stops)
    if (strcmp(audio_stream_name(0) ? audio_stream_name(0) : "", snd)) audio_stop_stream(0, 0.3f);
    if (show_frame(0)) V.shown = 0;
    hk_log("video %s: %d frames %dx%d at %.0f fps", name, V.n, V.w, V.h, V.fps);
    return true;
}

static void finish(void) {
    hk_log("video: %s at frame %d of %d", V.skipped ? "skipped" : "ended", V.shown, V.n);
    void (*done)(void *) = V.done; void *arg = V.arg;
    char music[32]; snprintf(music, sizeof music, "%s", V.music);
    bool skipped = V.skipped;
    close_video();
    V.on = false;
    audio_stop_stream(0, skipped ? 0.3f : 0.1f);
    if (music[0] && strncmp(music, "video_", 6)) audio_play_stream(0, music, true, 1.0f);
    if (done) done(arg);
}

void video_update(float dt, u32 down) {
    if (!V.on) return;
    V.t += dt;
    if (V.t > 0.5f && (down & (KEY_A | KEY_B | KEY_START))) { V.skipped = true; finish(); return; }
    int i = (int)(V.t * V.fps);
    if (i >= V.n) { finish(); return; }
    if (i != V.shown && show_frame(i)) V.shown = i;     // a slow frame: the next one shown is the one due then
}

void video_draw_top(void) {
    if (!V.on || V.shown < 0) return;
    C2D_Image img = { &V.tex, &V.sub };
    C2D_DrawImageAt(img, (TOP_W - V.w) / 2.0f, (TOP_H - V.h) / 2.0f, 0.5f, NULL, 1, 1);
}
