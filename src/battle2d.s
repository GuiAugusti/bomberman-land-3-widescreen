# Bomberman Land 3 widescreen: Battle Mode 2D (BATTLES.ELF, test 8; raster blits since test 11; test 12)
#
# Float compares: the EE only has C.F / C.EQ / C.LT / C.LE (function codes 0x30-0x36). Write them
# as c.olt.s / c.ole.s: keystone's c.lt.s / c.le.s are 0x3C / 0x3E, which the EE doesn't decode
# (tests 8-12 used them: the squeeze's whole-width check and test 12's cut acted on a stale
# condition). tools/asm.py now refuses them.
#
# Battle Mode is RenderWare 3.6. Its 2D (HUD, menus, text: the maglib sprite and layout code,
# and two debug text printers) is drawn with RenderWare's Im2D: RwIm2DVertex arrays, 0x40 bytes
# per vertex, screen pixels with x at +0, sent through the device's function pointers. Those are
# set at 0x26BC20: fpIm2DRenderLine = 0x26BC78, fpIm2DRenderPrimitive = 0x26BD30 (also a triangle
# and an indexed entry, which nothing in the game uses). VU1 code turns the floats into GS
# coordinates, so the squeeze is done on the vertices, before the call:
#     x' = 320 + (x - 320) * factor
# and the original x values are put back after the call, so a caller's vertex array is left as it
# was (all callers rewrite their vertices every time anyway).
#
# The first two words of each entry become "j <wrapper>; nop". The wrapper calls a copy of those
# two words, which goes on into the game's function, so the game's own code does the drawing.
#
# Left alone:
#   - anything drawn into something other than the 640-wide screen (render to texture): the
#     current camera's frame buffer, or, when no camera is current (test 12: some menu layers are
#     drawn after the camera's update), the device's current raster (gp-0x4150, set by
#     SetRasterContext 0x266858); with neither, it's the screen
#   - a primitive that spans the whole width (a vertex at x <= 1 and one at x >= 639) with the
#     same u and v at every vertex: fades and flat fills keep covering the whole screen. A
#     textured one (a full-screen picture, the menus' checkerboard) is squeezed like the rest
#     since test 12
# Since test 12 a squeezed 4-vertex fan that is an axis-aligned sprite (maglib's order: x0 = x3,
# x1 = x2, u0 = u3, u1 = u2) is also cut at the 4:3 picture (x 320 -/+ 320 * factor) with its u
# adjusted, so backgrounds drawn wider than the screen don't spill into the sides (as the main
# game's test 3 cut). Its u values are put back after the call (UBUF).
#
# Uses at, v0, t0, t1, f0-f4 (free in a call) and s0-s2 (saved). Lives at 0x2A5150 (unused Sony
# file I/O functions: sceRemove, sceMkdir...). Saved x values: @XBUF@ (@XMAX@ floats).
#
# Raster blits (test 11): some menu pieces (Game Mode Select / Character Select titles, Back and
# Next, name plates) aren't Im2D but whole pictures copied onto the screen with RenderWare's
# RwRasterRender / RwRasterRenderScaled / RwRasterRenderFast (the device's 0x261B30, 0x2636E8,
# 0x264D48, entries of the table at 0x4BDDB4). All three draw one sprite per strip of up to 64 rows
# with FUN_00260CE0(x0, y0, x1, y1, u0, v0, u1, v1, alpha), x / y in GS pixels (the target raster's
# offset, 1728 for the screen, added; XYOFFSET is set to that offset). FUN_00260CE0 keeps x0 in s4,
# x1 in s8 and builds each XYZ2 as 'sll a0, y, 0x14' then 'sll v0, x, 4'; the first of those two
# becomes 'jal blit_a' / 'jal blit_b' (0x260DB4 / 0x260E0C), so the 'sll v0, x, 4' runs in the delay
# slot, and blit_x squeezes v0 around the screen centre in 1/16 pixels (the UV stay, so the picture
# keeps its shape). Only while drawing into a 640-wide raster; since test 12 a blit spanning the
# whole width is squeezed too (it is always a picture). Uses t0-t7 only (a1, a2 and v1 are live there).

        .set noreorder
        .set noat

# the hooks jump here: 0x26BD30 -> +0, 0x26BC78 -> +8; FUN_00260CE0 calls +0x10 and +0x18
        b       im2d_prim
        nop
        b       im2d_line
        nop
        b       blit_a
        nop
        b       blit_b
        nop

