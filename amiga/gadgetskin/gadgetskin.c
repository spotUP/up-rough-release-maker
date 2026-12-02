/*
 * GadgetSkin: draws Intuition window system gadgets (sysiclass images) from
 * bitmap art in a GSK1 file. Design: thoughts/spot/research/gadget-skin-patch.md
 *
 * Usage: Run >NIL: GadgetSkin [FROM <file>]   (CTRL-C to remove)
 *
 * Mechanism: swaps sysiclass's cl_Dispatcher.h_Entry. Our entry tracks
 * OM_NEW / OM_DISPOSE and handles IM_DRAW / IM_DRAWFRAME for objects whose
 * SYSIA_Which has art and that draw into a MUI window; everything else goes to
 * the original dispatcher.
 * Intuition V40 creates window gadget images once per screen and caches them
 * (ROM fe0c66, screen+438), so images of an already open screen never pass
 * OM_NEW; those are matched at draw time to the system gadget rendering them.
 * Frame: V40 draws title bars, borders and the screen bar in private code with
 * DrawInfo pens only, so an optional PENS trailer in the file gives the skin's
 * frame pens; they are set on the default public screen and restored on CTRL-C.
 */
#include <string.h>
#include <exec/types.h>
#include <exec/memory.h>
#include <dos/dos.h>
#include <intuition/intuition.h>
#include <intuition/intuitionbase.h>
#include <intuition/classes.h>
#include <intuition/imageclass.h>
#include <intuition/screens.h>
#include <graphics/gfxbase.h>
#include <graphics/clip.h>
#include <graphics/layers.h>
#include <cybergraphx/cybergraphics.h>
#include <utility/tagitem.h>

#include <proto/exec.h>
#include <proto/dos.h>
#include <proto/intuition.h>
#include <proto/graphics.h>
#include <proto/utility.h>
#include <proto/cybergraphics.h>

struct IntuitionBase *IntuitionBase;
struct GfxBase *GfxBase;
struct Library *UtilityBase;
struct Library *CyberGfxBase;

static const char version[] = "$VER: GadgetSkin 1.0 (01.12.2026)";

#define DEFAULT_PATH "ENV:Sys/GadgetSkin.gsk"
#define MAX_ART 16
#define MAX_OBJ 256 /* shortcut: fixed side table, objects past 256 are looked up on every draw; grow to a hash if users hit it */

struct Art {
    UBYTE which, frames;
    UWORD fw, h, ncol;
    UBYTE *pal;    /* ncol * 3 */
    UBYTE *pix;    /* frames * fw * h */
};

static struct Art arts[MAX_ART];
static UWORD nart;
static UBYTE *file_buf;
static const UBYTE *frame_pens; /* PENS trailer: n x (dri index, R, G, B) */
static UBYTE nframe_pens;
/*
 * sysiclass (KS 3.1 intuition 40.85) keeps no SYSIA_Which in its instance data: OM_NEW maps
 * Which to a table index and pre-renders a bitmap, IM_DRAW only blits it. So the image type
 * comes from OM_NEW's tags, or for images made before GadgetSkin started (the per-screen
 * cache), from the system gadget whose GadgetRender is the image.
 */
struct ObjArt {
    Object *obj;
    struct Art *art;
};

static struct ObjArt objs[MAX_OBJ];

static struct IClass *sysi_class;
static HOOKFUNC orig_entry;
static volatile LONG in_flight;

/* ---------- art file ---------- */

static UWORD rd16(const UBYTE *p) { return (UWORD)((p[0] << 8) | p[1]); }

/* Parses GSK1 in place; art pointers point into buf. Returns FALSE on a bad file. */
static BOOL parse_art(UBYTE *buf, LONG len)
{
    const UBYTE *end = buf + len;
    UBYTE *p = buf + 6;
    UWORD count, i;

    if (len < 6 || buf[0] != 'G' || buf[1] != 'S' || buf[2] != 'K' || buf[3] != '1')
        return FALSE;
    count = rd16(buf + 4);
    for (i = 0; i < count; i++) {
        struct Art *a;
        ULONG npix;
        if (p + 8 > end)
            return FALSE;
        if (nart == MAX_ART)
            break;
        a = &arts[nart];
        a->which = p[0];
        a->frames = p[1];
        a->fw = rd16(p + 2);
        a->h = rd16(p + 4);
        a->ncol = rd16(p + 6);
        p += 8;
        if (a->frames < 1 || a->frames > 3 || !a->fw || !a->h || !a->ncol || a->ncol > 256)
            return FALSE;
        npix = (ULONG)a->frames * a->fw * a->h;
        if (p + a->ncol * 3 + npix > end)
            return FALSE;
        a->pal = p;
        p += a->ncol * 3;
        a->pix = p;
        p += npix;
        nart++;
    }
    if (i == count && p + 5 <= end && p[0] == 'P' && p[1] == 'E' && p[2] == 'N' && p[3] == 'S' &&
        p + 5 + p[4] * 4 <= end) {
        nframe_pens = p[4];
        frame_pens = p + 5;
    }
    return nart > 0;
}

