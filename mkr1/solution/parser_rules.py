"""Резервний парсер рецепту без AI (регулярні вирази).

Використовується, коли LLM недоступна, і як базова лінія для порівняння у звіті.
"""
import re

from units import UNIT_RE, normalize_unit

SECTION_KEYWORDS = {
    "coating": ("обмазк", "покритт", "глазур", "ганаш", "декор", "вирівнюв"),
    "filling": ("крем", "начинк", "прошар", "просочен", "сироп", "конфітюр", "мус", "соус"),
    "base": ("тісто", "корж", "бісквіт", "основ", "пісочн", "медов", "шоколадн"),
}
STOP_HEADERS = ("приготуван", "спосіб", "інструкц", "кроки", "порад", "випікан")

FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3}
NUM = r"(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?|[½¼¾⅓⅔])"
NOT_PCT = r"(?![\d.,]*\s*%)"
RANGE_RE = re.compile(rf"(?<![\w/])({NUM})\s*[-–—]\s*({NUM}){NOT_PCT}")
AMOUNT_RE = re.compile(rf"(?<![\w/])({NUM}){NOT_PCT}\s*({UNIT_RE})?", re.IGNORECASE)
UNIT_ONLY_RE = re.compile(rf"(?<![\w])({UNIT_RE})", re.IGNORECASE)
PAN_RE = re.compile(r"(?:форм\w*|діаметр\w*|ø)\D{0,20}?(\d{2}(?:[.,]\d)?)\s*(?:[x×х]\s*(\d{2}))?\s*см", re.IGNORECASE)
BULLET_RE = re.compile(r"^\s*(?:[-•*–—·]+|\d+[.)](?=\s))\s*")


def parse_number(s):
    s = s.strip()
    if s in FRACTIONS:
        return FRACTIONS[s]
    if " " in s and "/" in s:
        whole, frac = s.split(None, 1)
        return float(whole) + parse_number(frac)
    if "/" in s:
        n, d = s.split("/")
        return float(n) / float(d)
    return float(s.replace(",", "."))


def classify_section(title):
    t = title.lower()
    for kind in ("coating", "filling", "base"):
        if any(k in t for k in SECTION_KEYWORDS[kind]):
            return kind
    return "other"


def find_pan(text):
    m = PAN_RE.search(text)
    if not m:
        return None
    a = parse_number(m.group(1))
    if m.group(2):
        return {"shape": "rect", "a": a, "b": float(m.group(2))}
    return {"shape": "round", "a": a, "b": None}


def _is_instruction(line):
    low = line.lower()
    return len(line) > 70 or "°" in line or re.search(r"\d+\s*(?:хв|хвилин|год)\b", low) is not None


def parse_ingredient(line):
    """'Борошно — 200 г' / '200 г борошна' / '3 яйця' / 'Сіль — щіпка' -> dict або None."""
    note = ""
    work = line
    rm = RANGE_RE.search(work)
    amount = None
    unit = None
    if rm:
        lo, hi = parse_number(rm.group(1)), parse_number(rm.group(2))
        amount = (lo + hi) / 2
        note = f"діапазон {rm.group(1)}–{rm.group(2)}, взято середнє"
        um = re.match(rf"\s*({UNIT_RE})", work[rm.end():], re.IGNORECASE)
        unit = normalize_unit(um.group(1)) if um else "шт"
        work = work[: rm.start()] + work[rm.end() + (um.end() if um else 0):]
    else:
        m = AMOUNT_RE.search(work)
        if m:
            amount = parse_number(m.group(1))
            unit = normalize_unit(m.group(2)) if m.group(2) else "шт"
            work = work[: m.start()] + work[m.end():]
        else:
            um = UNIT_ONLY_RE.search(work)
            if um:
                unit = normalize_unit(um.group(1))
                work = work[: um.start()] + work[um.end():]
            elif "смак" in work.lower() or "за бажанням" in work.lower():
                unit = "за смаком"
            else:
                return None
    name = re.sub(r"\s*[—–:\-]\s*", " ", work).strip(" ,.;()")
    name = re.sub(r"\s{2,}", " ", name)
    if not name:
        return None
    return {"name": name, "amount": amount, "unit": unit, "original": line.strip(), "note": note}


def parse_recipe(text):
    lines = [l.rstrip() for l in text.splitlines()]
    title = next((l.strip(" #") for l in lines if l.strip()), "Рецепт")
    sections = []
    current = None
    skipping = False
    for raw in lines[1:]:
        line = BULLET_RE.sub("", raw).strip().lstrip("#").strip()
        if not line:
            continue
        low = line.lower()
        has_digit = bool(re.search(r"\d|[½¼¾⅓⅔]", line))
        is_header = (line.endswith(":") and not has_digit) or (
            not has_digit and len(line) < 40 and classify_section(line) != "other" and not parse_ingredient(line)
        )
        if is_header:
            if any(s in low for s in STOP_HEADERS):
                skipping = True
                continue
            skipping = False
            t = line.rstrip(":").strip()
            current = {"title": t, "type": classify_section(t), "ingredients": []}
            sections.append(current)
            continue
        if skipping or _is_instruction(line) or PAN_RE.search(line):
            continue
        ing = parse_ingredient(line)
        if ing is None:
            continue
        if current is None:
            current = {"title": "Інгредієнти", "type": "base", "ingredients": []}
            sections.append(current)
        current["ingredients"].append(ing)
    sections = [s for s in sections if s["ingredients"]]
    return {"title": title, "source_pan": find_pan(text), "sections": sections}
