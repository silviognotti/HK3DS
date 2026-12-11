#pragma once
#include <3ds.h>
#include <stdbool.h>

void prologue_start(void);
bool prologue_update(float dt, u32 down);      // true when it's over
void prologue_draw_top(void);