static BOOL load_art(const char *path)
{
    BPTR fh = Open((STRPTR)path, MODE_OLDFILE);
    LONG len;
    BOOL ok = FALSE;

    if (!fh)
        return FALSE;
    Seek(fh, 0, OFFSET_END);
    len = Seek(fh, 0, OFFSET_BEGINNING);
    if (len > 0 && (file_buf = AllocVec(len, MEMF_ANY))) {
        if (Read(fh, file_buf, len) == len)
            ok = parse_art(file_buf, len);
    }
    Close(fh);
    return ok;
}

static struct Art *art_for(ULONG which)
{
    UWORD i;
    for (i = 0; i < nart; i++)
        if (arts[i].which == which)
            return &arts[i];
    return NULL;
}

/* ---------- object side table ---------- */

static void obj_add(Object *o, struct Art *a)
{
    UWORD i;
    Forbid();
    for (i = 0; i < MAX_OBJ; i++)
        if (!objs[i].obj) {
            objs[i].art = a;
            objs[i].obj = o;
            break;
        }
    Permit();
}

static void obj_remove(Object *o)
{
    UWORD i;
    Forbid();
    for (i = 0; i < MAX_OBJ; i++)
        if (objs[i].obj == o) {
            objs[i].obj = NULL;
            break;
        }
    Permit();
}

static struct Art *obj_art(Object *o)
{
    UWORD i;
    for (i = 0; i < MAX_OBJ; i++)
        if (objs[i].obj == o)
            return objs[i].art;
    return NULL;
}

/* SYSIA_Which of the image a system gadget of this GadgetType shows, or -1. */
static LONG which_for_gtype(UWORD type)
{
    if (!(type & GTYP_SYSGADGET))
        return -1;
    switch (type & GTYP_SYSTYPEMASK) {
    case GTYP_SIZING: return SIZEIMAGE;
    case GTYP_WDEPTH: return DEPTHIMAGE;
    case GTYP_SDEPTH: return SDEPTHIMAGE;
    case GTYP_WZOOM:  return ZOOMIMAGE;
    case GTYP_CLOSE:  return CLOSEIMAGE;
    }
    return -1;
}

static LONG which_in(struct Gadget *g, Object *o)
{
    for (; g; g = g->NextGadget)
        if (g->GadgetRender == (APTR)o)
            return which_for_gtype(g->GadgetType);
    return -1;
}

/* Art for an image not seen at OM_NEW: find the system gadget that renders it. */
static struct Art *art_from_gadgets(Object *o)
{
    struct Screen *s;
    struct Window *w;
    LONG which = -1;
    struct Art *a = NULL;

    /* shortcut: Forbid, not LockIBase (callers hold layer locks; LockIBase would invert
       Intuition's lock order); upgrade if a window-close race shows */
    Forbid();
    for (s = IntuitionBase->FirstScreen; s && which < 0; s = s->NextScreen) {
        which = which_in(s->FirstGadget, o);
        for (w = s->FirstWindow; w && which < 0; w = w->NextWindow)
            which = which_in(w->FirstGadget, o);
    }
    Permit();
    if (which >= 0 && (a = art_for(which)))
        obj_add(o, a); /* not found: no negative cache, a later gadget may still adopt it */
    return a;
}

/* ---------- drawing ---------- */

static struct Screen *screen_of(struct RastPort *rp)
{
    struct Layer *l = rp->Layer;
    struct Screen *s;

    if (!l)
        return NULL;
    if (l->Window)
        return ((struct Window *)l->Window)->WScreen;
    /* shortcut: screen list walked under Forbid, not LockIBase (we hold layer locks here,
       LockIBase would invert Intuition's lock order); upgrade if a screen-close race shows */
    Forbid();
    for (s = IntuitionBase->FirstScreen; s; s = s->NextScreen)
        if (s->BarLayer == l)
            break;
    Permit();
    return s;
}

/* Skin art goes to MUI windows only (owner 2026-12-02); Shell, Workbench, GadTools, ReAction keep stock
   gadgets. The image objects are shared per screen, so this is decided per draw from the RastPort.
   OpenMUI (window.c) sets win->UserData to its Window.mui object. Other programs put
   anything in UserData, so every pointer is checked (non-NULL, even, TypeOfMem) before it is read, and
   the object's class chain is matched by cl_ID "Window.mui" (MUI builds its classes with MakeClass(id)).
   shortcut: stock MUI 3.8 (muimaster 19.35) leaves UserData NULL (rig probe 2026-12-02), so its windows
   keep stock gadgets; OpenMUI is the installed MUI. Find another MUI 3.8 marker if 3.8 must be skinned.
   By name rather than MUI_GetClass(): no muimaster.library open from a dispatcher running on any task
   under layer locks, no 1 s lag for the first MUI app started after us, nothing pinned in memory. */
