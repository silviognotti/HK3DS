#pragma once
#include <stdbool.h>
enum { LANG_EN, LANG_ES, LANG_FR, LANG_DE, LANG_IT, LANG_PT, LANG_RU, LANG_COUNT };   // (settings.txt keeps the number)
extern int g_lang;
const char *lang_get(const char *key, const char *sheet);          // NULL if missing
const char *lang_get_or_key(const char *key, const char *sheet);   // the key itself if missing (like Language.Get)
const char *lang_get_en(const char *key, const char *sheet);       // the English text whatever the language
const char *lang_port(const char *en);     // the chosen language's version of a line the port draws itself
#define TR(s) lang_port(s)
void lang_path(const char *name, char *out, int n);                // romfs path of a text file in the chosen language
void lang_set(int lang);                   // switch language: the old text is freed at the next lang_gc()
void lang_gc(void);                        // free the switched-away language (call where no old text is on show)
const char *lang_name(int lang);           // "English", "Español"... (in the language's own encoding)
bool lang_cyrillic(int lang);              // Russian: Windows-1251 text and the Cyrillic fonts
extern bool g_hints;                       // the button hints at the bottom of the screens (Options: Button Hints)
extern bool g_lowFx;                       // Options: Fewer Effects (fewer particles, no far background objects)
void settings_load(void);                  // sdmc:/3ds/hk3ds/settings.txt: language, volumes, button hints
void settings_save(void);
