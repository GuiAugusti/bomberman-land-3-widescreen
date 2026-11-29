#!/usr/bin/env python3
"""Run the Battle Mode widescreen code in an emulator (BATTLES.ELF with the patch words applied).

    python tools/test_battle.py <BATTLES.ELF> [--shape 16:9 | 3440x1440]

The game's own Im2D entries (0x26BD30, 0x26BC78, now jumping to src/battle2d.s) run with a fake
current camera; the drawing functions they end in (the VU1 trifan path at 0x26A6F8, the line
path at 0x269780) are replaced by small stubs that record the x values they were given. The
camera test runs the game's FUN_001884d0 and records the view window it passes on.
Needs: pip install unicorn keystone-engine capstone
"""
import os, struct, sys
import unicorn as U
from unicorn import mips_const as M

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_pnach import battle_patch_words, battle_shape, BATTLE_XMAX
from asm import assemble
from mips import load_elf_seg

SHAPE = sys.argv[sys.argv.index('--shape') + 1] if '--shape' in sys.argv else '16:9'
K = battle_shape(SHAPE)['k']
GP = 0x4DF3F0
CUR_CAMERA = 0x5656D8          # RwGlobals: current camera
CAM, RASTER = 0x600000, 0x600100
VERTS = 0x610000
REC = 0x700000                 # what the stubs saw
DONE = 0x7FFF00                # return address that ends a run
SP = 0x7F0000

TRIFAN_STUB = '''
        .set noreorder
        lui     $t4, 0x70
        lw      $t5, 0x0c($t4)
        addiu   $t5, $t5, 1
        sw      $t5, 0x0c($t4)              # calls
        sw      $a2, 0($t4)                 # vertices
        sw      $a3, 4($t4)                 # count
        addiu   $t5, $t4, 0x10
        or      $t6, $a2, $zero
        or      $t7, $a3, $zero
loop:   blez    $t7, done
        nop
        lw      $t8, 0($t6)
        sw      $t8, 0($t5)
        lw      $t8, 0x10($t6)
        sw      $t8, 0x800($t5)             # its u
        addiu   $t5, $t5, 4
        addiu   $t6, $t6, 0x40
        b       loop
        addiu   $t7, $t7, -1
done:   jr      $ra
        nop
'''
LINE_STUB = '''
        .set noreorder
        lui     $t4, 0x70
        lw      $t5, 0x20c($t4)
        addiu   $t5, $t5, 1
        sw      $t5, 0x20c($t4)
        lw      $t8, 0($a2)
        sw      $t8, 0x200($t4)
        lw      $t8, 0($a3)
        sw      $t8, 0x204($t4)
        jr      $ra
        nop
'''
VIEWWINDOW_STUB = '''
        .set noreorder
        lui     $t4, 0x70
        lw      $t5, 0($a1)
        sw      $t5, 0x300($t4)
        lw      $t5, 4($a1)
        sw      $t5, 0x304($t4)
        jr      $ra
        nop
'''


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def squeezed(x):
    return f32(f32(f32(x - 320.0) * f32(K)) + 320.0)


def clipped(xs, us):
    """the model of clip4 on a squeezed 4-vertex sprite (TL TR BR BL): returns (x, u) per vertex"""
    x, u = [squeezed(v) for v in xs], list(us)
    if not (x[0] == x[3] and x[1] == x[2] and u[0] == u[3] and u[1] == u[2]):
        return x, u
    L, R = f32(320.0 - f32(320.0 * f32(K))), f32(320.0 + f32(320.0 * f32(K)))
    a, b = (0, 3), (1, 2)
    if x[1] < x[0]:
        a, b = b, a
    xl, xr, ul, ur = x[a[0]], x[b[0]], u[a[0]], u[b[0]]
    if xr <= L or xl >= R:
        for i in b:
            x[i] = xl
        return x, u
    w, du = f32(xr - xl), f32(ur - ul)
    if xl < L:
        nu = f32(ul + f32(f32(f32(L - xl) * du) / w))
        for i in a:
            x[i], u[i] = L, nu
    if xr > R:
        nu = f32(ur - f32(f32(f32(xr - R) * du) / w))
        for i in b:
            x[i], u[i] = R, nu
    return x, u


