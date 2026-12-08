"""Xoroshiro128++ y derivación de flujos posicionales de Java."""
from dataclasses import dataclass
from hashlib import md5

MASK = (1 << 64) - 1
U32 = (1 << 32) - 1


def signed(n):
    return (n + (1 << 63)) % (1 << 64) - (1 << 63)


def rotate(n, k):
    return ((n << k) | (n >> (64 - k))) & MASK


def mix(seed):
    seed &= MASK
    seed = ((seed ^ (seed >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    seed = ((seed ^ (seed >> 27)) * 0x94D049BB133111EB) & MASK
    return seed ^ (seed >> 31)


@dataclass
class Random:
    lo: int
    hi: int

    def __post_init__(self):
        if not (self.lo | self.hi):
            self.lo, self.hi = 0x9E3779B97F4A7C15, 0x6A09E667F3BCC909

    @classmethod
    def from_seed(cls, seed):
        lo = (seed & MASK) ^ 0x6A09E667F3BCC909
        return cls(mix(lo), mix(lo + 0x9E3779B97F4A7C15))

    def bits(self):
        a, b = self.lo, self.hi
        output = (rotate((a + b) & MASK, 17) + a) & MASK
        b ^= a
        self.lo = rotate(a, 49) ^ b ^ ((b << 21) & MASK)
        self.hi = rotate(b, 28)
        return output

    def double(self):
        return (self.bits() >> 11) * 2.0**-53

    def bounded(self, n):
        if not 1 <= n < 1 << 31:
            raise ValueError("Límite de RNG inválido")
        threshold = (1 << 32) % n
        while True:
            product = (self.bits() & U32) * n
            if (product & U32) >= threshold:
                return product >> 32

    def positional(self):
        return Positional(self.bits(), self.bits())


@dataclass(frozen=True)
class Positional:
    lo: int
    hi: int

    def named(self, name):
        digest = md5(name.encode("utf-8"), usedforsecurity=False).digest()
        return Random(self.lo ^ int.from_bytes(digest[:8], "big"),
                      self.hi ^ int.from_bytes(digest[8:], "big"))
