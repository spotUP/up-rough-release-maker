#!/usr/bin/env python3
"""MorphOS skin folder -> OS 3.x settings for OpenMUI and Workbench (host side; the user runs it on their own download,
converted third-party assets are never committed or bundled).
usage: morphos2prefs.py SKIN_DIR OUT_DIR [--install-path MUI:Images] [--wallpaper 1024x768] [--screen-height 256]
SKIN_DIR holds SYS/ (or is SYS). Output, per skin variant V (a SYS/Prefs/Skins/V with a SkinConfig):
  OUT/V/mui.prefs        OpenMUI prefs, absolute SYS:Prefs/Skins/V/ paths remapped to <install-path>/V/ ; MUI 4 syntax passes through
  OUT/V/palette.prefs    ENVARC:Sys/palette.prefs from the SkinConfig pens
shared: OUT/MUI/Images/<V>/ (.mim brushes, background PNGs) and OUT/MUI/Images/frames/<V>/ (MUI 4 picture frame PNGs); copy to MUI:Images, OUT/Fonts/ (bitmap fonts, needs
Pillow; sizes scaled to --screen-height, see scale_fonts), OUT/Icons/*.info (GlowIcons from the SVG/PNG icons; SVG needs rsvg-convert, PNG needs magick), OUT/Backdrop/ (wallpaper).
Skipped: pointers, Ambient.prefs, Advanced.conf, sounds, window/menu art. OUT/REPORT.txt lists what was skipped or missing.
  OUT/V/GadgetSkin.gsk   GSK1 window gadget art (gadgetskin_pack.pack_skin), install as ENVARC:Sys/GadgetSkin.gsk
shortcut: the 8-colour pen slots follow first use (4-colour pens above slot 3 become pen 1); the wallpaper JPEG is copied as is (needs jpeg.datatype), no WBPattern prefs. Upgrade after a rig check."""
import argparse, importlib.util, os, re, shutil, struct, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mkicon, theme2prefs, gadgetskin_pack

PENS = ["DETAIL", "BLOCK", "TEXT", "SHINE", "SHADOW", "FILL", "FILLTEXT", "BACKGROUND", "HIGHLIGHTTEXT", "BARDETAIL", "BARBLOCK", "BARTRIM"]
FONT = re.compile(r"^([A-Za-z][^/:\x00]*)/(\d+)((?:/[^/\x00]+)*)$")   # "Nunito Sans Light/22/c0094d6", "Verdana/15/g/cb7ffff"; "/+10" relative sizes do not match
REF_HEIGHT, MIN_FONT = 1080, 8   # MorphOS skins size their fonts for ~1080-line screens; 8 = topaz, the smallest readable size
FONT_MAP = {"Verdana": "Inter"}   # Verdana is not free, never shipped: Inter (OFL) is the free humanist sans UP-MCC installs in FONTS:
ICON_TYPE = [("trash", 5), ("disk", 1), ("drawer", 2)]                   # first name match wins, else project
ICON_SIZE = 48


def skin_config(path):
    """({SYSTEMPEN/USERPEN n: 0xRRGGBB}, {DETAIL..BARTRIM: pen n}) from a SkinConfig."""
    col, pen = {}, {}
    for line in open(path, encoding="latin-1"):
        w = line.split(";")[0].split()
        if len(w) == 3 and w[0] in ("SYSTEMPEN", "USERPEN"):
            col[int(w[1])] = int(w[2], 16)
        elif len(w) == 2 and w[0].endswith("PEN") and w[0][:-3] in PENS:
            pen[w[0][:-3]] = int(w[1])
    return col, pen


