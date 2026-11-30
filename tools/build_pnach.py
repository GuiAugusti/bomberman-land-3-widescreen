#!/usr/bin/env python3
"""Build the PCSX2 widescreen patch files: the main game (SLPM_626.43, CRC A72FEACC) and Battle
Mode (BATTLES.ELF, CRC 0C7FC345; PCSX2 loads a separate file when the game starts it).

    python tools/build_pnach.py <SLPM_626.43> [BATTLES.ELF]

Assembles src/walker2d.s, src/minimap.s and src/capture.s (and src/battle2d.s for Battle Mode)
once per screen shape (SHAPES below), checks every patched word against the executables given
(the Japanese game or the English patch: both have the same words at these addresses) and writes
one .pnach per executable, with a patch group per shape, next to this folder's README. Both files
use the same group names, so the group ticked for the game is also used in Battle Mode. Reads the
game files only to check them; nothing from them goes into the output.

What each group does (16:9 numbers; the others follow from the screen shape, see shape()):
  - 3D: every camera 852 wide instead of 640 (Hor+): 0x1327D8 lui a1,0x4420 -> lui a1,0x4455
  - the sky projection (FUN_00132eb0, park sky and Kart backgrounds) gets the same width:
    0x132F44 / 0x132F50 load it in place of the screen width
  - minigame layers drawn by VU1 with a flat camera: X scale 0.75 (0x131AE0, 0x131B40)
  - 2D: the hook in FUN_0012e860 (0x12E874) and the 2D walker (src/walker2d.s) in ten unused
    memory card library functions, 0x10E3B0-0x10EE77 (code up to 0x10EDBF, variables after)
  - Kart minimap: FUN_00136C10's jal FUN_00141AA0 (0x136E38) goes through src/minimap.s, which
    squeezes the window's screen matrix
  - screen captures (BOMPAD background, thumbnail): their jal FUN_00137e20 (0x188F38, 0x1756E8)
    goes through src/capture.s, which adds a full-screen SCISSOR_1 after the capture's FRAME_1
  - crowds: a fix for the game's nearest-characters list (FUN_001665e0, 0x1666C8, src/npcpool.s).
    When its 40-entry pool is full, the game takes an entry back without unlinking it and the list
    turns into a loop: the game hangs. The 4:3 view practically never fills it; the wider view does
    in crowds (the Grand Opening and the camera pan before it)
  - gsaspectratio = the screen shape as a ratio (16:9, 43:18 for 3440x1440): PCSX2 2.x reads it as
    numbers (W:H); a name like 'Stretch' is rejected ("unknown aspect ratio")

Battle Mode (RenderWare 3.6):
  - 3D: the game's view window wrapper FUN_001884d0 computes vw.x = (1/factor) / sx instead of
    1 / sx (0x1884EC-0x1884F8: lui/ori the exact float, then the original mtc1 and lwc1)
  - 2D: RenderWare's Im2D entries fpIm2DRenderPrimitive (0x26BD30) and fpIm2DRenderLine
    (0x26BC78) jump to src/battle2d.s (0x2A5150, unused Sony file I/O functions), which squeezes
    the vertices around x = 320, calls the original and puts the vertices back
  - 2D raster blits (RwRasterRender and co., menu titles, buttons, name plates): FUN_00260CE0
    calls src/battle2d.s for each sprite x (0x260DB4, 0x260E0C), which squeezes it the same way
  - display: sceGsPutDispEnv (0x27CF5C-0x27CFA3) shows circuit 1 alone instead of blending both
    circuits one line apart (RenderWare's TV flicker filter)
"""
import math, os, struct, sys, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from asm import assemble

CAVE, CAVE_END = 0x10E3B0, 0x10EE78          # FUN_0010E3B0 .. FUN_0010ECD8 (10 functions): no references
VAR_D, VAR_SCRN, VAR_FBAD, VAR_OFX, VAR_PREV, VAR_OFF = 0x10EDC0, 0x10EDC4, 0x10EDC8, 0x10EDCC, 0x10EDD0, 0x10EDD4
VAR_SCA = 0x10EDE0                            # VAR_SCA + 4: a 3D layer's full-width scissor
OFF_MAGIC = 0x0FF0
HOOK = 0x12E874                               # FUN_0012e860: lw a0,-0x64b8(gp)
MINIMAP = 0x10ED00                            # src/minimap.s, after the walker
MINIMAP_HOOK = 0x136E38                       # FUN_00136C10: jal FUN_00141AA0 (the window's clip matrix)
CAPTURE = 0x10ED58                            # src/capture.s, after the minimap code
FRAME_SETTER = 0x137E20                       # FUN_00137e20: writes FRAME_1 (A+D)
CAPTURE_HOOKS = (0x188F38, 0x1756E8)          # FUN_00188e10 (BOMPAD background), FUN_001755f0 (thumbnail)
# CRC-32 of the original 0x10E3B0-0x10EE77 (same in the Japanese and the English executable)
CAVE_ORIGINAL_CRC = 0x8B018B31

