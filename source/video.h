#pragma once
#include <3ds.h>
#include <stdbool.h>

// The game's cinematics (issue #33): romfs/video/<Name>.hkv (tools/build_video.py), JPEG frames at 24 a second with
// their sound as music (romfs/music/video_<Name>.ogg). While one plays it has the top screen and the buttons; the
// game waits (main.c). A, B or START skips it.

// plays the video; done(arg) runs when it ends or is skipped. False (and done isn't called) when this build has no
// such video: the caller goes on as before
bool video_play(const char *name, void (*done)(void *), void *arg);
// the videos a scene plays (romfs/video/videos.txt), space-separated, or NULL
const char *video_for_scene(const char *scene);
bool video_active(void);
void video_update(float dt, u32 down);
void video_draw_top(void);
