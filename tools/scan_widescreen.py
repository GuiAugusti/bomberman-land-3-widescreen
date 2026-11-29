"""Rerun the widescreen searches from docs/WIDESCREEN_RESEARCH.md.

    python tools/scan_widescreen.py <SLPM_626.43> <OVL folder> [BATTLES.ELF]

Prints: the 2D GS-position sites (pos*16 + 0x8000), callers of the 2D chunk functions
(0x12E830 open / 0x12E860 close), callers of the camera builder, which overlays draw 2D or use
the camera, the orthographic-layer users, and, with BATTLES.ELF, RenderWare's
RwCameraSetViewWindow and its callers. Reads the game files given; writes nothing.
"""
import os, sys, bisect
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mips import load_elf_seg, words, jal_target, func_starts

OPEN, CLOSE, CAMERA, ORTHO_SET = 0x12E830, 0x12E860, 0x132740, 0x131970


def xy_sites(ws):
    """addiu rX, rY, 0x7FFF followed by addiu rX, rX, 1: the 2D code's '+ 0x8000'"""
    out = []
    for a, w in ws.items():
        if (w >> 26) == 9 and (w & 0xFFFF) == 0x7FFF:
            rt = (w >> 16) & 31
            for k in range(1, 7):
                w2 = ws.get(a + 4 * k, 0)
                if (w2 >> 26) == 9 and (w2 & 0xFFFF) == 1 and (w2 >> 16) & 31 == rt and (w2 >> 21) & 31 == rt:
                    out.append(a)
                    break
    return out


def main_elf(path):
    base, blob = load_elf_seg(path)[0]
    ws = dict(words(blob, base))
    st = func_starts(blob, base)
    fn = lambda a: st[bisect.bisect_right(st, a) - 1]
    sites = xy_sites(ws)
    print('2D position sites: %d in %d functions' % (len(sites), len({fn(a) for a in sites})))
    for t, name in ((OPEN, 'open chunk'), (CLOSE, 'close chunk'), (CAMERA, 'Camera_BuildMatrices')):
        calls = [a for a, w in ws.items() if jal_target(a, w) == t]
        print('%-22s %3d call sites in %3d functions' % (name, len(calls), len({fn(a) for a in calls})))


def overlays(folder):
    for f in sorted(os.listdir(folder)):
        b = open(os.path.join(folder, f), 'rb').read()
        base = 0x3F8E80 if f.upper() == 'A314.BIN' else 0x3B8180
        ws = dict(words(b, base))
        n = lambda t: sum(1 for a, w in ws.items() if jal_target(a, w) == t)
        c640 = sum(1 for w in ws.values() if (w >> 26) == 15 and (w & 0xFFFF) == 0x4420)
        print('%-13s close chunk %3d  camera %2d  ortho %d  640.0 %2d  2D sites %d'
              % (f, n(CLOSE), n(CAMERA) + n(0x132CA0) + n(0x132A40), n(ORTHO_SET), c640, len(xy_sites(ws))))


def battles(path):
    segs = [s for s in load_elf_seg(path) if s[0] == 0x100000]
    base, blob = segs[0]
    ws = dict(words(blob, base))
    # RwCameraSetViewWindow: copies the RwV2d to camera+0x68 (ldl/ldr, sdl/sdr), then 1/x, 1/y to +0x70/+0x74
    sdl = (0x2C << 26) | (16 << 21) | (2 << 16) | 0x6F       # sdl v0, 0x6f(s0)
    sdr = (0x2D << 26) | (16 << 21) | (2 << 16) | 0x68       # sdr v0, 0x68(s0)
    hits = [a for a, w in ws.items() if w == sdl and ws.get(a + 4) == sdr]
    print('RwCameraSetViewWindow store sites:', [hex(a) for a in sorted(hits)])
    for t in (0x246310,):
        print('callers of %s:' % hex(t), [hex(a) for a, w in ws.items() if jal_target(a, w) == t])


if __name__ == '__main__':
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main_elf(sys.argv[1])
    overlays(sys.argv[2])
    if len(sys.argv) > 3:
        battles(sys.argv[3])