static BOOL ram_ptr(const void *p) { return p && !((ULONG)p & 1) && TypeOfMem((APTR)p); }

static BOOL mui_window(struct RastPort *rp)
{
    struct Window *w;
    UBYTE *ud;
    struct IClass *cl;
    UWORD depth;

    if (!rp || !rp->Layer || !(w = (struct Window *)rp->Layer->Window))
        return FALSE;
    ud = (UBYTE *)w->UserData;
    if (!ram_ptr(ud) || !ram_ptr(ud - sizeof(struct _Object)))
        return FALSE;
    cl = OCLASS(ud);
    for (depth = 0; depth < 16 && ram_ptr(cl); depth++, cl = cl->cl_Super)
        if (ram_ptr(cl->cl_ID) && !strncmp((const char *)cl->cl_ID, "Window.mui", 11))
            return TRUE;
    return FALSE;
}

static UWORD frame_for(ULONG state, UBYTE frames)
{
    UWORD f = 0;
    if (state == IDS_SELECTED || state == IDS_INACTIVESELECTED)
        f = 1;
    else if (state == IDS_INACTIVENORMAL || state == IDS_INACTIVEDISABLED)
        f = 2;
    return f < frames ? f : 0;
}

/*
 * Fills rgb (w*h*3) with the frame scaled aspect-preserving, centred, border filled with the
 * frame's top-left colour. Each output pixel is the average of the source pixels it covers (box
 * filter): skin art is drawn ~3x larger than a topaz title bar, and nearest-neighbour dropped
 * whole rows and the art's own anti-aliased edges.
 */
static void scale_rgb(const struct Art *a, UWORD frame, UBYTE *rgb, WORD w, WORD h)
{
    const UBYTE *src = a->pix + (ULONG)frame * a->fw * a->h;
    const UBYTE *bg = a->pal + src[0] * 3;
    LONG sw, sh, ox, oy, x, y, sx, sy;

    /* fit: scale = min(w/fw, h/h_art), done in integers */
    if ((LONG)w * a->h < (LONG)h * a->fw) {
        sw = w;
        sh = ((LONG)a->h * w) / a->fw;
    } else {
        sh = h;
        sw = ((LONG)a->fw * h) / a->h;
    }
    if (sw < 1) sw = 1;
    if (sh < 1) sh = 1;
    ox = (w - sw) / 2;
    oy = (h - sh) / 2;

    for (y = 0; y < h; y++)
        for (x = 0; x < w; x++, rgb += 3) {
            LONG x0, x1, y0, y1;
            ULONG r = 0, g = 0, b = 0, n = 0;
            if (y < oy || y >= oy + sh || x < ox || x >= ox + sw) {
                rgb[0] = bg[0]; rgb[1] = bg[1]; rgb[2] = bg[2];
                continue;
            }
            y0 = ((y - oy) * a->h) / sh;
            y1 = ((y - oy + 1) * a->h) / sh;
            x0 = ((x - ox) * a->fw) / sw;
            x1 = ((x - ox + 1) * a->fw) / sw;
            if (y1 <= y0) y1 = y0 + 1;
            if (x1 <= x0) x1 = x0 + 1;
            for (sy = y0; sy < y1; sy++)
                for (sx = x0; sx < x1; sx++) {
                    const UBYTE *c = a->pal + src[sy * a->fw + sx] * 3;
                    r += c[0]; g += c[1]; b += c[2]; n++;
                }
            rgb[0] = (UBYTE)(r / n); rgb[1] = (UBYTE)(g / n); rgb[2] = (UBYTE)(b / n);
        }
}

static ULONG c32(UBYTE c) { return (ULONG)c * 0x01010101UL; }

/* ---------- art pens on the Workbench colour map ---------- */

static struct ColorMap *pen_cm; /* Workbench colour map (set by apply_pens()); with pen_scr tells a reopened Workbench */
static struct SignalSemaphore art_sem; /* draws run on any task */
static struct ColorMap *art_cm; /* colour map art_map[] belongs to */
/*
 * RGB 5:5:5 cell -> pen, open addressing: (key + 1) << 16 | pen, 0 = empty. 4:4:4 cells left
 * errors up to 15/255 and collapsed the box-filtered greys to a handful of shades; 5:5:5 halves
 * the error and FlatPapillon (light or dark) needs ~90 cells at title bar sizes (host_test lut_check).
 */
