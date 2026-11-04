# font

Fonts and text in pure Mettle. Functions use the `font_` prefix.

Planned features:

- TrueType and OpenType parsing (glyf and CFF outlines)
- Metrics and kerning (kern table and GPOS)
- Glyph rasterising with anti-aliasing, plus SDF and MSDF output
- A glyph atlas for GPU text
- Text layout with line breaking and basic shaping (GSUB ligatures)
- UTF-8 decoding and validation

Status: early setup. See PLAN.md.

## Build

```
mbuild build
mbuild test
```

## License

Apache-2.0.
