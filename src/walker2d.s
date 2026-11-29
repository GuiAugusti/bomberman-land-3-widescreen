# Bomberman Land 3 widescreen: 2D squeeze (the 2D walker), test 6
#
# Called from FUN_0012e860 (close VIF DIRECT chunk) in place of its 'lw a0,-0x64b8(gp)' at 0x12E874.
# The hook keeps the original delay slot ('lw v1,-0x64ac(gp)') and this code returns to 0x12E87C
# with a0 = chunk start and v1 = chunk end, as the original code expects.
# Lives in ten unused memory card library functions, 0x10E3B0-0x10EE77: this code first, the
# minimap hook (src/minimap.s) at 0x10ED00, the variables from 0x10EDC0.
#
# It walks the GIF data of the chunk (start + 16 .. end) and moves every 2D X coordinate towards
# the screen centre: X' = C + ((X - C) * K >> 12), C = XYOFFSET_1.X + 320 * 16 (the game's offset),
# K = the squeeze factor * 4096: 3072 (3/4) for 16:9, 2288 for 3440x1440. The values in at-signs come
# from tools/build_pnach.py (asm.substitute), one set per screen shape.
#   - PACKED: XYZ2 / XYZF2 / XYZ3 / XYZF3 descriptors; A+D writes to those registers, PRIM,
#     TEX0_1, XYOFFSET_1, SCISSOR_1 and FRAME_1
#   - REGLIST: the vertex registers, PRIM, UV and TEX0_1, 64 bits per register
#   - IMAGE: skipped
# Viewports move with the 2D: XYOFFSET_1.X is squeezed around the full-screen offset 0x6C00 (a
# small viewport's centre moves like a 2D point; full-screen viewports don't change) and
# SCISSOR_1 around pixel 320 unless it is the full width. Vertices drawn after a moved XYOFFSET
# get the difference added (D), so they land where the game meant them.
# Pillarbox (test 4): in the overlay layers (17-22: HUD, menus, text; the layer being drawn is
# at gp-0x643C), a full-width SCISSOR_1 becomes pixels 80-559, so all 2D there stops at the 4:3
# picture whatever its format. The 3D layers (1-16) keep the full width. When an untextured
# vertex on or past a screen edge shows up (a fade or flash), the last scissor cut this frame is
# put back to the full width, so fades still cover the whole screen.
# 3D layers keep the full width, but if one of them draws textured 2D past the 4:3 picture
# (the menu background circles are 2D sprites in a 3D layer), that layer's full-width scissor
# is cut to 80-559 too (test 5).
# Pillarbox (test 3, still there): textured 2D stops at the 4:3 picture (pixels 80-559), so
# backgrounds that the game draws wider than the screen don't spill into the 16:9 sides. Done per
# REGLIST row: sprites (2 vertices) and axis-aligned quads (4 vertices, fan or strip) are cut at
# the edges with their U adjusted; one entirely outside becomes zero-width. Rows without UV
# (ST, floats) are left alone. Untextured drawing isn't cut, so fades still cover the screen.
# Not moved:
#   - untextured vertices on or past the left / right edge (full-screen fades and flashes)
#   - textured vertices while TEX0_1 is a 640-wide colour buffer (TBW 10, PSMCT32/24/16): the
#     frame buffer drawn onto itself (ripple effect FUN_001E2300, screen copies)
#   - anything drawn while FRAME_1 is not the screen set up at the start of the frame
#     (render-to-texture)
#   - Gfx_KickFrame's first chunk (caller ra 0x130134): sets up the frame (its FRAME_1 is the
#     screen); here the offset is reset and the pad is read
#   - FUN_0012F710's chunk (0x12F710-0x12FE9F): the glow effect, which copies the frame buffer
# The Kart minimap's own screen matrix is squeezed by src/minimap.s (a hook in FUN_00136C10).
# Hold L1 and press SELECT to turn the squeeze off / on (read once per frame).
#
# Leaf code: uses only at, v0, v1, a0-a3, t0-t9 and ra (all free to change in a call); the caller's
# return address is read from FUN_0012e860's frame (0(sp)).
# t6 = PRIM bits 0-4 (type and TME). t8 while walking: bit 0 = this chunk may be changed,
# bit 1 = FRAME_1 is not the screen, bit 2 = Gfx_KickFrame's chunk, bit 3 = TEX0_1 is a frame
# buffer. Positions change when (t8 & 7) == 1; textured vertices also need bit 3 clear.
# Variables (t9 = 0x110000; not written by the patch file, so they keep their value):
        .equ    V_D,    -0x1240             # 0x10EDC0 XYOFFSET_1.X as sent minus as written
        .equ    V_SCRN, -0x123c             # 0x10EDC4 FRAME_1 bits 0-31 of the screen
        .equ    V_FBAD, -0x1238             # 0x10EDC8 bits 1 and 3 of t8, chunk to chunk
        .equ    V_OFX,  -0x1234             # 0x10EDCC XYOFFSET_1.X as the game wrote it
        .equ    V_PREV, -0x1230             # 0x10EDD0 combo held last frame (0 / 1)
        .equ    V_OFF,  -0x122c             # 0x10EDD4 0x0FF0 = off, anything else = on
        .equ    V_NV,   -0x1228             # 0x10EDD8 vertices noted in this REGLIST row
        .equ    V_LUV,  -0x1224             # 0x10EDDC address of the last UV in this row
        .equ    V_SCA,  -0x1220             # 0x10EDE0 address of the last scissor cut to 4:3
        .equ    V_SCL,  -0x121c             # 0x10EDE4 address of a 3D layer's full-width scissor
        .equ    V_SCLL, -0x11a8             # 0x10EE58 ... and that layer's number
        .equ    V_VL,   -0x1218             # 0x10EDE8 4 x (UV address, XYZ address)
        .equ    V_SV,   -0x11f8             # 0x10EE08 saved registers while cutting a row

        .set noreorder
        .set noat

