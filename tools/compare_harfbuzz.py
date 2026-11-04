#!/usr/bin/env python3
"""Compare shapedump with HarfBuzz (the system libharfbuzz, through ctypes).

    python3 tools/compare_harfbuzz.py FONT TEXT [FEATURE...]
    python3 tools/compare_harfbuzz.py --file FONT TEXTFILE   (one text per line)

Prints the lines where glyphs, clusters, advances or offsets differ and
exits non-zero when any do.
"""
import ctypes, ctypes.util, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DUMP = os.path.join(HERE, '..', 'build', 'linux', 'release', 'shapedump')

hb = ctypes.CDLL(ctypes.util.find_library('harfbuzz') or 'libharfbuzz.so.0')


class Info(ctypes.Structure):
    _fields_ = [('codepoint', ctypes.c_uint32), ('mask', ctypes.c_uint32),
                ('cluster', ctypes.c_uint32), ('v1', ctypes.c_uint32), ('v2', ctypes.c_uint32)]


class Pos(ctypes.Structure):
    _fields_ = [('x_advance', ctypes.c_int32), ('y_advance', ctypes.c_int32),
                ('x_offset', ctypes.c_int32), ('y_offset', ctypes.c_int32), ('var', ctypes.c_uint32)]


class Feature(ctypes.Structure):
    _fields_ = [('tag', ctypes.c_uint32), ('value', ctypes.c_uint32),
                ('start', ctypes.c_uint), ('end', ctypes.c_uint)]


hb.hb_blob_create_from_file.restype = ctypes.c_void_p
hb.hb_face_create.restype = ctypes.c_void_p
hb.hb_face_create.argtypes = [ctypes.c_void_p, ctypes.c_uint]
hb.hb_font_create.restype = ctypes.c_void_p
hb.hb_font_create.argtypes = [ctypes.c_void_p]
hb.hb_buffer_create.restype = ctypes.c_void_p
hb.hb_buffer_add_utf8.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint, ctypes.c_int]
hb.hb_buffer_guess_segment_properties.argtypes = [ctypes.c_void_p]
hb.hb_shape_full.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_char_p)]
# Only the OpenType shaper: fonts with Graphite tables would otherwise use
# HarfBuzz's Graphite shaper, which this library does not copy.
OT_ONLY = (ctypes.c_char_p * 2)(b'ot', None)
hb.hb_buffer_get_glyph_infos.restype = ctypes.POINTER(Info)
hb.hb_buffer_get_glyph_infos.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
hb.hb_buffer_get_glyph_positions.restype = ctypes.POINTER(Pos)
hb.hb_buffer_get_glyph_positions.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
hb.hb_buffer_destroy.argtypes = [ctypes.c_void_p]
hb.hb_feature_from_string.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(Feature)]

_fonts = {}


def hb_font(path):
    if path not in _fonts:
        blob = hb.hb_blob_create_from_file(path.encode())
        face = hb.hb_face_create(blob, 0)
        _fonts[path] = hb.hb_font_create(face)   # scale defaults to upem
    return _fonts[path]


def hb_shape(path, text, feats):
    buf = hb.hb_buffer_create()
    data = text.encode()
    hb.hb_buffer_add_utf8(buf, data, len(data), 0, len(data))
    hb.hb_buffer_guess_segment_properties(buf)
    arr = (Feature * max(1, len(feats)))()
    for i, s in enumerate(feats):
        hb.hb_feature_from_string(s.encode(), -1, ctypes.byref(arr[i]))
    hb.hb_shape_full(hb_font(path), buf, arr, len(feats), OT_ONLY)
    n = ctypes.c_uint()
    inf = hb.hb_buffer_get_glyph_infos(buf, ctypes.byref(n))
    pos = hb.hb_buffer_get_glyph_positions(buf, ctypes.byref(n))
    out = []
    for i in range(n.value):
        s = '%d=%d' % (inf[i].codepoint, inf[i].cluster)
        if pos[i].x_offset or pos[i].y_offset:
            s += '@%d,%d' % (pos[i].x_offset, pos[i].y_offset)
        s += '+%d' % pos[i].x_advance
        out.append(s)
    hb.hb_buffer_destroy(buf)
    return '[' + '|'.join(out) + ']'


def ours(path, text, feats):
    r = subprocess.run([DUMP, path, text] + feats, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else 'CRASH ' + r.stderr.strip()[:200]


def main():
    args = sys.argv[1:]
    if args and args[0] == '--file':
        path = args[1]
        texts = [l.rstrip('\n') for l in open(args[2], encoding='utf-8') if l.strip()]
        feats = args[3:]
    else:
        path, texts, feats = args[0], [args[1]], args[2:]
    bad = 0
    for t in texts:
        a, b = ours(path, t, feats), hb_shape(path, t, feats)
        if a != b:
            bad += 1
            print('DIFF %r\n  ours %s\n  hb   %s' % (t, a, b))
    print('%s: %d of %d texts differ' % (os.path.basename(path), bad, len(texts)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
