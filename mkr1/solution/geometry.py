"""Геометрія форм і коефіцієнти перерахунку."""
import math
import re
from dataclasses import dataclass

DEFAULT_CAKE_HEIGHT = 8.0  # см, якщо висоту не задано — для розрахунку обмазки


@dataclass
class Pan:
    shape: str  # "round" | "rect"
    a: float  # діаметр (round) або сторона (rect), см
    b: float = 0.0  # друга сторона (rect)

    @property
    def area(self):
        if self.shape == "round":
            return math.pi * (self.a / 2) ** 2
        return self.a * self.b

    @property
    def perimeter(self):
        if self.shape == "round":
            return math.pi * self.a
        return 2 * (self.a + self.b)

    def __str__(self):
        if self.shape == "round":
            return f"Ø{self.a:g} см"
        return f"{self.a:g}×{self.b:g} см"


def parse_pan(spec):
    """'24', 'd24', 'Ø24' -> кругла; '20x20', '20х30' -> прямокутна/квадратна."""
    s = str(spec).strip().lower().replace(",", ".")
    m = re.fullmatch(r"(?:d|ø|д)?\s*(\d+(?:\.\d+)?)\s*(?:см|cm)?", s)
    if m:
        return Pan("round", float(m.group(1)))
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[x×х*]\s*(\d+(?:\.\d+)?)\s*(?:см|cm)?", s)
    if m:
        return Pan("rect", float(m.group(1)), float(m.group(2)))
    raise ValueError(f"Не розумію розмір форми: {spec!r}. Приклади: 24, d24, 20x30")


def pan_from_dict(d):
    if not d:
        return None
    shape = d.get("shape") or "round"
    a = d.get("a")
    if not a:
        return None
    if shape in ("square",):
        return Pan("rect", float(a), float(a))
    if shape == "rect":
        b = d.get("b") or a
        return Pan("rect", float(a), float(b))
    return Pan("round", float(a))


@dataclass
class Coefficients:
    volume: float  # тісто, начинка, просочення
    surface: float  # обмазка/глазур (верх + боки)
    height_ratio: float
    assumed_height: bool

    def for_section(self, section_type):
        return self.surface if section_type == "coating" else self.volume


def coefficients(src: Pan, dst: Pan, h1=None, h2=None):
    """Об'єм ~ площа × висота; обмазка ~ площа верху + периметр × висота."""
    assumed = False
    if h1 is None and h2 is None:
        h1 = h2 = DEFAULT_CAKE_HEIGHT
        assumed = True
    elif h1 is None or h2 is None:
        h1 = h2 = h1 or h2
    hr = h2 / h1
    k_vol = dst.area / src.area * hr
    s1 = src.area + src.perimeter * h1
    s2 = dst.area + dst.perimeter * h2
    return Coefficients(volume=k_vol, surface=s2 / s1, height_ratio=hr, assumed_height=assumed)