def palette_prefs(col, pen):
    """PREF PALT chunk (struct PalettePrefs: 4 reserved longs, 4- and 8-colour pen arrays of 32, 32 ColorSpec)."""
    slot = {n: n for n in range(4)}   # skin pen -> screen colour; user pens take 4..7 in order of first use
    for p in (pen[k] for k in PENS if k in pen):
        if p not in slot and len(slot) < 8:
            slot[p] = len(slot)
    pens8 = [slot.get(pen.get(k, 1), 1) for k in PENS]
    pens4 = [s if s < 4 else 1 for s in pens8]
    arr = lambda a: struct.pack(">32H", *(a + [0xFFFF] * (32 - len(a))))
    specs = b"".join(struct.pack(">hHHH", s, *((c >> sh & 255) * 0x101 for sh in (16, 8, 0))) for p, s in sorted(slot.items(), key=lambda x: x[1]) for c in [col[p]])
    body = bytes(16) + arr(pens4) + arr(pens8) + specs + struct.pack(">hHHH", -1, 0, 0, 0)
    body += bytes(400 - len(body))
    out = b"FORM\0\0\0\0PREF" + theme2prefs.chunk(b"PRHD", bytes(6)) + theme2prefs.chunk(b"PALT", body)
    return out[:4] + struct.pack(">L", len(out) - 8) + out[8:]


def short_name(f, variant, renames):
    """f, or a name of at most 30 characters (the FFS limit; MorphOS SFS takes 107, so FlatPapillon_BLK_SliderBackground.png
    fails to copy to an FFS MUI:): drop the <variant>_ prefix, else cut the stem. Records "<variant>/<old>" -> "<variant>/<new>"."""
    if len(f) <= 30:
        return f
    stem, ext = os.path.splitext(f)
    n = f[len(variant) + 1:] if f.startswith(variant + "_") and len(f) - len(variant) - 1 <= 30 else stem[:30 - len(ext)] + ext
    assert "%s/%s" % (variant, n) not in renames.values(), "short name clash: " + n
    renames["%s/%s" % (variant, f)] = "%s/%s" % (variant, n)
    return n


def button_padding(spec):
    """Text button picture frame (MUICFG_Frame_Button 0x2b, ":SLRTB:x.png"): left/right inner spacing raised to the
    largest of L R T B. Content starts at the mask's white band plus L/R, and FlatPapillon's mask ends on the drawn
    outline, so its L=R=2 put labels 2 px from the line inside 8 px round corners (owner fail 2026-12-02)."""
    m = re.match(rb":([0-9a-fA-F])([0-9a-fA-F]{4}):", spec)
    if not m:
        return spec
    l, r, t, b = (int(c, 16) for c in m.group(2).decode())
    side = "%X" % max(l, r, t, b)
    return b":%s%s%s%X%X:" % (m.group(1), side.encode(), side.encode(), t, b) + spec[m.end():]


FLAT_BUTTON = "TextButton.png"   # drawn by flat_button, next to the skin's Button.png in MUI:Images/frames/<V>/


