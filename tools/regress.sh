#!/bin/bash
# Regression tests on the PC build (host/hk3ds_host): every one must pass before a release.
#   tools/regress.sh [build dir with <Room>.json transitions]       (prints PASS / FAIL per test)
H=$(cd "$(dirname "$0")/.." && pwd); B=${1:?usage: regress.sh BASELINE_DIR (a folder of earlier results to compare with)}; W=$(mktemp -d)
fails=0
run() {   # run <name> <HK_START> <script> [extra env...]: leaves the log in $W/<name>/log
  local n=$1 st=$2 sc=$3; shift 3
  rm -rf "$W/$n"; mkdir -p "$W/$n"; ln -s "${HK_ROMFS:-$H/romfs}" "$W/$n/romfs"
  (cd "$W/$n" && env HK_FAST=1 HK_FSMTRACE=1 HK_START="$st" HK_SCRIPT="150:;1:A;40:;1:A;30:;$sc" HK_OUT=shots "$@" timeout 600 "${HK_HOST:-$H/host/hk3ds_host}" > log 2>&1)
}
check() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fails=$((fails+1)); fi; }

# exits: every gate whose destination is installed has its target
n=$(CHECK_ONLY=1 python3 "$H/tools/fill_gate_targets.py" "$H/romfs/rooms" "$B" | awk '/^filled/ {print $2}')
check "all room exits linked ($n missing)" '[ "$n" = 0 ]'
# and none leads to a room that doesn't exist (the Nailsmith's door names "Room_nailmsith": tools/data/door_targets.txt)
nb=$(CHECK_ONLY=1 python3 "$H/tools/fill_gate_targets.py" "$H/romfs/rooms" "$B" | grep -c "^no such room")
check "no exit leads to a missing room ($nb)" '[ "$nb" = 0 ]'

# pack_objs.py writes a fresh <Room>.obj: a room with object particle art (<Room>_pto.spr) whose .obj has no particle
# systems was packed again without tools/obj_particles.py (Fungoons' gas went invisible that way)
np=$(python3 - "${HK_ROMFS:-$H/romfs}/rooms" <<'EOF'
import sys, os, glob, zlib
d = sys.argv[1]; bad = []
for p in glob.glob(f'{d}/*_pto.spr'):
    o = p[:-len('_pto.spr')] + '.obj'
    if not os.path.exists(o): continue
    b = open(o, 'rb').read(); b = zlib.decompress(b[8:]) if b[:4] == b'HKZ1' else b
    if b'"k":"ps"' not in b and b'"k": "ps"' not in b: bad.append(os.path.basename(o)[:-4])
print(len(bad), ' '.join(sorted(bad)[:5]))
EOF
)
check "rooms with object particle art keep their particle systems (${np})" '[ "${np%% *}" = 0 ]'

# the same for the per-frame collider tables (tools/tk_colliders.py: enemies' attack boxes follow their animation):
# running it again over a copy of the rooms must change nothing (25 re-packed rooms had lost them before v1.0.25)
mkdir -p "$W/tk"; cp "${HK_ROMFS:-$H/romfs}"/rooms/*.obj "$W/tk/"
python3 "$H/tools/tk_colliders.py" "$W"/tk/*.obj > /dev/null 2>&1
nt=0; tkl=""; for f in "$W"/tk/*.obj; do cmp -s "$f" "${HK_ROMFS:-$H/romfs}/rooms/$(basename "$f")" || { nt=$((nt+1)); tkl="$tkl $(basename "$f" .obj)"; }; done
check "rooms keep their per-frame collider tables ($nt:$(echo $tkl | cut -c1-60))" '[ "$nt" = 0 ]'
rm -rf "$W/tk"

run well "Town 185 4" "600:"
check "Dirtmouth well drops into the Crossroads" 'grep -q "enter_room(Crossroads_01, top1)" $W/well/log'
# room changes (issue #21): the load starts only once the screen is wholly black (two black frames drawn), and the new
# room stays black until it has settled, then fades in
run fadein "Town 185 4" "600:" HK_FADETRACE=1
check "a room loads only after black frames are on screen" 'grep -B1 "^enter_room(Crossroads_01" $W/fadein/log | head -1 | grep -q "fade=1.000 .*black=2"'
check "the new room stays black until it settles" 'awk "/^enter_room\\(Crossroads_01/{g=1; next} g && /^\\[fade/{print; exit}" $W/fadein/log | grep -q "fade=1.000 target=1 .*settling=1"'

run kp_exit "Tutorial_01 189 66" "300:;4:RIGHT;10:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;1:Y;25:;80:RIGHT;400:"
check "King's Pass great door breaks into Dirtmouth" 'grep -q "enter_room(Town" $W/kp_exit/log'

# King's Pass chest: open it, take the charm, read the tutorial; afterwards no burst or ring left on screen
run chest "Tutorial_01 181 18" "200:;4:LEFT;10:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;80:;1:UP;200:;1:A;150:;1:A;150:;1:A;150:;1:A;600:" HK_OBJDUMP=1500
check "chest opens" 'grep -q "Chest Control: Range? -> Open" $W/chest/log'
check "charm picked up (tutorial shown and closed)" 'grep -q "Charm Tute Msg: Regain Control? -> Destroy" $W/chest/log'
check "item burst gone afterwards" '! grep "^\[dump f1500\]" $W/chest/log | grep -q " Soul Burst "'
check "shiny ring gone afterwards" '! grep "^\[dump f1500\]" $W/chest/log | grep " White Wave " | grep -qv "a=0.00"'
check "charm owned" 'grep -q "Shiny Control: Get Charm" $W/chest/log'

# focus tablet: read it, the prompt fades in after its delay and out after reading
run tablet "Tutorial_01 110 34" "250:;1:UP;500:;1:A;150:;1:A;150:;1:A;150:;400:" HK_OBJDUMP=700
check "tablet text read and control regained" 'grep -q "Inspection: Turn Back -> Regain Control" $W/tablet/log'
check "focus prompt shown while reading" 'grep "^\[dump f700\]" $W/tablet/log | grep "Collect SOUL" | grep -qv "ta=0.00"'

# an enemy kill: blood and effects clean themselves up
run kill "Tutorial_01 118 11" "1500:" HK_GOD=1 HK_AUTOFIGHT=1 HK_OBJDUMP=1300
check "Crawler killed" 'grep -q "Crawler 1 dmg=.* hp=-" $W/kill/log'
check "no blood left after the fight" '! grep "^\[dump f1300\]" $W/kill/log | grep -q "Spatter Orange"'

# camera: walking from the chest toward the hole keeps the chest room's camera zone (polygon zones next to it; its
# x limit is 172.4 for the game's view, 170.3 for the 3DS's smaller one)
run cam "Tutorial_01 177 18" "250:;70:LEFT;200:" HK_TRACE=1
check "camera stays in the chest room's zone" '[ "$(grep "^t=" $W/cam/log | tail -1 | sed "s/.*cam=(\([0-9.]*\),.*/\1/" | cut -d. -f1)" -ge 170 ]'

# New Game: the opening fall lands on the floor (the landing animation and sound play at the bottom, not mid-air)
run intro "" "400:" HK_TRACE=1 HK_TRACEN=1
check "opening fall lands at the floor" '[ "$(awk "/Initial Fall Impact\/Control: Idle -> Land/{print y; exit} /^t=/{split(\$2,a,\",\"); y=a[2]+0}" $W/intro/log | cut -d. -f1)" -le 13 ]'

# Crossroads entry: walking left from the well's landing keeps the camera on the Knight (lock zones fall back properly)
run xcam "Town 185 4" "300:;80:LEFT;200:" HK_TRACE=1
check "Crossroads camera follows the Knight after leaving the entry zone" '[ "$(grep "^t=" $W/xcam/log | tail -1 | sed "s/.*cam=(\([0-9.]*\),.*/\1/" | cut -d. -f1)" -ge 30 ]'

run xcamR "Town 185 4" "300:;300:RIGHT;100:" HK_TRACE=1
check "Crossroads camera follows the Knight walking right" '[ "$(python3 $H/tools/camcheck.py $W/xcamR/log 70)" = 1 ]'

# Divine's tent door in Dirtmouth only works once the troupe has arrived
run divine "Town 66 11" "200:;150:RIGHT;300:"
check "no invisible door where Divine's tent isn't" '! grep -q "enter_room(Grimm_Divine" $W/divine/log'

# Baldur (Roller) in the Ancestral Mound: rolls into the Knight and hurts him; a nail hit knocks it back
run roller_dmg "Crossroads_ShamanTemple 95.5 24.5" "400:" HK_TRACE=1
check "rolling Baldur damages the Knight" 'grep "^t=" $W/roller_dmg/log | tail -1 | grep -q "hp=4 "'
S=""; for i in $(seq 20); do S="$S;1:Y;12:"; done
run roller_kb "Crossroads_ShamanTemple 95.5 24.5" "20:$S;100:" HK_UOTRACE="Roller 3"
check "nail hit knocks the rolling Baldur back" '[ "$(awk "/^\[hit [0-9]+\] Roller 3/{h=1; next} /^\[uo [0-9]+\] Roller 3/{split(\$5,a,\"[(,]\"); x=a[2]+0; if(h==1){h=2; x0=last} else if(h==2 && x>x0+1.5) ok=1; last=x} END{print ok+0}" $W/roller_kb/log)" = 1 ]'

# Ancestral Mound: the Snail Shaman is there, entering through the real door from the Crossroads
run shaman "Crossroads_ShamanTemple:left1 -1 0" "250:" HK_OBJDUMP=120
check "Snail Shaman present in the Ancestral Mound" 'grep "^\[dump f120\]" $W/shaman/log | grep -q " Shaman Meeting pos="'

# Vengeful Spirit: talk to the Snail Shaman, take the spell; the Knight wakes outside the hut, visible and in control
S=";1:UP;120:"; for i in $(seq 12); do S="$S;1:A;60:"; done
run spell "Crossroads_ShamanTemple 22 9.5" "150:$S;300:;14:LEFT;25:B;800:;1:A;100:;1:A;100:;1:A;300:;60:RIGHT;100:" HK_TRACE=1
check "Vengeful Spirit cutscene finishes and gives control back" 'grep -q "Check Fall: Get Up -> Regain Control" $W/spell/log'
check "the Knight wakes up in the room (not fallen out of it)" 'grep "^t=" $W/spell/log | tail -1 | grep -q "P=(4[0-9]\.[0-9]*,[0-9]\."'

