# Bomberman Land 3 widescreen: the Kart minimap (test 6)
#
# FUN_00136C10 (only Kart calls it) draws the course map in a window: it sets SCISSOR_1 for the
# window (relative to the screen centre; the walker squeezes it like any 2D), then builds an
# orthographic clip matrix and a screen matrix for that window on the stack and uploads them
# for VU1: jal FUN_00141AA0 (clip, at 0x136E38) and jal FUN_001419F0 (screen, sp+0xB0). The road
# and the kart markers are VU1 3D, so they only follow the squeeze through that screen matrix.
#
# This code replaces the jal at 0x136E38 (its delay slot has already stored the Y translation).
# It squeezes the screen matrix's X like the 2D: scale (sp+0xB0, w/2) times the factor,
# translation (sp+0xE0, 2048 + x offset + w/2) to 2048 + factor * (that - 2048), then goes on to FUN_00141AA0
# with a0, a1 and ra untouched. Skipped when the squeeze is switched off or the walker saw
# FRAME_1 pointing away from the screen (then it didn't squeeze the window either).
# Uses at, v0, f0-f2 (free to change in a call). Lives at 0x10ED00, after the walker.

        .set noreorder
        .set noat

minimap_window:
        lui     $at, 0x11                   # the walker's variables (0x10EDC0..)
        lw      $v0, -0x122c($at)           # V_OFF
        xori    $v0, $v0, 0x0ff0
        beq     $v0, $zero, mw_go           # squeeze switched off
        lw      $v0, -0x1238($at)           # (delay) V_FBAD
        andi    $v0, $v0, 2
        bne     $v0, $zero, mw_go           # not drawing into the screen
        lui     $v0, @SQ_FHI@                 # (delay) the squeeze factor (0.75 for 16:9)
        mtc1    $v0, $f1
        lwc1    $f0, 0xb0($sp)              # X scale
        mul.s   $f0, $f0, $f1
        swc1    $f0, 0xb0($sp)
        lui     $v0, 0x4500                 # 2048.0
        mtc1    $v0, $f2
        lwc1    $f0, 0xe0($sp)              # X translation
        sub.s   $f0, $f0, $f2
        mul.s   $f0, $f0, $f1
        add.s   $f0, $f0, $f2
        swc1    $f0, 0xe0($sp)
mw_go:
        j       0x141aa0                    # FUN_00141AA0 as before (returns to 0x136E40)
        nop
