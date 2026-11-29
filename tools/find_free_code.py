#!/usr/bin/env python3
"""List runs of code that nothing refers to (space for new code).

    python tools/find_free_code.py <SLPM_626.43> <OVL folder> [--min WORDS]
    python tools/find_free_code.py <BATTLES.ELF> [--min WORDS]   (Battle Mode: no overlays)

A function counts as unreferenced when no jal / j in the executable or the overlays targets it, no
word in the data or the overlays equals its address, no lui + addiu / ori / lw / sw pair builds its
address, and no branch from another function lands in it. Static analysis only: confirm a run in
the emulator (execution breakpoint) before trusting it. Reads the game files given; writes nothing.

Used by the widescreen patch: 0x10E3B0-0x10EE77 (ten unused memory card library functions;
tests 1-2 used 0x1167E0-0x116CD7).
Already used by the English patch: 0x127108 (credits screen) and 0x127690 (auction helpers).
Battle Mode (BATTLES.ELF): the widescreen patch uses the run the tool lists first that
build_battle_pnach.py names (see there).
"""
import bisect, glob, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mips import load_elf_seg, words, func_starts

CODE_END = 0x2B2000                            # data starts after the last function (0x2B1FE8)


def sext(x):
    return x - 0x10000 if x & 0x8000 else x


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    min_words = int(sys.argv[sys.argv.index('--min') + 1]) if '--min' in sys.argv else 60
    base, blob = load_elf_seg(args[0])[0]
    global CODE_END
    if 'BATTLES' in os.path.basename(args[0]).upper():
        CODE_END = 0x2AA4C0                    # end of .text (.vutext follows)
    ws = dict(words(blob, base))
    code = [(a, w) for a, w in ws.items() if a < CODE_END]
    data = [(a, w) for a, w in ws.items() if a >= CODE_END]
    for sbase, sblob in load_elf_seg(args[0])[1:]:      # other loaded segments (BATTLES.ELF: .data)
        data += list(words(sblob, sbase))
    ovl = []
    for f in glob.glob(os.path.join(args[1], '*.BIN')) if len(args) > 1 else []:
        d = open(f, 'rb').read()
        ovl += list(words(d, 0x3F8E80 if 'A314' in f.upper() else 0x3B8180))

    starts = set(func_starts(blob[:CODE_END - base], base))
    for a, w in code:                          # after every 'jr ra' + delay slot (+ alignment nops)
        if w == 0x03E00008:
            p = a + 8
            while ws.get(p) == 0 and p < CODE_END:
                p += 4
            starts.add(p)
    jumps = {((a + 4) & 0xF0000000) | ((w & 0x3FFFFFF) << 2) for a, w in code + ovl if w >> 26 in (2, 3)}
    starts = sorted(s for s in starts | jumps if base <= s < CODE_END)

    refs = set(jumps) | {w for a, w in data + ovl}
    lookup = dict(code + ovl)
    for a, w in code + ovl:
        if w >> 26 == 15:                      # lui rt, hi
            rt, hi = (w >> 16) & 31, (w & 0xFFFF) << 16
            for k in range(1, 32):
                w2 = lookup.get(a + 4 * k)
                if w2 is None:
                    break
                op = w2 >> 26
                if op in (9, 13, 0x23, 0x2B, 0x19) and (w2 >> 21) & 31 == rt:
                    lo = w2 & 0xFFFF
                    refs.add((hi + (lo if op == 13 else sext(lo))) & 0xFFFFFFFF)

    def fn(a):
        return bisect.bisect_right(starts, a) - 1
    entered = set()
    for a, w in code:
        op, rt = w >> 26, (w >> 16) & 31
        if op in (4, 5, 6, 7, 0x14, 0x15, 0x16, 0x17) or (op == 1 and rt in (0, 1, 2, 3, 0x10, 0x11, 0x12, 0x13)):
            t = a + 4 + sext(w & 0xFFFF) * 4
            if fn(a) != fn(t):
                entered.add(fn(t))

    runs = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else CODE_END
        if s in refs or i in entered:
            continue
        if runs and runs[-1][1] == s:
            runs[-1][1] = e
            runs[-1][2] += 1
        else:
            runs.append([s, e, 1])
    for s, e, n in sorted(runs, key=lambda r: r[0] - r[1]):
        if (e - s) // 4 < min_words:
            break
        print('%#x-%#x  %4d words  %2d functions' % (s, e - 1, (e - s) // 4, n))


if __name__ == '__main__':
    main()
