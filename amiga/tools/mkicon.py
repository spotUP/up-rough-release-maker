#!/usr/bin/env python3
"""mkicon.py SVG OUT.info [--stack N] -- the Release Dropper Workbench tool icon from the app's
floppy disk SVG (tauri/src-tauri/icons/icon.svg), written in the DiskObject format
(workbench/workbench.h): DiskObject, a 4-pen planar Image for every Workbench, then an
OS 3.5+ colour icon (IFF FORM ICON: FACE + IMAG, 8-bit RLE) that newer icon.library shows
instead. do_StackSize carries the stack the program needs (MUI custom classes: 48 KB).
Layout follows ~/Code/UP-Term/vtcon-sframe2/tools/mkicon.py. Needs rsvg-convert and magick."""
import argparse, re, struct, subprocess

SIZE = 46  # the usual OS 3.5 colour icon size
NO_ICON_POSITION = -0x80000000


def rgba(svg_path):
    """SIZE x SIZE RGBA pixels of the disk alone: the macOS plate dropped, the view cropped to the disk."""
    svg = open(svg_path).read()
    svg = re.sub(r'\s*<rect x="100(\.5)?"[^>]*/>', '', svg)            # the dark rounded plate
    svg = svg.replace('viewBox="0 0 1024 1024"', 'viewBox="222 222 580 580"')
    return decode(subprocess.run(['rsvg-convert', '-w', str(SIZE), '-h', str(SIZE)], input=svg.encode(),
                                 capture_output=True, check=True).stdout, SIZE)


def decode(png, size):
    """size x size RGBA pixels of PNG bytes (magick scales to size)."""
    raw = subprocess.run(['magick', 'png:-', '-resize', '%dx%d!' % (size, size), '-depth', '8', 'rgba:-'], input=png,
                         capture_output=True, check=True).stdout
    assert len(raw) == size * size * 4, len(raw)
    return [tuple(raw[i:i + 4]) for i in range(0, len(raw), 4)]


def rgba_file(path, size=SIZE):
    """Pixels of any SVG or PNG file, whole image (the morphos2prefs importer); SVG needs rsvg-convert."""
    data = open(path, 'rb').read()
    if b'<svg' in data[:600]:
        data = subprocess.run(['rsvg-convert', '-w', str(size), '-h', str(size)], input=data,
                              capture_output=True, check=True).stdout
    return decode(data, size)


def classic_pen(p):
    """Workbench pens: 0 grey (also the background), 1 black, 2 white, 3 blue (the disk body)."""
    r, g, b, a = p
    if a < 128:
        return 0
    if r > b + 60:
        return 3
    return 1 if (r + g + b) < 300 else 2


def planes(pens, w, h, depth=2):
    words = (w + 15) // 16
    out = b''
    for d in range(depth):
        for y in range(h):
            bits = [(pens[y * w + x] >> d) & 1 for x in range(w)] + [0] * (words * 16 - w)
            for i in range(words):
                v = 0
                for bit in bits[i * 16:(i + 1) * 16]:
                    v = (v << 1) | bit
                out += struct.pack('>H', v)
    return out


def rle(data):
    """ByteRun1 with 8-bit elements, literal runs only (always valid, a little larger)."""
    out = b''
    for i in range(0, len(data), 128):
        chunk = data[i:i + 128]
        out += bytes([len(chunk) - 1]) + chunk
    return out


def chunk(tag, body):
    return tag + struct.pack('>L', len(body)) + body + (b'\0' if len(body) & 1 else b'')


def colour_icon(px, size=SIZE):
    """FORM ICON: index 0 transparent, the rest RGB quantised to 6 levels per channel."""
    q = lambda c: min(5, (c + 25) // 51) * 51
    palette, index = [(0, 0, 0)], []
    for r, g, b, a in px:
        if a < 128:
            index.append(0)
            continue
        c = (q(r), q(g), q(b))
        if c not in palette:
            palette.append(c)
        index.append(palette.index(c))
    assert len(palette) <= 256
    img = rle(bytes(index))
    pal = rle(b''.join(bytes(c) for c in palette))
    face = struct.pack('>BBBBH', size - 1, size - 1, 0, 0x11, len(palette) * 3 - 1)
    imag = struct.pack('>BBBBBBHH', 0, len(palette) - 1, 0x03, 1, 1, 8, len(img) - 1, len(pal) - 1) + img + pal
    body = b'ICON' + chunk(b'FACE', face) + chunk(b'IMAG', imag)
    return b'FORM' + struct.pack('>L', len(body)) + body


def amiga_str(t):
    b = t.encode('latin-1') + b'\0'
    return struct.pack('>L', len(b)) + b


def icon(px, stack, size=SIZE, otype=3, default_tool=None, tooltypes=()):   # otype: do_Type, 1 disk 2 drawer 3 tool 4 project 5 trashcan
    w = h = size
    gadget = struct.pack('>LhhhhHHHLLLLLHL',
                         0, 0, 0, w, h,
                         0x0004,        # Flags: GFLG_GADGIMAGE, complement highlight
                         0x0003,        # Activation: RELVERIFY | GADGIMMEDIATE
                         0x0001,        # GadgetType: BOOLGADGET
                         1,             # GadgetRender: an image follows
                         0, 0, 0, 0, 0,
                         1)             # UserData: WB_DISKREVISION
    diskobj = struct.pack('>HH', 0xE310, 1) + gadget + struct.pack(
        '>BBLLllLLl',
        otype, 0,                      # do_Type (WBTOOL for the app icon)
        1 if default_tool else 0,      # do_DefaultTool, do_ToolTypes: non-zero = data follows the image
        1 if tooltypes else 0,
        NO_ICON_POSITION, NO_ICON_POSITION,
        0, 0, stack)
    image = struct.pack('>hhhhhLBBL', 0, 0, w, h, 2, 1, 3, 0, 0) + planes([classic_pen(p) for p in px], w, h)
    extra = amiga_str(default_tool) if default_tool else b''
    if tooltypes:  # array size (count + 1) * 4, then each string
        extra += struct.pack('>L', (len(tooltypes) + 1) * 4) + b''.join(amiga_str(t) for t in tooltypes)
    return diskobj + image + extra + colour_icon(px, size)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('svg')
    ap.add_argument('out')
    ap.add_argument('--stack', type=int, default=49152)
    ap.add_argument('--default-tool', help='makes a project icon run by this tool (e.g. C:IconX)')
    ap.add_argument('--tooltype', action='append', default=[])
    a = ap.parse_args()
    data = icon(rgba(a.svg), a.stack, otype=4 if a.default_tool else 3,
                default_tool=a.default_tool, tooltypes=a.tooltype)
    # self-check: DiskObject 78 bytes, Image header 20 + planar data, default tool + tooltypes, then a whole FORM
    form = 78 + 20 + 2 * SIZE * ((SIZE + 15) // 16) * 2
    if a.default_tool:
        assert struct.unpack('>L', data[form:form + 4])[0] == len(a.default_tool) + 1
        form += 4 + len(a.default_tool) + 1
    if a.tooltype:
        form += 4 + sum(4 + len(t) + 1 for t in a.tooltype)
    assert data[:2] == b'\xe3\x10' and data[form:form + 4] == b'FORM'
    assert struct.unpack('>L', data[form + 4:form + 8])[0] + 8 == len(data) - form
    assert struct.unpack('>l', data[74:78])[0] == a.stack
    open(a.out, 'wb').write(data)


if __name__ == '__main__':
    main()
