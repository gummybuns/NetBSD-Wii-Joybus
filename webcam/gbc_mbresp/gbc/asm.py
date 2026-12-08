# Minimal two-pass SM83 assembler helpers.
def J(op, t):
    def f(pc, L):
        if not L:
            return [op, 0]
        d = L[t] - (pc + 2)
        assert -128 <= d <= 127, (t, d)
        return [op, d & 0xFF]
    return f

def A16(op, t):
    return lambda pc, L: [op, L[t] & 0xFF, L[t] >> 8] if L else [op, 0, 0]

def assemble(org, prog):
    labels, pc = {}, org
    for lab, code, _ in prog:
        if lab:
            assert lab not in labels, lab
            labels[lab] = pc
        pc += len(code(pc, None) if callable(code) else code)
    out, pc = [], org
    for lab, code, txt in prog:
        b = code(pc, labels) if callable(code) else code
        out.append((pc, lab, b, txt))
        pc += len(b)
    return out, labels

def emit(name, org, prog, f):
    out, labels = assemble(org, prog)
    f.write("static const u8 %s[] = {\n" % name)
    for pc, lab, b, txt in out:
        f.write("\t%-18s/* %04X %-6s %-36s */\n" % (
            ", ".join("0x%02X" % x for x in b) + ",", pc,
            (lab + ":") if lab else "", txt))
    f.write("};\n")
    return out, labels
