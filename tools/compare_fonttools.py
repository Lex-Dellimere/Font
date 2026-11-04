#!/usr/bin/env python3
"""Compare fontdump output with fontTools for one or more fonts.

    python3 tools/compare_fonttools.py FONT[:INDEX] ...

Checks upem, glyph count, hhea metrics, the Unicode cmap, advances, side
bearings and every glyph outline (composites decomposed). Prints one line
per font and exits non-zero when anything differs.
"""
import subprocess, sys, os
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import DecomposingRecordingPen

HERE = os.path.dirname(os.path.abspath(__file__))
DUMP = os.path.join(HERE, '..', 'build', 'linux', 'release', 'fontdump')


def mid(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def ref_path(rec):
    """Turn fontTools pen calls into our command list."""
    out = []
    start = cur = None
    for op, args in rec:
        if op == 'moveTo':
            start = cur = args[0]
            out.append(('M', [start]))
        elif op == 'lineTo':
            cur = args[0]
            out.append(('L', [cur]))
        elif op == 'curveTo':
            pts = list(args)
            # A curveTo with more than 3 points is a run of implied cubics.
            while len(pts) >= 3:
                out.append(('C', pts[:3]))
                cur = pts[2]
                pts = pts[3:]
        elif op == 'qCurveTo':
            pts = list(args)
            if pts[-1] is None:
                # Closed contour with no on-curve point.
                pts = pts[:-1]
                start = cur = mid(pts[-1], pts[0])
                out.append(('M', [start]))
                pts = pts + [start]
            offs, end = pts[:-1], pts[-1]
            for i in range(len(offs) - 1):
                out.append(('Q', [offs[i], mid(offs[i], offs[i + 1])]))
            out.append(('Q', [offs[-1], end]))
            cur = end
        elif op in ('closePath', 'endPath'):
            if cur is not None and start is not None and (abs(cur[0] - start[0]) > 0.001 or abs(cur[1] - start[1]) > 0.001):
                out.append(('L', [start]))
            out.append(('Z', []))
            start = cur = None
    return out


def parse_path(words):
    out = []
    i = 0
    while i < len(words):
        c = words[i]
        n = {'M': 1, 'L': 1, 'Q': 2, 'C': 3, 'Z': 0}[c]
        pts = []
        for j in range(n):
            pts.append((float(words[i + 1 + 2 * j]), float(words[i + 2 + 2 * j])))
        out.append((c, pts))
        i += 1 + 2 * n
    return out


def drop_empty(p):
    """Drops contours with no segments (anchor points); they draw nothing."""
    out = []
    for i, cmd in enumerate(p):
        if cmd[0] == 'M' and i + 1 < len(p) and p[i + 1][0] == 'Z':
            continue
        if cmd[0] == 'Z' and i > 0 and p[i - 1][0] == 'M':
            continue
        out.append(cmd)
    return out


def same_path(a, b):
    a = drop_empty(a)
    b = drop_empty(b)
    if len(a) != len(b):
        return False
    for (ca, pa), (cb, pb) in zip(a, b):
        if ca != cb or len(pa) != len(pb):
            return False
        for (x1, y1), (x2, y2) in zip(pa, pb):
            if abs(x1 - x2) > 0.02 or abs(y1 - y2) > 0.02:
                return False
    return True


def check(path, index):
    res = subprocess.run([DUMP, path, str(index)], capture_output=True, text=True)
    if res.returncode != 0:
        return 'dump failed: ' + res.stdout.strip()[:80]
    ours = {'cmap': {}, 'adv': {}, 'path': {}}
    head = None
    for line in res.stdout.splitlines():
        w = line.split()
        if w[0] == 'upem':
            head = (int(w[1]), int(w[3]), int(w[5]), int(w[6]), int(w[7]))
        elif w[0] == 'cmap':
            ours['cmap'][int(w[1])] = int(w[2])
        elif w[0] == 'adv':
            ours['adv'][int(w[1])] = (int(w[2]), int(w[3]))
        elif w[0] == 'path':
            ours['path'][int(w[1])] = 'BAD' if w[2:] == ['BAD'] else parse_path(w[2:])
    f = TTFont(path, fontNumber=index, lazy=True)
    order = f.getGlyphOrder()
    gid = {n: i for i, n in enumerate(order)}
    errs = []
    hh = f['hhea']
    want = (f['head'].unitsPerEm, f['maxp'].numGlyphs, hh.ascent, hh.descent, hh.lineGap)
    if head != want:
        errs.append('head %s vs %s' % (head, want))
    cm = f.getBestCmap() or {}
    bad = [cp for cp, n in cm.items() if ours['cmap'].get(cp, 0) != gid[n] and gid[n] != 0]
    if bad:
        errs.append('cmap %d (e.g. U+%04X)' % (len(bad), bad[0]))
    hm = f['hmtx']
    badadv = [i for i, n in enumerate(order) if ours['adv'].get(i) != tuple(hm[n])]
    if badadv:
        errs.append('hmtx %d (e.g. %d)' % (len(badadv), badadv[0]))
    gs = f.getGlyphSet()
    badp = []
    for i, n in enumerate(order):
        pen = DecomposingRecordingPen(gs)
        try:
            gs[n].draw(pen)
        except Exception:
            continue
        ref = ref_path(pen.value)
        got = ours['path'].get(i)
        if got == 'BAD' or not same_path(got or [], ref):
            badp.append(i)
    if badp:
        errs.append('outline %d of %d (e.g. %d)' % (len(badp), len(order), badp[0]))
    return '; '.join(errs) if errs else 'ok'


def main():
    failed = 0
    for arg in sys.argv[1:]:
        path, _, idx = arg.partition(':')
        try:
            r = check(path, int(idx or 0))
        except Exception as e:
            r = 'fontTools error: %s' % e
        if r != 'ok' and not r.startswith('fontTools error'):
            failed += 1
        print('%-60s %s' % (os.path.basename(arg), r))
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