# Crossroads hot spring: sitting in the water refills SOUL
run spa "Crossroads_30 25 5" "600:" HK_TRACE=1
check "hot spring refills SOUL" 'grep "^t=" $W/spa/log | tail -1 | grep -q "soul=99 "'

# benches save: a plain one (Crossroads hot spring) and a script-driven one (Ancestral Mound)
run bench1 "Crossroads_30 37.94 5.3" "100:;1:UP;300:"
check "Crossroads hot spring bench saves" 'sed -n 5p $W/bench1/sdmc/3ds/hk3ds/save1.dat | grep -q "^Crossroads_30 .* 1$"'
run bench2 "Crossroads_ShamanTemple 15.09 8.3" "100:;1:UP;300:"
check "Ancestral Mound bench saves" 'sed -n 5p $W/bench2/sdmc/3ds/hk3ds/save1.dat | grep -q "^Crossroads_ShamanTemple .* 1$"'

# False Knight beaten: the arena's battle gates open again when you come back
run fkgates "Crossroads_10 11 27" "100:;150:RIGHT;300:" HK_PD=falseKnightDefeated
check "battle gates stay open after the False Knight" 'grep -q "Battle Gate 2/BG Control: Quick Close -> Quick Open" $W/fkgates/log'

# secret-area covers: an inverse remasker (a cover shown only while you're inside a secret) no longer blacks out the room
run remask "Deepnest_44:top1 -1 0" "200:" HK_SHOTS=380 HK_OUT=shots
# (a cover leaves only the Knight showing: judged by how much of the view shows anything, not by its average
# brightness, which the black terrain and the darker Deepnest of v1.0.15 brought down to ~8)
check "no black cover over Deepnest_44's entrance" '[ "$(python3 -c "from PIL import Image; im=Image.open(\"$W/remask/shots/f00380.png\").crop((0,60,400,240)).convert(\"L\"); d=list(im.getdata()); print(int(sum(v > 12 for v in d) / len(d) > 0.08))")" = 1 ]'

# Dirtmouth's ground under the walkway is the terrain's black (its tilemap is named "Town-TileMap Render Data": missed,
# the fog behind showed through as pale bands under the floor)
run townground "Town 40 11" "300:" HK_SHOTS=500 HK_OUT=shots HK_GOD=1
check "Dirtmouth's ground under the walkway is black" '[ "$(python3 -c "from PIL import Image; im=Image.open(\"$W/townground/shots/f00500.png\").crop((0,220,400,240)).convert(\"L\"); d=list(im.getdata()); print(int(sum(d)/len(d) < 8))")" = 1 ]'

# the Knight's light and spell effects (faint additive glows) stay 8-bit: at 4 bits the light around him shows hard rings
check "Knight effects page is full colour" '[ "$(python3 -c "import zlib,struct; d=open(\"$H/romfs/rooms/_Knight_objs.spr\",\"rb\").read(); d=zlib.decompress(d[8:]) if d[:4]==b\"HKZ1\" else d; print(struct.unpack_from(\"<B\",d,16)[0]&0x7f)")" = 0 ]'

# Elder Baldur: while open it spits goop (the projectile is picked with SetGameObject from a prefab)
run blocker "Crossroads_ShamanTemple 60 23" "500:" HK_SPAWNDBG=1
check "Elder Baldur spits goop" 'grep -q "\[spawn\] Blocker Control ti=[0-9]* -> Shot Mawlek" $W/blocker/log'

# Gruzzers bounce inside their room, also at the 3DS's lower frame rates (a doorway used to let them fly off forever)
run gruzzer "Crossroads_07 14 40" "1200:" HK_FPS=20 HK_GOD=1 HK_UOTRACE="Fly 4"
check "Gruzzer stays in the room at 20 fps" '[ "$(grep "^\[uo" $W/gruzzer/log | sed "s/.*pos=(\([-0-9.]*\),.*/\1/" | awk "\$1<-0.5||\$1>43.5{bad=1} END{print bad+0}")" = 0 ]'

# Sly's shop opens with its stock (and the PC build draws it; the 3DS no longer hides it behind the dimmer)
run shop "Room_shop 15.6 7.2" "100:;1:UP;200:;1:A;60:;1:A;60:;1:A;60:;1:A;120:" HK_PD="geo=500"
check "Sly's shop opens with items" 'grep -q "\[shop\] open: [1-9]" $W/shop/log'
# the fourth Mask Shard bought from Sly is a mask for good: maxHealthBase, which benches rebuild maxHealth from (#15)
run shard "Room_shop 15.6 7.2" "100:;1:UP;200:;1:A;60:;1:A;60:;1:A;60:;1:A;60:;1:A;700:" HK_PD="geo=2000,heartPieces=3" HK_PDTRACE=1
check "a fourth Mask Shard from the shop raises maxHealthBase" 'grep -q "\[pd\] maxHealthBase = 6" $W/shard/log'
# the camera locks' zones where the scene put them: the Moss Prophet's room kept the camera at its far left (#16)
run mossprophet "Fungus3_39 80.5 6" "200:" HK_TRACE=1 HK_TRACEN=30
check "the camera follows the Knight in the Moss Prophet's room" 'grep "^t=1[0-9][0-9] " $W/mossprophet/log | head -1 | grep -q "cam=([5-9][0-9]\."'

# Myla: her idle plays from the start (auto-played clips used to sit frozen) and her humming loop runs
run myla "Crossroads_45 40 4" "300:" HK_LOOPDBG=1 HK_UOTRACE="Miner"
check "Myla animates before you talk to her" 'grep "^\[uo [0-9]*\] Miner " $W/myla/log | grep -q " fr=[1-9]"'
check "Myla hums" 'grep -q "\[loop\] start Miner_idle_hum on Miner" $W/myla/log'
check "Myla's pickaxe cycle runs (sprite ids)" 'grep -q "Miner/Miner FX: Choice -> " $W/myla/log'

# Goam: its box follows the sprite's per-frame collider, so it hurts when it bursts out of the ground
run goam "Crossroads_13 45.5 9" "60:;20:LEFT;300:" HK_TRACE=1
check "Goam hurts the Knight" 'grep "^t=" $W/goam/log | tail -1 | grep -qv "hp=5 "'

# Grubfather's room: the saved grubs sit at their holes' depth and the Grubfather is drawn (not behind the wall layer)
check "saved grubs at their holes' depth" '[ "$(python3 -c "import sys; sys.path.insert(0,\"$H/tools\"); from merge_obj_update import load_obj; t=load_obj(\"$H/romfs/rooms/Crossroads_38.obj\"); print(min(float(o.get(\"z\",0)) for o in t[\"objects\"] if o.get(\"p\")==-1 and o[\"n\"].startswith(\"Grub Saved\")) > 1)")" = True ]'
run gf "Crossroads_38 30 6" "300:" HK_SHOTS=400
run gf_hidden "Crossroads_38 30 6" "300:" HK_SHOTS=400 HK_HIDEOBJ="Grub King"
check "Grubfather visible" '[ "$(python3 -c "from PIL import Image, ImageChops; A=Image.open(\"$W/gf/shots/f00400.png\"); k=(A.width-320)//400; r=(280*k,30,340*k,90); a=A.crop(r).convert(\"L\"); b=Image.open(\"$W/gf_hidden/shots/f00400.png\").crop(r).convert(\"L\"); d=list(ImageChops.difference(a,b).getdata()); print(int(sum(d)/len(d) > 3))" 2>/dev/null)" = 1 ]'

# Gruz Mother: her corpse bursts into babies (it finds "Fly Spawn" by name); killing them opens the gates, and the
# death burst's splat (a Mecanim Animator clip) turns orange and fades instead of staying as a big white shape
run gruzmom "Crossroads_04 90 17" "3000:" HK_GOD=1 HK_AUTOFIGHT=1 HK_OBJDUMP=2000
check "Gruz Mother's babies hatch" 'grep -q "^\[hit [0-9]*\] Fly [1-6] " $W/gruzmom/log'
check "Gruz Mother battle ends (gates open)" 'grep -q "Battle Scene/Battle Control: End Wait -> End" $W/gruzmom/log'
check "no white splat left after Gruz Mother" '! grep "^\[dump f2000\]" $W/gruzmom/log | grep " Splat Explode Orange " | grep -qv "a=0.00"'

# King's Pass great door: each nail hit shows the next, more cracked frame (Tk2dSpriteSetId by sprite name)
S=""; for i in $(seq 4); do S="$S;1:Y;25:"; done
run door "Tutorial_01 189 66" "300:;4:RIGHT;10:$S$S;100:" HK_OBJDUMP=-100
check "great door cracks as you hit it" '[ "$(grep "^\[dump" $W/door/log | grep " Door pos" | sed "s/.*srf=\([-0-9]*\).*/\1/" | sort -u | wc -l)" -ge 3 ]'

# City of Tears lift: hitting the call lever brings it down (TranslateV2, stopping at its yMin)
run lift "Ruins1_02 8.6 12.9" "100:;2:RIGHT;5:;1:Y;30:;1:Y;30:;1:Y;600:" HK_UOTRACE="Ruins Lift 1"
check "City of Tears lift answers its call lever" 'grep "^\[uo" $W/lift/log | tail -1 | grep -q "pos=(5.[0-9]*,15.9"'

# Brooding Mawlek: walking into its arena wakes it and starts the battle
run mawlek "Crossroads_09 44 7" "100:RIGHT;300:"
check "Brooding Mawlek wakes when you walk in" 'grep -q "Battle Scene/Battle Control: Detect -> Start" $W/mawlek/log'

# the Collector's jars drop and break into the enemies inside them (SpawnJarControl)
run collector "Ruins2_11 54.34 104.75" "4000:" HK_GOD=1 HK_AUTOFIGHT=1 HK_HITALL="21:20"
check "Collector's jars release enemies" 'grep -qE "^\[hit [0-9]+\] (Spitter|Roller|Buzzer) R" $W/collector/log'

# Soul Twister: picks a "Teleplane" (an object found by its tag) and teleports there, instead of freezing
run mage "Ruins1_09 31.33 26.5" "2000:" HK_GOD=1 HK_AUTOFIGHT=1
check "Soul Twister teleports" 'grep -q "Mage/Mage: .* -> Teleport$" $W/mage/log && ! grep -q "WARN fsm loop Mage" $W/mage/log'

