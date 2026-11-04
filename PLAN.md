# font plan

Pure Mettle font and text library. Prefix `font_`. Users: mistplot (exact
metrics), Glint apps, games, MythicUI.

Ideas taken from: stb_truetype (small, simple parser and rasteriser),
font-rs / fontdue (fast coverage-accumulation rasteriser), FreeType (CFF
hinting-free charstring interpreter, robust table checks), HarfBuzz (GSUB/GPOS
lookup model), msdfgen (MSDF). Start from MythicUI's mythic_ttf, mythic_glyph
and mythic_text and grow them.

## Module layout

```
src/font.mettle            facade: re-exports the public API
src/core/utf8.mettle       UTF-8 decode, validate, iterate (never crashes on bad bytes)
src/core/reader.mettle     bounds-checked big-endian reader for font bytes
src/sfnt/sfnt.mettle       table directory, TTC collections, checksums
src/sfnt/head.mettle       head, hhea, maxp, hmtx, vhea/vmtx, OS/2, post, name
src/sfnt/cmap.mettle       cmap formats 0, 4, 6, 12, 13, 14 (variation selectors)
src/outline/glyf.mettle    loca + glyf simple and composite glyphs
src/outline/cff.mettle     CFF and CFF2 Type 2 charstrings
src/outline/path.mettle    shared outline type (moves, lines, quads, cubics)
src/layout/kern.mettle     legacy kern table
src/layout/otl.mettle      common OpenType layout: scripts, features, coverage, class defs
src/layout/gpos.mettle     GPOS pair, single, mark-to-base, cursive
src/layout/gsub.mettle     GSUB single, multiple, alternate, ligature, contextual
src/raster/raster.mettle   anti-aliased coverage rasteriser (area accumulation)
src/raster/sdf.mettle      signed distance field from outlines
src/raster/msdf.mettle     multi-channel SDF with edge colouring
src/atlas/atlas.mettle     glyph atlas: skyline packing, pages, cache keys, eviction
src/text/shape.mettle      shaping: cmap -> GSUB -> advances -> GPOS
src/text/breaks.mettle     line break opportunities (UAX #14 subset)
src/text/layout.mettle     lines, wrapping, alignment, measuring, hit testing
```

## Build order

1. core: utf8, reader. Fuzz both.
2. sfnt: directory, head/hhea/maxp/hmtx/OS/2/name, cmap. Port from mythic_ttf.
3. outline: path type, glyf (port), then CFF/CFF2.
4. raster: coverage rasteriser (port and speed up mythic_glyph), then SDF, then MSDF.
5. metrics and kerning: kern table, then otl common code and GPOS.
6. atlas: packing and cache (from mythic_glyph).
7. text: GSUB ligatures, simple shaper, line breaking, layout (from mythic_text).
8. Tests, fuzzing on every parser, benchmarks against stb_truetype and fontdue
   numbers, docs, examples. Then move MythicUI over to font.

## Tests

- Real fonts with known metrics (checked against FreeType output).
- Raster output compared with reference bitmaps.
- Unicode line break test data for breaks.
- Fuzz every table parser with mutated fonts. Debug and release must both pass.
