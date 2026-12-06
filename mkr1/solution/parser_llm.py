"""Розбір рецепту (текст або фото) через LLM з OpenAI-сумісним API.

Працює з будь-яким OpenAI-сумісним endpoint: Google Gemini, Groq, OpenRouter,
OpenAI, локальна Ollama. Без сторонніх бібліотек — лише urllib.
LLM лише ВИТЯГУЄ структуру; всю арифметику робить Python (scaler.py),
бо мовні моделі помиляються в обчисленнях.
"""
import base64
import json
import mimetypes
import re
import time
import urllib.error
import urllib.request

from parser_rules import FRACTIONS, NUM, parse_number
from units import normalize_unit

SYSTEM_PROMPT = """Ти — помічник кондитера. Твоє завдання: перетворити рецепт торту на JSON.
Поверни ЛИШЕ JSON без пояснень за схемою:
{
  "title": "назва торту",
  "source_pan": {"shape": "round|square|rect", "a": число_см, "b": число_см_або_null} або null,
  "sections": [
    {
      "title": "назва частини, напр. Бісквіт / Крем / Просочення / Обмазка",
      "type": "base|filling|coating|other",
      "ingredients": [
        {"name": "борошно пшеничне", "amount": 200, "unit": "г",
         "original": "точний рядок з рецепту", "note": ""}
      ]
    }
  ]
}
Правила:
- type: base = тісто/корж/бісквіт/основа; filling = крем між коржами, начинка, просочення, сироп;
  coating = крем або глазур для покриття верху і боків, ганаш, декор; other = усе інше.
- amount — число (1/2 -> 0.5, "1,5" -> 1.5). Діапазон "2-3" -> середнє 2.5 і note "діапазон 2–3".
- Якщо кількість не вказана ("за смаком", "щіпка") -> amount null, unit "за смаком" або "щіпка".
- unit тільки з набору: г, кг, мл, л, шт, ст.л., ч.л., склянка, щіпка, за смаком.
  Яйця, жовтки, білки — "шт". НЕ переводь одиниці в інші (склянки не перетворюй на грами).
- original — дослівний рядок з рецепту, звідки взято інгредієнт (для перевірки).
- source_pan — діаметр/розмір форми, ЛИШЕ якщо він прямо вказаний у рецепті; інакше null.
- Нічого не вигадуй. Не включай кроки приготування, температуру й час.
"""


class LLMError(Exception):
    pass


def _post(url, body, api_key, timeout):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def extract_json(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError("Модель не повернула JSON")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"Некоректний JSON від моделі: {e}") from e


def call_llm(text=None, image_path=None, *, base_url, api_key, model, timeout=90, retries=2):
    """Повертає (recipe_dict, usage_dict, seconds)."""
    instruction = "Розбери цей рецепт торту за схемою."
    if text:
        instruction += "\n\nТЕКСТ РЕЦЕПТУ:\n" + text
    if image_path:
        mime = mimetypes.guess_type(image_path)[0] or "image/jpeg"
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        content = [
            {"type": "text", "text": instruction},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]
    else:
        content = instruction
    body = {
        "model": model,
        "temperature": 0,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": content}],
    }
    url = base_url.rstrip("/") + "/chat/completions"
    t0 = time.perf_counter()
    last_err = None
    for attempt in range(retries + 1):
        try:
            data = _post(url, body, api_key, timeout)
            msg = data["choices"][0]["message"]["content"]
            recipe = validate_recipe(extract_json(msg))
            return recipe, data.get("usage", {}) or {}, time.perf_counter() - t0
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore")[:300]
            last_err = LLMError(f"HTTP {e.code}: {detail}")
            if e.code not in (429, 500, 502, 503, 504):
                break
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = LLMError(f"Немає з'єднання з API: {e}")
        except (LLMError, KeyError, IndexError, TypeError, ValueError) as e:
            last_err = LLMError(f"Неочікувана відповідь моделі: {e}")
        if attempt < retries:
            time.sleep(2 * (attempt + 1))
    raise last_err


ALLOWED_TYPES = {"base", "filling", "coating", "other"}


def _to_float(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return parse_number(str(v))


def validate_recipe(obj):
    """Перевіряє структуру відповіді й приводить типи. Кидає LLMError, якщо структура зламана."""
    if not isinstance(obj, dict) or not isinstance(obj.get("sections"), list):
        raise LLMError("У відповіді немає списку sections")
    out = {"title": str(obj.get("title") or "Рецепт"), "source_pan": obj.get("source_pan"), "sections": []}
    for s in obj["sections"]:
        ings = []
        for i in s.get("ingredients") or []:
            if not i.get("name"):
                continue
            unit = normalize_unit(i.get("unit"))
            amount = _to_float(i.get("amount"))
            if amount is None and unit == "шт":
                unit = "за смаком"
            ings.append({
                "name": str(i["name"]).strip(),
                "amount": amount,
                "unit": unit,
                "original": str(i.get("original") or "").strip(),
                "note": str(i.get("note") or ""),
            })
        if ings:
            t = s.get("type") if s.get("type") in ALLOWED_TYPES else "other"
            out["sections"].append({"title": str(s.get("title") or "Частина"), "type": t, "ingredients": ings})
    if not out["sections"]:
        raise LLMError("Модель не знайшла жодного інгредієнта")
    return out


def _norm(s):
    return re.sub(r"\s+", " ", s.lower().replace(",", ".")).strip()


def verify_against_source(recipe, source_text):
    """Захист від «галюцинацій»: кожна кількість має реально бути в тексті рецепту.

    Додає ingredient["verified"] = True/False. Повертає кількість непідтверджених.
    """
    src = _norm(source_text)
    bad = 0
    for s in recipe["sections"]:
        for ing in s["ingredients"]:
            orig = _norm(ing.get("original", ""))
            ok = bool(orig) and orig in src
            if ok and ing["amount"] is not None:
                nums = [parse_number(n.replace(".", ",")) for n in re.findall(NUM, ing.get("original", ""))]
                ok = any(abs(n - ing["amount"]) < 1e-6 for n in nums) or "діапазон" in ing.get("note", "")
            ing["verified"] = ok
            bad += not ok
    return bad
