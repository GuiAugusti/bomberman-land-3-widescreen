# Bomberman Land 3 widescreen: HUD anchoring (test 10) - NOT USED
#
# Tried in test 10 and dropped: it pulled menus apart too (docs/WIDESCREEN_RESEARCH.md, 3.2b).
# tools/build_pnach.py doesn't build this file, and the walker no longer has the hud_note /
# hud_kick calls or the H_ON / H_SCO notes it needs. Kept for reference only.
#
# The 2D squeeze keeps every 2D shape right, but it also pulls the HUD in towards the centre: on a
# 16:9 screen everything 2D sits inside the 4:3 picture (pixels 80-559). This code moves whole HUD
# elements back out to the screen edges, so the HUD sits where it would on a wide screen.
#
# One element = one queued draw of an overlay layer (17-22). FUN_00140060 calls each queued draw
# with 'jalr v0' (0x140098); that becomes 'jal hud_cb'. For an overlay layer, hud_cb clears the
# notes and lets the walker (src/walker2d.s) note every 2D X it squeezes while the draw runs
# (hud_note: the window X before the squeeze, and the address). When the draw returns:
#   - all of it left of the centre (largest X <= 320): every noted X moves left by 320 * (1 - k)
#   - all of it right of the centre (smallest X >= 320): every noted X moves right by the same
#   - across the centre (windows, dialogs, centred text) or nothing noted: stays as it is
# A left element's window X then ends up at X * k, a right one's at 640 - (640 - X) * k: the
# element keeps its shape and its distance from the edge shrinks like everything else.
# Left alone (the walker clears H_ON, so nothing moves): a draw that writes SCISSOR_1 or
# XYOFFSET_1 (the Kart minimap: its road is VU1 3D that only follows its own matrix), draws into
# something other than the screen (captures), draws with the frame buffer as texture, uses a
# non-full-screen offset, or notes more than H_CAP coordinates.
# The overlay layers' full-width scissor is cut to the 4:3 picture by the walker (test 4); when an
# element of that layer moves, that layer's scissor (the walker notes it per layer in H_SCO) goes
# back to the full width, so the moved element isn't cut off. The walker's own per-sprite cut
# (test 3) still keeps other wide backgrounds inside the picture.
# Hold R1 and press SELECT to turn the anchoring off / on (hud_kick, called from the walker at the
# start of each frame). Turning the 2D squeeze off (L1 + SELECT) turns this off too.
#
# Lives at 0x10EE80, after the walker's variables, in the same unused memory card library run;
# its variables from 0x10F400 (t9 = 0x110000, offsets from build_pnach.py).

        .set noreorder
        .set noat

# --- the queued draw hook (from 0x140098, ra = 0x1400A0; a0, a1 = the draw's arguments) -----------
hud_cb:
        lw      $at, -0x643c($gp)           # the layer being drawn
        addiu   $at, $at, -17
        sltiu   $at, $at, 6
        beq     $at, $zero, hc_plain        # not an overlay layer (17-22)
        lui     $t9, 0x11                   # (delay)
        lw      $at, -0x122c($t9)           # walker V_OFF: 2D squeeze switched off
        xori    $at, $at, 0x0ff0
        beq     $at, $zero, hc_plain
        lw      $at, @H_OFF@($t9)           # (delay) anchoring switched off
        xori    $at, $at, 0x0ff0
        beq     $at, $zero, hc_plain
        nop
        addiu   $sp, $sp, -16
        sd      $ra, 0($sp)
        sw      $zero, @H_IDX@($t9)         # nothing noted yet
        lui     $at, 1
        sw      $at, @H_MIN@($t9)           # smallest X so far: 65536
        lui     $at, 0xffff
        sw      $at, @H_MAX@($t9)           # largest: -65536
        ori     $at, $zero, 1
        jalr    $v0                         # the queued draw
        sw      $at, @H_ON@($t9)            # (delay) the walker notes its X
        lui     $t9, 0x11
        lw      $at, @H_ON@($t9)
        sw      $zero, @H_ON@($t9)
        beq     $at, $zero, hc_ret          # the walker said: leave this one alone
        lw      $t0, @H_IDX@($t9)           # (delay)
        beq     $t0, $zero, hc_ret          # no 2D
        ori     $t1, $zero, @HUD_S16@       # (delay) the move, 1/16 pixels (right)
        lw      $at, @H_MIN@($t9)
        slti    $at, $at, 0x1400
        beq     $at, $zero, hc_move         # starts at or right of the centre: right side
        lw      $at, @H_MAX@($t9)           # (delay)
        slti    $at, $at, 0x1401
        beq     $at, $zero, hc_ret          # across the centre: stays
        nop
        subu    $t1, $zero, $t1             # left side