walker:
        lui     $t9, 0x11                   # variables at 0x10EDC0..
        lw      $t0, 0($sp)                 # FUN_0012e860's caller
        lui     $t1, 0x13
        ori     $t2, $t1, 0x0134            # Gfx_KickFrame's chunk?
        bne     $t0, $t2, notkick
        lw      $t7, V_OFX($t9)             # (delay) OFX
        ori     $t7, $zero, 0x6c00          # new frame: full-screen offset
        sw      $zero, V_D($t9)             # D = 0
        sw      $zero, V_SCA($t9)           # no scissor cut yet this frame
        sw      $zero, V_SCL($t9)
        lhu     $t2, -0x64e8($gp)           # pad 1 buttons held
        andi    $t2, $t2, 0x0104            # L1 + SELECT
        xori    $t2, $t2, 0x0104
        sltiu   $t2, $t2, 1                 # 1 = both held
        lw      $t3, V_PREV($t9)
        sw      $t2, V_PREV($t9)
        sltu    $t3, $t3, $t2               # just pressed?
        beq     $t3, $zero, kick_done
        lw      $t3, V_OFF($t9)             # (delay)
        xori    $t3, $t3, 0x0ff0            # 0 if it was off
        ori     $t4, $zero, 0x0ff0
        movz    $t4, $zero, $t3             # was off -> on (0), was on -> off (0x0FF0)
        sw      $t4, V_OFF($t9)
kick_done:
        b       parse
        ori     $t8, $zero, 4               # (delay) read only, kick chunk, FRAME_1 = screen

