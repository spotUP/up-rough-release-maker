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
5. art_pen_for() / art_pens_moved() with stub graphics calls: 5:5:5 pen cells (grey ramp keeps 32
   shades, error <= 7), the 128 obtained pen cap, and a pen changing colour marks the cache stale.
6. mui_window() with a stub TypeOfMem: only a window whose UserData is a Window.mui object (or a
   subclass) is skinned; NULL, odd, non-RAM and foreign UserData draw stock.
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


def lut_check():
    src = open(os.path.join(HERE, 'gadgetskin.c')).read()
    fn = re.search(r'static ULONG c32\(.*?\n', src).group(0)
    fn += re.search(r'static struct ColorMap \*pen_cm;.*?static UBYTE art_pen_for\(.*?\n}\n', src, re.S).group(0)
    fn += re.search(r'static BOOL art_pens_moved\(.*?\n}\n', src, re.S).group(0)
    test = r'''
#include <stdio.h>
#include <string.h>
#include <stdarg.h>
typedef unsigned char UBYTE; typedef unsigned short UWORD; typedef short BOOL;
typedef long LONG; typedef unsigned long ULONG;
#define TRUE 1
#define FALSE 0
#define TAG_END 0
#define OBP_Precision 1
#define OBP_FailIfBad 2
#define PRECISION_IMAGE 0
struct ColorMap { int dummy; }; struct SignalSemaphore { int dummy; };
static ULONG palette[256]; static int next_pen = 8, obtained;
static LONG ObtainBestPen(struct ColorMap *cm, ULONG r, ULONG g, ULONG b, ...)
{ palette[next_pen] = (r >> 24) << 16 | (g >> 24) << 8 | b >> 24; obtained++; return next_pen < 256 ? next_pen++ : -1; }
static LONG FindColor(struct ColorMap *cm, ULONG r, ULONG g, ULONG b, LONG max) { return 1; }
static void GetRGB32(struct ColorMap *cm, ULONG pen, ULONG n, ULONG *c)
{ c[0] = ((palette[pen] >> 16) & 255) * 0x01010101UL; c[1] = ((palette[pen] >> 8) & 255) * 0x01010101UL; c[2] = (palette[pen] & 255) * 0x01010101UL; }
%s
int main(void) {
    static struct ColorMap wb;
    UBYTE c[3], pens[256];
    int i, shades = 0, fails = 0, maxerr = 0, before;
    pen_cm = &wb;
    for (i = 0; i < 256; i++) {
        c[0] = c[1] = c[2] = (UBYTE)i;
        pens[i] = art_pen_for(&wb, c);
        if (!i || pens[i] != pens[i - 1]) shades++;
        if (i - (int)(palette[pens[i]] & 255) > maxerr) maxerr = i - (int)(palette[pens[i]] & 255);
    }
    fails += shades != 32;            /* 4:4:4 gave 16 */
    fails += maxerr > 7;
    before = obtained;
    c[0] = c[1] = c[2] = 0x81; fails += art_pen_for(&wb, c) != pens[0x81]; /* cached: no new pen */
    fails += obtained != before;
    for (i = 0; i < 4096; i++) { c[0] = (UBYTE)((i & 15) << 4); c[1] = (UBYTE)(i >> 4 & 0xF0); c[2] = (UBYTE)((i >> 8) << 4); art_pen_for(&wb, c); }
    fails += art_nobt > ART_MAX_PENS;  /* cap holds; the rest map to existing colours */
    fails += art_pens_moved(&wb);      /* nothing changed yet */
    palette[pens[0x81]] ^= 0x10;       /* another program rewrites a pen the bitmaps use */
    fails += !art_pens_moved(&wb);
    return fails;
}
''' % fn
    with tempfile.TemporaryDirectory() as d:
        c, exe = os.path.join(d, 't.c'), os.path.join(d, 't')
        open(c, 'w').write(test)
        subprocess.run(['cc', '-Wall', '-Wno-unused-variable', '-Wno-unused-function', '-o', exe, c], check=True)
        r = subprocess.run([exe], capture_output=True, text=True)
        assert r.returncode == 0, '%d pen table failures' % r.returncode
    print('[OK] art_pen_for: grey ramp 32 shades (error <= 7), 128 pen cap, changed pen colour detected')


def mui_check():
    src = open(os.path.join(HERE, 'gadgetskin.c')).read()
    fn = re.search(r'static BOOL ram_ptr\(.*?\n', src).group(0)
    fn += re.search(r'static BOOL mui_window\(.*?\n}\n', src, re.S).group(0)
    test = r'''
#include <string.h>
typedef unsigned char UBYTE; typedef unsigned short UWORD; typedef short BOOL;
typedef unsigned long ULONG; typedef void *APTR;
#define TRUE 1
#define FALSE 0
struct IClass { struct IClass *cl_Super; const char *cl_ID; };
struct _Object { void *n[2]; struct IClass *o_Class; };
#define OCLASS(o) ((((struct _Object *)(o))[-1]).o_Class)
struct Window { void *UserData; }; struct Layer { struct Window *Window; }; struct RastPort { struct Layer *Layer; };
static char ram[4096];
static ULONG TypeOfMem(APTR p) { return (char *)p >= ram && (char *)p < ram + sizeof(ram); }
%s
static struct Window win; static struct Layer lay = { &win }; static struct RastPort rp = { &lay };
static int skinned(void *ud) { win.UserData = ud; return mui_window(&rp); }
int main(void) {
    struct IClass *root = (struct IClass *)(ram + 0), *wcl = root + 1, *sub = root + 2, *other = root + 3;
    char *name = ram + 256, *oname = ram + 300;
    struct _Object *hdr = (struct _Object *)(ram + 1024), *ohdr = hdr + 4;
    int fails = 0;
    strcpy(name, "Window.mui"); strcpy(oname, "Window.mcc");
    root->cl_ID = name + 7; /* "mui" */
    wcl->cl_Super = root; wcl->cl_ID = name;
    sub->cl_Super = wcl; sub->cl_ID = NULL;      /* private app subclass */
    other->cl_Super = root; other->cl_ID = oname;
    hdr->o_Class = sub; ohdr->o_Class = other;
    fails += !skinned(hdr + 1);                  /* MUI window, subclass of Window.mui */
    hdr->o_Class = wcl; fails += !skinned(hdr + 1);
    fails += skinned(NULL);
    fails += skinned((char *)(hdr + 1) + 1);     /* odd */
    fails += skinned(&win);                      /* not in RAM */
    fails += skinned(ohdr + 1);                  /* BOOPSI object of another class */
    fails += skinned(ram + 2048);                /* arbitrary data: class pointer NULL */
    lay.Window = NULL; fails += mui_window(&rp); /* screen bar layer */
    fails += mui_window(NULL);
    return fails;
}
''' % fn
    with tempfile.TemporaryDirectory() as d:
        c, exe = os.path.join(d, 't.c'), os.path.join(d, 't')
        open(c, 'w').write(test)
        subprocess.run(['cc', '-Wall', '-Wno-unused-variable', '-Wno-unused-function', '-o', exe, c], check=True)
        r = subprocess.run([exe], capture_output=True, text=True)
        assert r.returncode == 0, '%d MUI window failures' % r.returncode
    print('[OK] mui_window: Window.mui and subclasses skinned; NULL, odd, non-RAM, foreign UserData stock')


rom_check()
sysiclass_rom_check()
gtype_check()
scale_check()
lut_check()
mui_check()
