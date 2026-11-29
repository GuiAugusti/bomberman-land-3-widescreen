#!/usr/bin/env python3
"""Read a PCSX2 GS dump (.gs / .gs.zst / .gs.xz) and list what the game drew.

    python tools/gsdump.py <dump> [--frame N] [--area X0 Y0 X1 Y1] [--regs]

Decodes every GIF packet (PACKED, REGLIST, IMAGE), follows the GS registers and prints each
primitive drawn into the screen buffer in window pixels (after XYOFFSET), with its scissor,
texture and the packet's GIF tag. --area keeps only primitives touching that pixel box, --regs
also prints the A+D register writes. Frames are split at the dump's vsyncs (default: frame 0).
Needs: pip install zstandard (for .zst).
"""
import lzma, struct, sys

NV = {0: 1, 1: 2, 2: 2, 3: 3, 4: 3, 5: 3, 6: 2, 7: 1}
NAMES = {0x06: 'TEX0_1', 0x08: 'CLAMP_1', 0x14: 'TEX1_1', 0x18: 'XYOFFSET_1', 0x1A: 'PRMODECONT', 0x1B: 'PRMODE',
         0x3B: 'TEXA', 0x3D: 'FOGCOL', 0x3F: 'TEXFLUSH', 0x40: 'SCISSOR_1', 0x42: 'ALPHA_1', 0x45: 'DTHE',
         0x46: 'COLCLAMP', 0x47: 'TEST_1', 0x49: 'PABE', 0x4A: 'FBA_1', 0x4C: 'FRAME_1', 0x4E: 'ZBUF_1',
         0x50: 'BITBLTBUF', 0x51: 'TRXPOS', 0x52: 'TRXREG', 0x53: 'TRXDIR', 0x61: 'FINISH'}


def read_dump(path):
    raw = open(path, 'rb').read()
    if path.endswith('.zst'):
        import zstandard
        raw = zstandard.ZstdDecompressor().stream_reader(raw).read()
    elif path.endswith('.xz'):
        raw = lzma.decompress(raw)
    magic, hsize = struct.unpack_from('<II', raw, 0)
    if magic != 0xFFFFFFFF:
        raise SystemExit('old GS dump format, not supported')
    state_size = struct.unpack_from('<I', raw, 12)[0]
    pos = 8 + hsize + state_size + 8192                 # header, GS state (VRAM), privileged regs
    out = []
    while pos < len(raw):
        t = raw[pos]
        pos += 1
        if t == 0:                                      # transfer: path, size, GIF data
            size = struct.unpack_from('<I', raw, pos + 1)[0]
            out.append(('gif', raw[pos + 5:pos + 5 + size]))
            pos += 5 + size
        elif t == 1:
            out.append(('vsync', None))
            pos += 1
        elif t == 2:
            pos += 4
        elif t == 3:
            pos += 8192
        else:
            raise SystemExit('unknown packet %d' % t)
    return out


class GS:
    def __init__(self):
        self.reg, self.prim, self.verts, self.uv, self.rgba = {}, 0, [], (0, 0), 0
        self.events, self.tag = [], ''

    def vertex(self, x, y, kick):
        self.verts.append((x, y, self.uv, self.rgba))
        t = self.prim & 7
        need = NV[t]
        if len(self.verts) >= need:
            if kick:
                self.events.append(('draw', dict(prim=self.prim, reg=dict(self.reg), verts=self.verts[-need:], tag=self.tag)))
            if t in (0, 1, 3, 6, 7):
                self.verts = []
            elif t == 2:
                self.verts = self.verts[-1:]
            elif t == 4:
                self.verts = self.verts[-2:]
            elif t == 5:
                self.verts = [self.verts[0]] + self.verts[-1:]

    def write(self, reg, val, ad=False):
        self.reg[reg] = val
        if reg == 0:
            self.prim, self.verts = val & 0x7FF, []
        elif reg == 1:
            self.rgba = val & 0xFFFFFFFF
        elif reg == 3:
            self.uv = (val & 0x3FFF, (val >> 16) & 0x3FFF)
        elif reg in (4, 5, 0xC, 0xD):
            self.vertex(val & 0xFFFF, (val >> 16) & 0xFFFF, reg in (4, 5))
        elif ad:
            self.events.append(('reg', (reg, val)))

    def gif(self, data):
        p = 0
        while p + 16 <= len(data):
            lo, regs = struct.unpack_from('<QQ', data, p)
            p += 16
            nloop, flg, nreg = lo & 0x7FFF, (lo >> 58) & 3, (lo >> 60) or 16
            self.tag = '%s nloop %d regs %x' % (('PACKED', 'REGLIST', 'IMAGE', 'IMAGE')[flg], nloop, regs)
            if (lo >> 46) & 1:
                self.write(0, (lo >> 47) & 0x7FF)
            if flg == 0:
                for _ in range(nloop * nreg):
                    if p + 16 > len(data):
                        return
                    d = (regs >> (4 * (_ % nreg))) & 15
                    a, b = struct.unpack_from('<QQ', data, p)
                    p += 16
                    if d == 0xE:
                        self.write(b & 0xFF, a, ad=True)
                    elif d in (4, 5, 0xC, 0xD):
                        self.vertex(a & 0xFFFF, (a >> 32) & 0xFFFF, d in (4, 5) and not (b >> 47) & 1)
                    elif d != 0xF:
                        self.write(d, a)
            elif flg == 1:
                n = nloop * nreg
                for i in range(n):
                    if p + 8 > len(data):
                        return
                    d = (regs >> (4 * (i % nreg))) & 15
                    a = struct.unpack_from('<Q', data, p)[0]
                    p += 8
                    if d not in (0xE, 0xF):
                        self.write(d, a)
                p += 8 if n & 1 else 0
            else:
                p += nloop * 16


def main():
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    frame = int(args[args.index('--frame') + 1]) if '--frame' in args else 0
    area = [float(v) for v in args[args.index('--area') + 1:args.index('--area') + 5]] if '--area' in args else None
    gs, f = GS(), 0
    for kind, data in read_dump(args[0]):
        if kind == 'vsync':
            f += 1
            continue
        if f == frame:
            gs.gif(data)
    for kind, e in gs.events:
        if kind == 'reg':
            if '--regs' in args:
                print('   %-10s %x' % (NAMES.get(e[0], hex(e[0])), e[1]))
            continue
        r = e['reg']
        ox, oy = r.get(0x18, 0) & 0xFFFF, (r.get(0x18, 0) >> 32) & 0xFFFF
        pts = [((x - ox) / 16, (y - oy) / 16) for x, y, uv, c in e['verts']]
        if area and not any(area[0] <= x <= area[2] and area[1] <= y <= area[3] for x, y in pts):
            continue
        sc = r.get(0x40, 0)
        tex = r.get(6, 0)
        print('prim %03x  frame %08x  scissor %d-%d,%d-%d  %s  %s  %s' % (
            e['prim'], r.get(0x4C, 0) & 0xFFFFFFFF, sc & 0x7FF, (sc >> 16) & 0x7FF, (sc >> 32) & 0x7FF, (sc >> 48) & 0x7FF,
            'tex %x/%d/psm%x' % (tex & 0x3FFF, (tex >> 14) & 0x3F, (tex >> 20) & 0x3F) if e['prim'] & 0x10 else 'untextured',
            ' '.join('(%.1f,%.1f)' % p for p in pts), e['tag']))


if __name__ == '__main__':
    main()