#define ART_HASH 512
static ULONG art_map[ART_HASH];
static UWORD art_nmap;
static UBYTE art_obt[256]; /* pens obtained on art_cm, released at exit */
static UWORD art_nobt;
static ULONG art_rgb[256]; /* colour (8:8:8) each pen had when cached bitmaps used it; 0 = unused */
#define ART_MAX_PENS 128 /* leave the rest of a 256 pen Workbench to programs */

static ULONG pen_rgb(struct ColorMap *cm, UBYTE pen)
{
    ULONG c[3];
    GetRGB32(cm, pen, 1, c);
    return 0x01000000UL | (c[0] >> 24) << 16 | (c[1] >> 24) << 8 | c[2] >> 24; /* top byte: used */
}

/* Pen for an RGB colour on cm. Only the Workbench colour map gets new pens (released at exit);
   a full palette or another screen gets the nearest existing colour. Call under art_sem. */
static UBYTE art_pen_for(struct ColorMap *cm, const UBYTE *c)
{
    UWORD k = (UWORD)((c[0] >> 3) << 10 | (c[1] >> 3) << 5 | c[2] >> 3), h = (k ^ k >> 7) & (ART_HASH - 1);
    LONG pen;
    if (cm != pen_cm)
        return (UBYTE)FindColor(cm, c32(c[0]), c32(c[1]), c32(c[2]), -1);
    if (art_cm != cm) { /* Workbench reopened: the old pens went with its colour map */
        art_cm = cm;
        art_nobt = 0;
        art_nmap = 0;
        memset(art_map, 0, sizeof art_map);
        memset(art_rgb, 0, sizeof art_rgb);
    }
    for (; art_map[h]; h = (h + 1) & (ART_HASH - 1))
        if (art_map[h] >> 16 == (ULONG)k + 1)
            return (UBYTE)art_map[h];
    pen = -1;
    if (art_nobt < ART_MAX_PENS) {
        /* the first colour of each 5:5:5 cell, exact: art pixels equal to a frame pen reuse that pen */
        pen = ObtainBestPen(cm, c32(c[0]), c32(c[1]), c32(c[2]),
                            OBP_Precision, PRECISION_IMAGE, OBP_FailIfBad, FALSE, TAG_END);
        if (pen >= 0)
            art_obt[art_nobt++] = (UBYTE)pen;
    }
    if (pen < 0)
        pen = FindColor(cm, c32(c[0]), c32(c[1]), c32(c[2]), -1);
    if (art_nmap < ART_HASH / 2) { /* past half full: not cached, probes stay short */
        art_map[h] = ((ULONG)k + 1) << 16 | (UBYTE)pen;
        art_nmap++;
    }
    if (!art_rgb[(UBYTE)pen])
        art_rgb[(UBYTE)pen] = pen_rgb(cm, (UBYTE)pen);
    return (UBYTE)pen;
}

/* ---------- rendered image cache ---------- */

/*
 * Scaling and pen lookup cost ~60-80 ms per draw on a 68000 (rig 6 bench), and Intuition redraws
 * every gadget on each activate/refresh, so each art+frame+size+screen is rendered once into a
 * bitmap like the screen's and each later draw is one blit. Entries live until evicted or exit.
 */
struct Cached {
    struct Art *art;
    struct ColorMap *cm; /* screen identity; pens in the bitmap belong to it */
    struct BitMap *bm;
    ULONG state; /* imp_State: the stock ring can differ per state */
    WORD w, h;
};
#define NCACHE 48 /* 9 images x 3 states x a few sizes; shortcut: round-robin eviction, LRU if sizes thrash */
static struct Cached cache[NCACHE];
static UWORD cache_next;

/* Frees every cached bitmap and forgets the art pens; release: art_cm is still alive, give its pens
   back first. Call under art_sem. */
static void cache_flush(BOOL release)
{
    UWORD i;
    for (i = 0; i < NCACHE; i++) {
        if (cache[i].bm)
            FreeBitMap(cache[i].bm);
        cache[i].bm = NULL;
    }
    if (release && art_cm)
        while (art_nobt)
            ReleasePen(art_cm, art_obt[--art_nobt]);
    art_cm = NULL;
    art_nobt = 0;
}

/* TRUE when a pen the cached bitmaps use changed colour on cm (palette prefs, a program's SetRGB32):
   chunky bitmaps hold pen numbers, so they would show the new colour. Call under art_sem. */
static BOOL art_pens_moved(struct ColorMap *cm)
{
    UWORD i;
    if (cm != art_cm)
        return FALSE;
    for (i = 0; i < 256; i++)
        if (art_rgb[i] && art_rgb[i] != pen_rgb(cm, (UBYTE)i))
            return TRUE;
    return FALSE;
}

