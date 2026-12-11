// The prologue a new game opens with (the game's Opening_Sequence scene): Monomon's "Elegy for Hallownest", one line
// at a time on black, over "short_piano_for_opening_text". The times are the scene's "Prologue Text" animation clip.
// In the game the intro cinematic (a video) follows; the port has no video player, so King's Pass comes next.
#include "prologue.h"
#include "game.h"
#include "audio.h"
#include "lang.h"
#include <stdio.h>
#include <string.h>
#include <stdlib.h>

// each line fades in from t0 to t1 (seconds) and stays; the music starts at 3.53 s and the clip ends at 30.77 s
static const struct { const char *key; float t0, t1; } LINES[] = {
    { "PROLOGUE_EXCERPT_01", 1.43f, 5.83f }, { "PROLOGUE_EXCERPT_02", 6.33f, 8.57f }, { "PROLOGUE_EXCERPT_03", 9.77f, 12.17f },
    { "PROLOGUE_EXCERPT_04", 13.5f, 15.97f }, { "PROLOGUE_EXCERPT_AUTHOR", 17.1f, 19.6f } };
#define NLINES 5
#define MUSIC_AT 3.53f
#define FADE_OUT_AT 28.63f      // the author line's last key: from here the scene fades to the cinematic
#define END_AT 30.77f
#define SKIP_FADE 0.8f

static float T, skipT;
static bool music;

void prologue_start(void) {
    T = 0; skipT = -1; music = false;
    audio_stop_stream(0, 0.5f);       // the title music
    audio_stop_stream(1, 0.5f);
#ifdef __HOST__
    if (getenv("HK_FSMTRACE")) fprintf(stderr, "[prologue] start\n");
#endif
}

// true once it's over (or skipped: any of A, B or START after the first second, as the game's skip prompt waits)
bool prologue_update(float dt, u32 down) {
    T += dt;
    if (!music && T >= MUSIC_AT && skipT < 0) { music = true; audio_play_stream(0, "short_piano_for_opening_text", false, 0); }
    if (skipT < 0 && T > 1.0f && (down & (KEY_A | KEY_B | KEY_START))) { skipT = 0; if (music) audio_stop_stream(0, SKIP_FADE); }
    if (skipT >= 0) { skipT += dt; return skipT >= SKIP_FADE; }
    return T >= END_AT;
}

void prologue_draw_top(void) {
    float all = 1;      // the whole scene's fade: out at the end, or when skipped
    if (T > FADE_OUT_AT) all = 1 - (T - FADE_OUT_AT) / (END_AT - FADE_OUT_AT);
    if (skipT >= 0) { float s = 1 - skipT / SKIP_FADE; if (s < all) all = s; }
    if (all <= 0) return;
    const Font *f = &A.fontText;
    float lh = f->lineh * 1.15f, y = TOP_H / 2 - lh * 3.2f;
    for (int i = 0; i < NLINES; i++) {
        float a = (T - LINES[i].t0) / (LINES[i].t1 - LINES[i].t0);
        if (a > 1) a = 1;
        const char *txt = lang_get(LINES[i].key, "General");
        if (i == NLINES - 1) y += lh * 0.8f;          // the author a little apart, under the verse
        if (a > 0 && txt) {
            float sc = font_fit(f, txt, TOP_W - 24, i == NLINES - 1 ? 0.9f : 1.0f);
            font_draw_centered(f, txt, TOP_W / 2, y, sc, C2D_Color32f(0.93f, 0.93f, 0.95f, a * all));
        }
        y += lh;
    }
}