# Grubfather: with several grubs saved he hands out every reward in a row (each one checks the loose-geo cap first)
run grubdad "Crossroads_38 36 6" "700:" HK_PD="grubsCollected=10"
check "Grubfather gives more than one reward" '[ "$(grep -c "King Control: At cap? -> Gift Anim" $W/grubdad/log)" -ge 2 ]'

# a freed grub stays freed: its bottle renames itself "Collected", but it is saved under its starting name
run grub "Crossroads_48 48 4" "100:;2:RIGHT;5:;1:Y;30:;1:Y;200:;600:LEFT;200:" HK_PDTRACE=1
check "freed grub is remembered after leaving the room" 'grep -q "\[pd\] pbi:Crossroads_48:Grub Bottle = 1" $W/grub/log'

# focus holds the Knight still even with a direction held (an old stand-in ended every focus one frame in: he ran off mid-focus)
run focus "Crossroads_ShamanTemple 30 9.5" "60:;40:A;110:A+RIGHT;1:" HK_TRACE=1 HK_PD="MPCharge=99"
check "the Knight stays put while focusing" 'grep "^t=" $W/focus/log | tail -1 | grep -q "P=(30\.00,"'
# entering a room always switches pausing back on (a tablet read cut off by an exit left pausing blocked until a restart)
run pauseent "Crossroads_ShamanTemple:left1 -1 0" "150:" HK_PD="disablePause" HK_PDTRACE=1
check "entering a room re-enables pausing" '[ "$(grep "\[pd\] disablePause" $W/pauseent/log | tail -1)" = "[pd] disablePause = 0" ]'
# no casting once an exit has fired (the cast used to start during the fade and finish in the next room)
run exitcast "Crossroads_ShamanTemple:left1 -1 0" "200:;12:LEFT;1:LEFT+A;60:LEFT;200:" HK_PD="fireballLevel=1,MPCharge=99"
check "no cast starts after an exit fires" '! awk "/\[gate\] left1 fired/{g=1} g && /Spell Control: Can Cast\? -> Spell Choice/{bad=1} /enter_room\(Crossroads_06/{g=0} END{exit !bad}" $W/exitcast/log'

# after Vengeful Spirit the Ancestral Mound's Bone Gate keeps the Knight in until the Elder Baldur is beaten (it's on the
# Soft Terrain layer, which only the Knight collides with: it used to let him walk straight out)
run bonegate "Crossroads_ShamanTemple 22 9.5" "150:;1:UP;120:;1:A;60:;1:A;60:;1:A;60:;1:A;60:;1:A;60:;1:A;60:;1:A;60:;1:A;60:;1:A;60:;1:A;60:;1:A;60:;1:A;60:;300:;14:LEFT;25:B;800:;1:A;100:;1:A;100:;1:A;300:;60:RIGHT;100:;200:LEFT;30:" HK_TRACE=1
check "the Bone Gate stops the Knight after he gets the spell" 'grep "^t=" $W/bonegate/log | tail -1 | awk -F"[(,]" "{exit !(\$2 > 42.8)}"'
# enemy hitboxes that tk2d switches on per animation frame: the False Knight's mace and the Husk Guard's club
run fkmace "Crossroads_10 11 27" "150:RIGHT;2500:" HK_TANK=1 HK_DMGTRACE=1
check "the False Knight's mace hurts" 'grep -q "^\[dmg [0-9]*\] Hitter (False Knight New)" $W/fkmace/log'
run hgclub "Crossroads_48 28 5" "20:RIGHT;1:Y;20:;1:Y;20:;1:Y;1500:" HK_TANK=1 HK_DMGTRACE=1
check "the Husk Guard's club hurts" 'grep -q "^\[dmg [0-9]*\] Swipe (Zombie Guard)" $W/hgclub/log'

# a fireball's recoil pushing the Knight through an exit: the cast is cancelled as he leaves (it used to carry on into the
# next room with its recoil state holding him for good: stuck in place or in the air)
run castexit "Crossroads_ShamanTemple:left1 -1 0" "200:;10:LEFT;1:RIGHT;1:A;300:" HK_PD="fireballLevel=1,MPCharge=99"
check "a cast through an exit ends cleanly" 'grep -q "\[gate\] left1" $W/castexit/log && grep -q "Spell Control: Cancel Some" $W/castexit/log && ! grep -q watchdog $W/castexit/sdmc/3ds/hk3ds/log.txt && grep "Knight/Spell Control" $W/castexit/log | tail -1 | grep -q "Inactive"'

# a charm picked up after the first one: the message names it (the message's script ran before the shiny gave it the
# charm's number: CHARM_NAME_0)
run charmname "Crossroads_ShamanTemple 37.81 21.12" "120:;1:UP;10:;1:UP;200:;1:A;120:;1:A;120:" HK_GOD=1 HK_TEXTTRACE=1 HK_PD="hasCharm"
check "Soul Catcher's pickup message names it" 'grep -q "^\[text [0-9]*\] Text: Soul Catcher" $W/charmname/log'
# Spanish: the same pickup in the game's Spanish text (romfs/text/es), and the menus from its MainMenu sheet
run charmname_es "Crossroads_ShamanTemple 37.81 21.12" "120:;1:UP;10:;1:UP;200:;1:A;120:;1:A;120:" HK_GOD=1 HK_TEXTTRACE=1 HK_PD="hasCharm" HK_LANG=1
check "in Spanish the pickup message reads Atrapaalmas" 'grep -q "^\[text [0-9]*\] Text: Atrapaalmas" $W/charmname_es/log'
# climbers (Crystal Peak's laser crawlers, the Crossroads' tiktiks) go round their platforms' corners: none ends up
# stuck walking into a platform's side (issue #18), and a laser's hitbox is only on while it fires (tk2d's colliderless
# "Beam Antic" and "Beam End" frames switch it off: tools/tk_colliders.py)
run climbers "Mines_05 -1 -1" "2400:" HK_GOD=1 HK_CLIMBTRACE=1
check "every laser crawler keeps moving round its platform" 'python3 - "$W/climbers/log" <<"PY"
import re, sys, collections
t = collections.defaultdict(list)
for l in open(sys.argv[1], errors="replace"):
    m = re.match(r"\[climb (\d+)\] (.*?) x=(\S+) y=(\S+) dir=(\d) ph=(\d) beam=(-?\d)", l)
    if m: t[m.group(2)].append((float(m.group(3)), float(m.group(4)), int(m.group(5))))
stuck = [n for n, v in t.items() if len(v) > 40 and len({(round(x, 2), round(y, 2)) for x, y, d in v[-40:]}) == 1]
turns = [n for n, v in t.items() if len({d for x, y, d in v}) < 4]
sys.exit(1 if len(t) < 8 or stuck or turns else 0)
PY'
check "a laser crawler's beam hitbox goes off again after a shot" 'python3 - "$W/climbers/log" <<"PY"
import re, sys, collections
t = collections.defaultdict(list)
for l in open(sys.argv[1], errors="replace"):
    m = re.match(r"\[climb (\d+)\] (.*?) x=.* beam=(-?\d)", l)
    if m: t[m.group(2)].append(m.group(3))
