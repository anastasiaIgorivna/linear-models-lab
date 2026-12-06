"""Нормалізація одиниць виміру та форматування кількостей."""
import re

# Канонічна одиниця -> варіанти написання (від довших до коротших усередині regex)
UNIT_ALIASES = {
    "кг": ["кілограми", "кілограм", "кг", "kg"],
    "г": ["грамів", "грами", "грам", "гр.", "гр", "г.", "г", "g"],
    "мл": ["мілілітрів", "мл", "ml"],
    "л": ["літри", "літр", "л", "l"],
    "ст.л.": ["столових ложок", "столові ложки", "столова ложка", "ст. ложки", "ст. л.", "ст.л.", "ст.л", "ст л", "tbsp"],
    "ч.л.": ["чайних ложок", "чайні ложки", "чайна ложка", "ч. ложки", "ч. л.", "ч.л.", "ч.л", "ч л", "tsp"],
    "склянка": ["склянок", "склянки", "склянка", "скл."],
    "щіпка": ["щіпки", "щіпка", "дрібка"],
    "шт": ["штук", "штуки", "шт.", "шт"],
}

SCALABLE_UNITS = {"г", "кг", "мл", "л", "ст.л.", "ч.л.", "склянка", "шт"}

_alias_to_unit = {}
for unit, aliases in UNIT_ALIASES.items():
    for a in aliases:
        _alias_to_unit[a.lower()] = unit

# Регулярний вираз для пошуку одиниці; довші варіанти першими, щоб «ст. л.» не з'їлось як «с»
_sorted_aliases = sorted(_alias_to_unit, key=len, reverse=True)
UNIT_RE = "(?:" + "|".join(re.escape(a) for a in _sorted_aliases) + r")(?![A-Za-zА-Яа-яЇїІіЄєҐґ'’])"


def normalize_unit(u):
    """Повертає канонічну одиницю або вихідний рядок (у нижньому регістрі)."""
    if not u:
        return "шт"
    u = u.strip().lower()
    return _alias_to_unit.get(u, u)


EGG_WORDS = ("яйц", "яєць", "яйко", "жовт", "білк", "білок")
EGG_GRAMS = {"яйце": 50, "жовток": 18, "білок": 32}  # маса без шкаралупи, приблизно


def egg_kind(name):
    n = name.lower()
    if "жовт" in n:
        return "жовток"
    if "білк" in n or "білок" in n:
        return "білок"
    if any(w in n for w in ("яйц", "яєць", "яйко")):
        return "яйце"
    return None


def fmt_number(x):
    """12.0 -> '12', 12.5 -> '12,5'."""
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.1f}".replace(".", ",")


def round_mass(x):
    """Округлення грамів/мілілітрів до практичної точності кухонних ваг."""
    if x >= 100:
        return round(x / 5) * 5
    if x >= 10:
        return round(x)
    return round(x * 2) / 2


def fmt_fraction(x):
    """Округлює до 1/4 і показує дробом: 1.5 -> '1 ½'."""
    q = round(x * 4) / 4
    if q == 0:
        return f"≈{fmt_number(round(x, 2))}"
    whole = int(q)
    frac = round(q - whole, 2)
    sym = {0.25: "¼", 0.5: "½", 0.75: "¾"}.get(frac, "")
    if whole == 0:
        return sym
    return f"{whole} {sym}".strip()
