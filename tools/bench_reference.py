#!/usr/bin/env python3
"""Time FreeType and HarfBuzz on the same work as bench/bench.mettle.

    python3 tools/bench_reference.py

Calls the system libfreetype and libharfbuzz through ctypes. Each call
crosses from Python into C, which adds roughly a microsecond, so the
glyph rates here are a little lower than FreeType's own speed.
"""
import ctypes, ctypes.util, time

FT = ctypes.CDLL(ctypes.util.find_library('freetype') or 'libfreetype.so.6')
HB = ctypes.CDLL(ctypes.util.find_library('harfbuzz') or 'libharfbuzz.so.0')

FT_LOAD_RENDER = 1 << 2
FT_LOAD_NO_HINTING = 1 << 1
FT_RENDER_MODE_SDF = 5

FONTS = ['/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
         '/usr/share/fonts/opentype/linux-libertine/LinLibertine_R.otf']
PARA = ("The quick brown fox jumps over the lazy dog. Pack my box with five dozen liquor jugs. "
        "Waltz, bad nymph, for quick jigs vex! office affluent fjord. ")
TEXT = (PARA * 10).encode()


class FaceRec(ctypes.Structure):
    _fields_ = [('num_faces', ctypes.c_long), ('face_index', ctypes.c_long),
                ('face_flags', ctypes.c_long), ('style_flags', ctypes.c_long),
                ('num_glyphs', ctypes.c_long), ('family_name', ctypes.c_char_p),
                ('style_name', ctypes.c_char_p), ('num_fixed_sizes', ctypes.c_int),
                ('available_sizes', ctypes.c_void_p), ('num_charmaps', ctypes.c_int),
                ('charmaps', ctypes.c_void_p), ('generic', ctypes.c_void_p * 2),
                ('bbox', ctypes.c_long * 4), ('units_per_EM', ctypes.c_ushort),
                ('ascender', ctypes.c_short), ('descender', ctypes.c_short),
                ('height', ctypes.c_short), ('max_advance_width', ctypes.c_short),
                ('max_advance_height', ctypes.c_short), ('underline_position', ctypes.c_short),
                ('underline_thickness', ctypes.c_short), ('glyph', ctypes.c_void_p)]


def ft_rate(path, px, rounds, sdf=False):
    lib = ctypes.c_void_p()
    FT.FT_Init_FreeType(ctypes.byref(lib))
    face = ctypes.POINTER(FaceRec)()
    FT.FT_New_Face(lib, path.encode(), 0, ctypes.byref(face))
    FT.FT_Set_Pixel_Sizes(face, 0, px)
    load = FT.FT_Load_Char
    render = FT.FT_Render_Glyph
    t0 = time.perf_counter()
    n = 0
    for _ in range(rounds):
        for cp in range(33, 127):
            if sdf:
                load(face, cp, FT_LOAD_NO_HINTING)
                render(ctypes.c_void_p(face.contents.glyph), FT_RENDER_MODE_SDF)
            else:
                load(face, cp, FT_LOAD_RENDER | FT_LOAD_NO_HINTING)
            n += 1
    dt = time.perf_counter() - t0
    FT.FT_Done_Face(face)
    FT.FT_Done_FreeType(lib)
    return int(n / dt)


def hb_rate(path, rounds=200):
    HB.hb_blob_create_from_file.restype = ctypes.c_void_p
    HB.hb_face_create.restype = ctypes.c_void_p
    HB.hb_face_create.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    HB.hb_font_create.restype = ctypes.c_void_p
    HB.hb_font_create.argtypes = [ctypes.c_void_p]
    HB.hb_buffer_create.restype = ctypes.c_void_p
    HB.hb_buffer_add_utf8.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint, ctypes.c_int]
    HB.hb_buffer_guess_segment_properties.argtypes = [ctypes.c_void_p]
    HB.hb_buffer_clear_contents.argtypes = [ctypes.c_void_p]
    HB.hb_shape.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
    font = HB.hb_font_create(HB.hb_face_create(HB.hb_blob_create_from_file(path.encode()), 0))
    buf = HB.hb_buffer_create()
    t0 = time.perf_counter()
    for _ in range(rounds):
        HB.hb_buffer_clear_contents(buf)
        HB.hb_buffer_add_utf8(buf, TEXT, len(TEXT), 0, len(TEXT))
        HB.hb_buffer_guess_segment_properties(buf)
        HB.hb_shape(font, buf, None, 0)
    dt = time.perf_counter() - t0
    return int(rounds * len(TEXT) / dt)


def main():
    rows = [('FreeType raster 16 px (glyphs/s)', lambda p: ft_rate(p, 16, 40)),
            ('FreeType raster 64 px (glyphs/s)', lambda p: ft_rate(p, 64, 10)),
            ('FreeType SDF 32 px (glyphs/s)', lambda p: ft_rate(p, 32, 1, True)),
            ('HarfBuzz shape (bytes/s)', hb_rate)]
    print('work                              ' + '  /  '.join(FONTS))
    for name, fn in rows:
        print('%-33s %s' % (name, '  /  '.join(str(fn(p)) for p in FONTS)))


if __name__ == '__main__':
    main()
