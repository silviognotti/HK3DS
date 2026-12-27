#!/usr/bin/env python3
"""The text the 3DS port draws itself (control hints, its own menu lines, messages) and the area names on the save
profiles, in every language: romfs/text/<lang>/_port.txt, one 'English<TAB>translation' line each, in the language's
encoding like its sheets (tools/text_sheets.py: Latin-1, Windows-1251 for Russian).
The game's own menus come from its sheets (already translated); these are the lines it doesn't have. Where the game
has the same line (map and journal notices, the False Knight's achievement), its own translation is used.
Area names are taken from the game's Map Zones sheet (English value -> translated value), plus the port's few others.
    python3 port_text.py <romfs/text>"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from text_sheets import charset, plain

# English, then es, fr, de, it, pt, ru
PORT = [
    # title menu, profiles, options
    ("Clear save %d?", "¿Borrar la partida %d?", "Supprimer la sauvegarde %d ?", "Spielstand %d löschen?",
     "Cancellare il salvataggio %d?", "Deletar jogo salvo %d?", "Удалить сохранение %d?"),
    ("B: back", "B: atrás", "B : retour", "B: zurück", "B: indietro", "B: voltar", "B: назад"),
    ("Fan demake for personal use", "Demake de fans para uso personal", "Demake de fan pour usage personnel",
     "Fan-Demake für den privaten Gebrauch", "Demake amatoriale per uso personale", "Demake de fã para uso pessoal",
     "Фанатский демейк для личного пользования"),
    ("A: play    X: clear save    B: back", "A: jugar    X: borrar partida    B: atrás",
     "A : jouer    X : supprimer    B : retour", "A: spielen    X: löschen    B: zurück",
     "A: gioca    X: cancella    B: indietro", "A: jogar    X: deletar    B: voltar", "A: играть    X: удалить    B: назад"),
    ("D-Pad: select    A: confirm    B: back", "Cruceta: elegir    A: aceptar    B: atrás",
     "Croix : choisir    A : confirmer    B : retour", "Steuerkreuz: wählen    A: bestätigen    B: zurück",
     "Croce: scegli    A: conferma    B: indietro", "Direcional: escolher    A: confirmar    B: voltar",
     "Крестовина: выбор    A: подтвердить    B: назад"),
    ("Left/Right: change    B: back", "Izq./Der.: cambiar    B: atrás", "Gauche/Droite : changer    B : retour",
     "Links/Rechts: ändern    B: zurück", "Sinistra/Destra: cambia    B: indietro", "Esq./Dir.: mudar    B: voltar",
     "Влево/вправо: изменить    B: назад"),
    ("Button Hints", "Ayuda de botones", "Aide des boutons", "Tastenhinweise", "Suggerimenti tasti", "Dicas de botões",
     "Подсказки кнопок"),
    ("Fewer Effects", "Menos efectos", "Moins d'effets", "Weniger Effekte", "Meno effetti", "Menos efeitos", "Меньше эффектов"),
    # in game
    ("Up: Enter", "Arriba: entrar", "Haut : entrer", "Hinauf: eintreten", "Su: entra", "Cima: entrar", "Вверх: войти"),
    ("B Jump  Y Nail  A Focus/Cast  R Dash  X Dream Nail",
     "B Saltar  Y Aguijón  A Concentrar/Hechizo  R Embestida  X Onírico",
     "B Sauter  Y Aiguillon  A Canaliser/Sort  R Ruée  X Aiguillon des Rêves",
     "B Springen  Y Nagel  A Fokus/Zaubern  R Sprint  X Traumnagel",
     "B Salto  Y Aculeo  A Concentra/Incantesimo  R Scatto  X Aculeo dei Sogni",
     "B Pulo  Y Ferrão  A Foco/Magia  R Esquiva  X Ferrão dos Sonhos",
     "B Прыжок  Y Гвоздь  A Фокус/Заклинание  R Рывок  X Гвоздь грез"),
    ("ZR Quick Cast  ZL Super Dash  SELECT Charms  START Pause",
     "ZR Hechizo rápido  ZL Superembestida  SELECT Amuletos  START Pausa",
     "ZR Sort rapide  ZL Ruée Puissante  SELECT Charmes  START Pause",
     "ZR Schnellzauber  ZL Supersprint  SELECT Talismane  START Pause",
     "ZR Incantesimo Rapido  ZL Super Scatto  SELECT Amuleti  START Pausa",
     "ZR Magia Rápida  ZL Super Investida  SELECT Amuletos  START Pausa",
     "ZR Быстрая магия  ZL Сверхрывок  SELECT Амулеты  START Пауза"),
    ("L Super Dash  SELECT Charms  START Pause", "L Superembestida  SELECT Amuletos  START Pausa",
     "L Ruée Puissante  SELECT Charmes  START Pause", "L Supersprint  SELECT Talismane  START Pause",
     "L Super Scatto  SELECT Amuleti  START Pausa", "L Super Investida  SELECT Amuletos  START Pausa",
     "L Сверхрывок  SELECT Амулеты  START Пауза"),
    ("L / R: Charms", "L / R: Amuletos", "L / R : Charmes", "L / R: Talismane", "L / R: Amuleti", "L / R: Amuletos",
     "L / R: Амулеты"),
    ("A: Unequip", "A: Quitar", "A : Retirer", "A: Ablegen", "A: Rimuovi", "A: Desequipar", "A: Снять"),
    ("A: Equip", "A: Equipar", "A : Équiper", "A: Ausrüsten", "A: Equipaggia", "A: Equipar", "A: Надеть"),
    ("L/R Charms   B/SELECT Close", "L/R Amuletos   B/SELECT Cerrar", "L/R Charmes   B/SELECT Fermer",
     "L/R Talismane   B/SELECT Schließen", "L/R Amuleti   B/SELECT Chiudi", "L/R Amuletos   B/SELECT Fechar",
     "L/R Амулеты   B/SELECT Закрыть"),
    ("A Equip   L/R Items   B/SELECT Close", "A Equipar   L/R Objetos   B/SELECT Cerrar",
     "A Équiper   L/R Objets   B/SELECT Fermer", "A Ausrüsten   L/R Gegenstände   B/SELECT Schließen",
     "A Equipaggia   L/R Oggetti   B/SELECT Chiudi", "A Equipar   L/R Itens   B/SELECT Fechar",
     "A Надеть   L/R Вещи   B/SELECT Закрыть"),
    ("L/R Inventory   B/SELECT Close", "L/R Inventario   B/SELECT Cerrar", "L/R Inventaire   B/SELECT Fermer",
     "L/R Inventar   B/SELECT Schließen", "L/R Inventario   B/SELECT Chiudi", "L/R Inventário   B/SELECT Fechar",
     "L/R Вещи   B/SELECT Закрыть"),
    ("A Buy   B Leave", "A Comprar   B Salir", "A Acheter   B Partir", "A Kaufen   B Gehen", "A Compra   B Esci",
     "A Comprar   B Sair", "A Купить   B Уйти"),
    ("No map of this area", "No hay mapa de esta zona", "Pas de carte de cette zone", "Keine Karte für dieses Gebiet",
     "Nessuna mappa di quest'area", "Não há mapa desta área", "Нет карты этой области"),
    ("Achievement unlocked", "Logro desbloqueado", "Succès déverrouillé", "Erfolg freigeschaltet", "Obiettivo sbloccato",
     "Conquista desbloqueada", "Достижение получено"),
    ("Charms can only be changed while resting at a bench.", "Los amuletos solo se pueden cambiar al descansar en un banco.",
     "Les charmes ne se changent qu'en se reposant sur un banc.",
     "Talismane lassen sich nur beim Ausruhen auf einer Bank wechseln.",
     "Gli amuleti si cambiano solo riposando su una panchina.",
     "Os amuletos só podem ser trocados ao descansar em um banco.",
     "Амулеты можно менять только на скамейке."),
    ("Mothwing Cloak - press R to dash", "Capa de ala de polilla: pulsa R para embestir",
     "Cape d'ailes de papillon : R pour la ruée", "Mottenflügel-Umhang: R zum Sprinten",
     "Mantello Ali di Falena: premi R per scattare", "Manto de Asa da Mariposa: aperte R para esquivar",
     "Накидка мотылька: нажмите R для рывка"),
    ("False Knight defeated", "Falso Caballero derrotado", "Faux Chevalier vaincu", "Falscher Ritter besiegt",
     "Falso Cavaliere sconfitto", "Falso Cavaleiro derrotado", "Ложный рыцарь повержен"),
    ("Geo recovered", "Geo recuperado", "Geo récupérés", "Geo zurückerhalten", "Geo recuperati", "Geo recuperado",
     "Гео возвращены"),
    ("Game saved", "Partida guardada", "Partie sauvegardée", "Spiel gespeichert", "Partita salvata", "Jogo salvo",
     "Игра сохранена"),
    ("A  Begin the pantheon      B  Leave", "A  Comenzar el panteón      B  Salir",
     "A  Commencer le panthéon      B  Partir", "A  Pantheon beginnen      B  Gehen",
     "A  Inizia il pantheon      B  Esci", "A  Começar o panteão      B  Sair", "A  Начать пантеон      B  Уйти"),
    ("A  Attuned challenge      B  Leave", "A  Desafío sintonizado      B  Salir",
     "A  Défi syntonisé      B  Partir", "A  Resonante Herausforderung      B  Gehen",
     "A  Sfida sintonizzata      B  Esci", "A  Desafio sintonizado      B  Sair",
     "A  Сонастроенное испытание      B  Уйти"),
]
LANGS = ('es', 'fr', 'de', 'it', 'pt', 'ru')
# lines the game has itself: (English, sheet, key); Spanish keeps the port's own wording from before
FROM_SHEETS = [("Journal entry complete", "Journal", "NOTIFICATION_FULL", "Diario actualizado"),
               ("Hunter's Journal updated", "Journal", "NOTIFICATION_HALF", "Nueva entrada en el diario"),
               ("Map updated", "UI", "MAP_UPDATED", "Mapa actualizado"),
               ("Falsehood", "Achievements", "FK_DEFEAT_TITLE", "Falsedad"),
               ("Defeat the False Knight", "Achievements", "FK_DEFEAT_TEXT", "Derrota al Falso Caballero")]
# the port's own area names (save profiles) that aren't a Map Zones value as written
ZONES = [("Hallownest", ("Hallownest",) * 6),
         ("Fog Canyon", ("Cañón de niebla", None, None, None, None, None))]     # None: the game's UI sheet's name
ZONE_KEYS = {"Fog Canyon": ("UI", "MAP_NAME_FOG_CANYON")}

def sheet(path, enc):
    d = {}
    if not os.path.exists(path): return d
    for ln in open(path, 'rb').read().decode(enc).split('\n'):
        if '\t' in ln:
            k, v = ln.split('\t', 1)
            d[k] = v.replace('\\n', ' ').replace('\\f', ' ').strip()
    return d

def encode(t, keep, enc):
    return ''.join(c if (32 <= ord(c) < 127 or c in keep) else plain(c) for c in t).encode(enc)

def main(text):
    en = sheet(f'{text}/Map Zones.txt', 'latin-1')
    total = 0
    for li, lang in enumerate(LANGS):
        if not os.path.isdir(f'{text}/{lang}'): continue
        keep, enc = charset(lang.upper())
        tr = lambda name: sheet(f'{text}/{lang}/{name}.txt', enc)
        rows = [(r[0], r[1 + li]) for r in PORT]
        for e, name, key, es in FROM_SHEETS:
            v = es if lang == 'es' else tr(name).get(key) or sheet(f'{text}/{name}.txt', 'latin-1').get(key) or e
            rows.append((e, v))
        seen = {a for a, b in rows}
        loc = tr('Map Zones')
        for k, v in en.items():
            if k in loc and v not in seen and v and loc[k]: rows.append((v, loc[k])); seen.add(v)
        for a, names in ZONES:
            if a in seen: continue
            b = names[li]
            if b is None: b = tr(ZONE_KEYS[a][0]).get(ZONE_KEYS[a][1]) or a
            rows.append((a, b)); seen.add(a)
        out = b'\n'.join(a.encode('latin-1') + b'\t' + encode(b, keep, enc) for a, b in rows) + b'\n'
        open(f'{text}/{lang}/_port.txt', 'wb').write(out)
        total += len(rows)
    print(total, 'lines')

if __name__ == '__main__':
    main(sys.argv[1])
