#!/usr/bin/env bash
# usage: amiga/tools/release-lha.sh [--private] [packer-build-dir] [upmcc-build-dir]
# Packs the Amiga Release Dropper as an LHA on ~/Desktop (RELEASE_OUT overrides):
#   Up_Rough_Release_Dropper_-_Amiga[_-_private].lha
#     ReleaseDropper/ReleaseDropper   (packer-cli)
#     ReleaseDropper/ReleaseDropper.info (tool icon from the app's disk SVG, stack 49152)
#     ReleaseDropper/groups/<id>/    (--private only: app/private-profiles, keys included)
#     ReleaseDropper/UP-MCC/         (up_mcc_dist output with its Installer script)
#     ReleaseDropper/OpenMUI/        (upstream OpenMUI v1.0 release, with its Install script and licences; its UP- classes replaced by ours)
#     ReleaseDropper/Fonts/          (Topaz Pro 16 bitmap font for the NFO preview on RTG screens, from amiga/fonts, with its MIT LICENSE)
#     ReleaseDropper/UP-MCC/GadgetSkin/ (amiga/gadgetskin/GadgetSkin, its SYS:WBStartup start icon, the .gsk packer; no skin)
#     ReleaseDropper/README, INSTALL.txt
# OpenMUI: OPENMUI_LHA=<path> or a cached `gh release download` into amiga/build/openmui/<tag>, sha256 pinned below.
# Builds nothing: build packer-cli and up_mcc_dist first. Keys never go to public CI,
# so the private archive is made here only.
set -euo pipefail

PRIVATE=0
[ "${1:-}" = "--private" ] && { PRIVATE=1; shift; }
A="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$(cd "$A/.." && pwd)"
B="${1:-$A/build/m68k-am}"; U="${2:-$A/build/upmcc}"
OUT="${RELEASE_OUT:-$HOME/Desktop}"
command -v lha >/dev/null || { echo "lha not found (brew install lha)" >&2; exit 1; }
for t in python3 rsvg-convert magick; do
  command -v "$t" >/dev/null || { echo "$t not found (icon needs python3, librsvg, imagemagick)" >&2; exit 1; }
done
[ -x "$B/packer-cli" ] || { echo "no $B/packer-cli: build it first" >&2; exit 1; }
[ -f "$U/dist/UP-MCC/Install-UP-MCC" ] || { echo "no $U/dist/UP-MCC: build up_mcc_dist first" >&2; exit 1; }
[ -x "$A/gadgetskin/GadgetSkin" ] || { echo "no $A/gadgetskin/GadgetSkin: make -C amiga/gadgetskin first" >&2; exit 1; }

# OpenMUI (no-keyfile MUI replacement), verified by hash. Pinned to spotUP/openmui release up-release-20261208b
# (d5733f65: up-release-20261208 + d77b9a7b, the Prefs Test/Use Guru #80000004 fix when a config change closes windows).
OPENMUI_TAG=up-release-20261208b
OPENMUI_ASSET=OpenMUI-1.1b4-2026.12.08-amigaos3-m68k.lha
OPENMUI_SHA=08eb013a3bce728f88352a17ec35efbd8a48f6ef630c50cc16409def08bf5b8b
OPENMUI_LHA="${OPENMUI_LHA:-$A/build/openmui/$OPENMUI_TAG/$OPENMUI_ASSET}"  # per tag: releases reuse asset names
if [ ! -f "$OPENMUI_LHA" ]; then
  command -v gh >/dev/null || { echo "no $OPENMUI_LHA and gh not found" >&2; exit 1; }
  mkdir -p "$(dirname "$OPENMUI_LHA")"
  gh release download "$OPENMUI_TAG" -R spotUP/openmui -p "$OPENMUI_ASSET" -O "$OPENMUI_LHA"
fi
[ "$(shasum -a 256 "$OPENMUI_LHA" | cut -d' ' -f1)" = "$OPENMUI_SHA" ] || { echo "$OPENMUI_LHA: sha256 mismatch (pinned $OPENMUI_SHA)" >&2; exit 1; }

