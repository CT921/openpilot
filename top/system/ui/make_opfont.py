#!/usr/bin/env python3
"""
TOP: fills OpFont with the hanzi it lacks, so that any road name is drawn from the one font. How OpFont-SemiBold.otf,
the weight road names are drawn with (openpilot/system/ui/lib/runtime_font.py), was made; not run on the device.

OpFont's hanzi are IBM Plex Sans's (SC / TC / JP) at 99.2 %, 6316 of them. The rest of Plex Sans TC, and a few hanzi only
Plex Sans SC has, are added the same way: same design, same weight. What OpFont has stays as it is.

  uv run --with cffsubr top/system/ui/make_opfont.py openpilot/selfdrive/assets/fonts/OpFont-SemiBold.otf \
    IBMPlexSansTC-SemiBold.otf IBMPlexSansSC-SemiBold.otf OUT.otf

The IBM fonts: https://github.com/IBM/plex, packages/plex-sans-{tc,sc}/fonts/complete/otf/unhinted.
"""
import argparse
import importlib
import unicodedata

from fontTools.misc.transform import Scale
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

SCALE = 0.992  # of OpFont's hanzi to Plex's: 992 wide, Plex's are 1000
ONLY_SC = "㫚嗮奬彅彞"  # variants Plex Sans TC doesn't have
PRIVATE_USE = range(0xE000, 0xF900)
SAME = {"‧": "・"}  # the dot in names, as typed in Taiwan: Plex has only the other
COMPATIBILITY = (*range(0xF900, 0xFB00), *range(0x2F800, 0x2FA20))
VERSION = "Version 1.100"


def characters(font: TTFont) -> dict[int, str]:
  """character: its glyph's name"""
  return font.getBestCmap() or {}


def wanted(char: int) -> bool:
  """punctuation, symbols and CJK: not Plex's Latin, Greek and accents (the Latin is OpFont's own), nor its private use ones"""
  return char >= 0x2000 and char not in PRIVATE_USE


def add_glyphs(font: TTFont, source: TTFont, chars: list[int]) -> None:
  cff = font["CFF "].cff
  top = cff.topDictIndex[0]
  private, charstrings = top.Private, top.CharStrings
  source_glyphs, source_cmap = source.getGlyphSet(), characters(source)
  cmaps = [table.cmap for table in font["cmap"].tables if table.isUnicode()]
  order = font.getGlyphOrder()
  added: dict[str, str] = {}  # the source's glyph: its name here (one glyph can be more than one character)
  for char in chars:
    source_name = source_cmap[char]
    if source_name not in added:
      name = added[source_name] = f"u{char:04X}.plex"
      glyph = source_glyphs[source_name]
      width = round(glyph.width * SCALE)
      pen = T2CharStringPen(None if width == private.defaultWidthX else width - private.nominalWidthX, None)
      glyph.draw(TransformPen(pen, Scale(SCALE)))
      charstrings.charStrings[name] = len(charstrings.charStringsIndex)
      charstring = pen.getCharString(private)
      charstring.globalSubrs = cff.GlobalSubrs
      charstrings.charStringsIndex.append(charstring)
      order.append(name)
      font["hmtx"].metrics[name] = (width, 0)  # the side bearing is set below, from the outline
    for cmap in cmaps:
      cmap[char] = added[source_name]
  font.setGlyphOrder(order)
  top.charset = order


def add_same(font: TTFont) -> None:
  """陸 as U+F9D3, the same character as U+9678 to a reader, in some data: drawn as that one"""
  same = {ord(char): ord(other) for char, other in SAME.items()}
  same |= {char: ord(other) for char in COMPATIBILITY if len(other := unicodedata.normalize("NFC", chr(char))) == 1}
  for table in font["cmap"].tables:
    for char, other in same.items() if table.isUnicode() else ():
      if char not in table.cmap and other in table.cmap:
        table.cmap[char] = table.cmap[other]


def set_side_bearings(font: TTFont) -> None:
  glyphs, charstrings = font.getGlyphSet(), font["CFF "].cff.topDictIndex[0].CharStrings
  metrics = font["hmtx"].metrics
  for name in font.getGlyphOrder():
    if name.endswith(".plex"):
      bounds = charstrings[name].calcBounds(glyphs)
      metrics[name] = (metrics[name][0], round(bounds[0]) if bounds else 0)


def make(base: str, plex_tc: str, plex_sc: str, out: str) -> None:
  font = TTFont(base, recalcTimestamp=False)
  for path, chars in ((plex_tc, None), (plex_sc, ONLY_SC)):
    source, have = TTFont(path), characters(font)
    missing = sorted(c for c in characters(source) if c not in have)
    add_glyphs(font, source, [c for c in missing if (wanted(c) if chars is None else chr(c) in chars)])
  add_same(font)
  set_side_bearings(font)
  for name in font["name"].names:
    if name.nameID == 5:
      name.string = VERSION
  importlib.import_module("cffsubr").subroutinize(font)  # what glyphs share is kept once: a third smaller
  font.save(out)


if __name__ == "__main__":
  parser = argparse.ArgumentParser(description="Fill OpFont with the hanzi it lacks, from IBM Plex Sans")
  for arg in ("base", "plex_tc", "plex_sc", "out"):
    parser.add_argument(arg)
  make(**vars(parser.parse_args()))
