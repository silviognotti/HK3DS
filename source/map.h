#pragma once
#include <stdbool.h>
void map_init(void);
void map_refresh_tex(void);      // the map's page again at full size, if it was halved and there's room now
void map_enter_scene(const char *scene);
void map_check_scenes(void);           // GameManager.CheckAllAchievements: scenes the save counts as visited
void map_add_visited(const char *scene);     // GameManager.AddToScenesVisited: a part of a scene with its own drawing
bool map_visited(const char *scene);
bool map_update(void);                 // PlayerData.UpdateGameMap (bench / quill): true if anything new was mapped
void map_draw_area(float x, float y, float w, float h, float alpha);
const char *map_area_name(void);
bool map_world_view(void);             // the whole map (a tap on the bottom screen's map switches)
void map_touch(bool down, bool held, int x, int y);   // the bottom screen's touches (down: just touched; held: still touching)
bool map_marking(void);                // placing markers (Iselda's): the marker button on the bottom screen's map
bool map_has_markers(void);
const char *map_last_scene(void);      // the last room entered that has a place on the map (where the shade shows)
