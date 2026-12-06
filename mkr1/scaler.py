"""Детермінований перерахунок кількостей (без AI) і формування звіту."""
import math

from geometry import Coefficients, Pan
from units import EGG_GRAMS, SCALABLE_UNITS, egg_kind, fmt_fraction, fmt_number, round_mass

SECTION_LABEL = {"base": "тісто/основа", "filling": "прошарок/начинка", "coating": "обмазка/покриття", "other": "інше"}


def scale_amount(ing, k):
    """Повертає (рядок «стало», список попереджень)."""
    amount, unit, name = ing["amount"], ing["unit"], ing["name"]
    warnings = []
    if amount is None or unit not in SCALABLE_UNITS:
        if unit in ("за смаком", "щіпка"):
            return ("за смаком" if unit == "за смаком" else "щіпка"), []
        return "—", [f"«{name}»: незрозуміла кількість, перевірте вручну"]
    x = amount * k
    if unit == "шт":
        kind = egg_kind(name)
        whole = math.floor(x)
        frac = x - whole
        if kind:
            if frac < 0.25:
                return f"{max(whole, 1)} шт", [] if whole else [f"«{name}»: округлено до 1 шт"]
            if frac > 0.75:
                return f"{whole + 1} шт", []
            grams = round(frac * EGG_GRAMS[kind])
            base = f"{whole} шт + " if whole else ""
            return f"{base}~{grams} г збитого ({fmt_number(round(x, 2))} шт)", []
        return f"{fmt_fraction(x)} шт", []
    if unit in ("г", "мл"):
        r = round_mass(x)
        if unit == "г" and r >= 1000:
            return f"{fmt_number(r)} г ({fmt_number(round(r / 1000, 2))} кг)", []
        return f"{fmt_number(r)} {unit}", []
    if unit in ("кг", "л"):
        return f"{fmt_number(round(x, 2))} {unit}", []
    # ложки, склянки
    if unit in ("ч.л.", "ст.л.") and x * 4 < 1:
        warnings.append(f"«{name}»: менше ¼ {unit}, відміряйте на око (≈{fmt_number(round(x, 2))})")
    if unit == "ч.л." and x >= 3:
        return f"{fmt_fraction(x)} ч.л. (≈{fmt_fraction(x / 3)} ст.л.)", warnings
    return f"{fmt_fraction(x)} {unit}", warnings


def _fmt_original(ing):
    a, unit = ing["amount"], ing["unit"]
    if a is None:
        return unit
    if unit in ("шт", "ч.л.", "ст.л.", "склянка") and abs(a - round(a)) > 1e-9:
        return f"{fmt_fraction(a)} {unit}"  # 0.25 -> «¼», а не «0,2»
    return f"{fmt_number(round(a, 2))} {unit}"


def scale_recipe(recipe, coef: Coefficients):
    """Додає до кожного інгредієнта поле 'scaled'; повертає список загальних попереджень."""
    warnings = []
    for s in recipe["sections"]:
        k = coef.for_section(s["type"])
        s["k"] = k
        for ing in s["ingredients"]:
            ing["scaled"], w = scale_amount(ing, k)
            warnings.extend(w)
            if ing.get("verified") is False:
                warnings.append(f"«{ing['name']}»: кількість не знайдено дослівно в тексті рецепту — звірте з оригіналом")
    return warnings


def render_markdown(recipe, src: Pan, dst: Pan, coef: Coefficients, warnings, meta):
    L = [f"# {recipe['title']} — перерахунок", ""]
    L.append(f"**Форма:** {src} → {dst}  ")
    L.append(
        f"**Коефіцієнти:** об'єм ×{coef.volume:.2f}, обмазка ×{coef.surface:.2f}"
        + (f", висота ×{coef.height_ratio:.2f}" if coef.height_ratio != 1 else "")
    )
    if coef.assumed_height:
        L.append("")
        L.append("_Висоту не задано: для обмазки прийнято однакову висоту торту 8 см (--h1/--h2, щоб уточнити)._")
    for s in recipe["sections"]:
        L += ["", f"## {s['title']} ({SECTION_LABEL[s['type']]}, ×{s['k']:.2f})", ""]
        L.append("| Інгредієнт | Було | Стало |")
        L.append("|---|---|---|")
        for ing in s["ingredients"]:
            mark = " ⚠️" if ing.get("verified") is False else ""
            n = ing.get("note") or ""
            note = f" _({n})_" if n and n.lower() not in ing["name"].lower() else ""
            L.append(f"| {ing['name']}{note}{mark} | {_fmt_original(ing)} | **{ing['scaled']}** |")
    L += ["", "## Зверніть увагу", ""]
    tips = list(dict.fromkeys(warnings))  # без дублікатів
    if coef.volume > 1.3:
        tips.append("Тісто стало значно більше: час випікання зросте, перевіряйте готовність шпажкою; "
                    "можна пекти в кілька прийомів.")
    elif coef.volume < 0.7:
        tips.append("Тісто стало значно менше: почніть перевіряти готовність раніше.")
    tips.append("Розпушувач/соду перераховано пропорційно; при зміні більш ніж удвічі краще трохи зменшити.")
    L += [f"- {t}" for t in tips]
    L += ["", f"<sub>Розбір: {meta['mode']}"
          + (f" ({meta['model']}, {meta['parse_seconds']:.1f} с)" if meta.get("model") else "")
          + "</sub>"]
    return "\n".join(L) + "\n"