notkick:
        ori     $t8, $zero, 1               # squeeze ...
        lw      $t3, V_OFF($t9)
        xori    $t3, $t3, 0x0ff0
        movz    $t8, $zero, $t3             # ... unless switched off
        lui     $t1, 0x12
        ori     $t2, $t1, 0xf710            # 0x12F710 <= ra < 0x12FEA0: glow effect
        subu    $t2, $t0, $t2
        sltiu   $t2, $t2, 0x0790
        movn    $t8, $zero, $t2
        lw      $t2, V_FBAD($t9)
        andi    $t2, $t2, 0x0a
        or      $t8, $t8, $t2

parse:
        lw      $a0, -0x64b8($gp)           # chunk start (its first qword is the DMA/VIF tag)
        lw      $v1, -0x64ac($gp)           # chunk end
        ori     $t6, $zero, 0x10            # textured, type unknown, until a PRIM says otherwise
        addiu   $a0, $a0, 16

tagloop:
        sltu    $t0, $a0, $v1
        beq     $t0, $zero, done
        nop
        ld      $t0, 0($a0)                 # GIF tag
        ld      $t1, 8($a0)                 # REGS
        addiu   $a0, $a0, 16
        andi    $t2, $t0, 0x7fff            # NLOOP
        dsrl32  $t5, $t0, 28                # NREG (bits 60-63)
        bne     $t5, $zero, nreg_ok
        nop
        ori     $t5, $zero, 16              # 0 means 16
nreg_ok:
        dsrl32  $t3, $t0, 14                # bit 0 = PRE
        andi    $t4, $t3, 1
        beq     $t4, $zero, pre_done
        dsrl32  $t3, $t0, 15                # (delay) the tag's PRIM in bits 0-10
        andi    $t6, $t3, 0x17              # PRE: type and TME from the tag
pre_done:
        dsrl32  $t3, $t0, 26
        andi    $t3, $t3, 3                 # FLG
        beq     $t3, $zero, packed
        addiu   $t4, $t3, -1                # (delay)
        beq     $t4, $zero, reglist
        nop
        sll     $t2, $t2, 4                 # IMAGE (FLG 2 / 3): skip NLOOP qwords
        b       tagloop
        addu    $a0, $a0, $t2               # (delay)

# --- PACKED: NLOOP x NREG qwords ------------------------------------------------------------------
packed:
        beq     $t2, $zero, tagloop
        nop
p_row:
        or      $t3, $t1, $zero             # REGS, 4 bits per register
        or      $t4, $t5, $zero             # registers left in this row
p_reg:
        sltu    $v0, $a0, $v1
        beq     $v0, $zero, done            # never past the chunk
        andi    $v0, $t3, 0xf               # (delay) descriptor
        addiu   $a1, $v0, -0xe
        beq     $a1, $zero, p_ad            # A+D
        addiu   $a1, $v0, -6                # (delay)
        beq     $a1, $zero, p_tex0          # TEX0_1
        nop
        beq     $v0, $zero, p_prim          # PRIM
        andi    $a1, $v0, 6                 # (delay) 4, 5, C, D -> 4
        xori    $a1, $a1, 4
        bne     $a1, $zero, p_next
        nop
p_xyz:
        bal     squeeze_x                   # XYZ2 / XYZF2 / XYZ3 / XYZF3: X is bits 0-15
        or      $a1, $a0, $zero             # (delay)
        b       p_next
        nop
p_tex0:
        bal     tex0
        or      $a1, $a0, $zero             # (delay)
        b       p_next
        nop
p_prim:
        lw      $a1, 0($a0)
        b       p_next
        andi    $t6, $a1, 0x17              # (delay) type and TME
p_ad:
        lbu     $a1, 8($a0)                 # register address
        beq     $a1, $zero, p_prim          # PRIM
        andi    $a2, $a1, 0xf6              # (delay) 0x04, 0x05, 0x0C, 0x0D -> 0x04
        xori    $a2, $a2, 4
        beq     $a2, $zero, p_xyz           # XYZ2 / XYZF2 / XYZ3 / XYZF3
        xori    $a2, $a1, 0x06              # (delay) TEX0_1
        beq     $a2, $zero, p_tex0
        xori    $a2, $a1, 0x18              # (delay) XYOFFSET_1
        beq     $a2, $zero, ad_xyoffset
        xori    $a2, $a1, 0x40              # (delay) SCISSOR_1
        bne     $a2, $zero, ad_frame
        xori    $a2, $a1, 0x4c              # (delay) FRAME_1
        bal     squeeze_sc
        or      $a1, $a0, $zero             # (delay)
        b       p_next
        nop
