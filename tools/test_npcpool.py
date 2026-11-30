#!/usr/bin/env python3
"""Run the game's nearest-characters list (FUN_00166780 / FUN_001665e0) in an emulator, with and
without src/npcpool.s, on random crowds.

    python tools/test_npcpool.py <SLPM_626.43> [frames]

Each frame clears the pool the way FUN_00166920 does (40 entries at 0x377A10, head = the first
entry), then inserts a random crowd: random distances, some characters with flag 0x10 (always
listed), more characters than the list keeps. After every insert the list is walked: it must end
(no loop) and hold each character once. The game's code is expected to loop on some frames (the
hang at the Grand Opening); with the fix none may. Needs: pip install unicorn keystone-engine capstone

The EE's 128-bit sq / lq (used to save s0-s4) aren't MIPS IV: they run as sd / ld here, which
keeps the low 64 bits, all these functions use.
"""
import os, random, struct, sys
import unicorn as U
from unicorn import mips_const as M

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_pnach import npc_take_fixed, NPC_TAKE_ORIGINAL, NPC_TAKE
from mips import load_elf_seg

GP = 0x33FEF0
INSERT = 0x166780                  # FUN_00166780(character)
POOL, POOL_N = 0x377A10, 40
HEAD, OUT, CLEARED = GP - 0x62E4, GP - 0x62E0, GP - 0x62E8
LIMIT = GP - 0x705C                # u16: how many ordinary characters the list keeps (FUN_001660d0)
CHARS = 0x600000                   # fake characters, 0x600 bytes each
STOP = 0x7FFF00
FUNCS = (0x1660D0, 0x166920)       # FUN_001660d0 .. FUN_00166780's end: where sq / lq become sd / ld


class Emu:
    def __init__(self, elf, fixed):
        base, blob = load_elf_seg(elf)[0]
        blob = bytearray(blob)
        if fixed:
            for a, old, new, what in npc_take_fixed():
                struct.pack_into('<I', blob, a - base, new)
        else:
            assert [struct.unpack_from('<I', blob, NPC_TAKE - base + 4 * i)[0] for i in range(24)] == list(NPC_TAKE_ORIGINAL)
        for a in range(FUNCS[0], FUNCS[1], 4):
            w = struct.unpack_from('<I', blob, a - base)[0]
            if w >> 26 in (0x1E, 0x1F):                  # lq / sq -> ld / sd
                struct.pack_into('<I', blob, a - base, (w & 0x03FFFFFF) | ((0x37 if w >> 26 == 0x1E else 0x3F) << 26))
        self.uc = U.Uc(U.UC_ARCH_MIPS, U.UC_MODE_MIPS64 + U.UC_MODE_LITTLE_ENDIAN)
        self.uc.ctl_set_cpu_model(M.UC_CPU_MIPS64_VR5432)
        self.uc.mem_map(0x100000, 0x700000)
        self.uc.mem_write(base, bytes(blob))

    def u32(self, a, v=None):
        if v is None:
            return struct.unpack('<I', self.uc.mem_read(a, 4))[0]
        self.uc.mem_write(a, struct.pack('<I', v & 0xFFFFFFFF))

    def new_frame(self, limit):
        self.uc.mem_write(POOL, bytes(12 * POOL_N))
        self.u32(HEAD, POOL)
        self.u32(OUT, 0)
        self.uc.mem_write(LIMIT, struct.pack('<H', limit))

    def character(self, i, dist, flagged):
        c = CHARS + 0x600 * i
        self.uc.mem_write(c + 0x558, struct.pack('<f', dist))
        self.u32(c + 0x58C, 0x10 if flagged else 0)
        return c

    def insert(self, c):
        """False if FUN_00166780 doesn't come back (the list is a loop)"""
        uc = self.uc
        uc.reg_write(M.UC_MIPS_REG_A0, c)
        uc.reg_write(M.UC_MIPS_REG_GP, GP)
        uc.reg_write(M.UC_MIPS_REG_SP, 0x7F0000)
        uc.reg_write(M.UC_MIPS_REG_RA, STOP)
        uc.emu_start(INSERT, STOP, count=20000)
        return uc.reg_read(M.UC_MIPS_REG_PC) == STOP

    def walk(self):
        """the characters in list order, or None if the list doesn't end within the pool's size"""
        out, n = [], self.u32(HEAD)
        while n:
            if len(out) > POOL_N:
                return None
            if self.u32(n + 4):
                out.append(self.u32(n + 4))
            n = self.u32(n)
        return out


def run(elf, fixed, frames, seed=1):
    rnd = random.Random(seed)
    emu = Emu(elf, fixed)
    hangs = bad = 0
    for f in range(frames):
        limit = rnd.choice((8, 12, 16, 24, 32, 40))   # 40 at boot; scenes lower it
        emu.new_frame(limit)
        crowd = [emu.character(i, rnd.uniform(1, 100), rnd.random() < 0.15) for i in range(rnd.randint(limit, 48))]
        rnd.shuffle(crowd)
        for c in crowd:
            if not emu.insert(c) or emu.walk() is None:
                hangs += 1
                break
            lst = emu.walk()
            if len(lst) != len(set(lst)):
                bad += 1
                break
    return hangs, bad


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    frames = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    h0, b0 = run(sys.argv[1], False, frames)
    h1, b1 = run(sys.argv[1], True, frames)
    print('game code: %d of %d frames hang, %d list a character twice' % (h0, frames, b0))
    print('with fix:  %d of %d frames hang, %d list a character twice' % (h1, frames, b1))
    ok = h1 == 0 and b1 == 0 and h0 > 0
    print('%-4s the fix keeps the list a list (and the game code is shown to loop)' % ('ok' if ok else 'FAIL'))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
