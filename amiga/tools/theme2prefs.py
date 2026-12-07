#!/usr/bin/env python3
"""UP-MCC theme file -> OpenMUI global.prefs (IFF FORM PREF: PRHD, MUIC), so the
stock MUI classes of every application take the UP-MCC colours with no source
change. usage: theme2prefs.py Dark.theme > Dark.prefs
       theme2prefs.py --theme "Up Rough Dark" Dark.theme out.prefs   (OpenMUI theme file: colours + pens, frames, fonts, spacing)
       theme2prefs.py --global NAME Dark.theme out.prefs             (global.prefs as the OpenMUI preferences write it with theme NAME picked and no settings of the user's own: the theme's records + MUICFG_Theme)
       --tier low (after --theme/--global): AGA/ECS low-res screens, topaz 8 and the up-mcc tight-tier sizes; default rtg
       theme2prefs.py --check out.prefs                              (parse back, assert the theme ids are present)
shortcut: colours only (backgrounds, string gadget, focus ring); frame, shine/shadow
and text pens stay the screen's, upgrade with a muimaster patch when frames must match."""
import struct, sys

# MUICFG id -> ("2:" image spec or bare pen spec, theme key). Ids: libraries/mui.h / muimaster config ids.
IMG = {0x37: "background", 0x38: "background", 0x95: "surface", 0x54: "surface",         # window, requester, page, register
       0x39: "surface_raised", 0x3d: "surface_raised", 0x3c: "surface", 0x5b: "surface",  # button, popup, prop, slider
       0x3a: "surface", 0x96: "surface", 0x3b: "surface", 0x5a: "surface",                # list, readlist, text, framed
       0x3e: "surface_pressed", 0x3f: "surface_hover", 0x40: "accent", 0x41: "accent",    # selected, list cursor/select/selcur
       0x5c: "surface_hover",                                                             # slider knob (numeric field fill: text stays readable)
       0x84: "surface", 0x86: "surface_raised"}                                           # string background, active
PEN = {0x85: "text", 0x87: "text", 0x400: "accent", 0x401: "accent", 0x402: "accent_text",  # string text/cursor/marked
       0x8f: "focus_ring"}                                                                 # active object


# Button-family faces sit on the window background and on panels (surface). When SURFACE_RAISED is no visible step from either (Light: EDEDF0 on F4F4F6,
# owner rig 6 2026-12-07 "most buttons have no bg colour") every state moves down this ramp until the rest face is one.
RAMP = ["surface_raised", "surface_hover", "surface_pressed", "divider"]
FACES = (0x39, 0x3d, 0x3e, 0x86, 0x517)   # button, popup, selected (pressed), string active, hover (MUICFG_Background_Hover)
STEP = 16   # largest channel difference that reads as a separate face; Dark has 30, so it keeps its colours


def face_key(t, cid, key):
    if cid not in FACES:
        return key
    diff = lambda k, fill: max(abs((int(t[k], 16) >> s & 255) - (int(t[fill], 16) >> s & 255)) for s in (0, 8, 16))
    near = lambda k: min(diff(k, "background"), diff(k, "surface")) < STEP   # faces sit on windows and on panels
    n = 0
    while near(RAMP[n]):
        n += 1
    return RAMP[RAMP.index(key) + n]


def chunk(cid, body):
    return cid + struct.pack(">L", len(body)) + body + b"\0" * (len(body) & 1)


# MUICFG_Theme (OpenMUI's own id, configdata.h): the theme's name in global.prefs; the preferences program lays
# ENVARC:OpenMUI/Themes/<name>.prefs under the user's settings (creep-ltx/openmui 8bc63e57, workbench/prefs/Zune/themes.c).
THEME_ID = 0x516
# Theme-file ids: 0x514 MUICFG_Frame_OutlineColor, 0x517 MUICFG_Background_Hover (OpenMUI configdata.h).
OUTLINE, HOVER = 0x514, 0x517
# MPEN_* order 0x50c-0x513: shine, halfshine, background, halfshadow, shadow, text, fill, mark
# shine = text_muted: MUI draws group frame titles (GroupTitle_Color HILITE) in MPEN_SHINE, rectangle.c rect_title
MPEN = ["text_muted", "surface_raised", "background", "divider", "frame", "text", "accent", "accent_text"]
# MUICFG_Frame_* -> (L R T B inner spacing, radius token). OpenMUI adds 2 per side for type b itself (frame.c), so these
# are the up-mcc 13-tier sizes minus 2 (owner 2026-12-07: MUI apps match Release Dropper/Selecta; design: openmui-work-4d spacing-design.md):
# button/popup 30 tall, pad_x 10 (up_metrics.c:38-47); string/text 30 tall, pad 8 + outline (map/mui_aa.c:546-551); lists pad 10/4
# (up_metrics.c:100-101); prop/gauge/slider/virtual unpadded; knob ~ slider hit 16; group = nested card pad 12 (mui_aa.c:308-315).
FRAMES = {0x2b: ("8867", "radius"), 0x34: ("8867", "radius"), 0x2c: ("1111", "radius_small"), 0x2d: ("7767", "radius"),
          0x2e: ("7767", "radius"), 0x2f: ("8822", "radius_small"), 0x30: ("8822", "radius_small"), 0x31: ("0000", "radius_small"),
          0x32: ("0000", "radius_small"), 0x36: ("0000", "radius_small"), 0x90: ("2200", "radius_small"), 0x33: ("group", "radius_large"),
          0x35: ("0000", "radius_large")}