ad_xyoffset:
        lhu     $t7, 0($a0)                 # OFX as the game wrote it
        andi    $at, $t8, 7
        addiu   $at, $at, -1
        bne     $at, $zero, xo_keep         # not changing this chunk / not the screen
        addiu   $a2, $t7, -0x6c00           # (delay) OFX - 0x6C00
        ori     $at, $zero, @SQ_K@
        mult    $a2, $at
        mflo    $a2
        sra     $a2, $a2, 12
        addiu   $a2, $a2, 0x6c00            # 0x6C00 + (OFX - 0x6C00) * factor
        sh      $a2, 0($a0)
        subu    $a2, $a2, $t7
        b       p_next
        sw      $a2, V_D($t9)               # (delay) D
xo_keep:
        b       p_next
        sw      $zero, V_D($t9)             # (delay) D = 0
ad_frame:
        bne     $a2, $zero, p_next
        lw      $a2, 0($a0)                 # (delay) FBP, FBW, PSM
        andi    $at, $t8, 4
        bne     $at, $zero, fr_screen       # Gfx_KickFrame's chunk: this is the screen
        nop
        lw      $at, V_SCRN($t9)
        xor     $a2, $a2, $at
        sltu    $a2, $zero, $a2             # 1 = not the screen
        sll     $a2, $a2, 1
        andi    $t8, $t8, 0x0d
        b       p_next
        or      $t8, $t8, $a2               # (delay)
fr_screen:
        sw      $a2, V_SCRN($t9)
p_next:
        dsrl    $t3, $t3, 4
        addiu   $t4, $t4, -1
        bne     $t4, $zero, p_reg
        addiu   $a0, $a0, 16                # (delay) next qword
        addiu   $t2, $t2, -1
        bne     $t2, $zero, p_row
        nop
        b       tagloop
        nop

# --- REGLIST: NLOOP x NREG doublewords, padded to a qword ------------------------------------------
reglist:
        mult    $t2, $t5
        mflo    $t4                         # doublewords
        addiu   $a2, $t4, 1
        srl     $a2, $a2, 1
        sll     $a2, $a2, 4
        addu    $a3, $a0, $a2               # end of this tag's data
        sltu    $a2, $v1, $a3
        bne     $a2, $zero, done            # runs past the chunk: stop
        nop
        beq     $t4, $zero, r_end
        nop
r_row:
        or      $t3, $t1, $zero
        or      $t0, $t5, $zero
        sw      $zero, V_NV($t9)            # a new row: no vertices, no UV yet
        sw      $zero, V_LUV($t9)
r_reg:
        andi    $v0, $t3, 0xf
        beq     $v0, $zero, r_prim
        addiu   $a1, $v0, -6                # (delay)
        beq     $a1, $zero, r_tex0
        addiu   $a1, $v0, -3                # (delay)
        beq     $a1, $zero, r_uv
        andi    $a1, $v0, 6                 # (delay)
        xori    $a1, $a1, 4
        bne     $a1, $zero, r_next
        nop
        bal     squeeze_x
        or      $a1, $a0, $zero             # (delay)
        bal     note_vertex
        nop
        b       r_next
        nop
r_uv:
        b       r_next
        sw      $a0, V_LUV($t9)             # (delay)
r_tex0:
        bal     tex0
        or      $a1, $a0, $zero             # (delay)
        b       r_next
        nop
r_prim:
        lw      $a1, 0($a0)
        andi    $t6, $a1, 0x17