# --- fpIm2DRenderPrimitive: a0 = type, a1 = vertices, a2 = count ----------------------------------
im2d_prim:
        addiu   $sp, $sp, -0x40
        sd      $ra, 0x00($sp)
        sd      $s0, 0x08($sp)
        sd      $s1, 0x10($sp)
        sd      $s2, 0x18($sp)
        sd      $a0, 0x20($sp)
        sd      $a1, 0x28($sp)
        sd      $a2, 0x30($sp)
        or      $s0, $a1, $zero
        or      $s1, $a2, $zero
        bal     wanted                      # v0 = 1: squeeze this one
        or      $s2, $zero, $zero           # (delay)
        beq     $v0, $zero, ip_call
        or      $a0, $s0, $zero             # (delay)
        or      $a1, $s1, $zero
        bal     squeeze
        ori     $s2, $zero, 1               # (delay) put the x values back afterwards
        or      $a0, $s0, $zero
        or      $a1, $s1, $zero
        bal     clip4                       # a sprite past the 4:3 picture: cut it there
        ld      $a2, 0x20($sp)              # (delay) the primitive type
ip_call:
        ld      $a0, 0x20($sp)
        ld      $a1, 0x28($sp)
        bal     prim_orig                   # the game's function
        ld      $a2, 0x30($sp)              # (delay)
        beq     $s2, $zero, ip_ret
        or      $a0, $s0, $zero             # (delay)
        bal     restore
        or      $a1, $s1, $zero             # (delay)
        bal     restore_u
        or      $a0, $s0, $zero             # (delay)
ip_ret:
        ld      $ra, 0x00($sp)
        ld      $s0, 0x08($sp)
        ld      $s1, 0x10($sp)
        ld      $s2, 0x18($sp)
        ori     $v0, $zero, 1               # what the game's function returns
        jr      $ra
        addiu   $sp, $sp, 0x40              # (delay)

prim_orig:
        lbu     $v0, -0x4788($gp)           # the two words replaced at 0x26BD30
        j       0x26bd38
        addiu   $sp, $sp, -0x10             # (delay)

# --- fpIm2DRenderLine: a0 = vertices, a1 = count, a2 / a3 = the two vertex numbers --------------
im2d_line:
        addiu   $sp, $sp, -0x40
        sd      $ra, 0x00($sp)
        sd      $s0, 0x08($sp)
        sd      $s1, 0x10($sp)
        sd      $s2, 0x18($sp)
        sd      $a0, 0x20($sp)
        sd      $a1, 0x28($sp)
        sd      $a2, 0x30($sp)
        sd      $a3, 0x38($sp)
        sll     $s0, $a2, 6
        addu    $s0, $s0, $a0               # first vertex
        sll     $s1, $a3, 6
        addu    $s1, $s1, $a0               # second vertex
        bal     screen_ok
        or      $s2, $zero, $zero           # (delay)
        beq     $v0, $zero, il_call
        or      $a0, $s0, $zero             # (delay)
        bal     squeeze_one
        ori     $s2, $zero, 1               # (delay)
        beq     $s0, $s1, il_call           # the same vertex twice: once is enough
        nop
        bal     squeeze_one
        or      $a0, $s1, $zero             # (delay)
il_call:
        ld      $a0, 0x20($sp)
        ld      $a1, 0x28($sp)
        ld      $a2, 0x30($sp)
        bal     line_orig
        ld      $a3, 0x38($sp)              # (delay)
        beq     $s2, $zero, il_ret
        nop
        bal     unsqueeze_one
        or      $a0, $s0, $zero             # (delay)
        beq     $s0, $s1, il_ret
        nop
        bal     unsqueeze_one
        or      $a0, $s1, $zero             # (delay)
il_ret:
        ld      $ra, 0x00($sp)
        ld      $s0, 0x08($sp)
        ld      $s1, 0x10($sp)
        ld      $s2, 0x18($sp)
        ori     $v0, $zero, 1
        jr      $ra
        addiu   $sp, $sp, 0x40              # (delay)

line_orig:
        lbu     $v0, -0x4788($gp)           # the two words replaced at 0x26BC78
        j       0x26bc80
        addiu   $sp, $sp, -0x10             # (delay)