STAGE=$(mktemp -d); trap 'rm -rf "$STAGE"' EXIT
D="$STAGE/ReleaseDropper"
mkdir -p "$D/groups"
cp "$B/packer-cli" "$D/ReleaseDropper"
python3 "$A/tools/mkicon.py" "$ROOT/tauri/src-tauri/icons/icon.svg" "$D/ReleaseDropper.info" --stack 49152
cp -R "$U/dist/UP-MCC" "$D/UP-MCC"
# Up Rough OpenMUI themes, with their own installer: theme files for ENVARC:OpenMUI/Themes (the OpenMUI preferences lay
# the picked one under the global settings, creep-ltx/openmui 8bc63e57) and the global.prefs the preferences write for
# "Up Rough Dark" with no settings of the user's own (used only when there are none). Never a full-colour global.prefs.
R="$D/UpRoughTheme"
mkdir -p "$R/Themes" "$R/global"
# "Lowres" variants (--tier low): topaz 8 and the up-mcc tight-tier sizes for native AGA/ECS screens; the installer picks one per screen.
for t in Dark Light; do
  python3 "$A/tools/theme2prefs.py" --theme "Up Rough $t" "$D/UP-MCC/Themes/$t.theme" "$R/Themes/Up Rough $t.prefs" || exit 1
  python3 "$A/tools/theme2prefs.py" --tier low --theme "Up Rough $t Lowres" "$D/UP-MCC/Themes/$t.theme" "$R/Themes/Up Rough $t Lowres.prefs" || exit 1
done
python3 "$A/tools/theme2prefs.py" --global "Up Rough Dark" "$D/UP-MCC/Themes/Dark.theme" "$R/global/Up Rough Dark.prefs" || exit 1
python3 "$A/tools/theme2prefs.py" --tier low --global "Up Rough Dark Lowres" "$D/UP-MCC/Themes/Dark.theme" "$R/global/Up Rough Dark Lowres.prefs" || exit 1
cp "$A/tools/Install-Up-Rough-Theme" "$R/"
cp "$A/README.md" "$D/README"
OM=$(mktemp -d "$STAGE/om.XXXXXX")
(cd "$OM" && lha -xq "$OPENMUI_LHA")
[ -f "$OM/OpenMUI/Install" ] && [ -f "$OM/OpenMUI/LICENSE" ] || { echo "OpenMUI archive layout unexpected" >&2; exit 1; }
cp -R "$OM/OpenMUI" "$D/OpenMUI"
# Workbench icons: OpenMUI's own drawer icon for the three install drawers, Installer project icons for our two scripts
[ -f "$OM/OpenMUI.info" ] || { echo "OpenMUI archive has no OpenMUI.info drawer icon" >&2; exit 1; }
for d in OpenMUI UP-MCC UpRoughTheme; do cp "$OM/OpenMUI.info" "$D/$d.info"; done
for s in UP-MCC/Install-UP-MCC:UP-MCC UpRoughTheme/Install-Up-Rough-Theme:Up-Rough-Theme; do
  python3 "$A/tools/mkicon.py" "$ROOT/tauri/src-tauri/icons/icon.svg" "$D/${s%%:*}.info" --stack 16384 \
    --default-tool installer --tooltype MINUSER=NOVICE --tooltype "APPNAME=${s##*:}" --tooltype "LOGFILE=RAM:Install-${s##*:}.log"
done
# The OpenMUI archive bundles older UP- classes that its Install copies to LIBS:MUI; ship ours instead
# (OpenMUI 1.1b4 and later move them to OpenMUI Extras, which we do not ship: then nothing matches)
for f in "$D/OpenMUI/Libs/MUI"/UP-*; do
  [ -e "$f" ] || continue
  n=$(basename "$f")
  [ -f "$D/UP-MCC/Libs/mui/$n" ] || { echo "no UP-MCC/Libs/mui/$n to replace OpenMUI's copy" >&2; exit 1; }
  cp "$D/UP-MCC/Libs/mui/$n" "$f"
done
# Same for its up-mcc.library: one copy in the archive, the one these classes were built with
[ -f "$D/OpenMUI/Libs/up-mcc.library" ] && { cp "$D/UP-MCC/Libs/up-mcc.library" "$D/OpenMUI/Libs/up-mcc.library" || exit 1; }
# And its bundled Up Rough themes (its Install copies them to ENVARC: first), so both installers lay down the same files
for t in Dark Light; do
  [ -f "$D/OpenMUI/Themes/OpenMUI/Up Rough $t.prefs" ] && { cp "$R/Themes/Up Rough $t.prefs" "$D/OpenMUI/Themes/OpenMUI/" || exit 1; }
  [ -f "$D/OpenMUI/Themes/UP-MCC/$t.theme" ] && { cp "$D/UP-MCC/Themes/$t.theme" "$D/OpenMUI/Themes/UP-MCC/" || exit 1; }