r_next:
        addiu   $a0, $a0, 8
        addiu   $t4, $t4, -1
        beq     $t4, $zero, r_last
        dsrl    $t3, $t3, 4                 # (delay)
        addiu   $t0, $t0, -1
        bne     $t0, $zero, r_reg
        nop
        bal     clip_row                    # end of a row
        nop
        b       r_row
        nop
r_last:
        bal     clip_row
        nop
r_end:
        b       tagloop
        or      $a0, $a3, $zero             # (delay) skip the padding

# --- note the vertex at a0 (and the UV before it) for clip_row --------------------------------------
note_vertex:
        lw      $a2, V_NV($t9)
        sltiu   $at, $a2, 4
        beq     $at, $zero, nv_count        # keep 4 at most, count them all
        sll     $at, $a2, 3                 # (delay)
        addu    $at, $at, $t9
        lw      $v0, V_LUV($t9)
        sw      $v0, V_VL($at)
        sw      $a0, V_VL+4($at)
nv_count:
        addiu   $a2, $a2, 1
        sw      $a2, V_NV($t9)
        jr      $ra
        sw      $zero, V_LUV($t9)           # (delay) each vertex needs its own UV

# --- cut the row's textured sprite / quad at the 4:3 picture ------------------------------------
clip_row:
        andi    $at, $t8, 0x0f
        addiu   $at, $at, -1
        bne     $at, $zero, cr_out          # changes allowed, screen, not the frame buffer
        andi    $at, $t6, 0x10
        beq     $at, $zero, cr_out          # textured only
        nop
        sw      $ra, V_SV($t9)
        sd      $t0, V_SV+0x08($t9)
        sd      $t1, V_SV+0x10($t9)
        sd      $t2, V_SV+0x18($t9)
        sd      $t3, V_SV+0x20($t9)
        sd      $t4, V_SV+0x28($t9)
        sd      $t5, V_SV+0x30($t9)
        sd      $a3, V_SV+0x38($t9)
        sd      $v1, V_SV+0x40($t9)
        lw      $a2, V_NV($t9)
        andi    $v0, $t6, 7                 # PRIM type
        addiu   $t0, $t9, -0x1218            # vertex 0
        xori    $at, $v0, 6
        bne     $at, $zero, cr_quad
        xori    $at, $a2, 2                 # (delay)
        bne     $at, $zero, cr_done         # a sprite has 2 vertices
        nop
        bal     clip_pair                   # sprite: vertices 0 and 1
        addiu   $t1, $t0, 8                 # (delay)
        b       cr_done
        nop
cr_quad:
        addiu   $at, $v0, -4                # strip (4) or fan (5) ...
        sltiu   $at, $at, 2
        beq     $at, $zero, cr_done
        xori    $at, $a2, 4                 # (delay) ... with 4 vertices
        bne     $at, $zero, cr_done
        nop
        lw      $a1, 4($t0)
        lhu     $a1, 2($a1)                 # Y of vertex 0
        lw      $a2, 12($t0)
        lhu     $a2, 2($a2)                 # Y of vertex 1
        beq     $a1, $a2, cr_pairs          # 0-1 and 2-3
        ori     $v0, $zero, 8               # (delay)
        lw      $a2, 20($t0)
        lhu     $a2, 2($a2)                 # Y of vertex 2
        beq     $a1, $a2, cr_pairs          # 0-2 and 1-3
        ori     $v0, $zero, 16              # (delay)
        lw      $a2, 28($t0)
        lhu     $a2, 2($a2)                 # Y of vertex 3
        bne     $a1, $a2, cr_done           # not axis-aligned: leave it
        ori     $v0, $zero, 24              # (delay) 0-3 and 1-2
