# Bomberman Land 3 widescreen: screen captures (test 8)
#
# FUN_00188e10 (the BOMPAD background) and FUN_001755f0 (the half-size thumbnail) copy the screen
# into another buffer with one sprite. Neither sets SCISSOR_1 before that sprite: they count on the
# scissor left by the chunk before being the full screen. With the 2D squeeze, an overlay layer's
# full-width scissor is cut to the 4:3 picture and stays in the GS, so the copy only got the
# middle and the sides of the captured picture were old video memory.
#
# Both functions call FUN_00137e20 (FRAME_1) for the capture buffer; that call now comes here. It
# writes FRAME_1 as before, then SCISSOR_1 = 0..639 x 0..447, the value the game expects. The
# walker leaves it alone: FRAME_1 is not the screen any more when it reads it.
#
# a0 = FRAME_1 value (the caller's argument, passed on). Uses v0, v1 and at (free to change in a
# call, and FUN_00137e20 itself changes a1-a3 and v1). Lives at 0x10ED58, after the minimap code.

        .set noreorder
        .set noat

capture_frame:
        addiu   $sp, $sp, -16
        sd      $ra, 0($sp)
        jal     0x137e20                    # FRAME_1 = a0 (A+D, as the game does it)
        nop
        lw      $v0, -0x64ac($gp)           # where the chunk goes on
        lui     $v1, 0x1000
        dsll32  $v1, $v1, 0
        ori     $v1, $v1, 0x8001            # GIF tag: NLOOP 1, EOP, PACKED, NREG 1
        sd      $v1, 0($v0)
        ori     $v1, $zero, 0xe             # REGS: A+D
        sd      $v1, 8($v0)
        lui     $v1, 0x01bf                 # SCAY1 447
        dsll32  $v1, $v1, 0
        lui     $at, 0x027f                 # SCAX1 639 (SCAX0 = SCAY0 = 0)
        or      $v1, $v1, $at
        sd      $v1, 16($v0)
        ori     $v1, $zero, 0x40            # SCISSOR_1
        sd      $v1, 24($v0)
        addiu   $v0, $v0, 32
        sw      $v0, -0x64ac($gp)
        ld      $ra, 0($sp)
        jr      $ra
        addiu   $sp, $sp, 16                # (delay)
