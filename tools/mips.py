"""Tiny EE (R5900) code scanner on capstone: ELF segments, words, function starts, jal targets.
Function starts are a heuristic (addiu sp after jr ra), good enough to group sites, not exact."""
import struct, capstone
md = capstone.Cs(capstone.CS_ARCH_MIPS, capstone.CS_MODE_MIPS64 | capstone.CS_MODE_LITTLE_ENDIAN)
md.detail = True
md.skipdata = True

def load_elf_seg(path):
    d = open(path, 'rb').read()
    phoff, = struct.unpack_from('<I', d, 0x1c); n, = struct.unpack_from('<H', d, 0x2c)
    segs = []
    for i in range(n):
        t, off, va, pa, fsz, msz, fl, al = struct.unpack_from('<8I', d, phoff + i * 32)
        if t == 1 and fsz:
            segs.append((va, d[off:off + fsz]))
    return segs

def words(blob, base):
    for i in range(0, len(blob) - 3, 4):
        yield base + i, struct.unpack_from('<I', blob, i)[0]

def decode(blob, base):
    return list(md.disasm(blob, base))

def jal_target(addr, w):
    if (w >> 26) == 3:
        return ((addr + 4) & 0xF0000000) | ((w & 0x3FFFFFF) << 2)
    return None

def func_starts(blob, base):
    """function starts: 'addiu sp,sp,-N' right after 'jr ra' + delay slot, or after alignment nops"""
    ws = dict(words(blob, base))
    starts = set()
    for a, w in ws.items():
        if (w & 0xFFFF8000) == 0x27BD8000:            # addiu sp,sp,-N
            p = a - 8
            if ws.get(p) == 0x03E00008 or ws.get(a - 4) == 0 and (ws.get(a - 8) in (0, 0x03E00008) or ws.get(a - 12) == 0x03E00008):
                starts.add(a)
    return sorted(starts)
