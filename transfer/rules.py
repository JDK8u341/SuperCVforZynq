"""Parse binary isotropic Moore rules into a row-major 3-by-3 truth table."""
import re
from functools import lru_cache


# Hensel class representatives, expressed with bit 4 reserved for the center.
# The classes for five to seven neighbors are complements of those for three to one.
REPRESENTATIVES = {
    1: dict(zip("ce", (1, 2))),
    2: dict(zip("ceaikn", (5, 10, 3, 40, 33, 68))),
    3: dict(zip("ceaiknjqry", (69, 42, 11, 7, 98, 13, 14, 70, 41, 97))),
    4: dict(zip("ceaiknjqrytwz", (325, 170, 15, 45, 99, 71, 106, 102, 43, 101, 105, 78, 108))),
}


def orbit(mask):
    points = {(i % 3-1, i//3-1) for i in range(9) if mask >> i & 1}
    for _ in range(4):
        for sign in (1,-1):
            yield sum(1 << (4 + x*sign + 3*y) for x,y in points)
        points = {(-y,x) for x,y in points}


@lru_cache(maxsize=1)
def classes():
    labels = {0:(0,""), 495:(8,"")}
    for n, reps in REPRESENTATIVES.items():
        for letter, mask in reps.items():
            for v in orbit(mask):
                labels[v] = n, letter
                if n != 4:
                    labels[495 ^ v] = 8-n, letter
    assert len(labels) == 256
    return labels


@lru_cache(maxsize=1)
def class_ids():
    labels = classes()
    ordered = {v:i for i,v in enumerate(sorted(set(labels.values())))}
    return tuple(ordered[labels[m&495]] + 51*((m>>4)&1) for m in range(512))


@lru_cache(maxsize=1)
def clause_bits():
    labels = sorted(set(classes().values()))
    return {(n,letter):1<<i for i,(n,letter) in enumerate(labels)}


def rule_bits(rule):
    if not isinstance(rule,str):
        raise ValueError("expected a binary Moore rule string")
    match = re.fullmatch(r"B([0-8a-z-]*)/S([0-8a-z-]*)", rule, re.I | re.ASCII)
    if not match:
        raise ValueError("expected a binary Moore rule in B.../S... Hensel notation")
    bits = 0
    masks = clause_bits()
    for center, part in enumerate(match.groups()):
        seen = set()
        pos = 0
        for token in re.finditer(r"([0-8])(-?)([a-z]*)", part.lower()):
            n = int(token[1])
            subtract, letters = token[2], token[3]
            allowed = set(REPRESENTATIVES.get(min(n,8-n), {}))
            if (token.start()!=pos or n in seen or len(set(letters))!=len(letters)
                    or set(letters)-allowed or (subtract and not letters)):
                raise ValueError("invalid Hensel clause in " + rule)
            seen.add(n)
            selected = (allowed-set(letters) if subtract else set(letters)) if letters else allowed
            if n in (0,8):
                selected={""}
            for letter in selected:
                bits |= masks[n,letter] << (center*51)
            pos = token.end()
        if pos != len(part):
            raise ValueError("invalid Hensel suffix in " + rule)
    return bits


def truth(rule):
    bits = rule_bits(rule)
    return bytes((bits>>cls)&1 for cls in class_ids())