sys.exit(0 if any("10" in "".join(v) for v in t.values()) else 1)
PY'
# a breakable's broken pieces stop once they're down (ObjectBounce debris: the "Geo Small" material's friction): they
# slid along the floor at their landing speed until they dropped off a ledge (the Ancestral Mound's torch and pod)
# a Shrumal Ogre's venom stays on the floor until it shrinks (#31): its puddle box (Enemy Attack) lands on the terrain
run venom "Fungus2_05 24 14" "1200:" HK_GOD=1 HK_SENDEV="30:Mushroom Brawler 2:WAKE" HK_UOTRACE="Vomit Glob NoiseFix"
check "Shrumal Ogre venom rests on the floor" 'python3 - "$W/venom/log" <<"PY"
import re, sys
ys = [float(m.group(1)) for m in re.finditer(r"Vomit Glob NoiseFix pos=\([-\d.]+,([-\d.]+)\).* fsm=(?:Land|Stop|Shrink)", open(sys.argv[1], errors="replace").read())]
sys.exit(0 if len(ys) > 20 and min(ys) > 11.5 else 1)
PY'
# an animator that doesn't play by itself shows its tk2dSprite's own sprite until played (#29): the City lift's doors
# in the Crossroads stay closed (the empty first frame of Lift Door Open, the last of their default clip)
run liftdoor "Crossroads_49:right1 -1 0" "60:" HK_UOTRACE="Door L"
check "the locked City lift's doors look closed" 'grep -q "^    still 86588d65:Lift Door Close#6" $W/liftdoor/log'
# the terrain's black hides the art just behind it where Unity's chunk sorting draws it over that art (#34): no fog over
# the ground under Ruins1_01's walkway
run blackfill "Ruins1_01 12 16" "200:" HK_SHOTS=400
check "the ground under Ruins1_01's walkway is black (no fog over it)" 'python3 - "$W/blackfill/shots/f00400.png" <<"PY"
import sys
from PIL import Image
im = Image.open(sys.argv[1]).convert("RGB").crop((0, 205, 400, 238))
px = list(im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()); sys.exit(0 if sum(sum(p) for p in px) / (3 * len(px)) < 6 else 1)
PY'
# a live object scrolls with the baked art it sits on (#28): the grubs in the Grubfather's room with their eggs' layer
run anchor "Crossroads_38 6 5" "40:" HK_PD="grubsCollected=46" HK_UOTRACE="Grub Saved 11"
check "a grub scrolls with its egg's layer" 'grep -q "^    srf=-1 pf=0.535 drawF=0.535" $W/anchor/log'
# waterfalls run as objects, so their animation plays (#30)
run waterfall "Fungus2_06 22 20" "100:" HK_UOTRACE="waterfall_v030000"
check "the Fungal Wastes waterfalls animate" '[ "$(grep -o "^    srf=[0-9]*" $W/waterfall/log | sort -u | wc -l)" -ge 4 ]'
# the cinematics (#33): the Watcher's telescope plays its video and the scene goes on (CINEMATIC END); the stag ride
# plays the tunnel run, a press skips it, and the ride ends at the station either way
if [ -f "${HK_ROMFS:-$H/romfs}/video/Telescope.hkv" ]; then
run telescope "Ruins2_Watcher_Room 23.9 136.5" "200:;1:UP;30:;1:UP;900:"
check "the Watcher's telescope plays its video, then the scene goes on" 'grep -q "^video Telescope:" $W/telescope/sdmc/3ds/hk3ds/log.txt && grep -q "^video: ended" $W/telescope/sdmc/3ds/hk3ds/log.txt && grep -q "Telescope Inspect/Conversation Control: Cinematic -> Can End" $W/telescope/log'
run stagvid "Crossroads_47 20 5" "140:;1:A;300:" HK_PDSTR="nextScene=Town" HK_LOADLEVEL="40:Cinematic_Stag_travel"
check "the stag ride's video plays, a press skips it, and the ride ends in Dirtmouth" 'grep -q "^video: skipped" $W/stagvid/sdmc/3ds/hk3ds/log.txt && grep -q "enter_room(Town, door_stagExit)" $W/stagvid/log'
else echo "SKIP cinematics (no romfs/video: tools/build_video.py)"; fi
# Dung Defender's balls bounce off the floor and burst after their bounces (#36): GetCollision2dInfo gives the contact's
# normal. Without it no bounce counted, so no ball burst: they piled up and sped up
run dungdef "Waterways_05 70 8" "4000:" HK_GOD=1 HK_AUTOFIGHT=1 HK_UOTRACE="Dung Ball Large"
check "Dung Defender's balls bounce and burst (no pile-up)" 'n=$(grep -c "Dung Ball Large/Ball Control: Init" $W/dungdef/log); b=$(grep -c "Dung Ball Large/Ball Control: .* -> Break" $W/dungdef/log); m=$(grep "^\[uo" $W/dungdef/log | awk "{print \$2}" | uniq -c | awk "{print \$1}" | sort -n | tail -1); [ "$n" -ge 3 ] && [ "$b" -ge $((n - 2)) ] && [ "${m:-9}" -le 3 ] && grep -q "Dung Ball Large/Ball Control: Check -> Bounce" $W/dungdef/log'
run debris "Crossroads_ShamanTemple 96.6 7.5" "55:;3:DRIGHT;1:Y;420:" HK_GOD=1 HK_UOTRACE="Fungus Top Sh_Generic"
check "broken pieces come to rest on the floor" 'grep -q "Breakable Torch Breakable broken" $W/debris/log && python3 - "$W/debris/log" <<"PY"
import re, sys
late = [l for l in open(sys.argv[1], errors="replace") if re.match(r"\[uo (3[5-9]\d|4\d\d)\] .* act=1 contacts=1", l)]
sys.exit(0 if late and all(" v=(0.00,0.00)" in l for l in late) else 1)
PY'
# the Vengefly King's swoop crosses the arena (iTweenMoveBy eases him down and up while his own velocity carries him
# sideways; set outright, the tween undid that and he only dropped and rose in place)
run swoop "Fungus1_20_v02 44 12" "1500:" HK_GOD=1 HK_SENDEV="60:Giant Buzzer:TAKE DAMAGE" HK_UOTRACE="Giant Buzzer"
check "the Vengefly King's swoop crosses the arena" 'python3 - "$W/swoop/log" <<"PY"
import re, sys
lines = open(sys.argv[1], errors="replace").read().splitlines()
start = next((i for i, l in enumerate(lines) if re.search(r"Big Buzzer: Swoop Direction -> Swoop [LR]", l)), None)
if start is None: sys.exit(1)
f0 = int(re.match(r"\[fsm (\d+)\]", lines[start]).group(1))
xs = [float(m.group(2)) for l in lines for m in [re.match(r"\[uo (\d+)\] Giant Buzzer pos=\(([-\d.]+),", l)] if m and f0 <= int(m.group(1)) <= f0 + 50]
sys.exit(0 if xs and max(xs) - min(xs) > 12 else 1)
PY'
# the camera reaches a room's edge: the 3DS view is smaller than the game's, so its centre may come 2.1 units nearer
run roomedge "Fungus1_31 2.5 70" "120:" HK_GOD=1 HK_CAMTRACE=1
check "the camera shows the wall at a room's edge" 'tail -n 2 <(grep "^\[cam\]" $W/roomedge/log) | grep -q "x=12.50"'
# French and Russian (Latin-1, and Windows-1251 with the Cyrillic fonts, tools/text_sheets.py): the same pickup
run charmname_fr "Crossroads_ShamanTemple 37.81 21.12" "120:;1:UP;10:;1:UP;200:;1:A;120:;1:A;120:" HK_GOD=1 HK_TEXTTRACE=1 HK_PD="hasCharm" HK_LANG=2
check "in French the pickup message reads Capturame (Latin-1)" 'grep -aq "^\[text [0-9]*\] Text: Captur$(printf "\xe2")me" $W/charmname_fr/log'
run charmname_ru "Crossroads_ShamanTemple 37.81 21.12" "120:;1:UP;10:;1:UP;200:;1:A;120:;1:A;120:" HK_GOD=1 HK_TEXTTRACE=1 HK_PD="hasCharm" HK_LANG=6
check "in Russian the pickup message reads Lovets dush (Windows-1251)" 'grep -aq "^\[text [0-9]*\] Text: $(printf "\xcb\xee\xe2\xe5\xf6") " $W/charmname_ru/log'

# a Husk Guard the save records as killed stays gone when the room switches its group on (it came back already dead:
# walking around, the nail bouncing off it)
run guarddead "Crossroads_21 64 4" "600:" HK_GOD=1 HK_PD="pbs:Crossroads_21:Zombie Guard"
check "a killed Husk Guard doesn't come back" '! grep -q "Zombie Guard/Zombie Guard: Dormant -> Wake" $W/guarddead/log'
run guardalive "Crossroads_21 64 4" "600:" HK_GOD=1
check "a living Husk Guard still wakes up" 'grep -q "Zombie Guard/Zombie Guard: Dormant -> Wake" $W/guardalive/log'

# Vengeful Spirit cast in the air: the Knight hangs for the recoil, is pushed back, then falls (gravity comes back)
run aircast "Crossroads_ShamanTemple 30 9.5" "120:;12:B;1:A;200:" HK_TRACE=1 HK_PD="fireballLevel=1,MPCharge=99"
check "Knight falls again after an air cast" 'grep "^t=" $W/aircast/log | tail -1 | grep -q "ground=1"'
check "fireball recoil plays out" 'awk "/Spell Control: Fireball 1 -> Fireball Recoil/{split(\$2,a,\"]\"); s=a[1]+0} /Spell Control: Fireball Recoil -> Spell End/{split(\$2,a,\"]\"); e=a[1]+0} END{exit !(e-s>=10)}" $W/aircast/log'

# breakable walls on the terrain layer take nail hits: Crossroads_03's wall breaks and the secret area (and its grub) is uncovered
S=""; for i in $(seq 8); do S="$S;1:Y;20:"; done
run bwall "Crossroads_03 17.6 39" "60:;2:LEFT;5:$S;100:"
check "breakable wall breaks and uncovers the secret area" 'grep -q "Break Wall 2/FSM: Pause Frame -> Break" $W/bwall/log && grep -q "crossroads_03_mask/unmasker: Idle -> Fade" $W/bwall/log'

# corpses stop sliding once they land (ground friction): a Husk Guard's corpse used to slide across the room
run guardcorpse "Crossroads_48 36 5.9" "1500:" HK_GOD=1 HK_AUTOFIGHT="Zombie Guard" HK_OBJDUMP=-60
check "Husk Guard corpse comes to rest" '[ "$(grep "^\[dump" $W/guardcorpse/log | grep " Corpse Zombie Guard pos" | tail -3 | sed "s/.*pos=(\([-0-9.]*\),.*/\1/" | sort -u | wc -l)" = 1 ]'

# False Knight: the barrels' splats are orange and fade (they stayed as big white shapes), and after the death his
# armour, head and staff stay on the floor (they fell out of the world once the death steam switched his collider off)
run fkfight "Crossroads_10 11 27" "150:RIGHT;4300:" HK_GOD=1 HK_AUTOFIGHT=1 HK_OBJDUMP=-200
check "False Knight dies (death sequence completes)" 'grep -q "FalseyControl: Decrement Battle Enemies -> Cough" $W/fkfight/log'
check "False Knight's armour stays on the floor after death" 'grep "^\[dump" $W/fkfight/log | grep " False Knight New pos" | tail -1 | grep -q "pos=([0-9.]*,[0-9]"'

# Watcher Knights: their boss scene only loads when the Knight drops in through the top door (it was checked against the
# previous room's arrival door, so the fight never appeared); dropping into the arena starts it, and all six can be beaten
run watchers "Ruins2_03:top1 60.2 85" "14000:" HK_GOD=1 HK_AUTOFIGHT=1 HK_AUTOFIGHT_AFTER=300 HK_HITALL="21:20" HK_PDTRACE=1
check "Watcher Knights' fight starts when dropping in from the top" 'grep -q "Battle Control/Battle Control: Idle -> Close" $W/watchers/log'
check "Watcher Knights' fight ends and is remembered" 'grep -q "Battle Control/Battle Control: Music End -> End" $W/watchers/log && grep -q "\[pd\] pbi:Ruins2_03:Battle Control = 1" $W/watchers/log'

# the Hollow Knight: breaking the four chains starts the fight, he stays in the arena (his root collider is off and a child
# collider holds him: he fell out of the world), and after the fight focusing on his body gives the first ending
S=""; for i in $(seq 12); do S="$S;3000:A;30:"; done
run thk "Room_Final_Boss_Core 40.58 9.88" "6000:$S" HK_GOD=1 HK_AUTOFIGHT=1 HK_BOTTARGETS="hollow_knight_chain_base" HK_HITALL="21:20:Slash|Dash|Jump|Evade|Dstab|Counter|Shot|Recover" HK_PDTRACE=1 HK_UOTRACE="Hollow Knight Boss"
check "Hollow Knight stays in his arena" '! grep "^\[uo .*Hollow Knight Boss pos" $W/thk/log | grep -q "pos=([-0-9.]*,-"'
check "Hollow Knight is beaten and focusing on him ends the game" 'grep -q "Boss Corpse/Corpse: Ending? -> To Ending A" $W/thk/log && grep -q "\[pd\] completedEndingA = 1" $W/thk/log'

