# GadgetSkin: OS 3.x sysiclass gadget skin patch. Build through buildq (see thoughts/spot/research/gadget-skin-patch.md).
CC      = m68k-amigaos-gcc
CFLAGS  = -m68000 -Os -noixemul -Wall -Wextra -Wno-unused-parameter -fomit-frame-pointer
LDFLAGS = -m68000 -noixemul -s

GadgetSkin: gadgetskin.c
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $<

check:
	$(CC) $(CFLAGS) -fsyntax-only gadgetskin.c

clean:
	rm -f GadgetSkin

.PHONY: check clean
