#!/usr/bin/env python3
"""Run the 2D walker on test GIF packets in an emulator and compare with a Python model.

    python tools/test_walker.py <SLPM_626.43> [--shape 16:9 | 3440x1440]

The executable's own FUN_0012e860 runs with the hook, exactly as in the game (unicorn, MIPS IV CPU).
Each test builds a VIF DIRECT chunk, closes it from a given caller and checks the coordinates and
the DMA / VIF tag. Needs: pip install unicorn keystone-engine capstone
"""
import os, struct, sys
import unicorn as U
from unicorn import mips_const as M

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_pnach import patch_words, shape, VAR_SCRN, VAR_OFF, OFF_MAGIC, VAR_D, VAR_SCA

# the screen shape under test (--shape NAME, default 16:9); the explicit expectations are for 16:9,
# other shapes are checked against the model only
SHAPE = sys.argv[sys.argv.index('--shape') + 1] if '--shape' in sys.argv else '16:9'
DEF = shape(SHAPE)['defines']
K, L16, R16, SC_L, SC_R = DEF['SQ_K'], DEF['PIC_L16'], DEF['PIC_R16'], DEF['SC_L'], DEF['SC_R']
from mips import load_elf_seg

GP = 0x33FEF0
CLOSE = 0x12E860
BUF = 0x600000                 # chunks go one after the other from here (as in a frame)
LAYER_3D, LAYER_UI = 1, 22     # the layer being drawn (gp-0x643C): 3D world / overlay
NORMAL_RA = 0x1D1DD0           # Sprite_DrawCallback's close: an ordinary 2D chunk
KICK_RA = 0x130134
VIEWPORT_RA = 0x131A6C
GLOW_RA = 0x12FE70
SCREEN_FRAME = 0x000A0000      # FBP 0, FBW 10 (640), PSMCT32


# --- GIF packet builders ---------------------------------------------------------------------------
def giftag(nloop, flg, nreg, regs, eop=1, pre=0, prim=0):
    lo = nloop | (eop << 15) | (pre << 46) | (prim << 47) | (flg << 58) | ((nreg & 15) << 60)
    return struct.pack('<QQ', lo, regs)

def ad(reg, value):
    return struct.pack('<QQ', value, reg)

def ad_packet(*pairs):
    return giftag(len(pairs), 0, 1, 0xE) + b''.join(ad(r, v) for r, v in pairs)

def xyz(x, y, z=0):
    return x | (y << 16) | (z << 32)

def sprite(x0, y0, x1, y1, prim=0x156):
    """REGLIST sprite like the game's (PRIM RGBAQ UV XYZ3 UV XYZ2, regs 0x53D310)"""
    d = struct.pack('<6Q', prim, 0x3F80000080808080, 0, xyz(x0, y0), (0x400 << 0) | (0x200 << 16), xyz(x1, y1))
    return giftag(1, 1, 6, 0x53D310) + d

def frame(value):
    return ad_packet((0x4C, value))