# --- v0 = 1 when 2D goes into the 640-wide screen (uses at, v0) -----------------------------------
screen_ok:
        lui     $at, 0x56
        lw      $v0, 0x56d8($at)            # RwGlobals: current camera
        beq     $v0, $zero, so_ctx          # none: some menu layers are drawn after its update
        nop
        b       so_width
        lw      $v0, 0x60($v0)              # (delay) its frame buffer raster
so_ctx:
        lw      $v0, -0x4150($gp)           # the device's current raster
        beq     $v0, $zero, so_yes          # none either: the screen
        nop
so_width:
        beq     $v0, $zero, so_no
        nop
        lw      $v0, 0x0c($v0)              # raster width
        xori    $v0, $v0, 640
        jr      $ra
        sltiu   $v0, $v0, 1                 # (delay)
so_yes:
        jr      $ra
        ori     $v0, $zero, 1               # (delay)
so_no:
        jr      $ra
        or      $v0, $zero, $zero           # (delay)

# --- v0 = 1: squeeze the a2 vertices at a1 (camera check + not edge to edge) --------------------
wanted:
        or      $t2, $ra, $zero
        bal     screen_ok
        nop
        or      $ra, $t2, $zero
        beq     $v0, $zero, wa_no           # not drawing into the screen
        nop
        blez    $a2, wa_no
        lui     $at, 0x3f80                 # (delay) 1.0
        mtc1    $at, $f2
        lui     $at, 0x441f
        ori     $at, $at, 0xc000            # 639.0
        mtc1    $at, $f3
        lwc1    $f0, 0($a1)                 # smallest x
        mov.s   $f1, $f0                    # largest x
        or      $t0, $a1, $zero
        or      $t1, $a2, $zero
wa_loop:
        lwc1    $f4, 0($t0)
        c.olt.s  $f4, $f0
        nop
        bc1f    wa_1
        nop
        mov.s   $f0, $f4
wa_1:
        c.olt.s  $f1, $f4
        nop
        bc1f    wa_2
        nop
        mov.s   $f1, $f4
wa_2:
        addiu   $t1, $t1, -1
        bgtz    $t1, wa_loop
        addiu   $t0, $t0, 0x40              # (delay)
        c.ole.s  $f0, $f2                    # reaches the left edge?
        nop
        bc1f    wa_yes
        nop
        c.ole.s  $f3, $f1                    # ... and the right edge: the whole width
        nop
        bc1f    wa_yes
        nop
        lw      $t3, 0x10($a1)              # whole width: leave it only if every vertex has
        lw      $t4, 0x14($a1)              # vertex 0's u and v (a fade or a flat fill)
        or      $t0, $a1, $zero
        or      $t1, $a2, $zero
wa_uv:
        lw      $t5, 0x10($t0)
        bne     $t5, $t3, wa_yes            # textured (a full-screen picture): squeeze it
        lw      $t5, 0x14($t0)              # (delay)
        bne     $t5, $t4, wa_yes
        addiu   $t1, $t1, -1                # (delay)
        bgtz    $t1, wa_uv
        addiu   $t0, $t0, 0x40              # (delay)
wa_no:
        jr      $ra
        or      $v0, $zero, $zero           # (delay)
wa_yes:
        jr      $ra
        ori     $v0, $zero, 1               # (delay)

# --- squeeze a1 vertices at a0, keeping their x in XBUF (the first XMAX of them) ----------------
squeeze:
        lui     $at, @SQ_FHI@
        mtc1    $at, $f2                    # factor
        lui     $at, 0x43a0
        mtc1    $at, $f3                    # 320.0
        lui     $t0, @XBUF_HI@
        addiu   $t0, $t0, @XBUF_LO@
        or      $t1, $zero, $zero           # vertex number
sq_loop:
        slt     $at, $t1, $a1
        beq     $at, $zero, sq_done
        lwc1    $f0, 0($a0)                 # (delay)
        slti    $at, $t1, @XMAX@
        beq     $at, $zero, sq_nosave
        sub.s   $f1, $f0, $f3               # (delay) x - 320
        swc1    $f0, 0($t0)
        addiu   $t0, $t0, 4
sq_nosave:
        mul.s   $f1, $f1, $f2
        add.s   $f1, $f1, $f3
        swc1    $f1, 0($a0)
        addiu   $t1, $t1, 1
        b       sq_loop
        addiu   $a0, $a0, 0x40              # (delay)
sq_done:
        jr      $ra
        nop

