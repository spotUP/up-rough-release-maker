#!/usr/bin/env python3
"""Packs MorphOS skin SysIClass*.png strips into a GSK1 file for amiga/gadgetskin.

Format and design: thoughts/spot/research/gadget-skin-patch.md. Needs magick (as mkicon.py).
Usage: gadgetskin_pack.py <Prefs/Skins/<name> dir> <out.gsk>
morphos2prefs.py calls pack_skin(skin_dir, out_path); install as ENVARC:Sys/GadgetSkin.gsk.
"""
import os, struct, subprocess, sys

# MorphOS file name -> SYSIA_Which (intuition/imageclass.h)
WHICH = {'Depth': 0x00, 'Zoom': 0x01, 'Size': 0x02, 'Close': 0x03, 'SDepth': 0x05,
         'Left': 0x0A, 'Up': 0x0B, 'Right': 0x0C, 'Down': 0x0D}
MAX_COLOURS = 256  # GSK1 palette limit; GadgetSkin box-filters, then obtains pens per drawn colour


def _rgb(path):
    w, h = map(int, subprocess.run(['magick', 'identify', '-format', '%w %h', path + '[0]'],
                                   capture_output=True, check=True, text=True).stdout.split())
    raw = subprocess.run(['magick', path + '[0]', '-alpha', 'off', '+dither', '-colors', str(MAX_COLOURS),
                          '-depth', '8', 'rgb:-'], capture_output=True, check=True).stdout
    assert len(raw) == w * h * 3, path
    return w, h, raw


def _frames(w, h):
    # shortcut: frame count guessed from strip width (3 = normal/selected/inactive, else 2, else 1);
    # read it from SkinConfig if a skin ever ships square 2-frame strips whose width divides by 3
    for n in (3, 2):
        if w % n == 0 and 0.5 <= (w // n) / h <= 2.0:
            return n
    return 1


def entry(which, w, h, raw):
    frames = _frames(w, h)
    fw = w // frames
    pal, index = [], {}
    pix = bytearray(frames * fw * h)
    for f in range(frames):
        for y in range(h):
            for x in range(fw):
                o = (y * w + f * fw + x) * 3
                c = raw[o:o + 3]
                if c not in index:
                    index[c] = len(pal)
                    pal.append(c)
                pix[(f * h + y) * fw + x] = index[c]
    assert len(pal) <= 256
    return struct.pack('>BBHHH', which, frames, fw, h, len(pal)) + b''.join(pal) + bytes(pix)


def pack_skin(skin_dir, out_path):
    entries = []
    for name, which in WHICH.items():
        p = os.path.join(skin_dir, 'SysIClass%s.png' % name)
        if os.path.isfile(p):
            entries.append(entry(which, *_rgb(p)))
    if not entries:
        raise SystemExit('no SysIClass*.png in %s' % skin_dir)
    data = b'GSK1' + struct.pack('>H', len(entries)) + b''.join(entries) + frame_pens(skin_dir)
    assert parse(data) == len(entries)
    with open(out_path, 'wb') as f:
        f.write(data)
    return len(entries)


# DrawInfo pens Intuition V40 draws window frames and the screen bar with (TEXT, SHINE, SHADOW, FILL,
# FILLTEXT, BACKGROUND, BARDETAIL, BARBLOCK, BARTRIM); GadgetSkin sets them so the frame matches the art.
FRAME_PENS = (2, 3, 4, 5, 6, 7, 9, 10, 11)


def frame_pens(skin_dir):
    """Optional trailer 'PENS' n, then n x (dri pen index, R, G, B) from the SkinConfig; b'' if none."""
    from morphos2prefs import PENS, skin_config  # lazy: morphos2prefs imports this module
    cfg = os.path.join(skin_dir, 'SkinConfig')
    if not os.path.isfile(cfg):
        return b''
    col, pen = skin_config(cfg)
    out = [struct.pack('>B3B', i, *(col[pen[PENS[i]]] >> sh & 255 for sh in (16, 8, 0)))
           for i in FRAME_PENS if PENS[i] in pen and pen[PENS[i]] in col]
    return b'PENS' + bytes([len(out)]) + b''.join(out) if out else b''


def parse(data):
    """Mirror of parse_art() in gadgetskin.c; returns the entry count or raises."""
    assert data[:4] == b'GSK1'
    (count,) = struct.unpack_from('>H', data, 4)
    p = 6
    for _ in range(count):
        which, frames, fw, h, ncol = struct.unpack_from('>BBHHH', data, p)
        assert 1 <= frames <= 3 and fw and h and 1 <= ncol <= 256
        p += 8 + ncol * 3 + frames * fw * h
        assert p <= len(data)
    if data[p:p + 4] == b'PENS':
        p += 5 + data[p + 4] * 4
    assert p == len(data)
    return count


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print('%d gadget images -> %s' % (pack_skin(sys.argv[1], sys.argv[2]), sys.argv[2]))