/* Renders the frame at w x h into a new bitmap like friend; NULL on no memory. Call under art_sem. */
static struct BitMap *render(struct Art *a, UWORD frame, WORD w, WORD h, struct Screen *scr, struct BitMap *friend)
{
    ULONG n = (ULONG)w * h, i;
    UBYTE *rgb, *out;
    struct BitMap *bm;
    struct RastPort trp;
    BOOL deep = CyberGfxBase && GetCyberMapAttr(friend, CYBRMATTR_ISCYBERGFX) &&
                GetCyberMapAttr(friend, CYBRMATTR_DEPTH) > 8;

    if (!deep && !scr->ViewPort.ColorMap)
        return NULL;
    if (!(rgb = AllocVec(n * 4, MEMF_ANY))) /* RGB + one pen byte per pixel */
        return NULL;
    if (!(bm = AllocBitMap(w, h, GetBitMapAttr(friend, BMA_DEPTH), BMF_MINPLANES, friend))) {
        FreeVec(rgb);
        return NULL;
    }
    InitRastPort(&trp);
    trp.BitMap = bm;
    out = rgb + n * 3;
    scale_rgb(a, frame, rgb, w, h);
    if (deep) {
        WritePixelArray(rgb, 0, 0, w * 3, &trp, 0, 0, w, h, RECTFMT_RGB);
    } else {
        for (i = 0; i < n; i++)
            out[i] = art_pen_for(scr->ViewPort.ColorMap, rgb + i * 3);
        WriteChunkyPixels(&trp, 0, 0, w - 1, h - 1, out, w);
    }
    FreeVec(rgb);
    return bm;
}

/* Returns TRUE when drawn; FALSE means the caller falls back to the original. */
static ULONG call_orig(struct IClass *cl, Object *o, Msg msg);

/*
 * V40 border and title bar images draw the window's frame lines in their own outer pixel ring
 * (right border column edges, title bar bottom row), so art fills only the box inset by 1 pixel;
 * art over the whole box erased the window borders. The ring comes from a fresh sysiclass image:
 * the one Intuition passes was pre-rendered at OM_NEW and cached per screen, so it keeps the
 * SHINE/SHADOW pens from before apply_pens() (black title bar bottom line, white size gadget top
 * on a dark skin). Call under art_sem; NULL on no memory.
 */
static struct BitMap *render_box(struct IClass *cl, struct Art *a, struct impDraw *m, WORD w, WORD h,
                                 struct Screen *scr, struct BitMap *friend)
{
    struct BitMap *bm, *art;
    struct DrawInfo *dri;
    struct RastPort trp;
    struct impDraw d = *m;
    Object *fresh = NULL;

    if (!(art = render(a, frame_for(m->imp_State, a->frames), w - 2, h - 2, scr, friend)))
        return NULL;
    if ((bm = AllocBitMap(w, h, GetBitMapAttr(friend, BMA_DEPTH), BMF_MINPLANES, friend)) &&
        (dri = GetScreenDrawInfo(scr))) {
        fresh = NewObject(NULL, (UBYTE *)"sysiclass", SYSIA_DrawInfo, (ULONG)dri, SYSIA_Which, (ULONG)a->which,
                          SYSIA_Size, (ULONG)((scr->Flags & SCREENHIRES) ? SYSISIZE_MEDRES : SYSISIZE_LOWRES),
                          IA_Width, (ULONG)w, IA_Height, (ULONG)h, TAG_END);
        if (fresh) {
            InitRastPort(&trp);
            trp.BitMap = bm;
            d.imp_RPort = &trp;
            d.imp_Offset.X = -((struct Image *)fresh)->LeftEdge;
            d.imp_Offset.Y = -((struct Image *)fresh)->TopEdge;
            d.imp_DrInfo = dri;
            call_orig(cl, fresh, (Msg)&d); /* stock look, bypassing skin_dispatch */
            BltBitMap(art, 0, 0, bm, 1, 1, w - 2, h - 2, 0xC0, 0xFF, NULL);
            DisposeObject(fresh);
        }
        FreeScreenDrawInfo(scr, dri);
    }
    FreeBitMap(art);
    if (bm && !fresh) {
        FreeBitMap(bm);
        bm = NULL;
    }
    return bm;
}