# the Radiance (dream): the challenge prompt starts the fight, her phases run to the climb, and the final nail hit gives
# the "Dream No More" ending (the bot can't climb: it is put on the arena's upper floor and next to her for the last hit;
# her hurtbox is a hexagon, not its bounding box: he is put under its bottom point, where an up-slash reaches it; at the
# height of his jump, so the hit doesn't hang on the bot jumping in the few frames before he falls past the platforms)
run radiance "Dream_Final_Boss:door1 60.4 33.2" "200:;6:UP;16000:" HK_PDSTR="dreamReturnScene=Room_Final_Boss_Core" HK_TPSTATE="Abyss Up=60.4,34.5;Ascend Cast=71.6,142.4" HK_GOD=1 HK_AUTOFIGHT=1 HK_AUTOFIGHT_AFTER=1500 HK_HITALL="21:20" HK_PDTRACE=1
check "Radiance fight runs from the challenge to the final hit" 'grep -q "Boss Control/Control: Knight Ready -> Battle Start" $W/radiance/log && grep -q "Radiance/Control: Ascend Cast -> Final Impact" $W/radiance/log'
check "beating the Radiance gives the Dream No More ending" 'grep -q "\[pd\] completedEndingC = 1" $W/radiance/log'

# dreams: dream-nailing the False Knight's body enters his dream, falling out of it wakes the Knight back in the Crossroads,
# and beating the Failed Champion also returns there
run dreamfk "Crossroads_10 31.2 47.6" "60:;3:RIGHT;20:;200:X;900:;400:LEFT;3000:" HK_PD="falseKnightDefeated,hasDreamNail"
check "dream nail on the False Knight's body enters his dream" 'grep -q "enter_room(Dream_01_False_Knight, door1)" $W/dreamfk/log'
check "falling out of a dream returns to the Crossroads" 'grep -q "enter_room(Crossroads_10, door_dreamReturn)" $W/dreamfk/log'
run champion "Dream_01_False_Knight:door1 40 27.5" "11000:" HK_PDSTR="dreamReturnScene=Crossroads_10" HK_GOD=1 HK_AUTOFIGHT=1 HK_HITALL="21:20" HK_PDTRACE=1
check "Failed Champion beaten, the Knight wakes in the Crossroads" 'grep -q "\[pd\] falseKnightDreamDefeated = 1" $W/champion/log && grep -q "enter_room(Crossroads_10, door_dreamReturn)" $W/champion/log'

# doors whose destination is set by their own Door Control script (it wasn't in the room data): Salubra's shop, the Black
# Egg Temple; Salubra sells a charm once inside
run salubra "Crossroads_04 144.06 11.9" "120:;1:UP;600:"
check "Salubra's door opens her shop" 'grep -q "enter_room(Room_Charm_Shop, left1)" $W/salubra/log'
# the Nailsmith's hut: its door's TransitionPoint names "Room_nailmsith" (the game's own typo; its script has the name)
run nailsmith "Ruins1_04 38.4 36.0" "150:;1:UP;400:"
check "the Nailsmith's door opens his hut" 'grep -q "enter_room(Room_nailsmith, left1)" $W/nailsmith/log'
# arrow prompts ("Challenge", "Enter"...) are prefabs the runtime draws itself, found by this export's guids
# (romfs/text/native_prefabs.txt): the Mantis Lords' challenge shows its prompt and starts the fight
run mantis "Fungus2_15 30 7" "200:;1:UP;300:"
check "the Mantis Lords' challenge prompt shows and starts the fight" 'grep -q "^\[prompt\] arrow prompt" $W/mantis/log && grep -q "Mantis Throne Main: Idle -> Music" $W/mantis/log'
# a new game opens with the prologue (Opening_Sequence's 30.8 s), its two videos where the build has them (Prologue
# 30.2 s, Intro 38.1 s), then King's Pass
run prologue "" "6100:;100:" HK_PROLOGUE=1 HK_SHOTS=700,6330
check "the prologue plays before King's Pass" 'grep -q "^\[prologue\] start" $W/prologue/log && [ -f $W/prologue/shots/f06330.png ] && grep -q "enter_room(Tutorial_01" $W/prologue/log'
if [ -f "${HK_ROMFS:-$H/romfs}/video/Intro.hkv" ]; then
check "the opening's videos play after the prologue (the Dreamers, then the Knight's arrival)" 'grep -q "^video Prologue:" $W/prologue/sdmc/3ds/hk3ds/log.txt && grep -q "^video Intro:" $W/prologue/sdmc/3ds/hk3ds/log.txt && [ "$(grep -c "^video: ended" $W/prologue/sdmc/3ds/hk3ds/log.txt)" = 2 ]'
fi
# the Shade: after a death soul is capped at 66 (soul limiter); beating it gives the Geo back and lifts the cap
run shade "Town 70 11.4" "60:;1:Y;300:" HK_SHADE="1.3 230 1" HK_SOUL=99
check "the soul limiter caps soul at 66 while the Shade lives" 'grep -q "^\[soul\] limiter on, soul 66" $W/shade/log'
check "beating the Shade gives its Geo back and lifts the soul limiter" 'grep -q "^\[shade\] killed: 230 geo back" $W/shade/log && grep -q "^\[soul\] limiter off" $W/shade/log'
run temple "Crossroads_02 46.47 4.93" "120:;1:UP;600:"
check "the Black Egg Temple door opens" 'grep -q "enter_room(Room_temple, left1)" $W/temple/log'
S=""; for i in $(seq 10); do S="$S;1:A;60:"; done
run salubra2 "Room_Charm_Shop:left1 -1 0" "100:;30:RIGHT;20:;1:UP;200:$S;1:DOWN;30:;1:A;60:;1:A;200:" HK_PD="geo=2000" HK_PDTRACE=1
check "Salubra talks and sells a charm" 'grep -q "\[pd\] metCharmSlug = 1" $W/salubra2/log && grep -q "\[pd\] gotCharm_18 = 1" $W/salubra2/log'

# Crystal Peak's item stand: its inspect region starts just above the Knight's head (Box2D's shape skin reaches it)
run slykey "Mines_11 34.8 41.27" "200:;1:UP;30:;1:UP;30:;1:UP;200:;1:A;120:;1:A;120:;1:A;300:" HK_PDTRACE=1
check "Crystal Peak item stand can be picked up" 'grep -q "\[pd\] hasSlykey = 1" $W/slykey/log'

# the Knight never floats with control and no gravity (playtest: hovering after jumping out of water, only able to move
# sideways): random play with every power in rooms with pools; the game's safety net logs "watchdog" if it had to step in
PDALL="hasDash,canDash,hasWalljump,hasSuperDash,hasDoubleJump,hasAcidArmour,hasShadowDash,fireballLevel=1,quakeLevel=1,screamLevel=1,MPCharge=99,maxMP=99,MPReserveMax=99"
run float1 "Abyss_Lighthouse_room -1 -1" "$(python3 "$H/tools/bot_script_powers.py" 5 4000 | cut -d';' -f6-)" HK_GOD=1 HK_PD="$PDALL"
run float2 "Waterways_06 -1 -1" "$(python3 "$H/tools/bot_script_powers.py" 7 4000 | cut -d';' -f6-)" HK_GOD=1 HK_PD="$PDALL"
run float3 "Fungus1_12 -1 -1" "$(python3 "$H/tools/bot_script_powers.py" 11 4000 | cut -d';' -f6-)" HK_GOD=1 HK_PD="$PDALL"
check "the Knight never floats after swimming or spells (3 rooms of random play with every power)" '! grep -q watchdog $W/float1/sdmc/3ds/hk3ds/log.txt $W/float2/sdmc/3ds/hk3ds/log.txt $W/float3/sdmc/3ds/hk3ds/log.txt'

# Hornet in Kingdom's Edge: the bot talks through her dialogue, the fight starts, and she ends up on the ground to talk to
run hornet2 "Deepnest_East_Hornet 25.28 29.54" "9000:" HK_GOD=1 HK_AUTOFIGHT=1 HK_HITALL="21:20" HK_PDTRACE=1 HK_UOTRACE="Hornet Boss 2"
check "Hornet 2 fight starts after her dialogue" 'grep -q "Encounter: Set Hero Active -> Start Fight" $W/hornet2/log'
check "Hornet 2 beaten and her body can be talked to" 'grep -q "\[pd\] hornetOutskirtsDefeated = 1" $W/hornet2/log && grep -q "Corpse Hornet Outskirts/Control: Land -> Can Talk" $W/hornet2/log'
# her air dash sets her down at the FSM's Floor Y, a unit into the arena floor: the physics pushes her back out (she stayed
# stuck in the ground for the rest of the fight). No two traced samples in a row with her box bottom under the floor (27)
check "Hornet 2 never stays sunk in the floor" '[ "$(grep "^\[uo [0-9]*\] Hornet Boss 2 " $W/hornet2/log | sed -n "s/.*box=(\([-0-9.]*\),\([-0-9.]*\)\.\..*/\2/p" | awk "BEGIN{n=0;m=0} {if (\$1 > 1 && \$1 < 26.9) {n++; if (n>m) m=n} else n=0} END{print (m<2)}")" = 1 ]'

# Mantis Lords: up at the challenge prompt starts the fight; beating the lords opens the way to Deepnest
run mantislords "Fungus2_15 30.2 7.5" "150:;6:UP;9000:" HK_GOD=1 HK_AUTOFIGHT=1 HK_AUTOFIGHT_AFTER=900 HK_HITALL="21:20" HK_PDTRACE=1
check "Mantis Lords challenge, fight and gate opening" 'grep -q "Mantis Throne Main: Idle -> Music" $W/mantislords/log && grep -q "\[pd\] defeatedMantisLords = 1" $W/mantislords/log && grep -q "deepnest_mantis_gate/Gate Control: Challenge -> Open" $W/mantislords/log'

# the Abyss core room's line-of-sight checks: each raycast tests only the terrain objects near its segment (they cost
# a third of a 3DS frame there)
run abyss "Abyss_06_Core 2.6 3.4" "1200:" HK_PROF=600
check "Abyss core room object update stays cheap" '[ "$(grep -o "uo avg [0-9]*" $W/abyss/log | tail -1 | awk "{print \$3}")" -lt 600 ]'

