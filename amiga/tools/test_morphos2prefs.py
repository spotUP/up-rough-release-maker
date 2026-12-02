#!/usr/bin/env python3
"""Self-check: python3 -I test_morphos2prefs.py [SKIN_DIR] -- imports a MorphOS skin (default: the owner's FlatPapillon download,
read only) into the session scratchpad and checks the prefs parse, paths are remapped, palette and icons are well formed."""
import os, struct, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import morphos2prefs, theme2prefs

SKIN = sys.argv[1] if len(sys.argv) > 1 else "/Users/spot/Downloads/FlatPapillon-Skin-1.4/FlatPapillon-Skin-1.4"
OUT = "/private/tmp/claude-501/-Users-spot-Code-UpRough-makerelease/0ecee339-52b9-4b26-86ca-b3d3d8a095ff/scratchpad/fp-import"
assert morphos2prefs.button_padding(b":02264:V/Button.png\0") == b":06664:V/Button.png\0"
assert morphos2prefs.button_padding(b":0BBD7:x.png\xa7VIS=0\0") == b":0DDD7:x.png\xa7VIS=0\0"
assert morphos2prefs.button_padding(b"202211\0") == b"202211\0"   # plain frame spec untouched
prefs = lambda d: theme2prefs.form(b"".join(struct.pack(">LL", k, len(v)) + v for k, v in d.items()))
fp = prefs({0x1e: b"Nunito Sans/20\0", 0x20: b"Nunito Sans/18\0", 0x22: b"Nunito Sans Light/22/c0094d6\0", 0x114: b"Nunito Sans Light/+10\0"})
ids = theme2prefs.parse(morphos2prefs.scale_fonts(fp, 256)[0])   # factor 8/18: smallest size -> MIN_FONT, the rest keep the ratio
assert (ids[0x20], ids[0x1e], ids[0x22], ids[0x114]) == (b"Nunito Sans/8\0", b"Nunito Sans/9\0", b"Nunito Sans Light/10/c0094d6\0", b"Nunito Sans Light/+10\0"), ids
assert morphos2prefs.scale_fonts(fp, 1080)[0] == fp   # the skin's own screen height: sizes unchanged
sb = prefs({0x80: b"Verdana/16/cb3f3f3\0", 0x88: b"Verdana/15/g/cb7ffff/C234d4d\0"})
assert morphos2prefs.scale_fonts(sb, 512)[1] == {"Inter/9/cb3f3f3", "Inter/8/g/cb7ffff/C234d4d"}   # Verdana is not free: Inter
r = morphos2prefs.convert(SKIN, OUT)
assert max(max(z) for z in r["fonts"].values()) <= 11 and 9 in r["fonts"]["Nunito Sans"], r["fonts"]   # 256 rows: 8..11 px
assert r["variants"] == ["FlatPapillon", "FlatPapillon_BLK"], r["variants"]
for v in r["variants"]:
    data = open(os.path.join(OUT, v, "mui.prefs"), "rb").read()
    ids = theme2prefs.parse(data)
    assert len(ids) > 150, len(ids)
    assert ids[0x2b] == b":08866:%s/TextButton.png\0" % v.encode(), ids[0x2b]   # our flat_button art, labels clear the outline
    tb = os.path.join(OUT, "MUI", "Images", "frames", v, "TextButton.png")
    raw = subprocess.run(["magick", tb, "-depth", "8", "rgba:-"], capture_output=True, check=True).stdout
    assert len(raw) == 72 * 24 * 4, len(raw)
    a = lambda x, y: raw[(y * 72 + x) * 4 + 3]
    assert a(12, 12) == 0 and a(2, 12) == a(3, 12) == 255 and a(4, 12) == 0 and a(2, 2) == 0   # outline at x 2..3, round corner
    assert raw[(12 * 72 + 48 + 12) * 4] == 0 and raw[(12 * 72 + 48 + 3) * 4] == 255   # mask: content from 4 px
    assert ids[0x513] == b"s8\0", ids.get(0x513)   # MUICFG_Pen_Mark: skin accent, not OpenMUI's default salmon rffa997
    assert ids[0x1e] == b"Nunito Sans/9\0" and ids[0x23] == b"Nunito Sans Light/11/c0094d6\0", (ids[0x1e], ids[0x23])   # scaled to 256 rows
    blob = b"\n".join(ids.values())
    assert b"SYS:Prefs" not in blob, "unmapped absolute path"
    assert b"5:MUI:Images/%s/%s_Gauge.png" % (v.encode(), v.encode()) in blob
    assert b"%s/InputTXT.png" % v.encode() in blob and b"\xa7VIS=0" in blob   # MUI 4 syntax unchanged
    for f in ("FlatPapillon_Gauge.png", "FlatPapillon_GaugeActive.png", "FlatPapillon_SliderBackground.png"):
        f = f.replace("FlatPapillon", v, 1)
        f = f if len(f) <= 30 else f[len(v) + 1:]   # short_name: FFS takes 30 characters
        assert os.path.isfile(os.path.join(OUT, "MUI", "Images", v, f)), f
    pal = open(os.path.join(OUT, v, "palette.prefs"), "rb").read()
    assert pal[:4] == b"FORM" and struct.unpack(">L", pal[4:8])[0] == len(pal) - 8 and b"PALT" in pal
    i = pal.index(b"PALT")
    assert struct.unpack(">L", pal[i + 4:i + 8])[0] == 400 == 16 + 64 + 64 + 32 * 8   # sizeof(struct PalettePrefs), NDK prefs/palette.h
    assert struct.unpack_from(">hHHH", pal, i + 8 + 144 + 8)[0] == 1                    # pap_Colors[1].ColorIndex
    gsk = open(os.path.join(OUT, v, "GadgetSkin.gsk"), "rb").read()
    assert gsk[:4] == b"GSK1" and struct.unpack(">H", gsk[4:6])[0] > 0
    assert "%s/GadgetSkin.gsk" % v in "\n".join(r["report"])
assert os.path.isfile(os.path.join(OUT, "MUI", "Images", "FlatPapillon", "Drawer.mim"))
assert os.path.isfile(os.path.join(OUT, "MUI", "Images", "frames", "FlatPapillon", "InputTXT.png"))   # MUI:Images/frames/<V>/
ic = [f for _, _, fs in os.walk(os.path.join(OUT, "Icons")) for f in fs]   # icons keep their folders
assert len(ic) > 100, len(ic)
d = open(os.path.join(OUT, "Icons", "Prefs", "Env-Archive", "sys", "def_drawer.info"), "rb").read()
assert d[:2] == b"\xe3\x10" and b"FORM" in d and b"ICON" in d and d[78 - 4 - 0:78] is not None
print("test_morphos2prefs: ok, %d icons, report:\n%s" % (len(ic), "\n".join(r["report"])))
