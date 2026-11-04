#!/usr/bin/env python3
"""Generates src/text/linebreak_data.mettle from the Unicode Character Database.

Inputs (downloaded once, then read from a cache directory outside the repo):
  LineBreak.txt, EastAsianWidth.txt, emoji/emoji-data.txt and
  extracted/DerivedGeneralCategory.txt. The two Derived files are read only
  for their "@missing" lines, which say what unassigned code points default to
  (the header of LineBreak.txt describes this less exactly).

Output: sorted, merged ranges (start, end, value) and a binary search lookup.
The value packs the line break class resolved by rule LB1 of Unicode Standard
Annex #14, plus two flags that later rules need:
  bit 6: East_Asian_Width is F, W or H (rules LB19a and LB30)
  bit 7: Extended_Pictographic and General_Category Cn (rule LB30b)
Quotation marks are split by General_Category into QU_PI, QU_PF and QU
(rules LB15a, LB15b and LB19).

Usage:
  python3 tools/gen_linebreak.py [--cache DIR] [--base URL] [--out FILE]
"""
import argparse
import os
import sys
import tempfile
import urllib.request

BASE = "https://www.unicode.org/Public/UCD/latest/ucd/"
FILES = [
    "LineBreak.txt",
    "EastAsianWidth.txt",
    "emoji/emoji-data.txt",
    "extracted/DerivedGeneralCategory.txt",
    "extracted/DerivedLineBreak.txt",
    "extracted/DerivedEastAsianWidth.txt",
]

# Order matters: the number is the class value used by breaks.mettle.
CLASSES = [
    "AL", "AK", "AP", "AS", "B2", "BA", "BB", "BK", "CB", "CL", "CM", "CP",
    "CR", "EB", "EM", "EX", "GL", "H2", "H3", "HH", "HL", "HY", "ID", "IN",
    "IS", "JL", "JT", "JV", "LF", "NL", "NS", "NU", "OP", "PO", "PR", "QU",
    "RI", "SP", "SY", "VF", "VI", "WJ", "ZW", "ZWJ", "QU_PI", "QU_PF",
]
CLASS_ID = {name: i for i, name in enumerate(CLASSES)}
FLAG_EA = 64
FLAG_PICT_CN = 128
MAX_CP = 0x10FFFF

# Names used by the "@missing" lines of the Derived files.
LB_MISSING = {"Ideographic": "ID", "Prefix_Numeric": "PR"}
EA_MISSING = {"Wide": True, "Fullwidth": True, "Halfwidth": True}


def fetch(cache, base):
    os.makedirs(cache, exist_ok=True)
    paths = {}
    for rel in FILES:
        path = os.path.join(cache, os.path.basename(rel))
        if not os.path.exists(path):
            url = base + rel
            print("downloading", url, file=sys.stderr)
            with urllib.request.urlopen(url) as r, open(path + ".part", "wb") as f:
                f.write(r.read())
            os.replace(path + ".part", path)
        paths[rel] = path
    return paths