# shortcut: the theme files carry no font tokens; sizes follow up_font_px tiers (13 normal at 600 rows), so Inter.font needs 11 13 15 17. Upgrade when themes get font tokens.
FONTS = {0x1e: 13, 0x1f: 13, 0x20: 11, 0x22: 15, 0x23: 17, 0x80: 13, 0x88: 11}   # normal list tiny title big button knob
SPACING = {0x07: "spacing", 0x08: "spacing", 0x01: "spacing", 0x02: "spacing", 0x03: "spacing", 0x04: "spacing", 0x0b: "spacing"}  # group h/v, window l/r/t/b, list row leading (row_h = font + 8, up_metrics.c:99)

# Low tier: up-mcc's tight tier (up_metrics.c:35-36, font_px 0 at <= 256 rows, 2:1 pixels): topaz 8 (up_metrics.h:13), vertical
# lengths in rows = up_rows(px, 512) = (px + 1) // 2 (up_metrics.c:24-28). Button/popup 12 rows = 8 + 2 * up_rows(3) (up_metrics.c:39,47),
# so after OpenMUI's own 2 a side T/B = 0; pad_x 4 (:38) -> L/R 2. Field pad_x 8 + outline on every tier (mui_aa.c:546-551) -> 7, height 12 -> T/B 0.
# Lists pad_x 4, pad_y up_rows(2) = 1 (up_metrics.c:100-101) -> 2/0. Radius 4 (:44), scroller/small 2 (:89), list/large 4 (:104).
LOW_FRAMES = {0x2b: "2200", 0x34: "2200", 0x2c: "1100", 0x2d: "7700", 0x2e: "7700", 0x2f: "2200", 0x30: "2200", 0x90: "1100"}
LOW_RADIUS = {"radius": 4, "radius_small": 2, "radius_large": 4}
LOW_FONTS = dict.fromkeys(FONTS, 8)   # topaz 8 everywhere: the tight tier keeps the Workbench font (up_metrics.h:18)
# group h/v: up_panel_gap sp/2 across, up_rows(sp) down (up_metrics.c:75-76); window l/r sp/2, t/b up_pad_rows(sp) (mui_aa.c:304-305);
# list leading row_h 10 - font 8 = 2 (up_metrics.c:99)
LOW_SPACING = {0x07: lambda sp: sp // 2, 0x08: lambda sp: (sp + 1) // 2, 0x01: lambda sp: sp // 2, 0x02: lambda sp: sp // 2,
               0x03: lambda sp: (sp // 2 + 1) // 2, 0x04: lambda sp: (sp // 2 + 1) // 2, 0x0b: lambda sp: 2}


def read_theme(theme_text):
    t = {}
    for line in theme_text.splitlines():
        if line.startswith("gui.") and "=" in line:
            k, v = line[4:].split("=", 1)
            t[k.strip()] = v.strip()
    return t


def rec_str(cid, s):
    s = s.encode() + b"\0"
    return struct.pack(">LL", cid, len(s)) + s


def frame_spec(inset, r, sp, low=False):   # type b (rounded), state 0, L R T B inner spacing, radius, width 1; every field <= 15
    f = lambda n: "0123456789abcdef"[min(int(n), 15)]
    if inset == "group" and low:   # nested card pad sp*3/2 = 12: half across, up_pad_rows down (mui_aa.c:302-305) -> 6/3, less 2
        inset = f(sp * 3 // 4 - 2) * 2 + f(max((sp * 3 // 4 + 1) // 2 - 2, 0)) * 2
    elif inset == "group":   # nested card pad = spacing * 3 / 2, less OpenMUI's own 2
        inset = f(sp * 3 // 2 - 2) * 4
    return "b0" + inset + f(r) + "1"


def theme_records(t, low=False):
    px = lambda k: "%06X" % int(t[k], 16)
    sp = int(t["spacing"])
    rec = b""
    for i, k in enumerate(MPEN):
        rec += rec_str(0x50c + i, "r" + px(k))
    for cid, (inset, k) in FRAMES.items():
        rec += rec_str(cid, frame_spec(LOW_FRAMES.get(cid, inset), LOW_RADIUS[k], sp, True) if low else frame_spec(inset, int(t[k]), sp))
    rec += rec_str(OUTLINE, "r" + px("track"))   # outline = track: checkboxes and string fields need a visible edge on the window background
    rec += rec_str(HOVER, "2:r" + px(face_key(t, HOVER, "surface_hover")))
    for cid, sz in (LOW_FONTS if low else FONTS).items():
        rec += rec_str(cid, ("topaz/%d" if low else "Inter/%d") % sz)   # MUI spec "<family>/<size>": muimaster appends ".font" itself (font.c zune_font_get)
    for cid, k in SPACING.items():
        rec += struct.pack(">LLL", cid, 4, LOW_SPACING[cid](sp) if low else int(t[k]))
    return rec


def prefs(theme_text, extra=False, low=False):
    t = read_theme(theme_text)
    rec = b""
    for table, lead in ((IMG, "2:r"), (PEN, "r")):
        for cid, key in sorted(table.items()):
            rec += rec_str(cid, lead + "%06X" % int(t[face_key(t, cid, key)], 16))   # KeyError: the theme lacks a colour we need
    if extra:
        rec += theme_records(t, low)
    return form(rec)


def form(rec):
    """FORM PREF around raw MUIC records (also used by morphos2prefs)."""
    out = b"FORM" + struct.pack(">L", 0) + b"PREF" + chunk(b"PRHD", bytes(6)) + chunk(b"MUIC", rec)
    return out[:4] + struct.pack(">L", len(out) - 8) + out[8:]


def parse(data):
    """IFF back to {id: bytes}; asserts the FORM PREF / PRHD / MUIC layout."""
    assert data[:4] == b"FORM" and data[8:12] == b"PREF" and struct.unpack(">L", data[4:8])[0] == len(data) - 8
    pos, ids = 12, {}
    while pos < len(data):
        cid, n = data[pos:pos + 4], struct.unpack(">L", data[pos + 4:pos + 8])[0]
        body, pos = data[pos + 8:pos + 8 + n], pos + 8 + n + (n & 1)
        if cid == b"MUIC":
            i = 0
            while i < len(body):
                k, m = struct.unpack(">LL", body[i:i + 8])
                ids[k] = body[i + 8:i + 8 + m]
                i += 8 + m
    return ids


def parse_muic(data):
    """The raw MUIC records of a FORM PREF made by form()."""
    i = data.index(b"MUIC")
    return data[i + 8:i + 8 + struct.unpack(">L", data[i + 4:i + 8])[0]]


def check(data):
    ids = parse(data)
    want = list(range(0x50c, 0x514)) + list(FRAMES) + [OUTLINE, HOVER, 0x8f] + list(FONTS) + list(SPACING)
    assert not [i for i in want if i not in ids], [hex(i) for i in want if i not in ids]
    low = ids[0x1e][:6] == b"topaz/"   # tier from the normal font: topaz = low tier
    assert ids[OUTLINE][:1] == b"r" and ids[0x2b].endswith(b"1\0")
    assert (ids[0x33][2:6], ids[0x2b][:6]) == ((b"4411", b"b02200") if low else (b"aaaa", b"b08867")), (ids[0x33], ids[0x2b])
    rgb = lambda i: int(ids[i][3:9], 16)
    assert max(abs((rgb(0x39) >> s & 255) - (rgb(0x37) >> s & 255)) for s in (0, 8, 16)) >= STEP, "button face lost on the window"
    assert ids[0x1e] == (b"topaz/8\0" if low else b"Inter/13\0") and not [i for i in FONTS if b".font" in ids[i]] and struct.unpack(">L", ids[0x07])[0] > 0
    assert not low or struct.unpack(">L", ids[0x01])[0] == 4 and struct.unpack(">L", ids[0x03])[0] == 2, "low tier window inset"
    return ids


LOW = __name__ == "__main__" and "--tier" in sys.argv
if LOW:   # --tier low|rtg anywhere on the command line
    i = sys.argv.index("--tier")
    assert sys.argv[i + 1] in ("low", "rtg"), "--tier low or rtg"
    LOW = sys.argv[i + 1] == "low"
    del sys.argv[i:i + 2]
if __name__ == "__main__" and sys.argv[1] == "--theme":   # --theme NAME theme-file out
    data = prefs(open(sys.argv[3]).read(), extra=True, low=LOW)
    check(data)
    open(sys.argv[4], "wb").write(data)
    print("theme2prefs: %s -> %s, %s sizes %s" % (sys.argv[2], sys.argv[4], "topaz.font" if LOW else "Inter.font",
                                                 sorted(set((LOW_FONTS if LOW else FONTS).values()))), file=sys.stderr)
elif __name__ == "__main__" and sys.argv[1] == "--global":   # --global NAME theme-file out
    body = prefs(open(sys.argv[3]).read(), extra=True, low=LOW)
    data = form(parse_muic(body) + rec_str(THEME_ID, sys.argv[2]))
    ids = check(data)
    assert ids[THEME_ID] == sys.argv[2].encode() + b"\0"
    open(sys.argv[4], "wb").write(data)
    print("theme2prefs: %s -> %s (MUICFG_Theme %s)" % (sys.argv[3], sys.argv[4], sys.argv[2]), file=sys.stderr)
elif __name__ == "__main__" and sys.argv[1] == "--check":
    check(open(sys.argv[2], "rb").read())
    print("theme2prefs: %s ok" % sys.argv[2], file=sys.stderr)
elif __name__ == "__main__":
    data = prefs(open(sys.argv[1]).read())
    assert data[8:12] == b"PREF" and len(data) % 2 == 0 and data.count(b"2:r") == len(IMG)
    sys.stdout.buffer.write(data)