static BOOL draw_art(struct IClass *cl, Object *o, struct impDraw *m, struct Art *a)
{
    struct Image *im = (struct Image *)o;
    struct RastPort *rp = m->imp_RPort;
    WORD x = m->imp_Offset.X + im->LeftEdge;
    WORD y = m->imp_Offset.Y + im->TopEdge;
    WORD w = im->Width, h = im->Height;
    struct Screen *scr;
    struct Cached *c = NULL;
    UWORD i;

    if (m->MethodID == IM_DRAWFRAME && m->imp_Dimensions.Width > 0 && m->imp_Dimensions.Height > 0) {
        w = m->imp_Dimensions.Width;
        h = m->imp_Dimensions.Height;
    }
    if (!rp || !rp->BitMap || w <= 2 || h <= 2 || !(scr = screen_of(rp)))
        return FALSE;

    ObtainSemaphore(&art_sem);
    for (i = 0; i < NCACHE; i++)
        if (cache[i].bm && cache[i].art == a && cache[i].state == m->imp_State && cache[i].w == w &&
            cache[i].h == h && cache[i].cm == scr->ViewPort.ColorMap) {
            c = &cache[i];
            break;
        }
    if (!c) {
        struct BitMap *bm = render_box(cl, a, m, w, h, scr, rp->BitMap);
        if (bm) {
            c = &cache[cache_next];
            cache_next = (cache_next + 1) % NCACHE;
            if (c->bm)
                FreeBitMap(c->bm);
            c->art = a; c->cm = scr->ViewPort.ColorMap; c->bm = bm; c->state = m->imp_State; c->w = w; c->h = h;
        }
    }
    if (c)
        BltBitMapRastPort(c->bm, 0, 0, rp, x, y, w, h, 0xC0);
    ReleaseSemaphore(&art_sem);
    return c != NULL;
}

/* ---------- dispatcher ---------- */

/* Calls the saved sysiclass entry with Intuition's register convention (A0 hook, A2 object, A1 msg). */
static ULONG call_orig(struct IClass *cl, Object *o, Msg msg)
{
    register ULONG d0 __asm("d0");
    register struct IClass *a0 __asm("a0") = cl;
    register Msg a1 __asm("a1") = msg;
    register Object *a2 __asm("a2") = o;

    __asm volatile("pea 1f\n\tmove.l %5,-(%%sp)\n\trts\n1:"
                   : "=r"(d0), "+r"(a0), "+r"(a1)
                   : "r"(a2), "0"(0), "m"(orig_entry)
                   : "d1", "cc", "memory");
    return d0;
}

static ULONG skin_dispatch(struct IClass *cl __asm("a0"), Object *o __asm("a2"), Msg msg __asm("a1"))
{
    ULONG rc;
    struct Art *a;

    __asm volatile("addq.l #1,%0" : "+m"(in_flight) : : "cc");
    switch (msg->MethodID) {
    case OM_NEW:
        rc = call_orig(cl, o, msg);
        if (rc && (a = art_for(GetTagData(SYSIA_Which, ~0UL, ((struct opSet *)msg)->ops_AttrList))))
            obj_add((Object *)rc, a);
        break;
    case OM_DISPOSE:
        obj_remove(o);
        rc = call_orig(cl, o, msg);
        break;
    case IM_DRAW:
    case IM_DRAWFRAME:
        if (mui_window(((struct impDraw *)msg)->imp_RPort) && ((a = obj_art(o)) || (a = art_from_gadgets(o))) &&
            draw_art(cl, o, (struct impDraw *)msg, a))
            rc = 0;
        else
            rc = call_orig(cl, o, msg);
        break;
    default:
        rc = call_orig(cl, o, msg);
        break;
    }
    __asm volatile("subq.l #1,%0" : "+m"(in_flight) : : "cc");
    return rc;
}

/* ---------- install / remove ---------- */

/* Finds sysiclass from a throwaway object (no public pointer to it in OS 3.1). */
static struct IClass *find_sysiclass(void)
{
    struct Screen *s = LockPubScreen(NULL);
    struct DrawInfo *dri;
    struct IClass *cl = NULL;
    Object *o;

    if (!s)
        return NULL;
    if ((dri = GetScreenDrawInfo(s))) {
        o = NewObject(NULL, (UBYTE *)"sysiclass", SYSIA_DrawInfo, (ULONG)dri, SYSIA_Which, CLOSEIMAGE, TAG_END);
        if (o) {
            cl = OCLASS(o);
            DisposeObject(o);
        }
        FreeScreenDrawInfo(s, dri);
    }
    UnlockPubScreen(NULL, s);
    return cl;
}

/* ---------- frame pens ---------- */

static struct Screen *pen_scr;
static UWORD old_pens[NUMDRIPENS];
static LONG new_pens[NUMDRIPENS]; /* -1: untouched */
/* allocation order when the palette has few free pens: screen bar and title bar first; the
   first NPAIRS*2 are background/text pairs */
static const UBYTE pen_order[] = { BARBLOCKPEN, BARDETAILPEN, FILLPEN, FILLTEXTPEN, BACKGROUNDPEN, TEXTPEN,
                                   SHINEPEN, SHADOWPEN, BARTRIMPEN };
#define NPAIRS 3