# geo pickup
run geo "Tutorial_01 161 6.5" "200:;6:RIGHT;10:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;60:LEFT;60:RIGHT;300:" HK_TRACE=1
check "geo collected" 'grep "^t=" $W/geo/log | tail -1 | grep -qv "geo=0 "'
# Gathering Swarm (#32): with the charm the rock's coins come to the Knight standing a step back; dropped coins too
# (3 small, a medium and a large: 33 Geo), but not in the Grubfather's room
run swarm "Tutorial_01 161 6.5" "200:;6:RIGHT;10:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;6:LEFT;400:" HK_TRACE=1 HK_PD="equippedCharm_1"
run noswarm "Tutorial_01 161 6.5" "200:;6:RIGHT;10:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;1:Y;20:;6:LEFT;400:" HK_TRACE=1
check "Gathering Swarm brings a Geo rock's coins (and without it they stay)" 'grep "^t=" $W/swarm/log | tail -1 | grep -qv "geo=0 " && grep "^t=" $W/noswarm/log | tail -1 | grep -q "geo=0 "'
run swarm2 "Town 30 20" "700:" HK_TRACE=1 HK_PD="equippedCharm_1" HK_DROPGEO="300 3 1 1 8"
run swarm3 "Crossroads_38 20 5" "700:" HK_PD="equippedCharm_1" HK_DROPGEO="300 3 1 1 8" HK_GEOTRACE=1
check "Gathering Swarm brings dropped coins, but not in the Grubfather's room" 'grep "^t=" $W/swarm2/log | tail -1 | grep -q "geo=33 " && grep -q "^\[geo\]" $W/swarm3/log && ! grep -q "^\[geo\].* bug=[12]" $W/swarm3/log'

# King's Pass walls: breaking one sounds (breakable_hit table) and uncovers the passage behind it (mask HIT link)
run kpwall "Tutorial_01 40 12" "8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;8:RIGHT;2:RIGHT+Y;4:RIGHT;" HK_GOD=1 HK_SNDTRACE=1
check "a broken wall makes its sound" 'grep -q "^\[snd [0-9]*\] breakable_wall_hit_1" $W/kpwall/log'
check "breaking Tute Door 1 uncovers the passage behind it" 'grep -q "\[mask\] HIT uncovers Tut_msk_03" $W/kpwall/log'
check "King's Pass has its black covers" '[ -f $H/romfs/rooms/Tutorial_01.msk ] && grep -q "^G .* Secret_Mask " $H/romfs/rooms/Tutorial_01.msk'

# a flying enemy's corpse bursts when it hits the ground (Corpse.breaker -> Smash), with a splat
run flyer "Fungus1_02 28.9 43" "600:" HK_GOD=1 HK_KILLALL=60 HK_SNDTRACE=1
check "a killed Squit's corpse smashes on landing" 'grep -q "\[corpse [0-9]*\] Corpse Mosquito v2 smashes" $W/flyer/log'
check "with a splat" 'grep -qE "^\[snd [0-9]*\] (splat_01|Splat_02|Splat_03)" $W/flyer/log'

# a Shrumal Ogre bursts into chunks where it lands (CorpseDeathStunChunker)
run ogre "Fungus2_05 30 12" "600:" HK_GOD=1 HK_KILLALL=60 HK_SNDTRACE=1
check "a killed Shrumal Ogre bursts" 'grep -q "\[corpse [0-9]*\] Corpse Mushroom Brawler bursts into chunks" $W/ogre/log'

# mushrooms shake with a rustle when the Knight walks through them (TouchShake)
run mush "Fungus2_05 48 13" "60:;80:RIGHT;60:" HK_GOD=1 HK_SNDTRACE=1
check "walking through a mushroom rustles it" 'grep -q "^\[snd [0-9]*\] mushroom_walk_through_" $W/mush/log'

# the Knight's vignette: on in every room (SceneManager sends RESET), small in dark rooms
run vignette "Deepnest_01b -1 -1" "150:" HK_GOD=1 HK_OBJDUMP=90
check "the vignette is drawn (dark room: Idle Scale 2.2)" 'grep -E "^\[dump f90\] [0-9]+ bank=1 Vignette " $W/vignette/log | grep -q "sr=1 .*sc=(-\{0,1\}2.20"'

# Spore Shroom: focusing next to a Crawlid, the spore cloud damages it (DamageEffectTicker -> ExtraDamageable)
run spore "Tutorial_01 116 11" "120:;300:A;100:" HK_PD="equippedCharm_17,gotCharm_17,MPCharge=99,health=3"
check "the spore cloud hurts enemies" 'grep -q "extra damage (type 0) to Crawler" $W/spore/log'

# corpses that go off after landing: Volatile Mosskin gas (which hurts: a damages_hero FSM), Fungified Husk gas,
# Spiny Husk spines, the Aspid Mother's young
run mossgas "Fungus1_02 31 30.6" "700:" HK_KILLALL=10 HK_DMGTRACE=1
check "a Volatile Mosskin's corpse bursts into gas" 'grep -q "\[corpse [0-9]*\] Corpse_Mossman_Shaker explodes" $W/mossgas/log'
check "the Mosskin's gas hurts the Knight (damages_hero)" 'grep -q "Gas Hit Box .*hits the Knight (damages_hero)" $W/mossgas/log'
run fungas "Fungus2_10 14 14.6" "700:" HK_GOD=1 HK_KILLALL=60
check "a Fungified Husk's corpse bursts into gas" 'grep -q "\[corpse [0-9]*\] Corpse Zombie Fung A explodes" $W/fungas/log'
run spiny "Fungus3_22 13 17.6" "800:" HK_GOD=1 HK_KILLALL=400
check "a Spiny Husk's corpse shoots its spines" 'grep -q "\[corpse [0-9]*\] Corpse Garden Zombie bursts its spines" $W/spiny/log'
run aspid "Crossroads_19 40 34.5" "700:" HK_GOD=1 HK_KILLALL=60
check "an Aspid Mother's corpse lets out her young" 'grep -q "\[corpse [0-9]*\] Corpse Hatcher v2 releases" $W/aspid/log'

# Greenpath's thorn vines are long diagonal polygons: they hurt where the vine is, not across their whole bounding box
# (the Knight falls through the open air inside one's box before he lands in the thorns)
run thorns "Fungus1_09 30 12" "120:" HK_DMGTRACE=1
check "thorns hurt only where the vine is" '! grep -qE "^\[dmg ([0-9]|1[0-9])\] Thorn Collider" $W/thorns/log && grep -q "^\[dmg [0-9]*\] Thorn Collider" $W/thorns/log'

# Iselda's Bench Pin: the benches show on the map
run pins "Fungus1_01b 10 5" "200:" HK_PD="mapGreenpath=1,hasPinBench=1" HK_PINTRACE=1
check "the Bench Pin shows benches on the map" 'grep -q "^\[pin\] .* hasPinBench" $W/pins/log'
run nopins "Fungus1_01b 10 5" "200:" HK_PD="mapGreenpath=1" HK_PINTRACE=1
check "no bench pins without it" '! grep -q "^\[pin\] .* hasPinBench" $W/nopins/log'

# Fungal Wastes' purple bounce shrooms: a down-slash (pogo) on one sends the Knight up fast (25 up; a jump is 16.65)
run shroom "Fungus2_10 53.6 42" "20:;2:DOWN;3:DOWN+Y;40:DOWN;20:" HK_TRACE=1 HK_TRACEN=2
check "pogo off a bounce shroom" 'grep "^t=" $W/shroom/log | grep -qE "v=\([-0-9.]*,2[0-4]\.[0-9]+\)"'
run noshroom "Fungus2_10 53.6 42" "20:;2:DOWN;43:DOWN;20:" HK_TRACE=1 HK_TRACEN=2
check "no shroom bounce without the slash" '! grep "^t=" $W/noshroom/log | grep -qE "v=\([-0-9.]*,2[0-4]\.[0-9]+\)"'

# Options: Button Hints off (from the pause menu) hides the control lines and is saved in settings.txt
# the nail slash: Mark of Pride + Longnail swing the " M" slash at 1.4x the slash object's scale; Fury at 1 mask the red one
run slashfx "Town 120 11" "200:;1:Y;27:;1:Y;40:" HK_SLASHFX=1 HK_PD="gotCharm_13,equippedCharm_13,gotCharm_18,equippedCharm_18"
check "Mark of Pride + Longnail: the M slash, 1.4x bigger" 'grep -q "^\[slashfx\] SlashEffect M at .* scale -\?2\.24[12]," $W/slashfx/log && grep -q "^\[slashfx\] SlashEffectAlt M at .* scale -\?1\.76[0-9]," $W/slashfx/log'
run slashfury "Town 120 11" "200:;1:Y;40:" HK_SLASHFX=1 HK_PD="gotCharm_6,equippedCharm_6,health=1"
check "Fury of the Fallen at 1 mask: the red slash" 'grep -q "^\[slashfx\] SlashEffect\(Alt\)\? F at" $W/slashfury/log'

run hints "Town 120 11" "200:;1:START;30:;1:DOWN;10:;1:A;30:;1:DOWN;5:;1:DOWN;5:;1:DOWN;5:;1:RIGHT;30:;1:B;20:;1:START;100:"
check "Button Hints switches off from the pause menu and is saved" 'grep -qx "hints 0" $W/hints/sdmc/3ds/hk3ds/settings.txt'

# wall cling: the Knight's sideways move stopped up to 0.05 short of a wall (his contacts reach 0.03), so about one
# approach in three never touched it and he didn't cling; these two start offsets were such misses (right and left walls)
run clingR "Fungus2_14 46.84 25.5" "130:;30:RIGHT;1:RIGHT+B;25:RIGHT+B;80:RIGHT" HK_WALLTRACE=1 HK_PD=hasWalljump
check "wall cling on a right-hand wall (any approach)" 'grep -q "^\[wall\] .* sliding=1" $W/clingR/log'
run clingL "Tutorial_01 58.16 23.5" "130:;30:LEFT;1:LEFT+B;25:LEFT+B;80:LEFT" HK_WALLTRACE=1 HK_PD=hasWalljump
check "wall cling on a left-hand wall (any approach)" 'grep -q "^\[wall\] .* sliding=1" $W/clingL/log'

