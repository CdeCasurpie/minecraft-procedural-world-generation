"""Decodificador NBT de Java con límites explícitos; no lee archivos por sí solo."""
from __future__ import annotations

import struct


class InvalidNBT(ValueError):
    pass


class IntArray(tuple):
    """NBT type 11, distinct from the equally iterable type 12."""


class LongArray(tuple):
    """NBT type 12."""


MAX_BYTES = 12 * 1024 * 1024


def _string(raw: bytes) -> str:
    # DataInput.readUTF uses modified UTF-8 (not ordinary UTF-8).
    if b"\x00" in raw:
        raise InvalidNBT("NUL sin codificar en una cadena NBT")
    text = raw.replace(b"\xc0\x80", b"\x00").decode("utf-8", errors="surrogatepass")
    if any(ord(c) > 0xffff for c in text):
        raise InvalidNBT("UTF-8 de cuatro bytes en una cadena NBT")
    if any(0xd800 <= ord(c) <= 0xdfff for c in text):
        text = text.encode("utf-16-be", errors="surrogatepass").decode("utf-16-be")
    return text


class _Reader:
    def __init__(self, data: bytes):
        if len(data) > MAX_BYTES:
            raise InvalidNBT("NBT demasiado grande")
        self.data = memoryview(data)
        self.pos = 0
        self.nodes = 500_000

    def take(self, n):
        end = self.pos + n
        if n < 0 or end > len(self.data):
            raise InvalidNBT("NBT truncado")
        view = self.data[self.pos:end]
        self.pos = end
        return view

    def number(self, fmt):
        return struct.unpack(">" + fmt, self.take(struct.calcsize(">" + fmt)))[0]

    def text(self):
        return _string(bytes(self.take(self.number("H"))))

    def payload(self, tag, depth):
        self.nodes -= 1
        if self.nodes < 0 or depth > 64:
            raise InvalidNBT("NBT excede su presupuesto de nodos o profundidad")
        if 1 <= tag <= 6:
            return self.number("bhiqfd"[tag - 1])
        if tag in (7, 11, 12):
            n = self.number("i")
            fmt = {7: "b", 11: "i", 12: "q"}[tag]
            size = {7: 1, 11: 4, 12: 8}[tag]
            raw = self.take(n * size)
            if tag == 7:
                return bytes(raw)
            array_kind = IntArray if tag == 11 else LongArray
            return array_kind(a[0] for a in struct.iter_unpack(">" + fmt, raw))
        if tag == 8:
            return self.text()
        if tag == 9:
            kind, size = self.number("B"), self.number("i")
            if kind > 12 or size < 0 or size > self.nodes or (kind == 0 and size != 0):
                raise InvalidNBT("Lista NBT inválida")
            result = [self.payload(kind, depth + 1) for _ in range(size)]
            if kind == 10:
                # Java 1.21.5+ encodes heterogeneous lists as compounds. An
                # empty-name-only compound wraps its non-compound element.
                result = [entry[""] if entry.keys() == {""} else entry for entry in result]
            return result
        if tag == 10:
            result = {}
            while kind := self.number("B"):
                name = self.text()
                if name in result:
                    raise InvalidNBT("Clave NBT duplicada")
                result[name] = self.payload(kind, depth + 1)
            return result
        raise InvalidNBT(f"Tipo NBT inválido: {tag}")


def read_nbt(data: bytes) -> dict:
    reader = _Reader(data)
    try:
        if reader.number("B") != 10:
            raise InvalidNBT("La raíz NBT no es un compound")
        reader.text()
        result = reader.payload(10, 0)
        if reader.pos != len(reader.data):
            raise InvalidNBT("Bytes extra después del NBT")
        return result
    except UnicodeError as exc:
        raise InvalidNBT("Cadena NBT inválida") from exc
