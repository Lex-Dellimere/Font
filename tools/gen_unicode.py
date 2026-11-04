#!/usr/bin/env python3
"""Generates src/text/unicode_data.mettle from the Unicode Character Database.

Inputs (downloaded once, then read from a cache directory outside the repo):
  UnicodeData.txt                       canonical combining class, decompositions
  extracted/DerivedGeneralCategory.txt  General_Category
  DerivedCoreProperties.txt             Default_Ignorable_Code_Point
  DerivedNormalizationProps.txt         Full_Composition_Exclusion
  auxiliary/GraphemeBreakProperty.txt   Grapheme_Cluster_Break

Output: tables of merged runs (start, value) for the per code point
properties, searched with a binary search, and sorted pair tables for
canonical decomposition and composition. Hangul syllables are not in the
tables; the Mettle code handles them with the arithmetic from Unicode chapter 3.

Usage:
  python3 tools/gen_unicode.py [--cache DIR] [--base URL] [--out FILE]
"""
import argparse
import os
import sys
import tempfile
import urllib.request

BASE = "https://www.unicode.org/Public/UCD/latest/ucd/"
FILES = [
    "UnicodeData.txt",
    "extracted/DerivedGeneralCategory.txt",
    "DerivedCoreProperties.txt",
    "DerivedNormalizationProps.txt",
    "auxiliary/GraphemeBreakProperty.txt",
]

# Cn is 0 so that a table full of zeros means "unassigned".
GENERAL_CATEGORIES = [
    "Cn", "Lu", "Ll", "Lt", "Lm", "Lo", "Mn", "Mc", "Me", "Nd", "Nl", "No",
    "Pc", "Pd", "Ps", "Pe", "Pi", "Pf", "Po", "Sm", "Sc", "Sk", "So", "Zs",
    "Zl", "Zp", "Cc", "Cf", "Cs", "Co",
]
GC_ID = {name: i for i, name in enumerate(GENERAL_CATEGORIES)}
FLAG_DEFAULT_IGNORABLE = 32
FLAG_GRAPHEME_EXTEND = 64
MAX_CP = 0x10FFFF

# Hangul syllables, decomposed by arithmetic instead of by table.
HANGUL_FIRST, HANGUL_LAST = 0xAC00, 0xD7A3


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
    """Yields (lo, hi, fields) for each data line of a UCD property file."""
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
            yield lo, hi, fields[1:]


