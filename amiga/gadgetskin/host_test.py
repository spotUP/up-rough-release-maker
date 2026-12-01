#!/usr/bin/env python3
"""Host checks for GadgetSkin's cached-image fix (no Amiga needed).

1. ROM proof (Kickstart 3.1 intuition 40.85, skipped if the ROM is absent): window gadget images
   come from a per-screen cache at Screen+438+which*4; NewObject runs only on an empty slot, so
   images of an already open screen never pass OM_NEW after GadgetSkin starts.
2. find_which_off() from gadgetskin.c, compiled for the host, finds the SYSIA_Which byte in
   synthetic instance data whatever its width or offset.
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


def which_off_check():
    src = open(os.path.join(HERE, 'gadgetskin.c')).read()
    fn = re.search(r'static LONG find_which_off\(.*?\n}\n', src, re.S).group(0)
    test = r'''
#include <stdio.h>
#include <string.h>
typedef unsigned char UBYTE; typedef unsigned short UWORD; typedef unsigned long ULONG; typedef long LONG;
%s
int main(void) {
    static const UBYTE which[] = {0, 1, 2, 3, 5, 10, 11, 12, 13};
    UBYTE buf[9][40]; UBYTE *data[9]; int i, off, width, fails = 0;
    for (width = 1; width <= 4; width *= 2)
        for (off = 0; off + width <= 40; off += width) {
            for (i = 0; i < 9; i++) {
                memset(buf[i], 0, 40);
                buf[i][(off + 7) %% 40] = (UBYTE)(0x40 + i); /* per-object noise */
                buf[i][off + width - 1] = which[i];          /* big-endian low byte */
                data[i] = buf[i];
            }
            if (((off + 7) %% 40) >= off && ((off + 7) %% 40) < off + width) continue;
            if (find_which_off(data, which, 9, 40) != off + width - 1) { printf("FAIL w=%%d off=%%d\n", width, off); fails++; }
        }
    for (i = 0; i < 9; i++) { memset(buf[i], 0x55, 40); data[i] = buf[i]; }
    if (find_which_off(data, which, 9, 40) != -1) { puts("FAIL absent"); fails++; }
    return fails;
}
''' % fn
    with tempfile.TemporaryDirectory() as d:
        c, exe = os.path.join(d, 't.c'), os.path.join(d, 't')
        open(c, 'w').write(test)
        subprocess.run(['cc', '-Wall', '-o', exe, c], check=True)
        r = subprocess.run([exe], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout
    print('[OK] find_which_off: byte/word/long field at every offset found, absent field -> -1')


rom_check()
which_off_check()