cr_pairs:
        sw      $v0, V_SV+0x48($t9)         # offset of vertex 0's partner
        bal     clip_pair
        addu    $t1, $t0, $v0               # (delay)
        lw      $v0, V_SV+0x48($t9)
        addiu   $t0, $t9, -0x1210            # the other two: 1-2, 1-3 or 2-3
        addiu   $t1, $t9, -0x1208
        xori    $at, $v0, 8
        bne     $at, $zero, cr_p2
        xori    $at, $v0, 16                # (delay)
        addiu   $t0, $t9, -0x1208            # partner was 1: pair 2-3
        b       cr_p3
        addiu   $t1, $t9, -0x1200            # (delay)
cr_p2:
        bne     $at, $zero, cr_p3           # partner was 3: pair 1-2
        nop
        addiu   $t1, $t9, -0x1200            # partner was 2: pair 1-3
cr_p3:
        lw      $a1, 4($t0)
        lhu     $a1, 2($a1)
        lw      $a2, 4($t1)
        lhu     $a2, 2($a2)
        bne     $a1, $a2, cr_done           # this pair must share a row too
        nop
        bal     clip_pair
        nop
cr_done:
        lw      $ra, V_SV($t9)
        ld      $t0, V_SV+0x08($t9)
        ld      $t1, V_SV+0x10($t9)
        ld      $t2, V_SV+0x18($t9)
        ld      $t3, V_SV+0x20($t9)
        ld      $t4, V_SV+0x28($t9)
        ld      $t5, V_SV+0x30($t9)
        ld      $a3, V_SV+0x38($t9)
        ld      $v1, V_SV+0x40($t9)
cr_out:
        jr      $ra
        nop

# --- cut one pair of vertices (entries at t0, t1: UV address, XYZ address) at pixels 80 / 560 ------
clip_pair:
        lw      $a1, 4($t0)
        lw      $a2, 4($t1)
        lhu     $t2, 0($a1)                 # xa
        lhu     $t3, 0($a2)                 # xb
        sltu    $at, $t3, $t2
        beq     $at, $zero, cp_ordered
        nop
        or      $v0, $t0, $zero             # left one first
        or      $t0, $t1, $zero
        or      $t1, $v0, $zero
        or      $v0, $t2, $zero
        or      $t2, $t3, $zero
        or      $t3, $v0, $zero
cp_ordered:
        lw      $at, V_D($t9)
        addu    $v0, $t7, $at               # XYOFFSET as sent
        addiu   $a3, $v0, @PIC_L16@          # L = left edge of the 4:3 picture (pixel 80 for 16:9)
        addiu   $v1, $v0, @PIC_R16@          # R = right edge (pixel 560)
        slt     $at, $t2, $a3
        bne     $at, $zero, cp_cut          # starts left of the picture
        slt     $at, $v1, $t3               # (delay)
        beq     $at, $zero, cp_ret          # ends inside: nothing to do
        nop
cp_cut:
        slt     $at, $a3, $t3
        beq     $at, $zero, cp_hide         # ends left of the picture
        slt     $at, $t2, $v1               # (delay)
        beq     $at, $zero, cp_hide         # starts right of it
        nop
        lw      $v0, 0($t0)                 # UV addresses (0 = no UV: leave it)
        beq     $v0, $zero, cp_ret
        lw      $at, 0($t1)                 # (delay)
        beq     $at, $zero, cp_ret
        nop
        lhu     $t4, 0($v0)
        andi    $t4, $t4, 0x3fff            # ua
        lhu     $t5, 0($at)
        andi    $t5, $t5, 0x3fff
        subu    $t5, $t5, $t4               # du = ub - ua
        subu    $a1, $t3, $t2               # dx = xb - xa (> 0)
        slt     $at, $v1, $t3
        beq     $at, $zero, cp_left         # right end inside
        subu    $v0, $t3, $v1               # (delay) xb - R
        mult    $v0, $t5
        mflo    $v0
        nop
        nop
        div     $zero, $v0, $a1
        mflo    $v0                         # du * (xb - R) / dx
        addu    $a2, $t4, $t5
        subu    $a2, $a2, $v0               # ub' = ub - that
        andi    $a2, $a2, 0x3fff
        lw      $at, 0($t1)
        lhu     $v0, 0($at)
        andi    $v0, $v0, 0xc000
        or      $a2, $a2, $v0
        sh      $a2, 0($at)
        lw      $at, 4($t1)
        sh      $v1, 0($at)                 # xb' = R
