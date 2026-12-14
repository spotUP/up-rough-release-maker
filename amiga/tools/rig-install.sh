#!/bin/bash
# usage: UPTERM_RIG=<n> amiga/tools/rig-install.sh [upmcc-build-dir] [packer-build-dir]
# Installs the up-mcc classes and the packer on a fresh vtcon rig and starts one instance.
# Creates the drawers a clean rig lacks (Packer, groups, ENV and ENVARC UP-MCC) and seeds every group drawer in amiga/scratch-rig/groups.
set -u
A="$(cd "$(dirname "$0")/.." && pwd)"
U="$(cd "${1:-$A/build/upmcc}" && pwd)"; B="$(cd "${2:-$A/build/m68k-am}" && pwd)"  # absolute: the script cd's away below
: "${UPTERM_RIG:?set UPTERM_RIG to your rig number}"
[ -f "$U/dist/UP-MCC/Fonts/Inter-Regular.ttf" ] || { echo "no $U/dist/UP-MCC: build up_mcc_dist first (themes + font come from it)" >&2; exit 2; }
cd /Users/spot/Code/UP-Term/vtcon/tools/rig || exit 1
P="python3 ami.py"
# a down rig makes every put fail quietly: stop before installing anything
timeout 12 $P ping >/dev/null 2>&1 || { echo "rig $UPTERM_RIG not answering; start it first" >&2; exit 2; }
fail=0
# one exec per dir: makedir aborts the rest of its chain when a dir exists
G="${RIG_GROUPS:-$(cd "$A/scratch-rig/groups" && ls -d */ | tr -d /)}"  # RIG_GROUPS="uprough xinnovations" installs only real groups
for d in DH0:Packer DH0:Packer/Fonts DH0:Packer/Fonts/TopazPro DH0:Packer/groups $(for g in $G; do echo DH0:Packer/groups/$g; done) ENVARC:UP-MCC ENV:UP-MCC; do $P exec "makedir $d" >/dev/null 2>&1; done
# AmiSSL: for the packer's TLS (same line as RIG_LIBS in UP-Term vtcon rig.py); a fresh rig has none after go
$P exec "Assign >NIL: AmiSSL: DH0:AmiSSL" >/dev/null 2>&1
# quit every running packer and flush: MUI keeps the old .mcc in memory, so a new instance would reuse it
for i in 1 2 3 4; do timeout 20 $P rexx "address 'RLSDROP.1'; 'QUIT'" 2>&1 | grep -q '^rc 10' && break; sleep 2; done
# an old build has no ARexx port (rc 10): Ctrl-C each packer-cli CLI found by Status (only that command name, nothing else)
for n in $(timeout 20 $P exec "status" 2>&1 | awk '/packer-cli/ {print $2}' | tr -d ':'); do $P exec "break $n C" >/dev/null 2>&1; done
sleep 2
$P exec "avail flush >NIL:" >/dev/null 2>&1
for f in "$U"/UP-*.mcc; do $P put "$f" "MUI:Libs/mui/$(basename "$f")" >/dev/null || { echo "put fail $f"; fail=1; }; done
# OpenMUI prefs skips MUI:Libs when it holds a different muimaster.library (zune.c real_mui_libs), so the .mcp goes to LIBS:MUI.
$P put "$U/UP-MCC.mcp" VTCX:ixp6/mui/UP-MCC.mcp >/dev/null || { echo "put fail UP-MCC.mcp"; fail=1; }
$P put "$U/up-mcc.library" VTCX:ixp6/up-mcc.library >/dev/null || { echo "put fail up-mcc.library"; fail=1; }
for t in Dark Light; do for d in ENVARC:UP-MCC ENV:UP-MCC; do $P put "$U/dist/UP-MCC/Themes/$t.theme" "$d/$t.theme" >/dev/null || { echo "put fail $d/$t.theme"; fail=1; }; done; done
# OpenMUI theme files (visible names "Up Rough Dark/Light" and their "Lowres" variants); needs the Themes drawer in both ENVARC: and ENV:
TH="$(mktemp -d)"
for d in ENVARC:OpenMUI ENVARC:OpenMUI/Themes ENV:OpenMUI ENV:OpenMUI/Themes; do $P exec "makedir $d" >/dev/null 2>&1; done
for t in Dark Light; do
  python3 "$A/tools/theme2prefs.py" --theme "Up Rough $t" "$U/dist/UP-MCC/Themes/$t.theme" "$TH/Up Rough $t.prefs" || { echo "theme2prefs $t failed"; fail=1; continue; }
  python3 "$A/tools/theme2prefs.py" --tier low --theme "Up Rough $t Lowres" "$U/dist/UP-MCC/Themes/$t.theme" "$TH/Up Rough $t Lowres.prefs" || { echo "theme2prefs $t Lowres failed"; fail=1; continue; }
  for n in "$t" "$t Lowres"; do
    for d in ENVARC:OpenMUI/Themes ENV:OpenMUI/Themes; do $P put "$TH/Up Rough $n.prefs" "$d/Up Rough $n.prefs" >/dev/null || { echo "put fail Up Rough $n.prefs"; fail=1; }; done
  done
done
rm -rf "$TH"
$P put "$U/dist/UP-MCC/Fonts/Inter-Regular.ttf" FONTS:Inter-Regular.ttf >/dev/null
# Inter bitmap font (amiga/fonts, from amiga/tools/ttf2amigafont.py) for OpenMUI themes: FONTS:Inter.font + FONTS:Inter/<size>
$P exec "makedir FONTS:Inter" >/dev/null 2>&1
$P put "$A/fonts/Inter.font" FONTS:Inter.font >/dev/null || { echo "put fail Inter.font"; fail=1; }
for z in 11 13 15 17; do $P put "$A/fonts/Inter/$z" FONTS:Inter/$z >/dev/null || { echo "put fail Inter/$z"; fail=1; }; done
# every group in scratch-rig; a group without file_id.diz gets a one-line one so Preview can read it
for g in $G; do
  for f in "$A"/scratch-rig/groups/$g/*; do $P put "$f" "DH0:Packer/groups/$g/$(basename "$f")" >/dev/null; done
  [ -f "$A/scratch-rig/groups/$g/file_id.diz" ] || $P exec "echo \"$g release\" >DH0:Packer/groups/$g/file_id.diz" >/dev/null 2>&1
done
# Topaz Pro 16 for the NFO preview on RTG screens, opened as PROGDIR:Fonts/TopazPro.font
$P put "$A/fonts/TopazPro.font" DH0:Packer/Fonts/TopazPro.font >/dev/null && $P put "$A/fonts/TopazPro/16" DH0:Packer/Fonts/TopazPro/16 >/dev/null && $P put "$A/fonts/LICENSE" DH0:Packer/Fonts/LICENSE >/dev/null || { echo "put fail TopazPro font"; fail=1; }
$P put "$B/packer-cli" DH0:Packer/packer-cli >/dev/null || { echo "put fail packer-cli"; fail=1; }
$P exec "run >NIL: <NIL: DH0:Packer/packer-cli ; echo started" 2>&1 | tail -1
sleep 10
if timeout 12 $P ping >/dev/null 2>&1; then echo ALIVE; else echo FROZEN; exit 1; fi
exit $fail