# --- put back the x of a1 vertices at a0 (saved ones exactly, any further ones by the inverse) ---
restore:
        lui     $at, @SQ_FHI@
        mtc1    $at, $f2
        lui     $at, 0x43a0
        mtc1    $at, $f3
        lui     $t0, @XBUF_HI@
        addiu   $t0, $t0, @XBUF_LO@
        or      $t1, $zero, $zero
re_loop:
        slt     $at, $t1, $a1
        beq     $at, $zero, re_done
        slti    $at, $t1, @XMAX@            # (delay)
        beq     $at, $zero, re_calc
        nop
        lwc1    $f0, 0($t0)
        b       re_store
        addiu   $t0, $t0, 4                 # (delay)
re_calc:
        lwc1    $f0, 0($a0)
        sub.s   $f0, $f0, $f3
        div.s   $f0, $f0, $f2
        add.s   $f0, $f0, $f3
re_store:
        swc1    $f0, 0($a0)
        addiu   $t1, $t1, 1
        b       re_loop
        addiu   $a0, $a0, 0x40              # (delay)
re_done:
        jr      $ra
        nop

# --- one vertex at a0 (lines): its x is kept at XBUF + 0x100 / + 0x104 by vertex address --------
squeeze_one:
        lui     $at, @SQ_FHI@
        mtc1    $at, $f2
        lui     $at, 0x43a0
        mtc1    $at, $f3
        lwc1    $f0, 0($a0)
        lui     $t0, @XBUF_HI@
        addiu   $t0, $t0, @XBUF_LO@
        beq     $a0, $s0, so_first
        nop
        addiu   $t0, $t0, 4
so_first:
        swc1    $f0, 0x100($t0)
        sub.s   $f0, $f0, $f3
        mul.s   $f0, $f0, $f2
        add.s   $f0, $f0, $f3
        jr      $ra
        swc1    $f0, 0($a0)                 # (delay)

unsqueeze_one:
        lui     $t0, @XBUF_HI@
        addiu   $t0, $t0, @XBUF_LO@
        beq     $a0, $s0, uo_first
        nop
        addiu   $t0, $t0, 4
uo_first:
        lwc1    $f0, 0x100($t0)
        jr      $ra
        swc1    $f0, 0($a0)                 # (delay)

# --- raster blits: FUN_00260CE0's XYZ2 x (v0 = x << 4 from the delay slot; s4 = x0, s8 = x1) --------
blit_a:                                     # from 0x260DB4 (was: sll a0, s3, 0x14)
        b       blit_x
        sll     $a0, $s3, 0x14              # (delay) what the game did there
blit_b:                                     # from 0x260E0C (was: sll a0, s7, 0x14)
        sll     $a0, $s7, 0x14
blit_x:
        lw      $t0, -0x4150($gp)           # the raster being drawn into
        beq     $t0, $zero, bx_ret
        nop
        lw      $t1, 0x0c($t0)              # its width
        xori    $t1, $t1, 640
        bne     $t1, $zero, bx_ret          # not the screen (render to texture)
        lh      $t1, 0x1c($t0)              # (delay) its x offset (1728 for the screen)
        addiu   $t1, $t1, 320               # the centre, GS pixels (a blit is always a picture:
                                            # full-screen ones are squeezed too since test 12)
        sll     $t1, $t1, 4                 # ... in 1/16 pixels
        subu    $t2, $v0, $t1
        ori     $t3, $zero, @SQ_K@          # the squeeze factor * 4096
        mult    $t2, $t3
        mflo    $t2
        sra     $t2, $t2, 12
        addu    $v0, $t2, $t1
        andi    $v0, $v0, 0xffff
bx_ret:
        jr      $ra
        nop