# the City bridge (Fungus2_21): the lever enables "Bridge Collider 1", exported only because the lever refers to it
run bridge "Fungus2_21 67.8 13.5" "130:;20:;1:Y;150:;400:LEFT" HK_HEROTRACE=1
check "the bridge holds the Knight after the lever" 'grep -qE "^\[hero\] x=2[3-9]\.[0-9]+ y=12\." $W/bridge/log'
run nobridge "Fungus2_21 67.8 13.5" "130:;20:;1:;150:;400:LEFT" HK_HEROTRACE=1
check "no bridge before the lever" '! grep -qE "^\[hero\] x=2[3-9]\.[0-9]+ y=12\." $W/nobridge/log'

# thorn vines with more than 4 polygons on one object (Fungus2_21 has 11): the ones past the 4th hurt too
run thorns9 "Fungus2_21 63.45 17.77" "140:" HK_DMGTRACE=1
check "the 9th thorn polygon of Fungus2_21 hurts" 'grep -q "^\[dmg [0-9]*\] Thorn Collider" $W/thorns9/log'

# a fallen stalactite's dust trail stops emitting when it lands (it smoked there for good)
run staltrail "Tutorial_01 58.5 48" "130:;20:RIGHT;700:" HK_PTCTRACE=2
check "the stalactite trail stops after landing" 'grep "Dust Trail" $W/staltrail/log | tail -1 | grep -q "emit 0 alive 0"'

# footsteps: one looping run sound while the Knight runs, stopped when he stops (one-shots every 0.55 s echoed)
run steps "Crossroads_04 120 3" "130:;60:RIGHT;60:" HK_STEPTRACE=1
check "one footstep loop per run" '[ "$(grep -c "^\[steps\] none -> run" $W/steps/log)" = 1 ] && [ "$(grep -c "^\[steps\] run -> none" $W/steps/log)" = 1 ]'

# Fungal Wastes floaters (Funglings, Fungoons) wake: their EnemyWakeRegion was exported as an empty FSM
run fwwake "Fungus2_03 56 17" "200:"
check "Funglings wake when the Knight comes near" 'grep -q "Fungoon Baby[^/]*/Fungoon baby: Sleep -> Wake" $W/fwwake/log'

# the Hunter's Journal: the Inventory's third pane once the Hunter has given it, listing what's been killed
run journal "Town -1 -1" "150:;2:SELECT;30:;2:R;30:;2:R;60:" HK_JOURNALTRACE=1 HK_PD="hasJournal,killedCrawler,killedBuzzer,newDataBuzzer,killedMawlek"
check "the Journal pane lists the killed creatures (the Shade shares the Crawlid's entry, as in the game)" 'grep -q "^\[journal\] 4 of 170 entries listed, first new 1" $W/journal/log'

# King's Pass's Secret Mask (turned 90 degrees, scaled unevenly) covers only the hidden area left of the opening shaft:
# with its scales composed per axis it came out over the shaft, black boxes around the falling Knight
run kpfall "Tutorial_01 -1 -1" "200:" HK_MASKTRACE=1
check "no secret mask over the opening fall" '! grep -q "^\[maskdraw\] Secret_Mask" $W/kpfall/log'

# the Hunter counts the Journal (GameManager.CountJournalEntries): an unfinished one gets his usual talk, not the Mark
run hunter "Fungus1_08 46.8 39.8" "150:;1:UP;20:;1:A;20:;1:A;20:;1:A;100:" HK_PD="metHunter,hasJournal,hunterRoared,killedCrawler"
check "the Hunter doesn't offer his Mark for an unfinished Journal" 'grep -q "Conversation Control: Convo Choice -> Convo 1" $W/hunter/log && ! grep -q "Convo Choice -> Completed" $W/hunter/log'

# a save given the Mark early (before v1.0.23) loads without it, and the Hunter's hut floor stays in place
mkdir -p "$W/hmark/sdmc/3ds/hk3ds"; ln -s "${HK_ROMFS:-$H/romfs}" "$W/hmark/romfs"
printf 'HK3DS2\nFungus1_08\nleft1\n5 0 0\n- 0.00 0.00 0\nF 0\nPT 0\nB hasJournal 1\nB metHunter 1\nB hasHuntersMark 1\nB killedHunterMark 1\nI killsHunterMark 0\nB hunterRewardOffered 1\nB pbi:Fungus1_08:Shiny|Item|HunterMark 1\nFungus1_08\n' > "$W/hmark/sdmc/3ds/hk3ds/save1.dat"
(cd "$W/hmark" && env HK_FAST=1 HK_FSMTRACE=1 HK_SCRIPT="150:;1:A;40:;1:A;30:;100:" HK_OUT=shots timeout 600 "${HK_HOST:-$H/host/hk3ds_host}" > log 2>&1)
check "an early Hunter's Mark is taken back on loading" 'grep -q "Hunter.s Mark given early" $W/hmark/sdmc/3ds/hk3ds/log.txt && ! grep -q "break_floor_grass/FSM: Check -> Destroy" $W/hmark/log'

# a battle scene opens once its one enemy dies: the enemy's HealthManager sends KILLED to "sendKilledToName" (the Soul
# Twister's gate in Ruins1_09 stayed shut, issue #40), and the room remembers it after the Knight leaves and comes back
run r109 "Ruins1_09 31.3 26" "2400:" HK_GOD=1 HK_AUTOFIGHT=1 HK_GOTO="1000:Ruins1_05:right1,1400:Ruins1_09:left1"
check "the Soul Twister's gate opens when he dies, and stays open" 'grep -q "Battle Scene/Battle Control: Enemy Killed -> Open" $W/r109/log && grep -q "Battle Scene/Battle Control: Init -> Activated" $W/r109/log'

# the City lift: its Hero Check writes "Control Lever", the lever's FSM is "Call Lever" (PlayMaker falls back to the
# object's first FSM); without it the lever never moved the lift
run lift "Crossroads_49b 16 7" "30:;1:LEFT;20:;3:Y;400:" HK_GOD=1 HK_PD="cityLift1=1"
check "hitting the lift's lever takes the lift up" 'grep -q "elev_main/Lift Move: Idle -> Close" $W/lift/log && grep -q "enter_room(Crossroads_49, elev_entrance)" $W/lift/log'

# picking up Desolate Dive: its cutscene is found next to the item under "Quake Real Parent", a plain grouping object
# the export used to leave out (the Knight froze with the item taken)
run quake "Ruins1_24 21 12.5" "60:;22:RIGHT;15:B;600:;1:A;100:;1:A;200:" HK_GOD=1 HK_PD="mageLordDefeated=1"
check "Desolate Dive's pickup plays through and gives control back" 'grep -q "Knight Get Quake/Get Quake: Get Up -> Regain Control" $W/quake/log'

# Crystal Heart from a wall, on either side (its wall checks look behind the Knight, at the wall: issue #44), and only
# on letting go (the button's held state wasn't read, so a charge fired by itself)
run sdl "Mines_35 10 10" "20:;20:LEFT;22:LEFT;80:LEFT+ZL;20:;60:" HK_GOD=1 HK_FINDWALL=L HK_PD="hasSuperDash=1" HK_TP="20:wall"
run sdr "Mines_35 10 10" "20:;20:RIGHT;22:RIGHT;80:RIGHT+ZL;20:;60:" HK_GOD=1 HK_FINDWALL=R HK_PD="hasSuperDash=1" HK_TP="20:wall"
f1=$(grep -m1 "Superdash: Wall Charge -> Wall Charged" $W/sdl/log | sed 's/^\[fsm \([0-9]*\)\].*/\1/'); f2=$(grep -m1 "Superdash: Wall Charged -> Direction Wall" $W/sdl/log | sed 's/^\[fsm \([0-9]*\)\].*/\1/')
check "Crystal Heart charges on a left wall and launches on release ($f1 -> $f2)" '[ -n "$f1" ] && [ -n "$f2" ] && [ "$f2" -gt "$f1" ] && grep -q "Superdash: Direction Wall -> Right" $W/sdl/log'
check "Crystal Heart charges on a right wall too" 'grep -q "Superdash: Wall Charge -> Wall Charged" $W/sdr/log && grep -q "Superdash: Direction Wall -> Left" $W/sdr/log'

# the shade appears at the room's Shade Marker closest to where the Knight fell (Soul Master's: up on the left ledge)
run shade "Ruins1_24 21 12.5" "500:" HK_PD="mageLordDefeated=1" HK_DIE=30
check "the shade goes to the room's shade marker" 'grep -q "shade: Ruins1_24 52.5 43.7" $W/shade/sdmc/3ds/hk3ds/log.txt'

# the Crystal Guardian's bench is switched off until he's beaten (his arena hides "RestBench": issue #49)
run cgb "Mines_18 30 11.5" "40:;1:UP;120:" HK_GOD=1 HK_HEROTRACE=1
run cgb2 "Mines_18 30 11.5" "40:;1:UP;120:" HK_GOD=1 HK_HEROTRACE=1 HK_PD="killedMegaBeamMiner=1"
check "the Crystal Guardian's bench can't be used while he's there, and can after" '! grep -q "ctl=1" $W/cgb/log && grep -q "ctl=1" $W/cgb2/log'

# spare soul: what the vessel can't hold goes to the spare vessels and pours back once soul is spent (issue #47)
run vessel "Crossroads_01 10 10" "150:" HK_GOD=1 HK_SOUL=40 HK_PD="MPReserveMax=66,MPReserve=50" HK_SOULTRACE=1
check "spare soul pours back into the vessel" 'grep -q "\[soul\] reserve 0, soul 90" $W/vessel/log'


