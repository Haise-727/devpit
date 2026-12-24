#!/usr/bin/env python3
"""Cuts the two small icon fonts the window carries out of Material Symbols
Rounded (Apache 2.0, github.com/google/material-design-icons). Run it again
after using a new icon; it needs fontTools.

    python3 make-icons.py "MaterialSymbolsRounded[FILL,GRAD,opsz,wght].ttf"
"""
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ICONS = """add apps arrow_forward bedtime bolt chat check_circle close code content_copy delete delete_forever deployed_code description dns download edit eject error expand_less expand_more folder folder_open hard_drive health_and_safety history hub keep lan memory monitor_heart neurology notes open_in_new palette play_arrow play_circle refresh restart_alt rocket_launch save search send settings smart_toy sort stop sync terminal tune upload visibility warning""".split()

OUT = Path(__file__).resolve().parent.parent / "fonts"


def cut(source, filled, family, file):
    font = instancer.instantiateVariableFont(TTFont(source), {"FILL": filled, "GRAD": 0, "opsz": 24, "wght": 400})
    names = set(font.getGlyphOrder())
    missing = [icon for icon in ICONS if icon not in names]
    if missing:
        sys.exit("not in this font: " + " ".join(missing))
    options = subset.Options()
    options.layout_closure = False
    options.layout_features = ["*"]
    options.glyph_names = True
    options.name_IDs = ["*"]
    cutter = subset.Subsetter(options)
    # the letters an icon's name is spelled with, and the icons themselves
    cutter.populate(text="".join(sorted(set("".join(ICONS)))), glyphs=ICONS)
    cutter.subset(font)
    for record in font["name"].names:
        if record.nameID in (1, 16):
            record.string = family
        elif record.nameID == 4:
            record.string = family
        elif record.nameID == 6:
            record.string = family.replace(" ", "")
    OUT.mkdir(exist_ok=True)
    font.save(OUT / file)
    print(f"{file}: {(OUT / file).stat().st_size // 1024} KB")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    cut(sys.argv[1], 0, "devpit Icons", "icons.ttf")
    cut(sys.argv[1], 1, "devpit Icons Filled", "icons-filled.ttf")
