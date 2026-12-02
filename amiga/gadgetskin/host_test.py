#!/usr/bin/env python3
"""Host checks for GadgetSkin's cached-image fix (no Amiga needed).

1. ROM proof (Kickstart 3.1 intuition 40.85, skipped if the ROM is absent): window gadget images
   come from a per-screen cache at Screen+438+which*4; NewObject runs only on an empty slot, so
   images of an already open screen never pass OM_NEW after GadgetSkin starts.
2. ROM proof: sysiclass instance data is 16 bytes of pre-rendered state; SYSIA_Which is not kept,
   so GadgetSkin must learn it at OM_NEW or from the system gadget rendering the image.
3. which_for_gtype() from gadgetskin.c, compiled for the host, maps system gadget types to Which.
4. scale_rgb() from gadgetskin.c box-filters skin art down to the title bar size: anti-aliased
   edges keep intermediate colours, no source row is dropped (owner: "fuzzy edges, no antialias").
Usage: host_test.py [kickstart.rom]
"""
import os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROM = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/Code/UP-Term/roms/kick40068-a1200.rom')


def rom_check():
    if not os.path.isfile(ROM):
        print('[SKIP] ROM check: %s missing' % ROM)
        return
    rom = open(ROM, 'rb').read()
    base = 0xF80000
    at = lambda a, n: rom[a - base:a - base + n]
    assert at(0xFE0C86, 4) == bytes.fromhex('41ea01b6'), 'lea a2@(438),a0 (cache slot base)'
    assert at(0xFE0C8E, 4) == bytes.fromhex('4a936652'), 'tstl a3@; bnes skip NewObject when cached'
    assert at(0xFE0CA8, 6) == bytes.fromhex('2f3c8002000d'), 'SYSIA_Which tag pushed for NewObject'
    assert at(0xFE0CD2, 6) == bytes.fromhex('4eb900fe518a'), 'jsr NewObject'
    assert at(0xFE0CD8, 2) == bytes.fromhex('2680'), 'movel d0,a3@ (store in cache)'
    print('[OK] ROM: sysiclass gadget images cached per screen, NewObject only on empty slot')


def sysiclass_rom_check():
    if not os.path.isfile(ROM):
        print('[SKIP] sysiclass ROM check: %s missing' % ROM)
        return
    rom = open(ROM, 'rb').read()
    at = lambda a, n: rom[a - 0xF80000:a - 0xF80000 + n]
    assert at(0xFD98EC, 6) == bytes.fromhex('2f3c00fd9938'), 'sysiclass dispatcher fd9938 pushed for MakeClass'
    assert at(0xFD98F2, 4) == bytes.fromhex('48780010'), 'sysiclass InstSize 16'
    print('[OK] ROM: sysiclass has 16 bytes instance data, filled from a render table (no SYSIA_Which kept)')


def gtype_check():
    src = open(os.path.join(HERE, 'gadgetskin.c')).read()
    fn = re.search(r'static LONG which_for_gtype\(.*?\n}\n', src, re.S).group(0)
    test = r'''
#include <stdio.h>
typedef unsigned short UWORD; typedef long LONG;
#define GTYP_SYSGADGET 0x8000
#define GTYP_SYSTYPEMASK 0x00F0
#define GTYP_SIZING 0x0010
#define GTYP_WDRAGGING 0x0020
#define GTYP_WDEPTH 0x0040
#define GTYP_SDEPTH 0x0050
#define GTYP_WZOOM 0x0060
#define GTYP_CLOSE 0x0080
#define DEPTHIMAGE 0
#define ZOOMIMAGE 1
#define SIZEIMAGE 2
#define CLOSEIMAGE 3
#define SDEPTHIMAGE 5
%s
int main(void) {
    int fails = 0;
    fails += which_for_gtype(0x8080) != 3;  /* close */
    fails += which_for_gtype(0x8040) != 0;  /* window depth */
    fails += which_for_gtype(0x8060) != 1;  /* zoom */
    fails += which_for_gtype(0x8010) != 2;  /* sizing */
    fails += which_for_gtype(0x8050) != 5;  /* screen depth */
    fails += which_for_gtype(0x8020) != -1; /* drag bar has no image */
    fails += which_for_gtype(0x0080) != -1; /* not a system gadget */
    fails += which_for_gtype(0x0001) != -1; /* boolean app gadget */
    return fails;
}
''' % fn
    with tempfile.TemporaryDirectory() as d:
        c, exe = os.path.join(d, 't.c'), os.path.join(d, 't')
        open(c, 'w').write(test)
        subprocess.run(['cc', '-Wall', '-o', exe, c], check=True)
        r = subprocess.run([exe], capture_output=True, text=True)
        assert r.returncode == 0, '%d mapping failures' % r.returncode
    print('[OK] which_for_gtype: close/depth/zoom/size/screen-depth mapped, others -> -1')


def scale_check():
    src = open(os.path.join(HERE, 'gadgetskin.c')).read()
    fn = re.search(r'struct Art \{.*?\n\};\n', src, re.S).group(0)
    fn += re.search(r'static void scale_rgb\(.*?\n}\n', src, re.S).group(0)
    test = r'''
#include <stdio.h>
typedef unsigned char UBYTE; typedef unsigned short UWORD; typedef short WORD;
typedef long LONG; typedef unsigned long ULONG;
%s
int main(void) {
    /* 1 frame, 34x34 vertical ramp of 34 grey levels, drawn into an 11x11 title bar gadget */
    static UBYTE pal[34 * 3], pix[34 * 34], rgb[11 * 11 * 3];
    struct Art a = { 3, 1, 34, 34, 34, pal, pix };
    int i, y, levels = 0, last = -1, fails = 0;
    for (i = 0; i < 34; i++) pal[i * 3] = pal[i * 3 + 1] = pal[i * 3 + 2] = (UBYTE)(i * 7);
    for (i = 0; i < 34 * 34; i++) pix[i] = (UBYTE)(i / 34);
    scale_rgb(&a, 0, rgb, 11, 11);
    for (y = 0; y < 11; y++) { int v = rgb[y * 33]; if (v != last) levels++; last = v; }
    fails += levels != 11;            /* every output row a distinct level */
    fails += rgb[0] != 7;             /* row 0 = mean of source rows 0..2 (0, 7, 14), nearest gave 0 */
    /* 2x2 black/white checker into 1x1: box filter gives mid grey, nearest gave black or white */
    pal[0] = pal[1] = pal[2] = 0; pal[3] = pal[4] = pal[5] = 254;
    pix[0] = 0; pix[1] = 1; pix[2] = 1; pix[3] = 0; a.fw = a.h = 2; a.ncol = 2;
    scale_rgb(&a, 0, rgb, 1, 1);
    fails += rgb[0] != 127;
    return fails;
}
''' % fn
    with tempfile.TemporaryDirectory() as d:
        c, exe = os.path.join(d, 't.c'), os.path.join(d, 't')
        open(c, 'w').write(test)
        subprocess.run(['cc', '-Wall', '-o', exe, c], check=True)
        r = subprocess.run([exe], capture_output=True, text=True)
        assert r.returncode == 0, '%d scale failures' % r.returncode
    print('[OK] scale_rgb: 34px art -> 11px keeps 11 levels, checker averages to grey')


rom_check()
sysiclass_rom_check()
gtype_check()
scale_check()