# FUN_00132eb0 builds a second projection (the camera's, with its own near and far planes) for
# the park sky and the Kart backgrounds. It divides by the screen width it reads (640) where the
# camera builder divides by the constant changed at 0x1327D8, so it gets the same number here.
SKY_PROJ = 0x132F44                                  # mtc1 v0,f0 (screen width) .. cvt.s.w f2,f0

# FUN_001665e0 hands out an entry of the nearest-characters pool (src/npcpool.s). When the pool is
# full, its code at 0x1666C8-0x166727 takes back the farthest ordinary entry without unlinking it,
# and the list becomes a loop (the game hangs). The 4:3 view never fills the pool in practice; the
# wider view does in crowds (the Grand Opening). src/npcpool.s replaces those 24 words.
NPC_TAKE = 0x1666C8
NPC_TAKE_ORIGINAL = (0x12600017, 0x00000000, 0x8E630004, 0x8C63058C, 0x30640010, 0x14800002, 0x00000000,
                     0x0260882D, 0x8E630000, 0x10600006, 0x00000000, 0x14800002, 0x00000000, 0x0260902D,
                     0x1000FFF3, 0x0060982D, 0x12400002, 0x00000000, 0xAE400000, 0x12200004, 0xAF919D20,
                     0xAE200000, 0x8F839D20, 0xAC600004)

# Battle Mode (BATTLES.ELF)
BATTLE_CAVE, BATTLE_CAVE_END = 0x2A5150, 0x2A5D20   # sceRemove .. (unreferenced): code, then saved values
BATTLE_XBUF, BATTLE_XMAX = 0x2A5C00, 64              # saved x values (+0x100, +0x104: a line's two)
BATTLE_UBUF = 0x2A5D10                               # clip4's saved u0, u1 and its flag
BATTLE_CAVE_ORIGINAL_CRC = 0x6FD2F5AA                # same in the Japanese and the English BATTLES.ELF
BATTLE_PRIM, BATTLE_LINE = 0x26BD30, 0x26BC78        # Im2D entries (set at 0x26BC20)
BATTLE_CAMERA = 0x1884EC                             # FUN_001884d0: lui at,0x3F80 (1.0 / sx)
BATTLE_BLIT = (0x260DB4, 0x260E0C)                   # FUN_00260CE0 (raster blit sprite): sll a0,s3/s7,0x14
# libgraph's sceGsPutDispEnv (0x27CEF8), the path that writes PMODE, SMODE2, DISPFB2, DISPLAY2 and
# BGCOLOR (0x27CF5C-0x27CFA3). RenderWare's flip (0x252914) also points circuit 1 at the frame (DBY 0,
# DH 448) while circuit 2 reads it one line down (DBY 1, DH 447), and PMODE 0x8067 blends both 50/50:
# the TV flicker filter, which softens and doubles every horizontal edge on a progressive picture. The
# rewrite uses one base register for the five stores, which leaves room to show circuit 1 alone at full
# strength (EN2 off, ALP 0xFF) whenever both circuits are on. Same in both video fields (GS dumps).
BATTLE_DISPENV = 0x27CF5C
BATTLE_DISPENV_ORIGINAL = (0x3C031200, 0x3C021200, 0x3C061200, 0xFC640000, 0x34420020, 0x34C60090,
                           0x3C051200, 0xDE030008, 0x34A500A0, 0x3C041200, 0xFC430000, 0x348400E0,
                           0xDE020010, 0xFCC20000, 0xDE030018, 0xFCA30000, 0xDE020020, 0xFC820000)