cp_left:
        slt     $at, $t2, $a3
        beq     $at, $zero, cp_ret          # left end inside
        subu    $v0, $a3, $t2               # (delay) L - xa
        mult    $v0, $t5
        mflo    $v0
        nop
        nop
        div     $zero, $v0, $a1
        mflo    $v0                         # du * (L - xa) / dx
        addu    $a2, $t4, $v0               # ua' = ua + that
        andi    $a2, $a2, 0x3fff
        lw      $at, 0($t0)
        lhu     $v0, 0($at)
        andi    $v0, $v0, 0xc000
        or      $a2, $a2, $v0
        sh      $a2, 0($at)
        lw      $at, 4($t0)
        b       cp_ret
        sh      $a3, 0($at)                 # (delay) xa' = L
cp_hide:
        lw      $at, 4($t1)                 # entirely outside: zero width
        sh      $t2, 0($at)
cp_ret:
        jr      $ra
        nop

# --- TEX0_1 at a1: bit 3 of t8 = TBW 10 and PSMCT32 / 24 / 16 / 16S (a frame buffer) ---------------
tex0:
        lw      $a2, 0($a1)
        srl     $at, $a2, 14
        andi    $at, $at, 0x3f              # TBW
        xori    $at, $at, 10
        srl     $a2, $a2, 20
        andi    $a2, $a2, 0x30              # PSM 0x00, 0x01, 0x02, 0x0A -> 0
        or      $at, $at, $a2
        sltiu   $at, $at, 1
        sll     $at, $at, 3
        andi    $t8, $t8, 7
        jr      $ra
        or      $t8, $t8, $at               # (delay)

# --- X' = C + D + ((X - C) * 3 >> 2) for the halfword at a1 -----------------------------------------
squeeze_x:
        andi    $at, $t8, 7
        addiu   $at, $at, -1
        bne     $at, $zero, sx_ret          # only when (t8 & 7) == 1
        lhu     $v0, 0($a1)                 # (delay) X
        andi    $at, $t6, 0x10
        bne     $at, $zero, sx_tex          # textured
        subu    $a2, $v0, $t7               # (delay) window X * 16
        blez    $a2, sx_fade                # untextured on / past the left edge: keep
        slti    $a2, $a2, 0x27f0            # (delay)
        beq     $a2, $zero, sx_fade         # on / past the right edge (639): keep
        nop
        b       sx_do
        nop
sx_fade:
        lw      $at, V_SCA($t9)             # a fade: the last scissor cut goes back to full
        lui     $v0, 0x0200
        sltu    $v0, $at, $v0               # a RAM address (the word there before the first
        beq     $v0, $zero, sx_ret          # frame is old code, far above 0x2000000) ...
        andi    $v0, $at, 1                 # (delay) ... and halfword-aligned, else nothing
        bne     $v0, $zero, sx_ret
        nop
        beq     $at, $zero, sx_ret
        ori     $v0, $zero, 639             # (delay)
        sh      $zero, 0($at)
        sh      $v0, 2($at)
        b       sx_ret
        sw      $zero, V_SCA($t9)           # (delay)
sx_tex:
        andi    $at, $t8, 8
        bne     $at, $zero, sx_ret          # texture is the frame buffer: keep
        nop
