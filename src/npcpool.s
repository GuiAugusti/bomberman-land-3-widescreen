# Bomberman Land 3 widescreen: the nearest-characters list (a fix for a bug in the game)
#
# Each frame the game keeps a list of the characters it will draw, nearest first, in a pool of
# 40 entries at 0x377A10 (12 bytes: next, character, distance; list head at gp-0x62E4).
# FUN_00166780 inserts a visible character; it calls FUN_001665e0 for a free entry. When the
# pool is full, FUN_001665e0 takes back the entry of the farthest ordinary character (one
# without flag 0x10 at +0x58C) and hands it out at gp-0x62E0.
#
# The game's own code for that (0x1666C8-0x166727) cuts the list after the last ordinary entry
# that has a successor instead of unlinking the entry it takes. When characters with flag 0x10
# come after the last ordinary one, the entry it hands out is still in the list; the caller then
# links it in again, in front of a nearer entry, and the list becomes a loop. The next walk of
# the list never ends: the game hangs on its last frame while the music plays on.
#
# With the 4:3 view the pool almost never fills. The wider 3D view sees more characters, so it
# fills in crowds (the Grand Opening, the camera pan before it) and the hang follows.
#
# This replaces that code, in place and with the same registers: walk the list, remember the
# last ordinary entry (s1) and the entry before it (s2), unlink it (the head moves on if it was
# first), clear it and hand it out. Nothing is cut off any more. If every entry is flagged,
# nothing is handed out (gp-0x62E0 stays 0), as before.
# In: s3 = list head (loaded at 0x166614), s1 = s2 = 0, gp-0x62E0 = 0. Uses a1 and v1 (free
# here). Ends at 0x166728, the function's return path. 24 words, the size of the code it replaces.

        .set noreorder
        .set noat

take:
        beq     $s3, $zero, done            # empty list: nothing to take
        or      $a1, $zero, $zero           # (delay) a1 = the entry before s3
walk:
        lw      $v1, 4($s3)                 # the character
        lw      $v1, 0x58c($v1)
        andi    $v1, $v1, 0x10
        bne     $v1, $zero, next            # flagged: never taken
        nop
        or      $s1, $s3, $zero             # last ordinary entry so far ...
        or      $s2, $a1, $zero             # ... and the entry before it
next:
        or      $a1, $s3, $zero
        lw      $s3, 0($s3)
        bne     $s3, $zero, walk
        nop
        beq     $s1, $zero, done            # every entry is flagged: nothing to take
        nop
        lw      $v1, 0($s1)                 # its successor
        beq     $s2, $zero, first
        nop
        b       taken
        sw      $v1, 0($s2)                 # (delay) unlink it
first:
        sw      $v1, -0x62e4($gp)           # it was the head: the list starts after it
taken:
        sw      $zero, 0($s1)
        sw      $zero, 4($s1)
        sw      $s1, -0x62e0($gp)           # the entry handed out
done:                                       # 0x166728: the game's return path