def flat_button(src, dst, cell=24, margin=2, line=2, radius=5):
    """Draw our own text button frame (normal, pressed, mask cells; MUI 4 picture frame layout) when the skin's button
    is a flat outline: one opaque colour per cell, transparent centre. Only those two colours are read from the skin.
    MorphOS sizes the skin's 36 px cell for a ~16 px font (30 px drawn, ~6 px corner, radius/height 0.2); MUI 4 draws
    corners at real size, so under Topaz 8 the same corners turn the 23 px button into a pill (owner fail 2026-12-02).
    radius 5 on a 24 px drawn button keeps the skin's ratio. Returns False (skin art kept) for any other button style."""
    w, h = (int(n) for n in subprocess.run(["magick", "identify", "-format", "%w %h", src], capture_output=True, check=True).stdout.split())
    raw = subprocess.run(["magick", src, "-depth", "8", "rgba:-"], capture_output=True, check=True).stdout
    if w != 3 * h:
        return False
    px = lambda x, y: tuple(raw[(y * w + x) * 4:(y * w + x) * 4 + 4])
    cols = []
    for c in range(2):
        seen = {px(c * h + x, y)[:3] for y in range(h) for x in range(h) if px(c * h + x, y)[3] > 200}
        if len(seen) != 1 or px(c * h + h // 2, h // 2)[3]:
            return False
        cols.append(seen.pop())

    def inside(x, y, inset, r):   # point in the rounded rect inset px from the cell edge, corner radius r
        lo, hi = inset + r, cell - inset - r
        dx, dy = max(lo - x, 0, x - hi), max(lo - y, 0, y - hi)
        return inset <= x <= cell - inset and inset <= y <= cell - inset and dx * dx + dy * dy <= r * r

    ss = [(i + 0.5) / 4 for i in range(4)]   # 4x4 supersampling per pixel for the anti-aliased edge
    alpha = [[round(255 * sum(inside(x + a, y + b, margin, radius) and not inside(x + a, y + b, margin + line, radius - line)
                              for a in ss for b in ss) / 16) for x in range(cell)] for y in range(cell)]
    inner = margin + line
    out = bytearray()
    for y in range(cell):
        for c in range(3):
            for x in range(cell):
                if c < 2:
                    out += bytes(cols[c]) + bytes([alpha[y][x]])
                else:   # mask: white = frame thickness, black = content area
                    v = 0 if inner <= x < cell - inner and inner <= y < cell - inner else 255
                    out += bytes([v, v, v, 255])
    subprocess.run(["magick", "-size", "%dx%d" % (3 * cell, cell), "-depth", "8", "rgba:-", "png32:" + dst], input=bytes(out), check=True)
    return True


def remap_prefs(data, variant, install, renames={}, flat=()):
    """(new prefs bytes, relative image paths still referenced, font specs). Only absolute SYS:Prefs/Skins/<v>/ paths
    and image names short_name shortened change."""
    ids = theme2prefs.parse(data)
    refs, fonts = set(), set()
    for k, v in ids.items():
        s = v.rstrip(b"\0").decode("latin-1")
        n = re.sub(r"SYS:Prefs/Skins/([^/]+)/", lambda m: "%s/%s/" % (install.rstrip("/"), m.group(1)), s)
        for a, b in renames.items():
            n = n.replace(a, b)
        ids[k] = n.encode("latin-1") + b"\0" if n != s else v
        for m in re.finditer(r"(?:^\d:|^:[0-9a-fA-F]{5}:)([^\x00\xa7]+\.(?:png|mim))", n):
            refs.add(m.group(1))
        if FONT.match(s):
            fonts.add(s)
    # MorphOS skins set no MUI mark pen (OpenMUI's 0x513): left empty, OpenMUI keeps MUI 3.9's salmon rffa997.
    # s8 = the screen's HIGHLIGHTTEXTPEN, which palette_prefs points at the skin's accent colour.
    ids.setdefault(0x513, b"s8\0")
    if 0x2b in ids:
        m = re.match(rb":[0-9a-fA-F]{5}:([^\x00\xa7]+)/Button\.png\0$", ids[0x2b])
        if m and m.group(1).decode("latin-1") in flat:   # our flat_button art: 8 px label gap left/right, 6 above/below
            ids[0x2b] = b":%s8866:%s/%s\0" % (ids[0x2b][1:2], m.group(1), FLAT_BUTTON.encode())
        else:
            ids[0x2b] = button_padding(ids[0x2b])
    return theme2prefs.form(b"".join(struct.pack(">LL", k, len(v)) + v for k, v in ids.items())), refs, fonts


def scale_fonts(data, height):
    """(prefs bytes, font specs) with every absolute font size scaled from the skin's REF_HEIGHT-line screen to one `height`
    rows high. The smallest size never drops under MIN_FONT, and the others keep their ratio to it: on 256 or 512 rows
    Nunito 18/20/22/24 become 8/9/10/11, not all 8 (a 20 px font makes MUI's window fitting fall back to helvetica 9 or
    topaz 8 on 256 rows). Families in FONT_MAP are renamed; colour and style modifiers stay."""
    ids = theme2prefs.parse(data)
    m = {k: FONT.match(v.rstrip(b"\0").decode("latin-1")) for k, v in ids.items()}
    m = {k: x for k, x in m.items() if x}
    if not m:
        return data, set()
    f = max(height / REF_HEIGHT, MIN_FONT / min(int(x.group(2)) for x in m.values()))
    specs = set()
    for k, x in m.items():
        s = "%s/%d%s" % (FONT_MAP.get(x.group(1), x.group(1)), max(MIN_FONT, round(int(x.group(2)) * f)), x.group(3))
        ids[k] = s.encode("latin-1") + b"\0"
        specs.add(s)
    return theme2prefs.form(b"".join(struct.pack(">LL", k, len(v)) + v for k, v in ids.items())), specs


def icon_type(name):
    return next((t for key, t in ICON_TYPE if key in name.lower()), 4)


def find_ttf(ttfdir, family):
    key = lambda s: re.sub(r"[^a-z]", "", s.lower())
    for f in sorted(os.listdir(ttfdir)) if os.path.isdir(ttfdir) else []:
        if f.lower().endswith(".ttf") and key(os.path.splitext(f)[0]) in (key(family), key(family) + "regular"):
            return os.path.join(ttfdir, f)


def convert(skin, out, install="MUI:Images", wallpaper="1024x768", screen_height=256):
    # the archive's outer dir holds the real skin dir (FlatPapillon-Skin-1.4/FlatPapillon-Skin-1.4/SYS/Prefs/Skins): take the shallowest match
    hits = sorted((d for d, _, _ in os.walk(skin) if os.path.isdir(os.path.join(d, "Prefs", "Skins"))), key=lambda d: d.count(os.sep))
    if not hits:
        sys.exit("morphos2prefs: no Prefs/Skins under %s (give the MorphOS skin dir that holds SYS/Prefs/Skins)" % skin)
    sysdir = hits[0]
    skins = os.path.join(sysdir, "Prefs", "Skins")
    report, fonts, refs, renames = [], set(), {}, {}
    variants = sorted(v for v in os.listdir(skins) if os.path.isfile(os.path.join(skins, v, "SkinConfig")))
    assert variants, "no skin variant (a Prefs/Skins/<name>/SkinConfig) under " + skins
    for v in variants:   # both variants' assets land in one tree: a prefs may name the other variant's art (FlatPapillon_BLK/group_Shadow.png)
        for src in (os.path.join(sysdir, "Prefs", "MUIGfx", v), os.path.join(sysdir, "Prefs", "MUIGfx", "frames", v), os.path.join(skins, v)):
            # MUI 4 picture frame specs (":02264:V/Button.png") are relative to MUI:Images/frames/, other images to MUI:Images/
            dst = os.path.join(out, "MUI", "Images", *(["frames", v] if os.path.basename(os.path.dirname(src)) == "frames" else [v]))
            os.makedirs(dst, exist_ok=True)
            for f in sorted(os.listdir(src)) if os.path.isdir(src) else []:
                if f.lower().endswith((".mim", ".png")) and os.path.isfile(os.path.join(src, f)) and (src != os.path.join(skins, v) or f.startswith(v)):
                    shutil.copyfile(os.path.join(src, f), os.path.join(dst, short_name(f, v, renames)))   # skin dir: only the MUI backgrounds (<V>_*.png), not window art
    frames = os.path.join(out, "MUI", "Images", "frames")
    flat = {v for v in variants if os.path.isfile(os.path.join(frames, v, "Button.png"))
            and flat_button(os.path.join(frames, v, "Button.png"), os.path.join(frames, v, FLAT_BUTTON))}
    for v in variants:
        os.makedirs(os.path.join(out, v), exist_ok=True)
        prefs, refs[v], f = remap_prefs(open(os.path.join(skins, v, "mui.prefs"), "rb").read(), v, install, renames, flat)
        prefs, f = scale_fonts(prefs, screen_height)
        fonts |= f
        open(os.path.join(out, v, "mui.prefs"), "wb").write(prefs)
        open(os.path.join(out, v, "palette.prefs"), "wb").write(palette_prefs(*skin_config(os.path.join(skins, v, "SkinConfig"))))
        n = gadgetskin_pack.pack_skin(os.path.join(skins, v), os.path.join(out, v, "GadgetSkin.gsk"))
        report.append("%s/GadgetSkin.gsk: %d gadget images; install as ENVARC:Sys/GadgetSkin.gsk" % (v, n))
        for r in sorted(refs[v]):
            if not os.path.isfile(os.path.join(out, "MUI", "Images", r[len(install.rstrip("/")) + 1:] if r.startswith(install) else r)):
                report.append("missing image (not in the skin, MUI falls back): %s in %s/mui.prefs" % (r, v))
    # fonts: one bitmap font per family at every absolute size the prefs use
    need = {}
    for s in fonts:
        m = FONT.match(s)
        need.setdefault(m.group(1), set()).add(int(m.group(2)))
    have_pil = importlib.util.find_spec("PIL") is not None
    for fam, sizes in sorted(need.items()):
        ttf = find_ttf(os.path.join(sysdir, "Fonts", "_ttf"), fam)
        if fam in FONT_MAP.values() and not ttf:
            report.append("font %s %s replaces a non-free skin font; installed by UP-MCC (FONTS:%s.font, diskfont scales other sizes)" % (fam, sorted(sizes), fam))
        elif not ttf:
            report.append("font not in the skin (no TTF): %s %s" % (fam, sorted(sizes)))
        elif not have_pil:
            report.append("font skipped, Pillow missing (run in a venv with Pillow): %s %s" % (fam, sorted(sizes)))
        else:
            subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "ttf2amigafont.py"), ttf,
                            os.path.join(out, "Fonts"), fam] + [str(n) for n in sorted(sizes)], check=True)
    # icons: every .info in SYS (SVG or PNG) except pointers (PNG .info under Pointers are mouse pointers)
    n_icons = 0
    for root, _, files in os.walk(sysdir):
        if "Pointers" in root.split(os.sep):
            continue
        for f in sorted(files):
            if not f.endswith(".info"):
                continue
            p = os.path.join(root, f)
            head = open(p, "rb").read(600)
            try:
                if b"<svg" in head and not shutil.which("rsvg-convert"):
                    raise FileNotFoundError("rsvg-convert")
                data = mkicon.icon(mkicon.rgba_file(p, ICON_SIZE), 0, ICON_SIZE, icon_type(f))
            except (FileNotFoundError, subprocess.CalledProcessError, AssertionError) as e:
                report.append("icon skipped (%s): %s" % (type(e).__name__, os.path.relpath(p, sysdir)))
                continue
            dst = os.path.join(out, "Icons", os.path.relpath(p, sysdir))   # keep the folder: mime deficons repeat names
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, "wb").write(data)
            n_icons += 1
    # backdrop
    wp = os.path.join(sysdir, "Prefs", "Wallpapers", wallpaper)
    if os.path.isdir(wp) and os.listdir(wp):
        os.makedirs(os.path.join(out, "Backdrop"), exist_ok=True)
        for f in os.listdir(wp):
            shutil.copyfile(os.path.join(wp, f), os.path.join(out, "Backdrop", f))
    else:
        report.append("no wallpaper folder for %s" % wallpaper)
    report.append("skipped by design: pointers, Ambient.prefs, Advanced.conf, sounds, window/menu/requester art")
    open(os.path.join(out, "REPORT.txt"), "w").write("\n".join(report) + "\n")
    return dict(variants=variants, icons=n_icons, fonts=need, report=report)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("skin")
    ap.add_argument("out")
    ap.add_argument("--install-path", default="MUI:Images")
    ap.add_argument("--wallpaper", default="1024x768")
    ap.add_argument("--screen-height", type=int, default=256, help="rows of the target screen; font sizes scale to it (default PAL 256)")
    a = ap.parse_args()
    r = convert(a.skin, a.out, a.install_path, a.wallpaper, a.screen_height)
    print("morphos2prefs: variants %s, %d icons, fonts %s" % (r["variants"], r["icons"], {k: sorted(v) for k, v in r["fonts"].items()}), file=sys.stderr)
    print("\n".join(r["report"]), file=sys.stderr)