# --- the model (same rules as src/walker2d.s) ------------------------------------------------------
class Model:
    def __init__(self):
        self.ofx, self.scrn, self.fbad, self.prev, self.off = 0x6C00, SCREEN_FRAME, 0, 0, False
        self.fbtex, self.d = 0, 0
        self.sca, self.unclipped = None, []
        self.scl, self.cut = None, []

    def close(self, chunk, ra, held=0, layer=LAYER_3D, addr=0):
        b = bytearray(chunk)
        kick = ra == KICK_RA
        base = 0
        self.unclipped, self.cut = [], []
        if kick:
            self.ofx, self.d, self.sca, self.scl = 0x6C00, 0, None, None
            combo = int(held & 0x104 == 0x104)
            if combo and not self.prev:
                self.off = not self.off
            self.prev = combo
            self.fbad = self.fbtex = 0
        else:
            base = 1
            if self.off or 0x12F710 <= ra < 0x12FEA0:
                base = 0
        prim = 0x10
        p, end = 16, len(b)
        u16 = lambda at: struct.unpack_from('<H', b, at)[0]

        def ok():
            return base and not self.fbad

        def sx(at):
            if not ok():
                return
            x = struct.unpack_from('<H', b, at)[0]
            wx = x - self.ofx
            tme = prim & 0x10
            if not tme and (wx <= 0 or wx >= 0x27F0):
                if self.sca is not None and self.sca[0] == 'garbage':
                    return
                if self.sca is not None:                  # a fade: the last cut goes back to full
                    sca_addr, sca_buf, sca_off = self.sca
                    if sca_buf is b:
                        struct.pack_into('<HH', b, sca_off, 0, 639)
                    self.unclipped.append(sca_addr)
                    self.sca = None
                return
            if tme and self.fbtex:
                return
            c = self.ofx + 0x1400
            nx = (c + self.d + (((x - c) * K) >> 12)) & 0xFFFF
            struct.pack_into('<H', b, at, nx)
            w16 = nx - (self.ofx + self.d)
            if tme and not (L16 <= w16 <= R16) and self.scl and self.scl[3] == layer:
                a_, buf_, off_, _ = self.scl                # 2D past the picture in a 3D layer
                if buf_ is b:
                    struct.pack_into('<HH', b, off_, SC_L, SC_R)
                self.cut.append(a_)
                self.sca, self.scl = (a_, buf_, off_), None

        def tex0(at):
            v = struct.unpack_from('<I', b, at)[0]
            self.fbtex = int((v >> 14) & 0x3F == 10 and (v >> 20) & 0x30 == 0)

        def xyoffset(at):
            self.ofx = struct.unpack_from('<H', b, at)[0]
            if ok():
                new = (0x6C00 + (((self.ofx - 0x6C00) * K) >> 12)) & 0xFFFF
                struct.pack_into('<H', b, at, new)
                self.d = new - self.ofx
            else:
                self.d = 0

        def ssc(at):
            if not ok():
                return
            x0, x1 = (v & 0x7FF for v in struct.unpack_from('<HH', b, at))
            if x0 == 0 and x1 >= 639:
                if layer >= 17:
                    struct.pack_into('<HH', b, at, SC_L, SC_R)
                    self.sca = (addr + at, b, at)
                else:
                    self.scl = (addr + at, b, at, layer)
                return
            struct.pack_into('<HH', b, at, (320 + (((x0 - 320) * K) >> 12)) & 0xFFFF,
                             (319 + (((x1 - 319) * K) >> 12)) & 0xFFFF)

        def clip_pair(A, B):
            xa, xb = u16(A[1]), u16(B[1])
            if xb < xa:
                A, B, xa, xb = B, A, xb, xa
            L, R = self.ofx + self.d + L16, self.ofx + self.d + R16
            if xa >= L and xb <= R:
                return
            if xb <= L or xa >= R:
                struct.pack_into('<H', b, B[1], xa)
                return
            if not A[0] or not B[0]:
                return
            ua, ub = u16(A[0]) & 0x3FFF, u16(B[0]) & 0x3FFF
            du, dx = ub - ua, xb - xa
            trunc = lambda n, d: (abs(n) // abs(d)) * (1 if (n >= 0) == (d > 0) else -1)
            if xb > R:
                nb = (ua + du - trunc((xb - R) * du, dx)) & 0x3FFF
                struct.pack_into('<H', b, B[0], nb | (u16(B[0]) & 0xC000))
                struct.pack_into('<H', b, B[1], R)
            if xa < L:
                na = (ua + trunc((L - xa) * du, dx)) & 0x3FFF
                struct.pack_into('<H', b, A[0], na | (u16(A[0]) & 0xC000))
                struct.pack_into('<H', b, A[1], L)

        def clip_row(verts):
            if not (ok() and not self.fbtex and prim & 0x10):
                return
            t = prim & 7
            if t == 6 and len(verts) == 2:
                clip_pair(verts[0], verts[1])
            elif t in (4, 5) and len(verts) == 4:
                y = [u16(v[1] + 2) for v in verts]
                k = next((i for i in (1, 2, 3) if y[i] == y[0]), None)
                if k is None:
                    return
                clip_pair(verts[0], verts[k])
                o = [i for i in (1, 2, 3) if i != k]
                if y[o[0]] == y[o[1]]:
                    clip_pair(verts[o[0]], verts[o[1]])

        while p < end:
            lo, regs = struct.unpack_from('<QQ', b, p)
            p += 16
            nloop, nreg, flg = lo & 0x7FFF, (lo >> 60) or 16, (lo >> 58) & 3
            if lo >> 46 & 1:
                prim = (lo >> 47) & 0x17
            if flg == 0:
                done = False
                for _ in range(nloop):
                    for r in range(nreg):
                        if p >= end:
                            done = True
                            break
                        d = (regs >> (4 * r)) & 15
                        if d == 0xE:
                            reg = b[p + 8]
                            if reg == 0:
                                prim = b[p] & 0x17
                            elif reg & 0xF6 == 4:
                                sx(p)
                            elif reg == 0x06:
                                tex0(p)
                            elif reg == 0x18:
                                xyoffset(p)
                            elif reg == 0x40:
                                ssc(p)
                            elif reg == 0x4C:
                                v = struct.unpack_from('<I', b, p)[0]
                                if kick:
                                    self.scrn = v
                                else:
                                    self.fbad = int(v != self.scrn)
                        elif d == 0:
                            prim = b[p] & 0x17
                        elif d == 6:
                            tex0(p)
                        elif d & 6 == 4:
                            sx(p)
                        p += 16
                    if done:
                        break
                if done:
                    break
            elif flg == 1:
                n = nloop * nreg
                tag_end = p + ((n + 1) // 2) * 16
                if tag_end > end:
                    break
                verts, luv = [], 0
                for i in range(n):
                    d = (regs >> (4 * (i % nreg))) & 15
                    if d == 0:
                        prim = b[p] & 0x17
                    elif d == 6:
                        tex0(p)
                    elif d == 3:
                        luv = p
                    elif d & 6 == 4:
                        sx(p)
                        verts.append((luv, p))
                        luv = 0
                    p += 8
                    if i % nreg == nreg - 1 or i == n - 1:
                        clip_row(verts)
                        verts, luv = [], 0
                p = tag_end
            else:
                p += nloop * 16
        return bytes(b)


# --- the emulator ----------------------------------------------------------------------------------
class Emu:
    def __init__(self, elf):
        base, blob = load_elf_seg(elf)[0]
        self.uc = U.Uc(U.UC_ARCH_MIPS, U.UC_MODE_MIPS64 + U.UC_MODE_LITTLE_ENDIAN)
        self.uc.ctl_set_cpu_model(M.UC_CPU_MIPS64_VR5432)
        self.uc.mem_map(0x100000, 0x700000)
        self.uc.mem_write(base, blob)
        for a, w in patch_words(SHAPE):
            self.uc.mem_write(a, struct.pack('<I', w))
        self.u32(VAR_SCRN, SCREEN_FRAME)
        self.ptr = BUF

    def u32(self, a, v=None):
        if v is None:
            return struct.unpack('<I', self.uc.mem_read(a, 4))[0]
        self.uc.mem_write(a, struct.pack('<I', v & 0xFFFFFFFF))

    def close(self, chunk, ra, held=0, layer=LAYER_3D, pre=b''):
        uc = self.uc
        if pre:                                         # something written just before the chunk
            uc.mem_write(self.ptr, pre)
            self.ptr += len(pre)
        start = self.ptr
        self.ptr += (len(chunk) + 64 + 15) & ~15
        uc.mem_write(start, chunk)
        uc.mem_write(start + len(chunk), b'\xEE' * 64)             # guard: must stay untouched
        self.u32(GP - 0x64BC, 1)
        self.u32(GP - 0x64B8, start)
        self.u32(GP - 0x64AC, start + len(chunk))
        self.u32(GP - 0x643C, layer)
        uc.mem_write(GP - 0x64E8, struct.pack('<H', held))
        for r in (M.UC_MIPS_REG_A0, M.UC_MIPS_REG_A1, M.UC_MIPS_REG_V1, M.UC_MIPS_REG_T0):
            uc.reg_write(r, 0x1234)
        uc.reg_write(M.UC_MIPS_REG_GP, GP)
        uc.reg_write(M.UC_MIPS_REG_SP, 0x3F0000)
        uc.reg_write(M.UC_MIPS_REG_RA, ra)
        uc.emu_start(CLOSE, ra, count=200000)
        assert uc.reg_read(M.UC_MIPS_REG_PC) == ra, 'did not return'
        assert uc.reg_read(M.UC_MIPS_REG_SP) == 0x3F0000
        assert bytes(uc.mem_read(start + len(chunk), 64)) == b'\xEE' * 64, 'wrote past the chunk'
        assert self.u32(GP - 0x64BC) == 0, 'chunk not closed'
        out = bytes(uc.mem_read(start, len(chunk)))
        self.last = start
        q = len(chunk) // 16 - 1
        tag = struct.unpack('<HBBIII', out[:16])
        assert tag == (q, 0, 0x10, 0, 0, 0x50000000 | q), 'bad DMA/VIF tag %r' % (tag,)
        return out


def xs_of_sprite(chunk, at):
    """X of XYZ3 and XYZ2 of the sprite whose GIF tag is at byte 'at'"""
    return struct.unpack_from('<H', chunk, at + 16 + 24)[0], struct.unpack_from('<H', chunk, at + 16 + 40)[0]


def main():
    emu, model = Emu(sys.argv[1]), Model()
    print('shape %s: factor %g, picture %d-%d' % (SHAPE, shape(SHAPE)['k'], SC_L, SC_R))
    fails = 0

    def run(name, body, ra=NORMAL_RA, held=0, check=None, layer=LAYER_3D):
        nonlocal fails
        if SHAPE != '16:9':
            check = None
        chunk = bytes(16) + body
        got = emu.close(chunk, ra, held, layer)
        want = model.close(chunk, ra, held, layer, emu.last)
        good = got[16:] == want[16:] and (check is None or check(got))
        for a in model.unclipped:                      # a fade put back an earlier chunk's scissor
            good = good and struct.unpack('<HH', bytes(emu.uc.mem_read(a, 4))) == (0, 639)
        for a in model.cut:                            # 2D past the picture cut an earlier one
            if a not in model.unclipped:
                good = good and struct.unpack('<HH', bytes(emu.uc.mem_read(a, 4))) == (SC_L, SC_R)
        fails += not good
        print('%-4s %s' % ('ok' if good else 'FAIL', name))
        if not good:
            for i in range(16, len(got), 8):
                if got[i:i + 8] != want[i:i + 8] or check:
                    print('     +%03x got %s want %s' % (i, got[i:i + 8].hex(), want[i:i + 8].hex()))
        return got

    C = 0x8000
    kick = frame(SCREEN_FRAME) + ad_packet((0x18, 0x6C00 | (0x7200 << 32)))
    run('frame start (Gfx_KickFrame) is only read', kick, KICK_RA)
    run('textured sprite 0..640 -> 80..560', sprite(0x6C00, 0x7200, 0x9400, 0x8E00),
        check=lambda g: xs_of_sprite(g, 16) == (C - 0xF00, C + 0xF00))
    run('textured sprite at the centre stays', sprite(C - 0x100, 0x7200, C + 0x100, 0x7400),
        check=lambda g: xs_of_sprite(g, 16) == (C - 0xC0, C + 0xC0))
    run('untextured full-screen fade keeps the whole width', sprite(0x6C00, 0x7200, 0x9400, 0x8E00, prim=0x46),
        check=lambda g: xs_of_sprite(g, 16) == (0x6C00, 0x9400))
    run('untextured box inside the screen is squeezed', sprite(0x7000, 0x7200, 0x8800, 0x7400, prim=0x46),
        check=lambda g: xs_of_sprite(g, 16) != (0x7000, 0x8800))
    run('viewport chunk: full-screen viewport unchanged', ad_packet((0x18, 0x6C00 | (0x7200 << 32)),
        (0x40, 0 | (639 << 16) | (447 << 48))), VIEWPORT_RA,
        check=lambda g: struct.unpack_from('<H', g, 32)[0] == 0x6C00 and struct.unpack_from('<HH', g, 48) == (0, 639))
    # Character Select: viewport 72x98 centred on x = 53 (FUN_00132a40(1.0, 2, -267, 16, 72, 98))
    cs_ofx = (0x8000 - 16 * 53) & 0xFFFF
    run('Character Select viewport moves to the squeezed box', ad_packet((0x18, cs_ofx | (0x7200 << 32)),
        (0x40, 17 | (88 << 16) | (0 << 32) | (447 << 48))), VIEWPORT_RA,
        check=lambda g: (0x8000 - struct.unpack_from('<H', g, 32)[0]) / 16 == 119.75
        and struct.unpack_from('<HH', g, 48) == (92, 145))
    run('2D drawn under the moved offset lands where the game meant it', sprite(cs_ofx + 0x100, 0x7200, cs_ofx + 0x300, 0x7400))
    run('back to the full-screen viewport: D = 0', ad_packet((0x18, 0x6C00)) + sprite(0x7000, 0x7200, 0x9000, 0x7400),
        VIEWPORT_RA, check=lambda g: emu.u32(VAR_D) == 0)
    run('glow effect chunk is only read', sprite(0x6C00, 0x7200, 0x9400, 0x8E00), GLOW_RA,
        check=lambda g: xs_of_sprite(g, 16) == (0x6C00, 0x9400))
    run('scissor 100..299 squeezed, full-width scissor kept',
        ad_packet((0x40, 100 | (299 << 16) | (0 << 32) | (447 << 48)), (0x40, 0 | (639 << 16) | (447 << 48))),
        check=lambda g: struct.unpack_from('<HH', g, 32) == (155, 304) and struct.unpack_from('<HH', g, 48) == (0, 639))
    run('PACKED RGBAQ + XYZ2 x3, A+D PRIM untextured line strip',
        ad_packet((0x00, 0x2)) + giftag(3, 0, 2, 0x51) + b''.join(
            struct.pack('<QQ', 0x80, 0) + struct.pack('<QQ', x | (0x7300 << 32), 0) for x in (0x6C00, 0x8000, 0x9000)))
    run('PACKED A+D XYZ2 / XYZF2 / XYZ3 writes', ad_packet((0x00, 0x16), (0x05, xyz(0x7000, 0x7300)),
                                                           (0x04, xyz(0x7400, 0x7300)), (0x0D, xyz(0x9000, 0x7300))))
    run('tag PRE/PRIM sets TME (untextured fade via PRE)', giftag(1, 1, 2, 0x55, pre=1, prim=0x46) +
        struct.pack('<QQ', xyz(0x6C00, 0x7200), xyz(0x9400, 0x8E00)))
    run('odd REGLIST (padding) then a sprite', giftag(1, 1, 3, 0x531) + struct.pack('<4Q', 0x156, 0x80, xyz(0x7000, 0x7300), 0xDEADBEEF)
        + sprite(0x7000, 0x7200, 0x9000, 0x7400))
    img = giftag(4, 2, 0, 0) + struct.pack('<8Q', *([xyz(0x7000, 0x7000)] * 8))
    run('IMAGE data is skipped', img + sprite(0x7000, 0x7200, 0x9000, 0x7400),
        check=lambda g: g[32:32 + 64] == img[16:])
    run('XYOFFSET for a half screen moves the centre', ad_packet((0x18, 0x5800)) + sprite(0x5800, 0x7200, 0x6800, 0x7400)
        + ad_packet((0x18, 0x6C00)))
    run('render-to-texture (other FRAME_1) is left alone, then the screen again',
        frame(0x0002016C) + ad_packet((0x18, 0x7C00), (0x40, 0 | (127 << 16) | (127 << 48))) + sprite(0x7C00, 0x7C00, 0x8400, 0x8400)
        + frame(SCREEN_FRAME) + ad_packet((0x18, 0x6C00)) + sprite(0x7000, 0x7200, 0x9000, 0x7400))
    run('...  and it carries over to the next chunk', frame(0x0002016C))
    run('...  (still the texture here)', sprite(0x7000, 0x7200, 0x9000, 0x7400),
        check=lambda g: xs_of_sprite(g, 16) == (0x7000, 0x9000))
    run('...  until FRAME_1 is the screen again', frame(SCREEN_FRAME | 0xFF000000) + sprite(0x7000, 0x7200, 0x9000, 0x7400))
    run('render-to-texture XYOFFSET is not moved', frame(0x0002016C) + ad_packet((0x18, 0x7C00)) + frame(SCREEN_FRAME)
        + sprite(0x7000, 0x7200, 0x9000, 0x7400) + ad_packet((0x18, 0x6C00)),
        check=lambda g: struct.unpack_from('<H', g, 64)[0] == 0x7C00)
    fb_tex0 = 10 << 14 | (10 << 26) | (10 << 30)       # TBP 0, TBW 10, PSMCT32, 1024 x 1024
    t8_tex0 = 0x123 | 10 << 14 | (0x13 << 20)        # TBW 10 but PSMT8 (the title logo)
    run('ripple effect: textured with TEX0 = frame buffer is not moved', ad_packet((0x06, fb_tex0)) +
        giftag(1, 1, 4, 0x5353, pre=1, prim=0x155) + struct.pack('<4Q', 0, xyz(0x6C00, 0x7200), 0x4000, xyz(0x7000, 0x7300)),
        check=lambda g: struct.unpack_from('<HH', g, 64 + 8)[0] == 0x6C00)
    run('...  untextured still follows the edge rule there', sprite(0x7000, 0x7200, 0x9000, 0x7400, prim=0x46))
    run('...  and it carries over to the next chunk', sprite(0x7000, 0x7200, 0x9000, 0x7400),
        check=lambda g: xs_of_sprite(g, 16) == (0x7000, 0x9000))
    run('PSMT8 640-wide texture is moved', ad_packet((0x06, t8_tex0)) + sprite(0x7000, 0x7200, 0x9000, 0x7400),
        check=lambda g: xs_of_sprite(g, 32) != (0x7000, 0x9000))
    run('frame buffer TEX0 inside a REGLIST (desc 6)', giftag(1, 1, 3, 0x561) + struct.pack('<4Q', 0x156, fb_tex0, xyz(0x7000, 0x7300), 0)
        + giftag(1, 1, 3, 0x561) + struct.pack('<4Q', 0x156, t8_tex0, xyz(0x7000, 0x7300), 0))
    run('a tag running past the chunk end stops the walk', giftag(50, 0, 1, 0x5) + struct.pack('<QQ', 0x7000, 0) * 2)
    run('REGLIST running past the end is not touched', giftag(9, 1, 6, 0x53D310) + struct.pack('<6Q', 0x156, 0, 0, 0x7000, 0, 0x9000))
    run('NREG 0 means 16 (PACKED, 16 x NOP + XYZ2 last)', giftag(1, 0, 0, 0x5FFFFFFFFFFFFFFF) +
        b''.join(struct.pack('<QQ', 0x7000, 0) for _ in range(16)))

    # pillarbox: textured 2D stops at pixels 80 / 560 (GS 0x7100 / 0x8F00 with XYOFFSET 0x6C00)
    def spr(x0, x1, u0=0, u1=0x1000, prim=0x156):
        return giftag(1, 1, 6, 0x53D310) + struct.pack('<6Q', prim, 0x80, u0, xyz(x0, 0x7200), u1, xyz(x1, 0x7400))
    run('background sprite wider than the screen: cut at both edges, U adjusted', spr(0x6000, 0xA000),
        check=lambda g: xs_of_sprite(g, 16) == (0x7100, 0x8F00) and struct.unpack_from('<H', g, 32 + 16)[0] not in (0, 0x1000))
    run('sprite just left of the picture: zero width', spr(0x5000, 0x6000),
        check=lambda g: xs_of_sprite(g, 16)[0] == xs_of_sprite(g, 16)[1])
    run('sprite inside the picture: untouched by the cut', spr(0x7000, 0x9000))
    run('sprite drawn right to left is cut too', spr(0xA000, 0x7800, 0x1000, 0))
    run('untextured box past the edge is not cut (fades)', spr(0x6000, 0x7800, prim=0x46),
        check=lambda g: xs_of_sprite(g, 16)[0] == 0x6000)
    run('several sprites in one tag (NLOOP 3)', giftag(3, 1, 6, 0x53D310) + b''.join(
        struct.pack('<6Q', 0x156, 0x80, 0, xyz(x, 0x7200), 0x800, xyz(x + 0x1000, 0x7400)) for x in (0x5800, 0x7800, 0x9800)))
    quad = lambda x0, x1, prim=0x155: giftag(1, 1, 10, 0x5353D3D310) + struct.pack('<10Q', prim, 0x80,
        0, xyz(x0, 0x7200), 0x800, xyz(x1, 0x7200), 0x800 | 0x400 << 16, xyz(x1, 0x7600), 0x400 << 16, xyz(x0, 0x7600))
    qx = lambda g: [struct.unpack_from('<H', g, 32 + 8 * i)[0] for i in (3, 5, 7, 9)]
    run('SprAnim quad (fan LT RT RB LB) cut at the edges', quad(0x6000, 0xA000),
        check=lambda g: qx(g) == [0x7100, 0x8F00, 0x8F00, 0x7100])
    run('quad as a strip (LT RT LB RB order)', giftag(1, 1, 10, 0x5353D3D310) + struct.pack('<10Q', 0x154, 0x80,
        0, xyz(0x6000, 0x7200), 0x800, xyz(0x7800, 0x7200), 0x400 << 16, xyz(0x6000, 0x7600), 0x800 | 0x400 << 16, xyz(0x7800, 0x7600)),
        check=lambda g: qx(g) == [0x7100, 0x7A00, 0x7100, 0x7A00])
    run('quad as a strip (LT LB RT RB order)', giftag(1, 1, 10, 0x5353D3D310) + struct.pack('<10Q', 0x154, 0x80,
        0, xyz(0x6000, 0x7200), 0x400 << 16, xyz(0x6000, 0x7600), 0x800, xyz(0x7800, 0x7200), 0x800 | 0x400 << 16, xyz(0x7800, 0x7600)),
        check=lambda g: qx(g) == [0x7100, 0x7100, 0x7A00, 0x7A00])
    run('quad with vertex 0 paired to vertex 3', giftag(1, 1, 10, 0x5353D3D310) + struct.pack('<10Q', 0x155, 0x80,
        0, xyz(0x6000, 0x7200), 0x400 << 16, xyz(0x6000, 0x7600), 0x800 | 0x400 << 16, xyz(0x7800, 0x7600), 0x800, xyz(0x7800, 0x7200)),
        check=lambda g: qx(g) == [0x7100, 0x7100, 0x7A00, 0x7A00])
    run('rotated quad (no shared rows) is left alone', giftag(1, 1, 10, 0x5353D3D310) + struct.pack('<10Q', 0x155, 0x80,
        0, xyz(0x6000, 0x7200), 0x800, xyz(0x7800, 0x7300), 0x800, xyz(0x7700, 0x7600), 0x400, xyz(0x5F00, 0x7500)))
    run('ST sprite (no UV) past the edge is not cut', giftag(1, 1, 6, 0x52D210) + struct.pack('<6Q', 0x56, 0x80, 0,
        xyz(0x6000, 0x7200), 0x3F8000003F800000, xyz(0x7800, 0x7400)))
    run('frame-buffer texture is not cut', ad_packet((0x06, fb_tex0)) + spr(0x6000, 0xA000) + ad_packet((0x06, t8_tex0)))
    run('cut follows a moved viewport', ad_packet((0x18, cs_ofx)) + spr(cs_ofx - 0x400, cs_ofx + 0x800) + ad_packet((0x18, 0x6C00)))

    # test 4: overlay layers (17-22) get the 4:3 scissor; a fade puts the full width back
    full_sc = ad_packet((0x40, 0 | (639 << 16) | (447 << 48)))
    sc_at = lambda g: struct.unpack_from('<HH', g, 32)
    run('3D layer: full-width scissor kept', full_sc, VIEWPORT_RA, layer=LAYER_3D, check=lambda g: sc_at(g) == (0, 639))
    run('overlay layer viewport: full-width scissor -> 80..559', full_sc, VIEWPORT_RA, layer=LAYER_UI,
        check=lambda g: sc_at(g) == (80, 559) and emu.u32(VAR_SCA) == emu.last + 32)
    run('layer 17 counts as overlay', full_sc, layer=17, check=lambda g: sc_at(g) == (80, 559))
    run('textured sprite past the edge: no change to the scissor', spr(0x6000, 0xA000), layer=LAYER_UI,
        check=lambda g: emu.u32(VAR_SCA) != 0)
    run('a fade (untextured, edge to edge) restores the last cut', spr(0x6C00, 0x9400, prim=0x46), layer=LAYER_UI,
        check=lambda g: emu.u32(VAR_SCA) == 0)
    run('a cut and a fade in the same chunk', full_sc + spr(0x6C00, 0x9400, prim=0x46), layer=LAYER_UI,
        check=lambda g: sc_at(g) == (0, 639))
    run('partial scissor in an overlay layer is squeezed, not cut', ad_packet((0x40, 100 | (299 << 16) | (447 << 48))),
        layer=LAYER_UI, check=lambda g: sc_at(g) == (155, 304))
    emu.u32(VAR_SCA, 0x26080011)                      # what the game's code left there before the first frame
    model.sca = ('garbage', None, 0)
    run('before the first frame, a fade touches nothing', spr(0x6C00, 0x9400, prim=0x46), layer=LAYER_UI,
        check=lambda g: emu.u32(VAR_SCA) == 0x26080011)
    emu.u32(VAR_SCA, 0)
    model.sca = None
    run('frame start forgets the last cut', full_sc, layer=LAYER_UI)
    run('...', kick, KICK_RA, check=lambda g: emu.u32(VAR_SCA) == 0)
    run('...  so a later fade changes nothing', spr(0x6C00, 0x9400, prim=0x46), layer=LAYER_UI)

    # test 5: a 3D layer that draws 2D past the 4:3 picture gets its scissor cut (menu circles)
    run('frame start', kick, KICK_RA)
    run('3D layer 9 viewport: full width kept, remembered', full_sc, VIEWPORT_RA, layer=9,
        check=lambda g: sc_at(g) == (0, 639) and emu.u32(VAR_SCA + 4) == emu.last + 32)
    run('2D inside the picture in that layer: nothing', spr(0x7000, 0x9000), layer=9, check=lambda g: emu.u32(VAR_SCA + 4) != 0)
    run('2D in another layer past the picture: nothing', spr(0x5000, 0x6000), layer=10, check=lambda g: emu.u32(VAR_SCA + 4) != 0)
    run('2D past the picture in layer 9: its scissor is cut', spr(0x5000, 0x9000), layer=9,
        check=lambda g: emu.u32(VAR_SCA + 4) == 0 and emu.u32(VAR_SCA) != 0)
    run('a fade puts it back', spr(0x6C00, 0x9400, prim=0x46), layer=LAYER_UI)
    run('3D layer viewport again', full_sc, VIEWPORT_RA, layer=3)
    run('untextured past the edge does not cut it', spr(0x6000, 0x7800, prim=0x46), layer=3,
        check=lambda g: emu.u32(VAR_SCA + 4) != 0)
    run('cut inside the same chunk', full_sc + spr(0xA000, 0xB000), VIEWPORT_RA, layer=4,
        check=lambda g: sc_at(g) == (80, 559))
    run('frame start', kick, KICK_RA, check=lambda g: emu.u32(VAR_SCA + 4) == 0)

    # test 6: the Kart minimap window (FUN_00136C10 -> src/minimap.s -> FUN_00141AA0)
    from build_pnach import MINIMAP, VAR_FBAD

    def minimap_case(name, want_squeezed, off=False, fbad=0):
        nonlocal fails
        uc, sp, buf, done_ra = emu.uc, 0x3E0000, 0x680000, 0x700300
        clip = [2.0 / 128, 0, 0, 0, 0, 2.0 / 128, 0, 0, 0, 0, 0.01, 0, 0, 0, 0.5, 1.0]
        uc.mem_write(sp + 0x130, struct.pack('<16f', *clip))
        uc.mem_write(sp + 0xB0, struct.pack('<f', 64.0))                      # X scale: w / 2
        uc.mem_write(sp + 0xE0, struct.pack('<f', 2048.0 - 288 + 64))         # X: 2048 + offset + w / 2
        old_off, old_fbad = emu.u32(VAR_OFF), emu.u32(VAR_FBAD)
        emu.u32(VAR_OFF, OFF_MAGIC if off else 0)
        emu.u32(VAR_FBAD, fbad)
        for r, v in ((M.UC_MIPS_REG_SP, sp), (M.UC_MIPS_REG_A0, buf), (M.UC_MIPS_REG_A1, sp + 0x130),
                     (M.UC_MIPS_REG_RA, done_ra), (M.UC_MIPS_REG_GP, GP)):
            uc.reg_write(r, v)
        uc.reg_write(M.UC_MIPS_REG_CP0_STATUS, uc.reg_read(M.UC_MIPS_REG_CP0_STATUS) | (1 << 29))   # FPU on
        # run up to FUN_00141AA0 (it copies with the EE's 128-bit lq/sq, which the emulator lacks)
        uc.emu_start(MINIMAP, 0x141AA0, count=10000)
        regs_ok = (uc.reg_read(M.UC_MIPS_REG_A0), uc.reg_read(M.UC_MIPS_REG_A1),
                   uc.reg_read(M.UC_MIPS_REG_RA), uc.reg_read(M.UC_MIPS_REG_SP)) == (buf, sp + 0x130, done_ra, sp)
        emu.u32(VAR_OFF, old_off)
        emu.u32(VAR_FBAD, old_fbad)
        sx, tx = (struct.unpack('<f', bytes(uc.mem_read(sp + o, 4)))[0] for o in (0xB0, 0xE0))
        kf = shape(SHAPE)['k']
        want = (64.0 * kf, 2048.0 + kf * (-288 + 64)) if want_squeezed else (64.0, 2048.0 - 288 + 64)
        packet_ok = regs_ok and bytes(uc.mem_read(sp + 0x130, 64)) == struct.pack('<16f', *clip)
        good = (uc.reg_read(M.UC_MIPS_REG_PC) == 0x141AA0 and abs(sx - want[0]) < 1e-4 and abs(tx - want[1]) < 1e-3
                and packet_ok)
        fails += not good
        print('%-4s %s' % ('ok' if good else 'FAIL', name))
        if not good:
            print('     scale %r x %r regs/clip %r' % (sx, tx, packet_ok))

    minimap_case('minimap window: screen matrix X squeezed, on to FUN_00141AA0 with a0 a1 ra sp kept', True)
    minimap_case('...  not with the squeeze switched off', False, off=True)
    minimap_case('...  not while FRAME_1 is not the screen', False, fbad=2)
    good = (0x136E38, 0x0C000000 | (MINIMAP >> 2)) in patch_words(SHAPE)
    fails += not good
    print('%-4s %s' % ('ok' if good else 'FAIL', 'the patch file hooks 0x136E38'))

    run('switch: L1 + SELECT -> off', kick, KICK_RA, held=0x104)
    run('off: sprite unchanged', sprite(0x7000, 0x7200, 0x9000, 0x7400),
        check=lambda g: xs_of_sprite(g, 16) == (0x7000, 0x9000))
    run('switch: still held, no change', kick, KICK_RA, held=0x104)
    run('switch: released', kick, KICK_RA, held=0x004)
    run('still off', sprite(0x7000, 0x7200, 0x9000, 0x7400), check=lambda g: xs_of_sprite(g, 16) == (0x7000, 0x9000))
    run('switch: pressed again -> on', kick, KICK_RA, held=0x104)
    run('on again: squeezed', sprite(0x7000, 0x7200, 0x9000, 0x7400), check=lambda g: xs_of_sprite(g, 16) != (0x7000, 0x9000))
    run('SELECT alone does nothing', kick, KICK_RA, held=0x100)
    assert emu.u32(VAR_OFF) != OFF_MAGIC

    # test 8: screen captures. The game's own FUN_00188e10 (BOMPAD background) and FUN_001755f0
    # (thumbnail) run up to their first chunk close, right after an overlay layer left its scissor cut
    # to the 4:3 picture. The copy sprite must see the full screen scissor. The functions save
    # registers with the EE's 128-bit sq/lq, which become sd/ld here; the VRAM allocator, the
    # capture size and FUN_00133380 (frame buffer pages for ZBUF_1, uses the EE's 3-operand mult)
    # are stubbed.
    from build_pnach import CAPTURE, CAPTURE_HOOKS, FRAME_SETTER, jal
    import gsdump
    uc = emu.uc
    for lo, hi in ((0x188E10, 0x189154), (0x1755F0, 0x17586C), (0x137C00, 0x137D34), (0x1379E0, 0x137B08)):
        for a in range(lo, hi, 4):
            w = emu.u32(a)
            if w >> 26 in (0x1E, 0x1F):                 # lq / sq -> ld / sd
                emu.u32(a, (w & 0x03FFFFFF) | ((0x37 if w >> 26 == 0x1E else 0x3F) << 26))
    for a, v in ((0x143010, 0x2D80), (0x19A0B0, 0x1000), (0x19A090, 640), (0x19A0A0, 448), (0x133380, 140)):
        emu.u32(a, 0x03E00008)                          # jr ra
        emu.u32(a + 4, 0x34020000 | v)                  # ori v0, zero, v
    uc.mem_write(GP - 0x6480, struct.pack('<H', 640))   # screen width, height, frame buffer
    uc.mem_write(GP - 0x6484, struct.pack('<H', 448))
    uc.mem_write(GP - 0x648C, struct.pack('<H', 0))
    cut_sc = SC_L | (SC_R << 16) | (447 << 48)

    def capture_case(name, func, stop, hook, width, fbw, fixed=True):
        nonlocal fails
        run('frame start', kick, KICK_RA)
        run('overlay layer: full-width scissor cut', full_sc, VIEWPORT_RA, layer=LAYER_UI,
            check=lambda g: sc_at(g) == (80, 559))
        if not fixed:
            emu.u32(hook, jal(FRAME_SETTER))
            uc.ctl_remove_cache(hook, hook + 4)         # the emulator caches translated code
        start = emu.ptr
        emu.u32(GP - 0x64BC, 0)
        emu.u32(GP - 0x64AC, start)
        emu.u32(GP - 0x643C, LAYER_UI)
        param = 0x6F0000                                # FUN_001755f0's argument: colour at +4
        uc.mem_write(param, bytes(4) + b'\x80' * 4 + bytes(0x20))
        for r, v in ((M.UC_MIPS_REG_SP, 0x3F0000), (M.UC_MIPS_REG_RA, 0x700300), (M.UC_MIPS_REG_GP, GP),
                     (M.UC_MIPS_REG_A0, param)):
            uc.reg_write(r, v)
        uc.emu_start(func, stop, count=200000)
        end = emu.u32(GP - 0x64AC)
        emu.ptr = ((end + 15) & ~15) + 64
        emu.u32(hook, jal(CAPTURE))
        uc.ctl_remove_cache(hook, hook + 4)
        gs = gsdump.GS()
        gs.reg[0x40], gs.reg[0x4C] = cut_sc, SCREEN_FRAME   # what the GS has when the chunk starts
        gs.gif(bytes(uc.mem_read(start + 16, end - start - 16)))
        draws = [e for k, e in gs.events if k == 'draw']
        d0 = draws[0] if draws else dict(reg={0x40: 0, 0x4C: 0, 0x18: 0}, verts=[])
        sc = (d0['reg'][0x40] & 0x7FF, (d0['reg'][0x40] >> 16) & 0x7FF)
        fr = d0['reg'][0x4C] & 0xFFFFFFFF
        ofx = d0['reg'].get(0x18, 0) & 0xFFFF
        xs = [(x - ofx) // 16 for x, y, uv, c in d0['verts']]
        uvs = [uv[0] // 16 for x, y, uv, c in d0['verts']]
        good = (uc.reg_read(M.UC_MIPS_REG_PC) == stop and len(draws) == 1 and xs == [0, width] and uvs == [0, 640]
                and fr == (0x16C | fbw << 16) and sc == ((0, 639) if fixed else (SC_L, SC_R))
                and emu.u32(GP - 0x64BC) == 0)
        fails += not good
        print('%-4s %s' % ('ok' if good else 'FAIL', name))
        if not good:
            print('     draws %d scissor %r frame %#x x %r u %r' % (len(draws), sc, fr, xs, uvs))

    capture_case('BOMPAD background capture copies the whole screen (full scissor, 640 wide)',
                 0x188E10, 0x189080, CAPTURE_HOOKS[0], 640, 10)
    capture_case('...  without src/capture.s the copy is cut to the picture (the bug)',
                 0x188E10, 0x189080, CAPTURE_HOOKS[0], 640, 10, fixed=False)
    capture_case('thumbnail capture (320 x 224) sees the full scissor too', 0x1755F0, 0x1757CC, CAPTURE_HOOKS[1], 320, 5)
    capture_case('...  and without the fix it is cut', 0x1755F0, 0x1757CC, CAPTURE_HOOKS[1], 320, 5, fixed=False)
    good = all((h, jal(CAPTURE)) in patch_words(SHAPE) for h in CAPTURE_HOOKS)
    fails += not good
    print('%-4s %s' % ('ok' if good else 'FAIL', 'the patch file hooks 0x188F38 and 0x1756E8'))
    run('frame start', kick, KICK_RA)

    # the game's own clear packet from FUN_00131e80, closed as an ordinary chunk: XYZ2 via A+D
    run('A+D sprite strips (FUN_00131e80 style), untextured edges kept',
        b''.join(ad_packet((0x47, 0x30000), (0x00, 6), (0x01, 0), (0x05, xyz(x, 0x7200)), (0x05, xyz(x + 0x400, 0x7400)))
                 for x in range(0x6C00, 0x9400, 0x400)))

    # test 9: the sky projection. FUN_00132eb0 (park sky, Kart backgrounds) builds a copy of the
    # camera projection with other near / far planes; its x scale must match the camera's, as in
    # the original game. Runs the game's Camera_BuildMatrices (up to where P and its copy are done) and
    # FUN_00132eb0 on the same layer; sin / cos and the VU0 identity-matrix helper are done here.
    from build_pnach import SKY_PROJ
    from asm import assemble
    import math
    for lo, hi in ((0x132740, 0x132A3C), (0x132EB0, 0x1330A4)):
        for a in range(lo, hi, 4):
            w = emu.u32(a)
            if w >> 26 in (0x1E, 0x1F):                 # lq / sq -> ld / sd
                emu.u32(a, (w & 0x03FFFFFF) | ((0x37 if w >> 26 == 0x1E else 0x3F) << 26))
    emu.u32(0x1328D8, 0x02202025)                       # EE move (por) -> or a0, s1, zero
    ident = assemble('''
        .set noreorder
        lui     $t4, 0x3f80
        sw      $t4, 0x00($a0)
        sw      $zero, 0x04($a0)
        sw      $zero, 0x08($a0)
        sw      $zero, 0x0c($a0)
        sw      $zero, 0x10($a0)
        sw      $t4, 0x14($a0)
        sw      $zero, 0x18($a0)
        sw      $zero, 0x1c($a0)
        sw      $zero, 0x20($a0)
        sw      $zero, 0x24($a0)
        sw      $t4, 0x28($a0)
        sw      $zero, 0x2c($a0)
        sw      $zero, 0x30($a0)
        sw      $zero, 0x34($a0)
        sw      $zero, 0x38($a0)
        jr      $ra
        sw      $t4, 0x3c($a0)
    ''', 0x126668)
    for i, w in enumerate(ident):
        emu.u32(0x126668 + 4 * i, w)
    trig = {0x1181C0: math.cos, 0x118478: math.sin}

    def on_trig(uc, address, size, user):
        x = struct.unpack('<f', struct.pack('<I', uc.reg_read(M.UC_MIPS_REG_F12) & 0xFFFFFFFF))[0]
        uc.reg_write(M.UC_MIPS_REG_F0, struct.unpack('<I', struct.pack('<f', trig[address](x)))[0])
        uc.reg_write(M.UC_MIPS_REG_PC, uc.reg_read(M.UC_MIPS_REG_RA))
    hooks = [uc.hook_add(U.UC_HOOK_CODE, on_trig, begin=a, end=a) for a in trig]
    uc.ctl_remove_cache(0x100000, 0x200000)
    LAYER, CAMERA, OUT = 3, 0x36E6D0, 0x6F1000
    uc.mem_write(0x2B5B90 + LAYER, b'\x00')                  # layer -> camera 0, viewport 0
    uc.mem_write(0x2B5B70 + LAYER, b'\x00')
    uc.mem_write(0x36EE68, struct.pack('<3f', 640.0, 448.0, 1.0))           # viewport w, h, aspect
    uc.mem_write(CAMERA + 0x1C0, struct.pack('<6f', 50.0, 0.0, 0.0, 0.0, 10.0, 50000.0))  # fov .. far

    def float_at(a):
        return struct.unpack('<f', bytes(uc.mem_read(a, 4)))[0]

    def call(entry, stop, a0=0, a1=0, f15=0.0, f16=0.0):
        for r, v in ((M.UC_MIPS_REG_A0, a0), (M.UC_MIPS_REG_A1, a1), (M.UC_MIPS_REG_SP, 0x3F0000),
                     (M.UC_MIPS_REG_RA, 0x700300), (M.UC_MIPS_REG_GP, GP)):
            uc.reg_write(r, v)
        uc.reg_write(M.UC_MIPS_REG_F15, struct.unpack('<I', struct.pack('<f', f15))[0])
        uc.reg_write(M.UC_MIPS_REG_F16, struct.unpack('<I', struct.pack('<f', f16))[0])
        uc.emu_start(entry, stop, count=100000)
        return uc.reg_read(M.UC_MIPS_REG_PC) == stop

    def projections(original):
        words = {0x1327D8: 0x3C054420, SKY_PROJ: 0x44820000, SKY_PROJ + 12: 0x468000A0} if original else \
            {a: w for a, w in patch_words(SHAPE) if a in (0x1327D8, SKY_PROJ, SKY_PROJ + 12)}
        for a, w in words.items():
            emu.u32(a, w)
        uc.ctl_remove_cache(0x132000, 0x134000)
        ok = call(0x132740, 0x132948, a0=LAYER) and call(0x132EB0, 0x700300, a0=OUT, a1=LAYER, f15=1.0, f16=90000.0)
        return ok, float_at(CAMERA + 0xC0), float_at(CAMERA + 0xD4), float_at(OUT), float_at(OUT + 0x14)

    ok0, cam_x0, cam_y0, sky_x0, sky_y0 = projections(True)
    ok1, cam_x1, cam_y1, sky_x1, sky_y1 = projections(False)
    for a, w in patch_words(SHAPE):
        emu.u32(a, w)
    uc.ctl_remove_cache(0x100000, 0x200000)
    for h in hooks:
        uc.hook_del(h)
    good = (ok0 and ok1 and abs(sky_x0 - cam_x0) < 1e-5 * cam_x0 and abs(cam_x1 - cam_x0 * shape(SHAPE)['k']) < 5e-3 * cam_x0  # camera width is lui-rounded
            and abs(sky_x1 - cam_x1) < 1e-5 * cam_x1 and sky_y1 == sky_y0 and cam_y1 == cam_y0)
    fails += not good
    print('%-4s %s' % ('ok' if good else 'FAIL', 'sky projection: x scale %.4f follows the camera (%.4f; %.4f / %.4f in 4:3)'
                       % (sky_x1, cam_x1, sky_x0, cam_x0)))

    print('%d failed' % fails if fails else 'all passed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