done
# PROGDIR:Fonts: the NFO preview opens it by path on RTG screens, so nothing goes to FONTS:
mkdir -p "$D/Fonts"
cp -R "$A/fonts/TopazPro.font" "$A/fonts/TopazPro" "$D/Fonts/"
cp "$A/fonts/LICENSE" "$D/Fonts/LICENSE"
# Inter bitmap font for the OpenMUI themes: Install-UP-MCC reads UP-MCC/Fonts/Inter.font and Inter/ and copies them to FONTS:
mkdir -p "$D/UP-MCC/Fonts"
cp -R "$A/fonts/Inter.font" "$A/fonts/Inter" "$D/UP-MCC/Fonts/"
cp "$A/fonts/LICENSE.Inter" "$D/Fonts/LICENSE.Inter"
# GadgetSkin: Install-UP-MCC copies it to C: and the start script + icon to SYS:WBStartup (runs after all of
# S:User-Startup, so UP-Term's Patina-Pens block cannot overwrite its frame pens). It is a Shell program
# (ReadArgs, Printf), so IconX gives it a CLI and Run detaches it. No skin ships: no Up Rough art exists yet.
G="$D/UP-MCC/GadgetSkin"
mkdir -p "$G/WBStartup"
cp "$A/gadgetskin/GadgetSkin" "$A/tools/gadgetskin_pack.py" "$G/"
printf '%s\n' '; Starts GadgetSkin when a skin is installed (make one with gadgetskin_pack.py)' \
  'If EXISTS ENV:Sys/GadgetSkin.gsk' '  Run >NIL: C:GadgetSkin' 'EndIf' > "$G/WBStartup/GadgetSkin"
python3 "$A/tools/mkicon.py" "$ROOT/tauri/src-tauri/icons/icon.svg" "$G/WBStartup/GadgetSkin.info" --stack 4096 \
  --default-tool C:IconX --tooltype WINDOW=NIL: --tooltype DONOTWAIT
if [ "$PRIVATE" = 1 ]; then
  node "$ROOT/tauri/scripts/check-private-profiles.mjs"
  for g in "$ROOT"/app/private-profiles/*/; do
    id=$(basename "$g"); mkdir -p "$D/groups/$id"; cp "$g"/* "$D/groups/$id/"
    # Build reads groups/<id>/file_id.diz when the server seed has no banner art (same fallback as rig-install.sh)
    [ -f "$D/groups/$id/file_id.diz" ] || printf '%s release\n' "$id" > "$D/groups/$id/file_id.diz"
  done
  SUFFIX="_-_private"
else
  SUFFIX=""
fi
cat > "$D/INSTALL.txt" <<'EOF'
Up Rough Release Dropper - Amiga
================================

1. REQUIREMENTS

   AmigaOS 3.x, 68020 or better. MUI 3.8 or OpenMUI (OpenMUI is
   in this archive and needs no keyfile).
   lhA (Aminet util/arc/lha.run) and zip (Info-ZIP) in the Shell path.
   AmiSSL 5 or 6 for the release server, Door repo and Aminet upload.
   ttengine.library is optional (anti-aliased text).

2. INSTALL

   Copy the ReleaseDropper drawer anywhere, e.g. Work:ReleaseDropper.
   a) Install OpenMUI first: run OpenMUI/Install with Installer.
      Skip this only if you keep a registered MUI.
      OpenMUI is a third-party project (APL 1.1, TextEditor and
      BetterString LGPL; licences in OpenMUI/LICENSE and OpenMUI/Docs).
   b) Then run UP-MCC/Install-UP-MCC with Installer: it copies the UP-
      classes to MUI:Libs/mui, up-mcc.library, the Inter fonts (TrueType and bitmap) and the
      themes. It leaves your OpenMUI preferences alone.
      It also offers GadgetSkin (window gadget art): C:GadgetSkin
      and a start icon in SYS:WBStartup. It stays idle until a skin
      is saved as ENVARC:Sys/GadgetSkin.gsk (none ships; make one
      with UP-MCC/GadgetSkin/gadgetskin_pack.py on a computer).
      Workbench colours (palette.prefs, PublicScreens.iff, screen
      pens) are never touched.
   c) Then run UpRoughTheme/Install-Up-Rough-Theme with Installer: it
      copies the OpenMUI themes Up Rough Dark and Up Rough Light to
      ENVARC:OpenMUI/Themes and asks whether to enable the theme now.
      Yes, with no OpenMUI settings of your own: Up Rough Dark becomes
      the look. With settings of your own (or later): open the OpenMUI
      preferences, System page, choose the Theme, press Save or Use.

3. START

   Double-click the ReleaseDropper icon. The icon and the program
   both ask for a 49152 byte stack, so no Stack command is needed.
   From a Shell:

       cd Work:ReleaseDropper
       ReleaseDropper

   On an RTG screen the NFO preview uses Fonts/TopazPro (topaz 8 on
   chipset screens); keep the Fonts drawer next to the program.

   Groups live in ReleaseDropper/groups; builds land in
   ReleaseDropper/releases.
EOF
# private archives hold write keys: owner-only permissions on the result
umask 077
NAME="Up_Rough_Release_Dropper_-_Amiga$SUFFIX.lha"
rm -f "$OUT/$NAME"
(cd "$STAGE" && lha -aq "$OUT/$NAME" ReleaseDropper >/dev/null)
lha -l "$OUT/$NAME" | tail -1
echo "wrote $OUT/$NAME"