# props on the Interactive Object layer (barrels, poles, lamps) don't push the Knight back when slashed (#53): NailSlash
# only recoils off enemies; a down-slash still bounces off the props (the pogo)
run propslash "Crossroads_01 19.6 10.5" "60:;2:RIGHT;20:;1:Y;40:;1:Y;40:" HK_HEROTRACE=1 HK_SLASHTRACE="brk_barrel"
check "slashing a barrel doesn't push the Knight back" 'grep -q "brk_barrel.*touch 1" $W/propslash/log && ! grep -q "rc=\(10\|01\)" $W/propslash/log'
run proppogo "Crossroads_01 21.65 13" "20:;2:DOWN;3:DOWN+Y;40:DOWN;20:" HK_HEROTRACE=1
check "a down-slash still bounces off a barrel" 'grep "^\[hero" $W/proppogo/log | grep -q "vy=11\."'
# a down-slash bounces off the hero-attack layer too: Crystal Peak's crystals, below the Pale Ore (#63)
run crystalpogo "Mines_34 141.5 22" "20:;2:DOWN;3:DOWN+Y;40:DOWN;20:" HK_HEROTRACE=1 HK_GOD=1
check "pogo off Crystal Peak's crystals" 'grep "^\[hero" $W/crystalpogo/log | grep -q "vy=11\."'
# Crystal Heart through a side exit: noted as the Knight leaves, started again as he enters the next room (#59)
run sdexit "Crossroads_01 94.5 14" "80:;5:RIGHT;70:ZL;400:" HK_PD="hasSuperDash=1" HK_KILLALL=1
check "Crystal Heart carries on into the next room" 'grep -q "Knight/Superdash: Inactive -> Enter Super Dash" $W/sdexit/log && grep -q "Knight/Superdash: Enter Velocity -> Dashing" $W/sdexit/log'
# a save from before v1.2.5 with the Soul Twister dead but his arena not done: the arena hears KILLED, its gate opens
run r109dead "Ruins1_09 31.3 26" "600:" HK_GOD=1 HK_PD="pbs:Ruins1_09:Mage=1"
check "an old save's dead Soul Twister lets his arena open" 'grep -q "Battle Scene/Battle Control: Enemy Killed -> Open" $W/r109dead/log'
# Great Slash: the charge is still there when the Nail Arts script checks it on letting go (#60)
run gslash "Crossroads_01 96 14" "80:;120:Y;100:" HK_PD="hasNailArt=1,hasDashSlash=1" HK_KILLALL=1
check "a charged nail gives the Great Slash" 'grep -q "Knight/Nail Arts: Right -> G Slash" $W/gslash/log'
# vessel fragments taken before v1.2.6 give their spare vessels when the save loads (#58)
mkdir -p "$W/vfrag/sdmc/3ds/hk3ds"; ln -s "${HK_ROMFS:-$H/romfs}" "$W/vfrag/romfs"
printf 'HK3DS2\nCrossroads_01\nleft1\n5 0 0\n- 0.00 0.00 0\nF 0\nPT 0\nB pbi:Fungus1_13:Vessel|Fragment 1\nB pbi:Crossroads_37:Vessel|Fragment 1\nB vesselFragStagNest 1\nB slyVesselFrag1 1\nI vesselFragments 1\nCrossroads_01\n' > "$W/vfrag/sdmc/3ds/hk3ds/save1.dat"
(cd "$W/vfrag" && env HK_FAST=1 HK_SCRIPT="150:;1:A;40:;1:A;30:;100:" HK_OUT=shots timeout 600 "${HK_HOST:-$H/host/hk3ds_host}" > log 2>&1)
check "vessel fragments from an old save give their spare vessel" 'grep -q "save: 4 vessel fragments taken, spare soul 0 -> 33" $W/vfrag/sdmc/3ds/hk3ds/log.txt'

# the City lift brings the Knight up into Crossroads_49 and he stays on it, also at 30 fps (#48)
run liftarrive "Crossroads_47 10 10" "1200:" HK_GOTO="100:Crossroads_49:elev_entrance" HK_PD="cityLift1=1,liftArrival=1" HK_HEROTRACE=1 HK_GOD=1 HK_FPS=30
check "the City lift brings the Knight up and he stays on it" 'grep "^\[hero\]" $W/liftarrive/log | tail -1 | grep -qE " y=15[89]\."'

# a bench takes Up from the Circle Pad too (#66)
run benchcp "Crossroads_30 35.5 5.3" "100:;14:RIGHT;40:;8:PUP;200:" HK_HEROTRACE=1
check "sitting on a bench with the Circle Pad" 'grep "^\[hero\]" $W/benchcp/log | tail -1 | grep -q "x=37.94 .* ctl=1"'
# Thorns of Agony: the recoil's end tells the charm's script, which hits back (#64)
run thorns "Ruins1_01 86 18.5" "700:" HK_PD="equippedCharm_12=1,gotCharm_12=1,maxHealthBase=9,maxHealth=9,health=9" HK_FSMTRACE=1
check "Thorns of Agony hits back" 'grep -q "Thorn Counter: Set Thorn Scale -> Counter" $W/thorns/log && grep -q "^\[hit [0-9]*\] Ruins Sentry 1 dmg=" $W/thorns/log'
# Iselda's markers: the tray on the bottom screen's map places one, kept in the save (#64)
run mkbench "Crossroads_30 35.5 5.3" "60:;3:TOUCH;20:;3:TOUCH;20:;14:RIGHT;40:;8:PUP;200:" HK_PD="mapCrossroads=1,hasMarker_b=1,spareMarkers_b=6" HK_TOUCH="301,14;160,140"
check "a map marker placed and saved" 'grep -q "^I placedMarkers_b 1$" $W/mkbench/sdmc/3ds/hk3ds/save1.dat && grep -q "^I spareMarkers_b 5$" $W/mkbench/sdmc/3ds/hk3ds/save1.dat'
# Uumuu: his multi-zap patterns are found by tag in the room (they show), and the boss scene's particles use its own sheet (#65)
run uumuu "Fungus3_archive_02 52 104" "1500:" HK_GOD=1 HK_AUTOFIGHT=1 HK_DRAWLOG="Anim" HK_PTCDRAW="Pt Attack"
check "Uumuu's multi-zap shows" 'grep -q "^\[draw f[0-9]*\] Anim at" $W/uumuu/log'
check "Uumuu's lightning drawn from its own scene's tiles" 'test "$(grep "^\[ptcdraw\] Pt Attack" $W/uumuu/log | grep -o "([0-9]*x[0-9]*)" | sort -u | wc -l)" = 1'

# the Dreamers' plaque: the inscription, the Dreamers' scene, then the dream ("Dream_NailCollection", stored as
# Dream_Nailcollection: a scene asked for in another case, #68 #70)
run dreamers "RestingGrounds_04 55.9 6" "150:;2:UP;800:;2:A;400:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;2:A;90:;600:"
check "the Dreamers take the Knight into the dream" 'grep -q "enter_room(Dream_Nailcollection, door_dreamReturn)" $W/dreamers/log && grep -q "room Dream_Nailcollection: objects ok" $W/dreamers/sdmc/3ds/hk3ds/log.txt'

# a Desolate Dive cut short (Spell Control's LEAVING SCENE, as a room change or the watchdog sends it) leaves the Knight
# open to enemies again: ResetQuakeDamage (#71)
run divecancel "Ruins1_01 60 12" "40:;3:DOWN+A;300:" HK_PD="quakeLevel=1,MPCharge=99" HK_HEROTRACE=1 HK_SENDEV="45:Knight:LEAVING SCENE"
check "a cut-short dive leaves no invincibility" 'grep "^\[hero\]" $W/divecancel/log | tail -1 | grep -q " dm=0 "'
# Hornet 2's barbs: the nail knocks them loose (TinkEffect's BLOCKED HIT), and they go (#71)
run barbs "Deepnest_East_Hornet 26 27" "40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;2:A;40:;140:;2:RIGHT+Y;10:;2:RIGHT+Y;10:;2:RIGHT+Y;10:;2:RIGHT+Y;10:;2:RIGHT+Y;10:;2:RIGHT+Y;10:;2:RIGHT+Y;10:;2:RIGHT+Y;10:;2:RIGHT+Y;10:;2:RIGHT+Y;10:;300:" HK_GOD=1 HK_SENDEV="600:Barb Region:SPAWN3" HK_TP="1380:26.7,32.4;1382:26.7,32.4;1384:26.7,32.4;1386:26.7,32.4;1388:26.7,32.4;1390:26.7,32.4;1392:26.7,32.4;1394:26.7,32.4;1396:26.7,32.4;1398:26.7,32.4;1400:26.7,32.4;1402:26.7,32.4;1404:26.7,32.4;1406:26.7,32.4;1408:26.7,32.4;1410:26.7,32.4;1412:26.7,32.4;1414:26.7,32.4;1416:26.7,32.4;1418:26.7,32.4;1420:26.7,32.4;1422:26.7,32.4;1424:26.7,32.4;1426:26.7,32.4;1428:26.7,32.4;1430:26.7,32.4;1432:26.7,32.4;1434:26.7,32.4;1436:26.7,32.4;1438:26.7,32.4;1440:26.7,32.4;1442:26.7,32.4;1444:26.7,32.4;1446:26.7,32.4;1448:26.7,32.4;1450:26.7,32.4;1452:26.7,32.4;1454:26.7,32.4;1456:26.7,32.4;1458:26.7,32.4;1460:26.7,32.4;1462:26.7,32.4;1464:26.7,32.4;1466:26.7,32.4;1468:26.7,32.4;1470:26.7,32.4;1472:26.7,32.4;1474:26.7,32.4;1476:26.7,32.4;1478:26.7,32.4;1480:26.7,32.4;1482:26.7,32.4;1484:26.7,32.4;1486:26.7,32.4;1488:26.7,32.4;1490:26.7,32.4;1492:26.7,32.4;1494:26.7,32.4;1496:26.7,32.4;1498:26.7,32.4;1500:26.7,32.4;1502:26.7,32.4;1504:26.7,32.4;1506:26.7,32.4;1508:26.7,32.4;1510:26.7,32.4;1512:26.7,32.4;1514:26.7,32.4;1516:26.7,32.4;1518:26.7,32.4;1520:26.7,32.4;1522:26.7,32.4;1524:26.7,32.4;1526:26.7,32.4;1528:26.7,32.4;1530:26.7,32.4;1532:26.7,32.4;1534:26.7,32.4;1536:26.7,32.4;1538:26.7,32.4;1540:26.7,32.4;1542:26.7,32.4;1544:26.7,32.4;1546:26.7,32.4;1548:26.7,32.4;1550:26.7,32.4;1552:26.7,32.4;1554:26.7,32.4;1556:26.7,32.4;1558:26.7,32.4;1560:26.7,32.4" HK_FSMTRACE=1
check "the nail knocks Hornet's barbs loose" 'grep -q "Hornet Barb/Control: Barb -> Hit" $W/barbs/log && grep -q "Hornet Barb/Control: Land -> Recycle Pause" $W/barbs/log'

echo "$fails failed"; rm -rf "$W"
exit $fails