class Emu:
    def __init__(self, elf):
        self.uc = uc = U.Uc(U.UC_ARCH_MIPS, U.UC_MODE_MIPS64 + U.UC_MODE_LITTLE_ENDIAN)
        uc.ctl_set_cpu_model(M.UC_CPU_MIPS64_VR5432)
        uc.mem_map(0x100000, 0x700000)
        for base, blob in load_elf_seg(elf):
            uc.mem_write(base, blob)
        for a, w in battle_patch_words(SHAPE):
            self.u32(a, w)
        for addr, src in ((0x26A6F8, TRIFAN_STUB), (0x26A1C0, TRIFAN_STUB), (0x269780, LINE_STUB),
                          (0x246310, VIEWWINDOW_STUB)):     # 0x26A1C0: the triangle list path, same recorder
            uc.mem_write(addr, b''.join(struct.pack('<I', w) for w in assemble(src, addr)))
        uc.reg_write(M.UC_MIPS_REG_CP0_STATUS, uc.reg_read(M.UC_MIPS_REG_CP0_STATUS) | (1 << 29))  # FPU on
        self.camera(640)

    def u32(self, a, v=None):
        if v is None:
            return struct.unpack('<I', self.uc.mem_read(a, 4))[0]
        self.uc.mem_write(a, struct.pack('<I', v & 0xFFFFFFFF))

    def camera(self, width):
        """width None: no current camera"""
        self.u32(CUR_CAMERA, 0 if width is None else CAM)
        self.u32(CAM + 0x60, RASTER)
        self.u32(RASTER + 0x0C, width or 0)

    def verts(self, xs, us=None, ys=None):
        for i, x in enumerate(xs):
            u = us[i] if us else 0.0
            y = ys[i] if ys else 100.0 + i
            self.uc.mem_write(VERTS + 0x40 * i, struct.pack('<4f', x, y, 0.0, 1.0) + struct.pack('<4f', u, 0.5, 1.0, 0.0)
                              + bytes(0x20))
        return [bytes(self.uc.mem_read(VERTS + 0x40 * i, 0x40)) for i in range(len(xs))]

    def context(self, width):
        """the device's current raster (gp-0x4150): None = none"""
        self.u32(GP - 0x4150, 0 if width is None else RASTER + 0x40)
        self.u32(RASTER + 0x40 + 0x0C, width or 0)

    def run(self, entry, args):
        uc = self.uc
        uc.mem_write(REC, bytes(0x1000))
        for r, v in zip((M.UC_MIPS_REG_A0, M.UC_MIPS_REG_A1, M.UC_MIPS_REG_A2, M.UC_MIPS_REG_A3), args):
            uc.reg_write(r, v)
        for i, r in enumerate((M.UC_MIPS_REG_S0, M.UC_MIPS_REG_S1, M.UC_MIPS_REG_S2)):
            uc.reg_write(r, 0x5150 + i)
        uc.reg_write(M.UC_MIPS_REG_GP, GP)
        uc.reg_write(M.UC_MIPS_REG_SP, SP)
        uc.reg_write(M.UC_MIPS_REG_RA, DONE)
        uc.emu_start(entry, DONE, count=100000)
        regs_ok = (uc.reg_read(M.UC_MIPS_REG_PC) == DONE and uc.reg_read(M.UC_MIPS_REG_SP) == SP
                   and [uc.reg_read(r) for r in (M.UC_MIPS_REG_S0, M.UC_MIPS_REG_S1, M.UC_MIPS_REG_S2)]
                   == [0x5150, 0x5151, 0x5152] and uc.reg_read(M.UC_MIPS_REG_V0) == 1)
        return regs_ok

    def seen(self, n):
        return [struct.unpack_from('<f', bytes(self.uc.mem_read(REC + 0x10 + 4 * i, 4)))[0] for i in range(n)]

    def seen_u(self, n):
        return [struct.unpack_from('<f', bytes(self.uc.mem_read(REC + 0x810 + 4 * i, 4)))[0] for i in range(n)]