def build_runs(values):
    """Merges equal neighbours: returns the start of each run and its value.
    The first run starts at 0, so a binary search always finds a run."""
    starts, vals = [], []
    for cp, v in enumerate(values):
        if cp == 0 or v != values[cp - 1]:
            starts.append(cp)
            vals.append(v)
    return starts, vals


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=os.path.join(tempfile.gettempdir(), "font-ucd-cache"))
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--out", default=os.path.join(here, "..", "src", "text", "unicode_data.mettle"))
    args = ap.parse_args()
    paths = fetch(args.cache, args.base)
    n = MAX_CP + 1

    # UnicodeData.txt: combining class and decomposition mapping.
    ccc = bytearray(n)
    decomp = {}
    with open(paths["UnicodeData.txt"], encoding="utf-8") as f:
        for line in f:
            fields = line.rstrip("\n").split(";")
            if len(fields) < 6:
                continue
            cp = int(fields[0], 16)
            ccc[cp] = int(fields[3])
            d = fields[5]
            # A mapping with a <tag> is a compatibility mapping; skip it.
            if d and not d.startswith("<"):
                decomp[cp] = [int(x, 16) for x in d.split()]
    version = "unknown"
    with open(paths["DerivedCoreProperties.txt"], encoding="utf-8") as f:
        first = f.readline().strip()  # "# DerivedCoreProperties-18.0.0.txt"
        if first.startswith("# DerivedCoreProperties-") and first.endswith(".txt"):
            version = first[len("# DerivedCoreProperties-"):-len(".txt")]

    props = bytearray(n)  # category in the low 5 bits, flags above
    for lo, hi, fl in parse(paths["extracted/DerivedGeneralCategory.txt"]):
        for cp in range(lo, hi + 1):
            props[cp] = GC_ID[fl[0]]
    for lo, hi, fl in parse(paths["DerivedCoreProperties.txt"]):
        if fl[0] == "Default_Ignorable_Code_Point":
            for cp in range(lo, hi + 1):
                props[cp] |= FLAG_DEFAULT_IGNORABLE
    for lo, hi, fl in parse(paths["auxiliary/GraphemeBreakProperty.txt"]):
        if fl[0] in ("Extend", "SpacingMark", "ZWJ"):
            for cp in range(lo, hi + 1):
                props[cp] |= FLAG_GRAPHEME_EXTEND

    excluded = set()
    for lo, hi, fl in parse(paths["DerivedNormalizationProps.txt"]):
        if fl[0] == "Full_Composition_Exclusion":
            excluded.update(range(lo, hi + 1))

    dec_rows = sorted((cp, m) for cp, m in decomp.items()
                      if not (HANGUL_FIRST <= cp <= HANGUL_LAST))
    for cp, m in dec_rows:
        assert len(m) in (1, 2), hex(cp)
    comp_rows = sorted((m[0], m[1], cp) for cp, m in dec_rows
                       if len(m) == 2 and cp not in excluded)

    out = []
    w = out.append
    w("// Unicode character properties for normalization and text segmentation,\n")
    w("// Unicode %s.\n" % version)
    w("//\n")
    w("// Generated by tools/gen_unicode.py from UnicodeData.txt,\n")
    w("// DerivedGeneralCategory.txt, DerivedCoreProperties.txt,\n")
    w("// DerivedNormalizationProps.txt and GraphemeBreakProperty.txt.\n")
    w("// Do not edit by hand.\n\n")
    for name, i in GC_ID.items():
        w("export const FONT_GC_%s: uint8 = %d;\n" % (name, i))
    w("\n")

    def emit_array(name, ty, items):
        w("const %s: %s[%d] = [\n" % (name, ty, len(items)))
        line = " "
        for x in items:
            piece = " %d," % x
            if len(line) + len(piece) > 100:
                w(line + "\n")
                line = " "
            line += piece
        w(line + "\n];\n\n")

    def emit_runs(prefix, values):
        starts, vals = build_runs(values)
        emit_array(prefix + "_START", "uint32", starts)
        emit_array(prefix + "_VALUE", "uint8", vals)
        w("const %s_COUNT: int64 = %d;\n\n" % (prefix, len(starts)))
        return len(starts)

    sizes = [emit_runs("PROPS", props), emit_runs("CCC", ccc)]

    emit_array("DEC_CP", "uint32", [cp for cp, m in dec_rows])
    emit_array("DEC_A", "uint32", [m[0] for cp, m in dec_rows])
    emit_array("DEC_B", "uint32", [m[1] if len(m) == 2 else 0 for cp, m in dec_rows])
    emit_array("COMP_A", "uint32", [r[0] for r in comp_rows])
    emit_array("COMP_B", "uint32", [r[1] for r in comp_rows])
    emit_array("COMP_C", "uint32", [r[2] for r in comp_rows])
    w("const DEC_COUNT: int64 = %d;\n" % len(dec_rows))
    w("const COMP_COUNT: int64 = %d;\n\n" % len(comp_rows))

    w('''// Hangul syllable arithmetic (Unicode chapter 3.12).
const S_BASE: uint32 = 0xAC00;
const L_BASE: uint32 = 0x1100;
const V_BASE: uint32 = 0x1161;
const T_BASE: uint32 = 0x11A7;
const L_COUNT: uint32 = 19;
const V_COUNT: uint32 = 21;
const T_COUNT: uint32 = 28;
const N_COUNT: uint32 = 588;
const S_COUNT: uint32 = 11172;

// Value of the last run that starts at or before cp. The first run starts at 0.
fn ucd_props(cp: uint32) -> int32 {
  if (cp > 0x10FFFF) { return 0; }
  var lo: int64 = 0;
  var hi: int64 = PROPS_COUNT;
  while (lo < hi) {
    var mid: int64 = (lo + hi) / 2;
    if (PROPS_START[mid] <= cp) { lo = mid + 1; } else { hi = mid; }
  }
  return (int32)PROPS_VALUE[lo - 1];
}

/// General_Category of cp, one of the FONT_GC_* values (FONT_GC_Cn if unassigned).
export fn font_ucd_gc(cp: uint32) -> uint8 {
  return (uint8)(ucd_props(cp) & 31);
}

/// True for Default_Ignorable_Code_Point.
export fn font_ucd_default_ignorable(cp: uint32) -> bool {
  return (ucd_props(cp) & %(di)d) != 0;
}

/// True when Grapheme_Cluster_Break is Extend, SpacingMark or ZWJ.
export fn font_ucd_grapheme_extend(cp: uint32) -> bool {
  return (ucd_props(cp) & %(ge)d) != 0;
}

/// Canonical_Combining_Class of cp (0 for starters and unassigned code points).
export fn font_ucd_ccc(cp: uint32) -> uint8 {
  if (cp > 0x10FFFF) { return 0; }
  var lo: int64 = 0;
  var hi: int64 = CCC_COUNT;
  while (lo < hi) {
    var mid: int64 = (lo + hi) / 2;
    if (CCC_START[mid] <= cp) { lo = mid + 1; } else { hi = mid; }
  }
  return CCC_VALUE[lo - 1];
}

/// One level of canonical decomposition. A pair gives *a and *b; a singleton
/// gives *a and *b = 0. Returns false (and leaves a and b alone) when cp has
/// no canonical decomposition. Hangul syllables are decomposed by arithmetic.
export fn font_ucd_decompose(cp: uint32, a: uint32*, b: uint32*) -> bool {
  if (cp >= S_BASE && cp < S_BASE + S_COUNT) {
    var si: uint32 = cp - S_BASE;
    var t: uint32 = si %% T_COUNT;
    if (t == 0) {
      *a = L_BASE + si / N_COUNT;
      *b = V_BASE + (si %% N_COUNT) / T_COUNT;
    } else {
      *a = cp - t;
      *b = T_BASE + t;
    }
    return true;
  }
  var lo: int64 = 0;
  var hi: int64 = DEC_COUNT;
  while (lo < hi) {
    var mid: int64 = (lo + hi) / 2;
    if (DEC_CP[mid] < cp) { lo = mid + 1; } else { hi = mid; }
  }
  if (lo < DEC_COUNT && DEC_CP[lo] == cp) {
    *a = DEC_A[lo];
    *b = DEC_B[lo];
    return true;
  }
  return false;
}

/// The primary composite of the pair (a, b), or 0 when there is none. Pairs
/// whose composite is excluded from composition (Full_Composition_Exclusion)
/// give 0. Hangul jamo compose by arithmetic.
export fn font_ucd_compose(a: uint32, b: uint32) -> uint32 {
  if (a >= L_BASE && a < L_BASE + L_COUNT && b >= V_BASE && b < V_BASE + V_COUNT) {
    return S_BASE + ((a - L_BASE) * V_COUNT + (b - V_BASE)) * T_COUNT;
  }
  if (a >= S_BASE && a < S_BASE + S_COUNT && (a - S_BASE) %% T_COUNT == 0
    && b > T_BASE && b < T_BASE + T_COUNT) {
    return a + (b - T_BASE);
  }
  var lo: int64 = 0;
  var hi: int64 = COMP_COUNT;
  while (lo < hi) {
    var mid: int64 = (lo + hi) / 2;
    var ma: uint32 = COMP_A[mid];
    if (ma < a || (ma == a && COMP_B[mid] < b)) { lo = mid + 1; } else { hi = mid; }
  }
  if (lo < COMP_COUNT && COMP_A[lo] == a && COMP_B[lo] == b) { return COMP_C[lo]; }
  return 0;
}
''' % {"di": FLAG_DEFAULT_IGNORABLE, "ge": FLAG_GRAPHEME_EXTEND})

    path = os.path.normpath(args.out)
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(out))
    print("wrote %s: %d bytes, %s property runs, %s combining class runs, %d decompositions, %d compositions"
          % (path, len("".join(out)), sizes[0], sizes[1], len(dec_rows), len(comp_rows)),
          file=sys.stderr)


if __name__ == "__main__":
    main()