static void refresh_frames(struct Screen *s)
{
    struct Window *w;
    /* shortcut: Forbid, not LockIBase (no Intuition calls allowed under it); a window closing
       while RefreshWindowFrame waits could break the walk, take a window snapshot if that shows */
    Forbid();
    for (w = s->FirstWindow; w; w = w->NextWindow)
        RefreshWindowFrame(w);
    Permit();
    /* the screen bar is drawn by Intuition only on a title change: re-set the active window's
       screen title (same text) so BARBLOCK/BARDETAIL show at once */
    w = IntuitionBase->ActiveWindow;
    if (w && w->WScreen == s)
        SetWindowTitles(w, (UBYTE *)~0, w->ScreenTitle ? w->ScreenTitle : s->DefaultTitle);
}

/* Sets the skin's frame pens on Workbench; returns a bit per DrawInfo pen index set. The screen
   is not kept locked: a held lock stops IPrefs closing Workbench for a new screen mode, so
   watch_pens() re-applies on the reopened screen. */
static LONG apply_pens(void)
{
    struct DrawInfo *dri;
    UWORD i, j;
    LONG set = 0; /* bit per DrawInfo pen index set */

    for (i = 0; i < NUMDRIPENS; i++)
        new_pens[i] = -1;
    if (!(pen_scr = LockPubScreen((UBYTE *)"Workbench")))
        return 0;
    pen_cm = pen_scr->ViewPort.ColorMap; /* art pens are obtained here, with or without frame pens */
    if (!nframe_pens || !(dri = GetScreenDrawInfo(pen_scr))) {
        UnlockPubScreen(NULL, pen_scr);
        return 0;
    }
    for (j = 0; j < sizeof pen_order; j++)
        for (i = 0; i < nframe_pens; i++) {
            const UBYTE *e = frame_pens + i * 4;
            if (e[0] != pen_order[j] || e[0] >= dri->dri_NumPens || new_pens[e[0]] != -1)
                continue;
            /* FailIfBad: a full palette must not give a wrong nearest colour (purple title text);
               -2 = asked for but not obtained, the slot keeps the theme pen */
            new_pens[e[0]] = ObtainBestPen(pen_scr->ViewPort.ColorMap, c32(e[1]), c32(e[2]), c32(e[3]),
                                           OBP_Precision, PRECISION_EXACT, OBP_FailIfBad, TRUE, TAG_END);
            if (new_pens[e[0]] == -1)
                new_pens[e[0]] = -2;
        }
    /* text and its background change together, or a skin fill under a theme text pen can be unreadable */
    for (i = 0; i < NPAIRS * 2; i += 2) {
        UBYTE a = pen_order[i], b = pen_order[i + 1];
        if (new_pens[a] == -2 && new_pens[b] >= 0) { ReleasePen(pen_scr->ViewPort.ColorMap, new_pens[b]); new_pens[b] = -2; }
        if (new_pens[b] == -2 && new_pens[a] >= 0) { ReleasePen(pen_scr->ViewPort.ColorMap, new_pens[a]); new_pens[a] = -2; }
    }
    for (i = 0; i < NUMDRIPENS; i++) {
        if (new_pens[i] < 0) {
            new_pens[i] = -1;
            continue;
        }
        set |= 1L << i;
        old_pens[i] = dri->dri_Pens[i];
        dri->dri_Pens[i] = (UWORD)new_pens[i]; /* the screen's own DrawInfo: Intuition reads these pens */
    }
    FreeScreenDrawInfo(pen_scr, dri);
    /* bitmaps cached since the screen opened carry its stock frame pens in their ring */
    ObtainSemaphore(&art_sem);
    cache_flush(TRUE);
    ReleaseSemaphore(&art_sem);
    refresh_frames(pen_scr);
    UnlockPubScreen(NULL, pen_scr);
    return set;
}

/* TRUE when s is still the screen apply_pens() set (same pointer and colour map, our pens still in
   its DrawInfo; a reopened Workbench can come back at the same address with stock pens). */
static BOOL pens_ours(struct Screen *s)
{
    struct DrawInfo *dri;
    BOOL ours = s == pen_scr && s->ViewPort.ColorMap == pen_cm;
    UWORD i;

    if (ours && (dri = GetScreenDrawInfo(s))) {
        for (i = 0; i < NUMDRIPENS && i < dri->dri_NumPens; i++)
            if (new_pens[i] >= 0 && dri->dri_Pens[i] != (UWORD)new_pens[i])
                ours = FALSE;
        FreeScreenDrawInfo(s, dri);
    }
    return ours;
}

/* Workbench closed and reopened (new screen mode): its pens went with the old colour map,
   set them again on the new screen. */