hc_move:
        lw      $t2, -0x643c($gp)           # this layer's scissor back to the full width
        addiu   $t2, $t2, -17
        sll     $t2, $t2, 2
        addu    $t2, $t2, $t9
        lw      $t3, @H_SCO@($t2)
        beq     $t3, $zero, hc_list         # none noted (or already done)
        lui     $at, 0x0200                 # (delay)
        sltu    $at, $t3, $at
        beq     $at, $zero, hc_list         # not a RAM address
        andi    $at, $t3, 1                 # (delay)
        bne     $at, $zero, hc_list         # not halfword-aligned
        ori     $at, $zero, 639             # (delay)
        sh      $zero, 0($t3)
        sh      $at, 2($t3)
        sw      $zero, @H_SCO@($t2)
hc_list:
        addiu   $t2, $t9, @H_LIST@          # every noted X
hc_loop:
        lw      $t3, 0($t2)
        lhu     $at, 0($t3)
        addu    $at, $at, $t1
        sh      $at, 0($t3)
        addiu   $t0, $t0, -1
        bne     $t0, $zero, hc_loop
        addiu   $t2, $t2, 4                 # (delay)
hc_ret:
        ld      $ra, 0($sp)
        jr      $ra
        addiu   $sp, $sp, 16
hc_plain:
        jr      $v0                         # the queued draw as before (returns to 0x1400A0)
        nop

# --- note the X at a1 (called by the walker's squeeze_x while H_ON is set, before the squeeze) -----
# Uses at, v0, a2 only; t6 (PRIM), t7 (XYOFFSET as written), t8 (walker flags), t9 as the walker has them.
hud_note:
        andi    $at, $t8, 7
        xori    $at, $at, 1
        bne     $at, $zero, hn_bad          # this chunk isn't squeezed (not the screen, ...)
        andi    $at, $t8, 8                 # (delay) the texture is the frame buffer ...
        andi    $v0, $t6, 0x10
        and     $at, $at, $v0
        bne     $at, $zero, hn_bad          # ... and this is textured
        xori    $at, $t7, 0x6c00            # (delay)
        lw      $v0, -0x1240($t9)           # walker V_D
        or      $at, $at, $v0
        bne     $at, $zero, hn_bad          # not the full-screen offset
        lhu     $v0, 0($a1)                 # (delay) X
        subu    $a2, $v0, $t7               # window X * 16
        lw      $at, @H_MIN@($t9)
        slt     $at, $a2, $at
        beq     $at, $zero, hn_1
        lw      $at, @H_MAX@($t9)           # (delay)
        sw      $a2, @H_MIN@($t9)
hn_1:
        slt     $at, $at, $a2
        beq     $at, $zero, hn_2
        lw      $v0, @H_IDX@($t9)           # (delay)
        sw      $a2, @H_MAX@($t9)
hn_2:
        sltiu   $at, $v0, @H_CAP@
        beq     $at, $zero, hn_bad          # list full
        sll     $a2, $v0, 2                 # (delay)
        addiu   $v0, $v0, 1
        sw      $v0, @H_IDX@($t9)
        addu    $a2, $a2, $t9
        jr      $ra
        sw      $a1, @H_LIST@($a2)          # (delay)
hn_bad:
        jr      $ra
        sw      $zero, @H_ON@($t9)          # (delay)

# --- start of a frame (called from the walker's Gfx_KickFrame chunk; uses at, v0) -----------------
hud_kick:
        sw      $zero, @H_SCO@($t9)         # no overlay scissor noted yet
        sw      $zero, @H_SCO4@($t9)
        sw      $zero, @H_SCO8@($t9)
        sw      $zero, @H_SCOC@($t9)
        sw      $zero, @H_SCO10@($t9)
        sw      $zero, @H_SCO14@($t9)
        sw      $zero, @H_ON@($t9)
        lhu     $v0, -0x64e8($gp)           # pad 1 buttons held
        andi    $v0, $v0, 0x0108            # R1 + SELECT
        xori    $v0, $v0, 0x0108
        sltiu   $v0, $v0, 1                 # 1 = both held
        lw      $at, @H_PREV@($t9)
        sw      $v0, @H_PREV@($t9)
        sltu    $at, $at, $v0               # just pressed?
        beq     $at, $zero, hk_ret
        lw      $at, @H_OFF@($t9)           # (delay)
        xori    $at, $at, 0x0ff0            # 0 if it was off
        ori     $v0, $zero, 0x0ff0
        movz    $v0, $zero, $at             # was off -> on (0), was on -> off (0x0FF0)
        sw      $v0, @H_OFF@($t9)
hk_ret:
        jr      $ra
        nop
