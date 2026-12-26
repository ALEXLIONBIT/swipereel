#!/usr/bin/python3
"""Testo meme in PNG trasparente con emoji a colori (PangoCairo: DejaVu Sans Bold + fallback Noto Color Emoji).
Uso: textpng.py TESTO.txt FONTSIZE OUT.png [BORDER=5]"""
import sys
import gi
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo
import cairo


def main():
    txt, size, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    border = int(sys.argv[4]) if len(sys.argv) > 4 else 5
    text = open(txt, encoding="utf-8").read().strip("\n")
    fd = Pango.FontDescription("DejaVu Sans Bold")
    fd.set_absolute_size(size * Pango.SCALE)          # pixel, non punti

    probe = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1)
    layout = PangoCairo.create_layout(cairo.Context(probe))
    layout.set_font_description(fd)
    layout.set_text(text, -1)
    _, log = layout.get_pixel_extents()
    pad = border + 3
    W, H = log.width + 2 * pad, log.height + 2 * pad

    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    cr = cairo.Context(surf)
    layout = PangoCairo.create_layout(cr)
    layout.set_font_description(fd)
    layout.set_text(text, -1)
    layout.set_alignment(Pango.Alignment.CENTER)
    layout.set_width(log.width * Pango.SCALE)
    cr.move_to(pad, pad)
    PangoCairo.layout_path(cr, layout)                # contorno nero (come il vecchio drawtext)
    cr.set_source_rgb(0, 0, 0)
    cr.set_line_width(2 * border)
    cr.stroke_preserve()
    cr.set_source_rgb(1, 1, 1)
    cr.fill()
    cr.move_to(pad, pad)
    PangoCairo.show_layout(cr, layout)                # emoji a colori sopra
    surf.write_to_png(out)


if __name__ == "__main__":
    main()