#!/usr/bin/env python3
"""TTF -> Amiga bitmap font (diskfont): <outdir>/<Name>.font (FontContents) + <outdir>/<Name>/<size> (hunk DiskFontHeader + TextFont).
usage: ttf2amigafont.py in.ttf outdir Name size [size ...]   (needs Pillow: run it from a venv, never pip install globally)
Each size is the Amiga YSize (ascent+descent in pixels); the em is scaled so the font's ascent+descent fits it.
Glyphs are rendered anti-aliased, then cut to 1 bit at THRESH so thin strokes stay solid. Chars LO..HI (ISO 8859-1), proportional.
shortcut: no kerning pairs and no left bearing (ink left of the origin is clipped), upgrade when a size looks tight."""
import os, struct, sys
from PIL import Image, ImageDraw, ImageFont

LO, HI, THRESH, FLAGS = 32, 255, 100, 0x62  # FPF_DISKFONT|FPF_PROPORTIONAL|FPF_DESIGNED


def render(ttf, ysize):
    em = float(ysize)
    for _ in range(40):  # shrink the em until ascent+descent fits ysize
        f = ImageFont.truetype(ttf, round(em * 64) / 64)
        a, d = f.getmetrics()
        if a + d <= ysize:
            break
        em -= 0.1
    base = a + max(0, ysize - a - d)  # spare rows go below the baseline
    glyphs, spaces = [], []
    for c in list(range(LO, HI + 1)) + [ord("?")]:  # last = default glyph
        ch = chr(c) if not 127 <= c < 160 else None
        adv = int(round(f.getlength(ch))) if ch else 0
        w = max(adv, 1)
        im = Image.new("L", (w + 4, ysize), 0)
        if ch and ch != " ":
            ImageDraw.Draw(im).text((0, base), ch, font=f, fill=255, anchor="ls")
        im = im.crop((0, 0, w, ysize)).point(lambda v: 255 if v >= THRESH else 0)
        glyphs.append(im)
        spaces.append(adv if ch else 0)
    return glyphs, spaces, base


def build(ttf, ysize):
    glyphs, spaces, base = render(ttf, ysize)
    total = sum(g.width for g in glyphs)
    mod = (total + 15) // 16 * 2
    rows = [bytearray(mod) for _ in range(ysize)]
    loc, x = b"", 0
    for g in glyphs:
        px = g.load()
        for y in range(ysize):
            for i in range(g.width):
                if px[i, y]:
                    rows[y][(x + i) >> 3] |= 0x80 >> ((x + i) & 7)
        loc += struct.pack(">HH", x, g.width)
        x += g.width
    n = HI - LO + 2
    space = b"".join(struct.pack(">h", s) for s in spaces)
    kern = bytes(2 * n)
    bits = b"".join(bytes(r) for r in rows)
    name = ("%s/%d" % (os.environ.get("AFONT_NAME", "font"), ysize)).encode()[:31]
    o_data = 110
    o_loc = o_data + len(bits)
    o_sp = o_loc + len(loc)
    o_kern = o_sp + len(space)
    d = bytearray(106)  # DiskFontHeader (54 bytes) + TextFont (52), placed after the 4-byte moveq/rts at hunk offset 4
    struct.pack_into(">LLBBL", d, 0, 0, 0, 12, 0, 26)           # Node: succ pred NT_FONT pri name -> dfh_Name (hunk offset 26)
    struct.pack_into(">HHL", d, 14, 0x0F80, 1, 0)               # dfh_FileID, Revision, Segment
    d[22:22 + len(name)] = name
    struct.pack_into(">L", d, 64, 26)                           # tf_Message ln_Name -> dfh_Name
    assert 0 < base < ysize, (base, ysize)                      # tf_Baseline must lie inside the glyph rows
    struct.pack_into(">HBBHHHH", d, 74, ysize, 0, FLAGS & 0xFF, max(spaces), base, 1, 0)  # BoldSmear 1 as in Topaz
    struct.pack_into(">BBLHLLL", d, 86, LO, HI, o_data, mod, o_loc, o_sp, o_kern)
    body = bytes([0x70, 0x00, 0x4E, 0x75]) + bytes(d) + bits + loc + space + kern
    body += bytes(-len(body) % 4)
    relocs = [14, 68, 92, 98, 102, 106]  # the six pointers above, as hunk offsets
    ln = len(body) // 4
    return hunk(body, ln, relocs)


def hunk(body, ln, relocs):
    out = struct.pack(">LLLLL", 0x3F3, 0, 1, 0, 0) + struct.pack(">L", ln)
    out += struct.pack(">LL", 0x3E9, ln) + body
    out += struct.pack(">LL", 0x3EC, len(relocs)) + struct.pack(">L", 0) + b"".join(struct.pack(">L", r) for r in relocs) + struct.pack(">L", 0)
    return out + struct.pack(">L", 0x3F2)


def parse(data):
    """Read a font file back: returns (ysize, lochar, hichar, [advance per char], bitmap rows as ints, modulo)."""
    assert struct.unpack_from(">L", data, 0)[0] == 0x3F3
    ln = struct.unpack_from(">L", data, 20)[0]
    assert struct.unpack_from(">LL", data, 24) == (0x3E9, ln)
    code = data[32:32 + ln * 4]
    tf = 58  # TextFont offset in the hunk
    ys, = struct.unpack_from(">H", code, tf + 20)
    lo, hi, cd, mod, cl, cs, ck = struct.unpack_from(">BBLHLLL", code, tf + 32)
    sp = [struct.unpack_from(">h", code, cs + 2 * i)[0] for i in range(hi - lo + 1)]
    return ys, lo, hi, sp, [code[cd + y * mod:cd + (y + 1) * mod] for y in range(ys)], (cl, mod, code)


if __name__ == "__main__":
    ttf, out, name = sys.argv[1:4]
    sizes = [int(s) for s in sys.argv[4:]]
    os.environ["AFONT_NAME"] = name
    os.makedirs(os.path.join(out, name), exist_ok=True)
    fc = struct.pack(">HH", 0x0F00, len(sizes))
    for s in sizes:
        data = build(ttf, s)
        open(os.path.join(out, name, str(s)), "wb").write(data)
        ys, lo, hi, sp, rows, (cl, mod, code) = parse(data)
        assert (ys, lo, hi) == (s, LO, HI), (ys, lo, hi)
        assert sp[ord("i") - LO] < sp[ord("m") - LO] and sp[ord(" ") - LO] > 0
        assert any(any(r) for r in rows) and mod % 2 == 0
        # relocated pointers: ln_Name, tf ln_Name, CharData, CharLoc, CharSpace, CharKern, with the hunk's RELOC32 listing exactly those
        rl = struct.unpack_from(">%dL" % 6, data, data.rfind(struct.pack(">L", 0x3EC)) + 12)
        assert rl == (14, 68, 92, 98, 102, 106) and struct.unpack_from(">H", code := data[32:], 4 + 14)[0] == 0x0F80
        fc += ("%s/%d" % (name, s)).encode().ljust(256, b"\0") + struct.pack(">HBB", s, 0, FLAGS)  # fc_FileName[MAXFONTPATH=256]
    assert len(fc) == 4 + 260 * len(sizes), len(fc)  # FontContentsHeader 4 + FontContents (256+2+1+1) each
    open(os.path.join(out, name + ".font"), "wb").write(fc)
    print("ok", name, sizes)