BATTLE_DISPENV_NEW = '''
        .set noreorder
        lui     $v1, 0x1200                 # GS privileged registers
        andi    $v0, $a0, 3
        xori    $v0, $v0, 3
        bne     $v0, $zero, pm_store        # not both circuits: PMODE as it is
        ori     $v0, $a0, 0xff02            # (delay)
        xori    $a0, $v0, 2                 # both (flicker filter): circuit 1 alone, ALP 0xFF
pm_store:
        sd      $a0, 0x00($v1)              # PMODE
        ld      $v0, 0x08($s0)
        sd      $v0, 0x20($v1)              # SMODE2
        ld      $v0, 0x10($s0)
        sd      $v0, 0x90($v1)              # DISPFB2
        ld      $v0, 0x18($s0)
        sd      $v0, 0xa0($v1)              # DISPLAY2
        ld      $v0, 0x20($s0)
        sd      $v0, 0xe0($v1)              # BGCOLOR
        nop
        nop
        nop
'''

VERSION = '1.1'
REPO_URL = 'https://github.com/GuiAugusti/bomberman-land-3-widescreen'

# screen shapes: name -> (width, height, patch group name). The 16:9 group is named exactly
# "Widescreen 16:9": PCSX2's "Enable Widescreen Patches" setting turns on the group with that name.
SHAPES = {
    '16:9': (16, 9, 'Widescreen 16:9'),
    '16:10': (16, 10, 'Widescreen 16:10'),
    '2560x1080': (2560, 1080, 'Ultrawide 2560x1080'),
    '3440x1440': (3440, 1440, 'Ultrawide 3440x1440'),
    '32:9': (32, 9, 'Super ultrawide 32:9'),
}


def jal(target):
    return 0x0C000000 | (target >> 2)


def float_hi(value):
    """the upper 16 bits of the nearest float a single 'lui' can make"""
    bits = struct.unpack('<I', struct.pack('<f', value))[0]
    return (bits + 0x8000) >> 16