def main():
    emu = Emu(sys.argv[1])
    print('shape %s: factor %g' % (SHAPE, K))
    fails = 0

    def report(name, good, detail=''):
        nonlocal fails
        fails += not good
        print('%-4s %s' % ('ok' if good else 'FAIL', name))
        if not good and detail:
            print('     ' + detail)

    def prim(name, xs, want, ptype=5, calls=1):
        before = emu.verts(xs)
        regs = emu.run(0x26BD30, (ptype, VERTS, len(xs)))
        got = emu.seen(len(xs)) if calls else []
        after = [bytes(emu.uc.mem_read(VERTS + 0x40 * i, 0x40)) for i in range(len(xs))]
        good = (regs and emu.u32(REC + 0x0C) == calls and after == before
                and all(abs(g - w) < 1e-3 for g, w in zip(got, want)))
        report(name, good, 'calls %d, seen %r, want %r, restored %s' % (emu.u32(REC + 0x0C), got[:6], want[:6],
                                                                         after == before))

    box = [209.0, 416.9, 416.9, 209.0]
    prim('menu box (trifan, 4 vertices) is squeezed for the call, then put back', box, [squeezed(x) for x in box])
    prim('text past the right edge (472..671.9) is squeezed, then cut at the picture', [472.0, 671.9, 671.9, 472.0],
         clipped([472.0, 671.9, 671.9, 472.0], [0.0] * 4)[0])
    fade = [0.0, 640.0, 640.0, 0.0]
    prim('full-screen fade (0..640, flat u v) keeps the whole width', fade, fade)
    prim('flat fill wider than the screen (-50..700) is left alone too', [-50.0, 700.0, 700.0, -50.0], [-50.0, 700.0, 700.0, -50.0])

    def sprite(name, xs, us, ptype=5, ys=None):
        """a 4-vertex sprite with texture: x and u seen by the game's draw, and everything put back"""
        before = emu.verts(xs, us, ys)
        regs = emu.run(0x26BD30, (ptype, VERTS, len(xs)))
        gx, gu = emu.seen(len(xs)), emu.seen_u(len(xs))
        wx, wu = clipped(xs, us) if ptype == 5 else ([squeezed(v) for v in xs], list(us))
        after = [bytes(emu.uc.mem_read(VERTS + 0x40 * i, 0x40)) for i in range(len(xs))]
        good = (regs and emu.u32(REC + 0x0C) == 1 and after == before
                and all(abs(g - w) < 1e-3 for g, w in zip(gx + gu, wx + wu)))
        report(name, good, 'x %r u %r, want x %r u %r, put back %s' % (gx, gu, wx, wu, after == before))

    sprite('textured full-screen picture (0..640, u 0..1): squeezed (pillarbox)', fade, [0.0, 1.0, 1.0, 0.0])
    sprite('textured background wider than the screen (-100..740): squeezed, cut at the picture',
           [-100.0, 740.0, 740.0, -100.0], [0.0, 1.0, 1.0, 0.0])
    sprite('sprite -100..300: cut at the left picture edge, u from 0.25', [-100.0, 300.0, 300.0, -100.0], [0.0, 1.0, 1.0, 0.0])
    if SHAPE == '16:9':
        report('...  (16:9: x 80..305, u 0.25..1)', clipped([-100.0, 300.0, 300.0, -100.0], [0.0, 1.0, 1.0, 0.0])
               == ([80.0, 305.0, 305.0, 80.0], [0.25, 1.0, 1.0, 0.25]))
    sprite('mirrored sprite (right to left) is cut too', [300.0, -100.0, -100.0, 300.0], [0.0, 1.0, 1.0, 0.0])
    sprite('sprite 500..800: cut at the right picture edge', [500.0, 800.0, 800.0, 500.0], [0.0, 1.0, 1.0, 0.0])
    sprite('sprite entirely right of the screen (700..800): zero width', [700.0, 800.0, 800.0, 700.0], [0.0, 1.0, 1.0, 0.0])
    sprite('sprite entirely left of the screen (-200..-100): zero width', [-200.0, -100.0, -100.0, -200.0], [0.0, 1.0, 1.0, 0.0])
    sprite('sprite inside (100..300): not cut, u unchanged', [100.0, 300.0, 300.0, 100.0], [0.0, 1.0, 1.0, 0.0])
    sprite('not axis-aligned (x0 != x3): squeezed, not cut', [-100.0, 300.0, 300.0, -90.0], [0.0, 1.0, 1.0, 0.0])
    sprite('triangle list of 4 vertices: squeezed, not cut', [-100.0, 300.0, 300.0, -100.0], [0.0, 1.0, 1.0, 0.0], ptype=3)
    prim('touching only the left edge: squeezed', [0.0, 300.0, 300.0, 0.0], [squeezed(x) for x in (0.0, 300.0, 300.0, 0.0)])
    many = [10.0 + 9 * i for i in range(BATTLE_XMAX + 6)]
    before = emu.verts(many)
    regs = emu.run(0x26BD30, (5, VERTS, len(many)))
    got = emu.seen(len(many))
    after = [struct.unpack_from('<f', bytes(emu.uc.mem_read(VERTS + 0x40 * i, 4)))[0] for i in range(len(many))]
    good = (regs and all(abs(g - squeezed(x)) < 1e-3 for g, x in zip(got, many))
            and [bytes(emu.uc.mem_read(VERTS + 0x40 * i, 0x40)) for i in range(BATTLE_XMAX)] == before[:BATTLE_XMAX]
            and all(abs(a - x) < 1e-3 for a, x in zip(after, many)))
    report('%d vertices: all squeezed, the first %d put back exactly, the rest by the inverse' % (len(many), BATTLE_XMAX), good)
    prim('no vertices: still calls the game', [], [])
    prim('unknown primitive type 0: nothing drawn, vertices put back', box, [], ptype=0, calls=0)

    emu.camera(512)
    prim('camera drawing into a 512-wide raster (render to texture): left alone', box, box)
    emu.camera(None)
    emu.context(None)
    prim('no current camera, no device raster (menu layers drawn after the camera update): squeezed', box,
         [squeezed(x) for x in box])
    emu.context(640)
    prim('no current camera, device raster 640 wide: squeezed', box, [squeezed(x) for x in box])
    emu.context(256)
    prim('no current camera, device raster 256 wide (render to texture): left alone', box, box)
    emu.context(None)
    emu.camera(640)

    def line(name, xs, i1, i2, want1, want2, cam=640):
        emu.camera(cam)
        before = emu.verts(xs)
        regs = emu.run(0x26BC78, (VERTS, len(xs), i1, i2))
        got = [struct.unpack_from('<f', bytes(emu.uc.mem_read(REC + 0x200 + 4 * i, 4)))[0] for i in range(2)]
        after = [bytes(emu.uc.mem_read(VERTS + 0x40 * i, 0x40)) for i in range(len(xs))]
        good = regs and emu.u32(REC + 0x20C) == 1 and after == before and abs(got[0] - want1) < 1e-3 and abs(got[1] - want2) < 1e-3
        report(name, good, 'seen %r, want %r' % (got, (want1, want2)))
        emu.camera(640)

    xs = [50.0 * i for i in range(8)]
    line('line between vertices 2 and 5: both squeezed, all put back', xs, 2, 5, squeezed(100.0), squeezed(250.0))
    line('line from a vertex to itself: squeezed once', xs, 3, 3, squeezed(150.0), squeezed(150.0))
    line('line while drawing into a 256-wide raster: left alone', xs, 1, 6, 50.0, 300.0, cam=256)
    emu.context(None)
    line('line with no current camera and no device raster: squeezed', xs, 2, 5, squeezed(100.0), squeezed(250.0), cam=None)

    # 3D: FUN_001884d0(sx, sy, camera) -> RwCameraSetViewWindow(camera, {1/sx * (1/factor), 1/sy})
    uc = emu.uc
    uc.mem_write(REC, bytes(0x400))
    uc.reg_write(M.UC_MIPS_REG_F12, struct.unpack('<I', struct.pack('<f', 4.5))[0])
    uc.reg_write(M.UC_MIPS_REG_F13, struct.unpack('<I', struct.pack('<f', 5.85))[0])
    uc.reg_write(M.UC_MIPS_REG_A0, CAM)
    uc.reg_write(M.UC_MIPS_REG_SP, SP)
    uc.reg_write(M.UC_MIPS_REG_RA, DONE)
    uc.emu_start(0x1884D0, DONE, count=1000)
    vw = struct.unpack('<2f', bytes(uc.mem_read(REC + 0x300, 8)))
    want = (f32(1 / K) / 4.5, 1 / 5.85)
    report('battle camera: view window x %.6f (1/factor / 4.5), y %.6f unchanged' % vw,
           uc.reg_read(M.UC_MIPS_REG_PC) == DONE and abs(vw[0] - want[0]) < 1e-6 and abs(vw[1] - want[1]) < 1e-6,
           'want %r' % (want,))

    # raster blits (test 11): the game's FUN_00260CE0 (one sprite of RwRasterRender and co.) with its
    # two x hooks. The EE's 128-bit stores become 64-bit ones and pcpyld a move of its low half, so each qword's low
    # half (the register data) lands in the packet; FUN_00253B20 (DMA packet opener) is stubbed.
    from build_pnach import BATTLE_BLIT, BATTLE_CAVE, battle_shape as bs
    import build_pnach
    SQK = bs(SHAPE)['battle_defines']['SQ_K']
    for a in range(0x260CE0, 0x260E58, 4):
        w = emu.u32(a)
        if w >> 26 in (0x1E, 0x1F):                     # lq / sq -> ld / sd
            emu.u32(a, (w & 0x03FFFFFF) | ((0x37 if w >> 26 == 0x1E else 0x3F) << 26))
        elif w >> 26 == 0x1C and (w & 0x7FF) == 0x389:  # pcpyld rd, rs, rt -> or rd, zero, rt (the low half)
            emu.u32(a, (w & 0x001F0000) | (w & 0xF800) | 0x25)
    emu.u32(0x253B20, 0x03E00008)                       # jr ra
    emu.u32(0x253B24, 0)
    uc.ctl_remove_cache(0x100000, 0x300000)
    PKT, DEST = 0x620000, 0x600200

    def blit(name, x0, x1, y0=100, y1=164, width=640, offx=1728, offy=1824, squeeze=True, alpha=1):
        nonlocal fails
        emu.u32(GP - 0x4150, DEST)
        emu.u32(DEST + 0x0C, width)
        uc.mem_write(DEST + 0x1C, struct.pack('<hh', offx, offy))
        uc.mem_write(PKT, bytes(0x100))
        emu.u32(GP - 0x4220, PKT)
        uc.mem_write(SP, struct.pack('<I', alpha))      # 9th argument (alpha) on the stack
        args = (M.UC_MIPS_REG_A0, x0 + offx), (M.UC_MIPS_REG_A1, y0 + offy), (M.UC_MIPS_REG_A2, x1 + offx), \
               (M.UC_MIPS_REG_A3, y1 + offy), (M.UC_MIPS_REG_T0, 8), (M.UC_MIPS_REG_T1, 8), \
               (M.UC_MIPS_REG_T2, (x1 - x0) * 16 - 8), (M.UC_MIPS_REG_T3, (y1 - y0) * 16 - 8)
        for r, v in args:
            uc.reg_write(r, v)
        for i, r in enumerate((M.UC_MIPS_REG_S3, M.UC_MIPS_REG_S4, M.UC_MIPS_REG_S8)):
            uc.reg_write(r, 0x5300 + i)
        uc.reg_write(M.UC_MIPS_REG_GP, GP)
        uc.reg_write(M.UC_MIPS_REG_SP, SP)
        uc.reg_write(M.UC_MIPS_REG_RA, DONE)
        uc.emu_start(0x260CE0, DONE, count=10000)
        q = [struct.unpack_from('<Q', bytes(uc.mem_read(PKT + 16 * i, 8)))[0] for i in range(7)]
        xyz = [(q[3] & 0xFFFF, (q[3] >> 16) & 0xFFFF), (q[6] & 0xFFFF, (q[6] >> 16) & 0xFFFF)]
        c16 = (offx + 320) * 16
        sq = lambda x: (c16 + ((((x + offx) * 16 - c16) * SQK) >> 12)) & 0xFFFF if squeeze else (x + offx) * 16
        want = [(sq(x0), (y0 + offy) * 16), (sq(x1), (y1 + offy) * 16)]
        uv_ok = q[2] == (8 | 8 << 16) and q[5] == (((x1 - x0) * 16 - 8) | ((y1 - y0) * 16 - 8) << 16)
        good = (uc.reg_read(M.UC_MIPS_REG_PC) == DONE and uc.reg_read(M.UC_MIPS_REG_SP) == SP
                and [uc.reg_read(r) for r in (M.UC_MIPS_REG_S3, M.UC_MIPS_REG_S4, M.UC_MIPS_REG_S8)] == [0x5300, 0x5301, 0x5302]
                and xyz == want and uv_ok and q[1] == (0x156 if alpha else 0x116) and emu.u32(GP - 0x4220) == PKT + 0x70)
        fails += not good
        print('%-4s %s' % ('ok' if good else 'FAIL', name))
        if not good:
            print('     xyz %r want %r, uv ok %s, prim %#x' % (xyz, want, uv_ok, q[1]))

    blit('raster blit 40..300 (a menu title): x squeezed around 320, y and UV kept', 40, 300)
    if SHAPE == '16:9':
        g = [(x - 0x8000) / 16 + 320 for x in ((0x8000 + (((40 - 320) * 16 * 3072) >> 12)),)]
        good = g == [110.0]
        fails += not good
        print('%-4s %s' % ('ok' if good else 'FAIL', '...  (16:9: pixel 40 lands on 110)'))
    blit('raster blit 500..640 (touches the right edge only): squeezed', 500, 640)
    blit('raster blit without alpha (RwRasterRenderFast): squeezed too', 320, 400, alpha=0)
    blit('full-screen picture 0..640: squeezed too (pillarbox)', 0, 640)
    blit('wider than the screen: squeezed', -20, 660)
    blit('drawn into a 256-wide raster (render to texture): left alone', 10, 200, width=256, offx=1920, squeeze=False)
    blit('second strip of the same picture (y 164..228): same x', 40, 300, y0=164, y1=228)
    good = all((a, build_pnach.jal(BATTLE_CAVE + o)) in battle_patch_words(SHAPE) for a, o in zip(BATTLE_BLIT, (0x10, 0x18)))
    fails += not good
    print('%-4s %s' % ('ok' if good else 'FAIL', 'the patch file hooks 0x260DB4 and 0x260E0C'))

    # display: libgraph's sceGsPutDispEnv (0x27CEF8) with the flicker filter fix. The GS privileged
    # registers (0x12000000) are plain memory here; sceGsGetGParam (0x27CA58) is a stub whose +6
    # (the interlace mode) picks the path: anything but 1 = the PMODE, SMODE2, DISPFB2... path.
    from build_pnach import BATTLE_DISPENV
    uc.mem_map(0x12000000, 0x2000)
    GPARAM, ENV = 0x6F8800, 0x6F8900
    for i, w in enumerate(assemble("""
        .set noreorder
        lui     $v0, 0x6f
        jr      $ra
        ori     $v0, $v0, 0x8800
    """, 0x27CA58)):
        emu.u32(0x27CA58 + 4 * i, w)
    uc.ctl_remove_cache(0x200000, 0x300000)

    def dispenv(name, pmode, want_pmode, mode=0):
        nonlocal fails
        uc.mem_write(0x12000000, bytes(0x100))
        uc.mem_write(GPARAM, struct.pack('<4H', 0, 0, 0, mode))
        env = (pmode, 0x1, 0x0000_0800_0001_408C, 0x001B_F09F_0183_227C, 0x00)   # PMODE SMODE2 DISPFB DISPLAY BGCOLOR
        uc.mem_write(ENV, struct.pack('<5Q', *env))
        for r, v in ((M.UC_MIPS_REG_A0, ENV), (M.UC_MIPS_REG_SP, SP), (M.UC_MIPS_REG_RA, DONE), (M.UC_MIPS_REG_GP, GP),
                     (M.UC_MIPS_REG_S0, 0x5150)):
            uc.reg_write(r, v)
        uc.emu_start(0x27CEF8, DONE, count=1000)
        q = lambda o: struct.unpack('<Q', bytes(uc.mem_read(0x12000000 + o, 8)))[0]
        if mode == 1:
            good = q(0) == want_pmode and q(0x70) == env[2] and q(0x80) == env[3]
        else:
            good = (q(0) == want_pmode and q(0x20) == env[1] and q(0x90) == env[2] and q(0xA0) == env[3]
                    and q(0xE0) == env[4] and q(0x70) == 0)
        good = good and uc.reg_read(M.UC_MIPS_REG_PC) == DONE and uc.reg_read(M.UC_MIPS_REG_S0) == 0x5150 \
            and uc.reg_read(M.UC_MIPS_REG_SP) == SP
        fails += not good
        print('%-4s %s' % ('ok' if good else 'FAIL', name))
        if not good:
            print('     PMODE %#x (want %#x) SMODE2 %#x DISPFB2 %#x DISPLAY2 %#x' % (q(0), want_pmode, q(0x20), q(0x90), q(0xA0)))

    dispenv('flicker filter (PMODE 0x8067, both circuits): circuit 1 alone at full strength (0xFF65)', 0x8067, 0xFF65)
    dispenv('circuit 2 only (0x66, like the main game): unchanged', 0x66, 0x66)
    dispenv('circuit 1 only (0x65): unchanged', 0x65, 0x65)
    dispenv('the other path (interlace mode 1) is the game\'s own: PMODE unchanged', 0x8067, 0x8067, mode=1)

    print('%d failed' % fails if fails else 'all passed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