static void watch_pens(void)
{
    struct Screen *s;
    BOOL ours, moved;

    if (!(s = LockPubScreen((UBYTE *)"Workbench")))
        return;
    ours = pens_ours(s);
    ObtainSemaphore(&art_sem);
    if ((moved = ours && art_pens_moved(s->ViewPort.ColorMap)))
        cache_flush(TRUE);
    ReleaseSemaphore(&art_sem);
    if (moved)
        refresh_frames(s); /* redraw with bitmaps re-rendered from the new colours */
    UnlockPubScreen(NULL, s);
    if (!ours) {
        ObtainSemaphore(&art_sem);
        cache_flush(FALSE); /* a new colour map can come back at the old address */
        ReleaseSemaphore(&art_sem);
        Printf((STRPTR)"GadgetSkin: Workbench reopened, frame pens set 0x%lx\n", apply_pens());
    }
}

static void restore_pens(void)
{
    struct DrawInfo *dri;
    struct Screen *s;
    UWORD i;

    if (!pen_scr || !(s = LockPubScreen((UBYTE *)"Workbench")))
        return;
    if (pens_ours(s) && (dri = GetScreenDrawInfo(pen_scr))) {
        for (i = 0; i < NUMDRIPENS; i++)
            if (new_pens[i] != -1) {
                dri->dri_Pens[i] = old_pens[i];
                ReleasePen(pen_scr->ViewPort.ColorMap, new_pens[i]);
            }
        FreeScreenDrawInfo(pen_scr, dri);
        refresh_frames(pen_scr);
    }
    if (s->ViewPort.ColorMap == art_cm)
        while (art_nobt)
            ReleasePen(art_cm, art_obt[--art_nobt]);
    UnlockPubScreen(NULL, s);
}

static BOOL try_remove(void)
{
    BOOL ok = FALSE;
    Forbid();
    if (sysi_class->cl_Dispatcher.h_Entry == (HOOKFUNC)(APTR)skin_dispatch) {
        sysi_class->cl_Dispatcher.h_Entry = orig_entry;
        ok = TRUE;
    }
    Permit();
    if (ok)
        while (in_flight) /* a task may still be inside skin_dispatch */
            Delay(5);
    return ok;
}

int main(void)
{
    LONG args[1] = { 0 };
    struct RDArgs *rda;
    const char *path = DEFAULT_PATH;
    int rc = RETURN_FAIL;

    IntuitionBase = (struct IntuitionBase *)OpenLibrary("intuition.library", 39);
    GfxBase = (struct GfxBase *)OpenLibrary("graphics.library", 40); /* WriteChunkyPixels */
    UtilityBase = OpenLibrary("utility.library", 39);
    CyberGfxBase = OpenLibrary("cybergraphics.library", 40); /* optional: truecolour RTG */
    if (!IntuitionBase || !GfxBase || !UtilityBase) {
        PutStr("GadgetSkin: needs OS 3.1 (graphics.library 40)\n");
        goto out;
    }
    if (!(rda = ReadArgs("FROM", args, NULL))) {
        PrintFault(IoErr(), "GadgetSkin");
        goto out;
    }
    if (args[0])
        path = (const char *)args[0];
    if (!load_art(path)) {
        Printf((STRPTR)"GadgetSkin: cannot load %s (missing or not GSK1)\n", (ULONG)path);
        FreeArgs(rda);
        goto out;
    }
    FreeArgs(rda);
    InitSemaphore(&art_sem);
    if (!(sysi_class = find_sysiclass())) {
        PutStr("GadgetSkin: sysiclass not found\n");
        goto out;
    }

    Forbid();
    orig_entry = sysi_class->cl_Dispatcher.h_Entry;
    sysi_class->cl_Dispatcher.h_Entry = (HOOKFUNC)(APTR)skin_dispatch;
    Permit();
    Printf((STRPTR)"GadgetSkin: %ld gadget images, frame pens set 0x%lx (DrawInfo index bits, %ld in skin) from %s; CTRL-C removes\n", (LONG)nart,
           apply_pens(), (LONG)nframe_pens, (ULONG)path);
    Flush(Output()); /* buffered Printf would stay unseen: we wait for CTRL-C below */

    for (;;) {
        /* shortcut: 1 s poll, no Workbench reopen notification in OS 3.x */
        while (!(SetSignal(0, SIGBREAKF_CTRL_C) & SIGBREAKF_CTRL_C)) {
            Delay(50);
            watch_pens();
        }
        if (try_remove())
            break;
        PutStr("GadgetSkin: another patch sits on top of sysiclass; remove it first\n");
    }
    restore_pens();
    cache_flush(FALSE);
    PutStr("GadgetSkin: removed\n");
    rc = RETURN_OK;

out:
    if (file_buf)
        FreeVec(file_buf);
    if (CyberGfxBase) CloseLibrary(CyberGfxBase);
    if (UtilityBase) CloseLibrary(UtilityBase);
    if (GfxBase) CloseLibrary((struct Library *)GfxBase);
    if (IntuitionBase) CloseLibrary((struct Library *)IntuitionBase);
    (void)version;
    return rc;
}