def shape(name):
    """every number that depends on the screen shape.

    k = how wide the 4:3 picture is on this screen (3/4 on 16:9), rounded to what 'lui' can hold so
    the 2D, the flat layers and the minimap use exactly the same factor (k * 4096 is then a whole
    number). The camera width is 640 / k, rounded the same way (852 for 16:9: 0.16% narrow)."""
    w, h, group = SHAPES[name]
    k_hi = float_hi((4 / 3) / (w / h))
    k = struct.unpack('<f', struct.pack('<I', k_hi << 16))[0]
    sq_k = round(k * 4096)
    assert abs(sq_k - k * 4096) < 1e-6
    cam_hi = float_hi(640 / k)
    cam = struct.unpack('<f', struct.pack('<I', cam_hi << 16))[0]
    left16 = 0x1400 + ((-0x1400 * sq_k) >> 12)       # where window pixel 0 goes, in 1/16 pixels
    right16 = 0x1400 + ((0x1400 * sq_k) >> 12)       # ... and pixel 640
    defines = dict(SQ_K=sq_k, SQ_FHI=k_hi, PIC_L16=left16, PIC_R16=right16, PIC_W16P1=right16 - left16 + 1,
                   SC_L=round(left16 / 16), SC_R=round(right16 / 16) - 1)
    return dict(name=name, group=group, k=k, cam=cam, defines=defines,
                aspect=('%d:%d' % (w, h)) if w < 100 else '%d:%d' % (w // math.gcd(w, h), h // math.gcd(w, h)),
                fixed=[  # (address, original word, new word, what)
                    (0x1327D8, 0x3C054420, 0x3C050000 | cam_hi,
                     '3D: camera width 640.0 -> %g (lui a1,0x%04X)' % (cam, cam_hi)),
                    (SKY_PROJ, 0x44820000, 0x3C020000 | cam_hi,
                     'sky: FUN_00132eb0 divides by %g, not the screen width (lui v0,0x%04X)' % (cam, cam_hi)),
                    (SKY_PROJ + 12, 0x468000A0, 0x44821000, '    mtc1 v0,f2 (was cvt.s.w f2,f0)'),
                    (0x131AE0, 0x3C023F80, 0x3C020000 | k_hi,
                     'flat VU1 layers: shared 1.0 -> %g (lui v0,0x%04X)' % (k, k_hi)),
                    (0x131B40, 0x46020002, 0x00000000, 'flat VU1 layers: Y keeps 1.0 (mul.s f0,f0,f2 -> nop)'),
                    (HOOK, 0x8F849B48, 0x0C000000 | (CAVE >> 2), '2D: FUN_0012e860 calls the walker (jal 0x10E3B0)'),
                    (MINIMAP_HOOK, 0x0C0506A8, 0x0C000000 | (MINIMAP >> 2),
                     'Kart minimap: FUN_00136C10 calls src/minimap.s (jal 0x10ED00)'),
                    (CAPTURE_HOOKS[0], jal(FRAME_SETTER), jal(CAPTURE),
                     'BOMPAD background capture: FUN_00188e10 calls src/capture.s (jal 0x10ED58)'),
                    (CAPTURE_HOOKS[1], jal(FRAME_SETTER), jal(CAPTURE),
                     'thumbnail capture: FUN_001755f0 calls src/capture.s (jal 0x10ED58)'),
                ] + npc_take_fixed())


def npc_take_fixed():
    """src/npcpool.s over the game's own code at NPC_TAKE: (address, original word, new word, what)"""
    new = assemble(open(os.path.join(ROOT, 'src', 'npcpool.s')).read(), NPC_TAKE)
    if len(new) != len(NPC_TAKE_ORIGINAL):
        raise SystemExit('src/npcpool.s is %d words, it must replace exactly %d' % (len(new), len(NPC_TAKE_ORIGINAL)))
    return [(NPC_TAKE + 4 * i, old, w, ('crowds: the nearest-characters list takes an entry back without '
                                         'unlinking it, and the game hangs (src/npcpool.s)') if i == 0 else '    ')
            for i, (old, w) in enumerate(zip(NPC_TAKE_ORIGINAL, new))]


def battle_shape(name):
    """Battle Mode numbers and fixed words for one screen shape"""
    s = shape(name)
    inv = struct.unpack('<I', struct.pack('<f', 1 / s['k']))[0]      # 1/factor as a float
    j = lambda target: 0x08000000 | (target >> 2)
    defines = dict(SQ_FHI=s['defines']['SQ_FHI'], SQ_K=s['defines']['SQ_K'], XBUF=BATTLE_XBUF, XMAX=BATTLE_XMAX,
                   XBUF_HI=(BATTLE_XBUF + 0x8000) >> 16, XBUF_LO=BATTLE_XBUF & 0xFFFF,
                   UBUF_HI=(BATTLE_UBUF + 0x8000) >> 16, UBUF_LO=BATTLE_UBUF & 0xFFFF)
    assert defines['XBUF_LO'] < 0x8000 and defines['UBUF_LO'] < 0x8000
    return dict(s, inv=struct.unpack('<f', struct.pack('<I', inv))[0], battle_defines=defines, battle_fixed=[
        (BATTLE_CAMERA, 0x3C013F80, 0x3C010000 | (inv >> 16),
         '3D: view window x = %.6f / sx instead of 1 / sx (lui at,0x%04X)' % (1 / s['k'], inv >> 16)),
        (BATTLE_CAMERA + 4, 0x44810800, 0x34210000 | (inv & 0xFFFF), '    ori at,at,0x%04X' % (inv & 0xFFFF)),
        (BATTLE_CAMERA + 8, 0xC7C00004, 0x44810800, '    mtc1 at,f1 (moved down one word)'),
        (BATTLE_CAMERA + 12, 0x00000000, 0xC7C00004, '    lwc1 f0,4(s8) (in place of a nop)'),
        (BATTLE_PRIM, 0x9382B878, j(BATTLE_CAVE), '2D: fpIm2DRenderPrimitive jumps to src/battle2d.s'),
        (BATTLE_PRIM + 4, 0x27BDFFF0, 0, '    nop'),
        (BATTLE_LINE, 0x9382B878, j(BATTLE_CAVE + 8), '2D: fpIm2DRenderLine jumps to src/battle2d.s'),
        (BATTLE_LINE + 4, 0x27BDFFF0, 0, '    nop'),
        (BATTLE_BLIT[0], 0x00132500, jal(BATTLE_CAVE + 0x10),
         '2D: raster blits (FUN_00260CE0, first x) call src/battle2d.s (was sll a0,s3,0x14)'),
        (BATTLE_BLIT[1], 0x00172500, jal(BATTLE_CAVE + 0x18),
         '2D: raster blits (FUN_00260CE0, second x) call src/battle2d.s (was sll a0,s7,0x14)'),
    ] + [(BATTLE_DISPENV + 4 * i, old, new, ('display: no TV flicker filter (sceGsPutDispEnv shows circuit 1 alone '
                                              'when both are on)') if i == 0 else '    ')
         for i, (old, new) in enumerate(zip(BATTLE_DISPENV_ORIGINAL, assemble(BATTLE_DISPENV_NEW, BATTLE_DISPENV)))])


def battle_words(name='16:9'):
    words = assemble(open(os.path.join(ROOT, 'src', 'battle2d.s')).read(), BATTLE_CAVE,
                     battle_shape(name)['battle_defines'])
    if BATTLE_CAVE + 4 * len(words) > BATTLE_XBUF:
        raise SystemExit('battle2d.s too long: ends at %#x, the saved x values start at %#x'
                         % (BATTLE_CAVE + 4 * len(words), BATTLE_XBUF))
    return words


def battle_patch_words(name='16:9'):
    out = [(a, new) for a, old, new, what in battle_shape(name)['battle_fixed']]
    return out + [(BATTLE_CAVE + 4 * i, w) for i, w in enumerate(battle_words(name))]


def walker_words(name='16:9'):
    words = assemble(open(os.path.join(ROOT, 'src', 'walker2d.s')).read(), CAVE, shape(name)['defines'])
    if CAVE + 4 * len(words) > MINIMAP:
        raise SystemExit('walker too long: ends at %#x, the minimap hook starts at %#x' % (CAVE + 4 * len(words), MINIMAP))
    return words


def minimap_words(name='16:9'):
    words = assemble(open(os.path.join(ROOT, 'src', 'minimap.s')).read(), MINIMAP, shape(name)['defines'])
    if MINIMAP + 4 * len(words) > CAPTURE:
        raise SystemExit('minimap hook too long')
    return words


def capture_words():
    words = assemble(open(os.path.join(ROOT, 'src', 'capture.s')).read(), CAPTURE)
    if CAPTURE + 4 * len(words) > VAR_D:
        raise SystemExit('capture code too long: ends at %#x, the variables start at %#x' % (CAPTURE + 4 * len(words), VAR_D))
    return words


def patch_words(name='16:9'):
    out = [(a, new) for a, old, new, what in shape(name)['fixed']]
    out += [(CAVE + 4 * i, w) for i, w in enumerate(walker_words(name))]
    out += [(MINIMAP + 4 * i, w) for i, w in enumerate(minimap_words(name))]
    out += [(CAPTURE + 4 * i, w) for i, w in enumerate(capture_words())]
    return out


def read_elf_words(path):
    from mips import load_elf_seg
    base, blob = load_elf_seg(path)[0]
    return lambda a: struct.unpack_from('<I', blob, a - base)[0], lambda a, n: blob[a - base:a - base + n]


def check(path, battle=False):
    word, raw = read_elf_words(path)
    fixed = battle_shape('16:9')['battle_fixed'] if battle else shape('16:9')['fixed']
    lo, hi, want_crc = (BATTLE_CAVE, BATTLE_CAVE_END, BATTLE_CAVE_ORIGINAL_CRC) if battle else (CAVE, CAVE_END, CAVE_ORIGINAL_CRC)
    bad = [(a, word(a), old) for a, old, new, what in fixed if word(a) != old]
    for a, have, want in bad:
        print('  %#x is %08x, expected %08x' % (a, have, want))
    crc = zlib.crc32(raw(lo, hi - lo))
    if crc != want_crc:
        print('  code space %#x-%#x differs from the original (CRC %08x)' % (lo, hi, crc))
        bad.append(None)
    return not bad


def group_lines(name):
    s = shape(name)
    w, h, _ = SHAPES[name]
    lines = [
        '[%s]' % s['group'],
        'author=GuiAugusti',
        'description=%s (v%s): wider 3D view, 2D (menus, HUD, text) kept in shape. Hold L1 and press SELECT to turn '
        'the 2D squeeze off/on.%s' % (name, VERSION, '' if s['aspect'] == '16:9' else
                                      ' Sets the picture shape to %s: play full screen on a %s screen.' % (
                                          s['aspect'], ('%dx%d' % (w, h)) if w >= 100 else s['aspect'])),
        'gsaspectratio=%s' % s['aspect'],
        '',
    ]
    for a, old, new, what in s['fixed']:
        if what.strip():
            lines.append('// %s' % what.strip())
        lines.append('patch=1,EE,%08x,word,%08x' % (a, new))
    words = walker_words(name)
    lines.append('// 2D walker (src/walker2d.s), %d words at %08x, factor %g' % (len(words), CAVE, s['k']))
    lines += ['patch=1,EE,%08x,word,%08x' % (CAVE + 4 * i, w_) for i, w_ in enumerate(words)]
    mm = minimap_words(name)
    lines.append('// Kart minimap (src/minimap.s), %d words at %08x' % (len(mm), MINIMAP))
    lines += ['patch=1,EE,%08x,word,%08x' % (MINIMAP + 4 * i, w_) for i, w_ in enumerate(mm)]
    cap = capture_words()
    lines.append('// Screen captures (src/capture.s), %d words at %08x' % (len(cap), CAPTURE))
    lines += ['patch=1,EE,%08x,word,%08x' % (CAPTURE + 4 * i, w_) for i, w_ in enumerate(cap)]
    return lines


def battle_group_lines(name):
    s = battle_shape(name)
    lines = ['[%s]' % s['group'], 'author=GuiAugusti',
             'description=Battle Mode, %s (v%s): wider 3D view, HUD and menus kept in shape, TV flicker filter off.'
             % (name, VERSION),
             'gsaspectratio=%s' % s['aspect'], '']
    for a, old, new, what in s['battle_fixed']:
        if what.strip():
            lines.append('// %s' % what.strip())
        lines.append('patch=1,EE,%08x,word,%08x' % (a, new))
    words = battle_words(name)
    lines.append('// Battle Mode 2D (src/battle2d.s), %d words at %08x, factor %g' % (len(words), BATTLE_CAVE, s['k']))
    lines += ['patch=1,EE,%08x,word,%08x' % (BATTLE_CAVE + 4 * i, w_) for i, w_ in enumerate(words)]
    return lines


def join_lines(lines):
    """the file text; PCSX2's patch repository rejects lines with leading or trailing whitespace"""
    bad = [l for l in lines if l != l.strip()]
    if bad:
        raise ValueError('pnach line with extra whitespace: %r' % bad[0])
    return '\n'.join(lines)


def battle_pnach():
    lines = ['gametitle=Bomberman Land 3 (NTSC-J) (SLPM-62643) Battle Mode (BATTLES.ELF)',
             '// Bomberman Land 3 Widescreen v%s by GuiAugusti.' % VERSION,
             '// ' + REPO_URL,
             '// PCSX2 loads this file when the game starts Battle Mode. The group names match the ones',
             '// in SLPM-62643_A72FEACC.pnach, so the group ticked for the game applies here too.', '']
    for name in SHAPES:
        lines += battle_group_lines(name) + ['']
    return join_lines(lines)


def pnach():
    lines = ['gametitle=Bomberman Land 3 (NTSC-J) (SLPM-62643)',
             '// Bomberman Land 3 Widescreen v%s by GuiAugusti.' % VERSION,
             '// ' + REPO_URL,
             '// Tick one group only (Game Properties > Patches). PCSX2\'s "Enable Widescreen Patches" setting',
             '// turns on the "Widescreen 16:9" group by itself: turn that setting off to use another group.', '']
    for name in SHAPES:
        lines += group_lines(name) + ['']
    return join_lines(lines)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    if not check(sys.argv[1]):
        raise SystemExit('this executable is not SLPM_626.43 (Japanese or English patch); nothing written')
    battle = sys.argv[2] if len(sys.argv) > 2 else None
    if battle and not check(battle, battle=True):
        raise SystemExit('the second file is not BATTLES.ELF (Japanese or English patch); nothing written')
    out = os.path.join(ROOT, 'SLPM-62643_A72FEACC.pnach')
    open(out, 'w', newline='').write(pnach())
    print(out)
    if battle:
        bout = os.path.join(ROOT, 'SLPM-62643_0C7FC345.pnach')
        open(bout, 'w', newline='').write(battle_pnach())
        print(bout)
        for name in SHAPES:
            b = battle_shape(name)
            print('  %-10s Battle Mode: view window x times %.6f, 2D factor %.6f, battle2d %d words' % (
                name, b['inv'], b['k'], len(battle_words(name))))
    for name in SHAPES:
        s = shape(name)
        print('  %-10s factor %.6f (K %d), camera %g, picture %d-%d, walker %d words, minimap %d words, capture %d words' % (
            name, s['k'], s['defines']['SQ_K'], s['cam'], s['defines']['SC_L'], s['defines']['SC_R'],
            len(walker_words(name)), len(minimap_words(name)), len(capture_words())))


if __name__ == '__main__':
    main()