def parse(path):
    """Yields (lo, hi, value) for each data line of a UCD property file."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            fields = [x.strip() for x in line.split(";")]
            rng = fields[0]
            if ".." in rng:
                lo, hi = (int(x, 16) for x in rng.split(".."))
            else:
                lo = hi = int(rng, 16)
            yield lo, hi, fields[1]


def parse_missing(path):
    """Yields (lo, hi, name) for the "# @missing: lo..hi; name" lines."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.startswith("# @missing:"):
                continue
            rng, name = (x.strip() for x in line[len("# @missing:"):].split(";"))
            lo, hi = (int(x, 16) for x in rng.split(".."))
            yield lo, hi, name


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=os.path.join(tempfile.gettempdir(), "font-ucd-cache"))
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--out", default=os.path.join(here, "..", "src", "text", "linebreak_data.mettle"))
    args = ap.parse_args()
    paths = fetch(args.cache, args.base)

    version = "unknown"
    with open(paths["LineBreak.txt"], encoding="utf-8") as f:
        first = f.readline().strip()  # "# LineBreak-18.0.0.txt"
        if first.startswith("# LineBreak-") and first.endswith(".txt"):
            version = first[len("# LineBreak-"):-len(".txt")]

    n = MAX_CP + 1
    lb = ["XX"] * n
    for lo, hi, name in parse_missing(paths["extracted/DerivedLineBreak.txt"]):
        if name in LB_MISSING:
            for cp in range(lo, hi + 1):
                lb[cp] = LB_MISSING[name]
    for lo, hi, v in parse(paths["LineBreak.txt"]):
        for cp in range(lo, hi + 1):
            lb[cp] = v

    gc = ["Cn"] * n
    for lo, hi, v in parse(paths["extracted/DerivedGeneralCategory.txt"]):
        for cp in range(lo, hi + 1):
            gc[cp] = v

    ea = [False] * n
    for lo, hi, name in parse_missing(paths["extracted/DerivedEastAsianWidth.txt"]):
        if name in EA_MISSING:
            for cp in range(lo, hi + 1):
                ea[cp] = True
    for lo, hi, v in parse(paths["EastAsianWidth.txt"]):
        wide = v in ("F", "W", "H")
        for cp in range(lo, hi + 1):
            ea[cp] = wide

    pict = [False] * n
    for lo, hi, v in parse(paths["emoji/emoji-data.txt"]):
        if v == "Extended_Pictographic":
            for cp in range(lo, hi + 1):
                pict[cp] = True

    # Resolve classes (LB1) and pack the value of every code point.
    vals = bytearray(n)
    for cp in range(n):
        c = lb[cp]
        if c in ("AI", "SG", "XX"):
            c = "AL"
        elif c == "SA":
            c = "CM" if gc[cp] in ("Mn", "Mc") else "AL"
        elif c == "CJ":
            c = "NS"
        elif c == "QU":
            if gc[cp] == "Pi":
                c = "QU_PI"
            elif gc[cp] == "Pf":
                c = "QU_PF"
        v = CLASS_ID[c]
        if ea[cp]:
            v |= FLAG_EA
        if pict[cp] and gc[cp] == "Cn":
            v |= FLAG_PICT_CN
        vals[cp] = v

    # Merge runs of equal values. Runs holding the default (AL, no flags) are
    # left out; the lookup answers that value for a code point in no range.
    ranges = []
    cp = 0
    while cp < n:
        v = vals[cp]
        end = cp
        while end + 1 < n and vals[end + 1] == v:
            end += 1
        if v != 0:
            ranges.append((cp, end, v))
        cp = end + 1

    out = []
    w = out.append
    w("// Line break classes for Unicode Standard Annex #14, Unicode %s.\n" % version)
    w("//\n")
    w("// Generated by tools/gen_linebreak.py from LineBreak.txt, EastAsianWidth.txt,\n")
    w("// emoji-data.txt and DerivedGeneralCategory.txt. Do not edit by hand.\n")
    w("//\n")
    w("// A value is a class (LB1 already applied) plus flag bits:\n")
    w("//   FONT_LB_FLAG_EA       East_Asian_Width is F, W or H\n")
    w("//   FONT_LB_FLAG_PICT_CN  Extended_Pictographic and General_Category Cn\n")
    w("// Quotation marks are split into QU_PI (Pi), QU_PF (Pf) and QU (the rest).\n")
    w("// Code points in no range below are AL with no flags.\n\n")
    for name, i in CLASS_ID.items():
        w("export const FONT_LB_%s: int32 = %d;\n" % (name, i))
    w("export const FONT_LB_CLASS_MASK: int32 = 63;\n")
    w("export const FONT_LB_FLAG_EA: int32 = %d;\n" % FLAG_EA)
    w("export const FONT_LB_FLAG_PICT_CN: int32 = %d;\n\n" % FLAG_PICT_CN)
    count = len(ranges)
    w("const LB_COUNT: int64 = %d;\n\n" % count)

    def table(name, ty, items):
        w("const %s: %s[%d] = [\n" % (name, ty, count))
        line = " "
        for i, x in enumerate(items):
            piece = " %d," % x
            if len(line) + len(piece) > 100:
                w(line + "\n")
                line = " "
            line += piece
        w(line + "\n];\n\n")

    table("LB_START", "uint32", [r[0] for r in ranges])
    table("LB_END", "uint32", [r[1] for r in ranges])
    table("LB_VALUE", "uint8", [r[2] for r in ranges])

    w("/// Packed class and flags of code point cp (see the top of this file).\n")
    w("export fn font_lb_value(cp: uint32) -> int32 {\n")
    w("  // Binary search for the last range that starts at or before cp.\n")
    w("  var lo: int64 = 0;\n")
    w("  var hi: int64 = LB_COUNT;\n")
    w("  while (lo < hi) {\n")
    w("    var mid: int64 = (lo + hi) / 2;\n")
    w("    if (LB_START[mid] <= cp) { lo = mid + 1; } else { hi = mid; }\n")
    w("  }\n")
    w("  if (lo == 0) { return FONT_LB_AL; }\n")
    w("  var i: int64 = lo - 1;\n")
    w("  if (cp > LB_END[i]) { return FONT_LB_AL; }\n")
    w("  return (int32)LB_VALUE[i];\n")
    w("}\n")

    path = os.path.normpath(args.out)
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(out))
    print("wrote %s: %d ranges, Unicode %s" % (path, count, version), file=sys.stderr)


if __name__ == "__main__":
    main()