# --- cut a squeezed sprite at the 4:3 picture: a0 = vertices, a1 = count, a2 = primitive type -------
# Only a trifan of 4 vertices in maglib's order (TL TR BR BL: x0 = x3, x1 = x2, u0 = u3, u1 = u2),
# drawn left to right or mirrored. Saves u0 / u1 in UBUF for restore_u. Uses at, t0-t7, f0-f9.
clip4:
        xori    $at, $a2, 5
        bne     $at, $zero, c4_ret          # trifans only ...
        xori    $at, $a1, 4                 # (delay)
        bne     $at, $zero, c4_ret          # ... with 4 vertices
        nop
        lw      $t0, 0x00($a0)              # x0 == x3
        lw      $t1, 0xc0($a0)
        bne     $t0, $t1, c4_ret
        lw      $t0, 0x40($a0)              # (delay) x1 == x2
        lw      $t1, 0x80($a0)
        bne     $t0, $t1, c4_ret
        lw      $t0, 0x10($a0)              # (delay) u0 == u3
        lw      $t1, 0xd0($a0)
        bne     $t0, $t1, c4_ret
        lw      $t0, 0x50($a0)              # (delay) u1 == u2
        lw      $t1, 0x90($a0)
        bne     $t0, $t1, c4_ret
        lui     $t2, @UBUF_HI@              # (delay)
        addiu   $t2, $t2, @UBUF_LO@
        lw      $t0, 0x10($a0)
        sw      $t0, 0($t2)                 # u0
        sw      $t1, 4($t2)                 # u1
        ori     $t0, $zero, 1
        sw      $t0, 8($t2)                 # restore_u puts them back
        lui     $at, @SQ_FHI@
        mtc1    $at, $f4
        lui     $at, 0x43a0
        mtc1    $at, $f5                    # 320.0
        mul.s   $f6, $f5, $f4               # 320 * factor
        sub.s   $f4, $f5, $f6               # L: where pixel 0 went
        add.s   $f5, $f5, $f6               # R: where pixel 640 went
        lwc1    $f0, 0x00($a0)              # left x (vertices 0 and 3)
        lwc1    $f1, 0x40($a0)              # right x (vertices 1 and 2)
        lwc1    $f2, 0x10($a0)              # their u
        lwc1    $f3, 0x50($a0)
        addiu   $t3, $a0, 0x00              # left side vertices
        addiu   $t4, $a0, 0xc0
        addiu   $t5, $a0, 0x40              # right side vertices
        addiu   $t6, $a0, 0x80
        c.olt.s  $f1, $f0
        nop
        bc1f    c4_ordered
        nop
        mov.s   $f9, $f0                    # mirrored: swap the sides
        mov.s   $f0, $f1
        mov.s   $f1, $f9
        mov.s   $f9, $f2
        mov.s   $f2, $f3
        mov.s   $f3, $f9
        or      $t7, $t3, $zero
        or      $t3, $t5, $zero
        or      $t5, $t7, $zero
        or      $t7, $t4, $zero
        or      $t4, $t6, $zero
        or      $t6, $t7, $zero
c4_ordered:
        c.ole.s  $f1, $f4                    # entirely left of the picture
        nop
        bc1t    c4_hide
        nop
        c.ole.s  $f5, $f0                    # entirely right of it
        nop
        bc1t    c4_hide
        nop
        sub.s   $f6, $f1, $f0               # width (> 0)
        sub.s   $f7, $f3, $f2               # du
        c.olt.s  $f0, $f4
        nop
        bc1f    c4_right                    # left end inside
        nop
        sub.s   $f8, $f4, $f0
        mul.s   $f8, $f8, $f7
        div.s   $f8, $f8, $f6
        add.s   $f8, $f2, $f8               # u at L
        swc1    $f4, 0x00($t3)
        swc1    $f4, 0x00($t4)
        swc1    $f8, 0x10($t3)
        swc1    $f8, 0x10($t4)
c4_right:
        c.olt.s  $f5, $f1
        nop
        bc1f    c4_ret                      # right end inside
        nop
        sub.s   $f8, $f1, $f5
        mul.s   $f8, $f8, $f7
        div.s   $f8, $f8, $f6
        sub.s   $f8, $f3, $f8               # u at R
        swc1    $f5, 0x00($t5)
        swc1    $f5, 0x00($t6)
        swc1    $f8, 0x10($t5)
        swc1    $f8, 0x10($t6)
c4_ret:
        jr      $ra
        nop
c4_hide:
        swc1    $f0, 0x00($t5)              # entirely outside: zero width
        jr      $ra
        swc1    $f0, 0x00($t6)              # (delay)

# --- put back the u values clip4 saved: a0 = vertices -------------------------------------------
restore_u:
        lui     $t2, @UBUF_HI@
        addiu   $t2, $t2, @UBUF_LO@
        lw      $t0, 8($t2)
        beq     $t0, $zero, ru_ret
        sw      $zero, 8($t2)               # (delay)
        lw      $t0, 0($t2)
        sw      $t0, 0x10($a0)
        sw      $t0, 0xd0($a0)
        lw      $t0, 4($t2)
        sw      $t0, 0x50($a0)
        sw      $t0, 0x90($a0)
ru_ret:
        jr      $ra
        nop
