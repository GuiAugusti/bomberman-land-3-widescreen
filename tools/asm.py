"""Assemble EE (R5900) code with keystone, using the PS2's register names (O32 style: t0 = r8).

keystone's MIPS64 mode follows the N64 names (t0 = r12), so names are turned into numbers first."""
import re, keystone

O32 = 'zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra'.split()
NUM = {n: i for i, n in enumerate(O32)}


def numeric(src):
    out = []
    for line in src.splitlines():
        code, hash_, comment = line.partition('#')
        code = re.sub(r'\$([a-z][a-z0-9]*)', lambda m: '$%d' % NUM[m.group(1)] if m.group(1) in NUM else m.group(0), code)
        out.append(code)
    return '\n'.join(out)


def substitute(src, defines):
    """@NAME@ in the source becomes defines['NAME'] (keystone can't use .equ names as immediates)"""
    def value(m):
        if m.group(1) not in defines:
            raise KeyError('no value for @%s@' % m.group(1))
        return '%#x' % defines[m.group(1)] if defines[m.group(1)] >= 0 else '-%#x' % -defines[m.group(1)]
    return re.sub(r'@([A-Z0-9_]+)@', value, src)


def assemble(src, addr, defines=None):
    ks = keystone.Ks(keystone.KS_ARCH_MIPS, keystone.KS_MODE_MIPS64 + keystone.KS_MODE_LITTLE_ENDIAN)
    enc, _ = ks.asm(numeric(substitute(src, defines or {})), addr)
    if enc is None:
        raise ValueError('nothing assembled')
    data = bytes(enc)
    words = [int.from_bytes(data[i:i + 4], 'little') for i in range(0, len(data), 4)]
    check_ee(words, addr)
    return words


def check_ee(words, addr):
    """refuse floating-point instructions the EE doesn't have. Its FPU is single precision only and
    its compares are C.F / C.EQ / C.LT / C.LE with function codes 0x30 / 0x32 / 0x34 / 0x36 (the
    'c.olt.s' / 'c.ole.s' encodings); keystone's 'c.lt.s' / 'c.le.s' are 0x3C / 0x3E, which the EE
    doesn't decode (PCSX2 leaves the condition as it was), while a MIPS emulator runs them fine."""
    for i, w in enumerate(words):
        if w >> 26 != 0x11:
            continue
        fmt, funct = (w >> 21) & 31, w & 0x3F
        if fmt in (0, 2, 4, 6, 8):                     # mfc1 cfc1 mtc1 ctc1 bc1
            continue
        if fmt not in (0x10, 0x14):
            raise ValueError('%#x: FPU format %#x (not single / word): the EE has no doubles' % (addr + 4 * i, fmt))
        if funct >= 0x30 and funct not in (0x30, 0x32, 0x34, 0x36):
            raise ValueError('%#x: FPU compare function %#x: the EE only has C.F/EQ/LT/LE (0x30/32/34/36); '
                             "write c.olt.s / c.ole.s, not c.lt.s / c.le.s" % (addr + 4 * i, funct))