sx_do:
        addiu   $a2, $t7, 0x1400            # C = OFX + 320 * 16
        subu    $v0, $v0, $a2
        ori     $at, $zero, @SQ_K@          # the squeeze factor * 4096 (3072 = 3/4 for 16:9)
        mult    $v0, $at
        mflo    $v0
        sra     $v0, $v0, 12
        addu    $v0, $v0, $a2
        lw      $at, V_D($t9)
        addu    $v0, $v0, $at
        sh      $v0, 0($a1)
        andi    $a2, $t6, 0x10
        beq     $a2, $zero, sx_ret          # textured 2D only ...
        addu    $a2, $t7, $at               # (delay) XYOFFSET as sent
        subu    $a2, $v0, $a2               # window X * 16
        addiu   $a2, $a2, -@PIC_L16@
        sltiu   $a2, $a2, @PIC_W16P1@          # ... inside the 4:3 picture: done
        bne     $a2, $zero, sx_ret
        nop
        lw      $a2, V_SCL($t9)             # past the 4:3 picture in a 3D layer (the menu
        beq     $a2, $zero, sx_ret          # background circles): cut that layer's
        lw      $at, V_SCLL($t9)            # (delay) full-width scissor to 80-559
        lw      $v0, -0x643c($gp)
        bne     $v0, $at, sx_ret            # only the layer being drawn
        ori     $v0, $zero, @SC_L@          # (delay)
        sh      $v0, 0($a2)
        ori     $v0, $zero, @SC_R@
        sh      $v0, 2($a2)
        sw      $a2, V_SCA($t9)             # a fade can put it back
        b       sx_ret
        sw      $zero, V_SCL($t9)           # (delay)
sx_ret:
        jr      $ra
        nop

# --- SCISSOR_1 at a1: SCAX0 bits 0-10, SCAX1 bits 16-26 (pixels; centre 320) ------------------------
squeeze_sc:
        andi    $at, $t8, 7
        addiu   $at, $at, -1
        bne     $at, $zero, sc_ret          # only when (t8 & 7) == 1
        lhu     $v0, 0($a1)                 # (delay) SCAX0
        lhu     $a2, 2($a1)                 # SCAX1
        andi    $v0, $v0, 0x7ff
        andi    $a2, $a2, 0x7ff
        bne     $v0, $zero, sc_do
        slti    $at, $a2, 639               # (delay)
        beq     $at, $zero, sc_full         # 0..639 or wider: full width
        nop
sc_do:
        addiu   $v0, $v0, -320
        ori     $at, $zero, @SQ_K@
        mult    $v0, $at
        mflo    $v0
        sra     $v0, $v0, 12
        addiu   $v0, $v0, 320
        sh      $v0, 0($a1)
        addiu   $a2, $a2, -319              # SCAX1 is inclusive: squeeze SCAX1 + 1
        mult    $a2, $at
        mflo    $a2
        sra     $a2, $a2, 12
        addiu   $a2, $a2, 319
        sh      $a2, 2($a1)
sc_ret:
        jr      $ra
        nop
sc_full:
        lw      $v0, -0x643c($gp)           # the layer being drawn
        slti    $at, $v0, 17
        beq     $at, $zero, sc_cut          # overlay layer: cut now
        nop
        sw      $a1, V_SCL($t9)             # 3D layer: keep the full width, but remember it
        b       sc_ret                      # (cut later if this layer draws 2D past the
        sw      $v0, V_SCLL($t9)            # (delay) 4:3 picture, see squeeze_x)
sc_cut:
        ori     $v0, $zero, @SC_L@
        sh      $v0, 0($a1)                 # overlay layers: the 4:3 picture (80-559 for 16:9)
        ori     $v0, $zero, @SC_R@
        sh      $v0, 2($a1)
        b       sc_ret
        sw      $a1, V_SCA($t9)             # (delay) remembered for fades

done:
        andi    $at, $t8, 0x0a
        sw      $at, V_FBAD($t9)            # keep FBAD and OFX for the next chunk
        sw      $t7, V_OFX($t9)
        lw      $v1, -0x64ac($gp)           # what the hooked code expects
        j       0x12e87c
        lw      $a0, -0x64b8($gp)           # (delay)
