"""Запуск: python -m unittest discover -s tests   (з папки solution/)"""
import json
import math
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import parser_llm  # noqa: E402
import parser_rules  # noqa: E402
from geometry import coefficients, parse_pan  # noqa: E402
from scaler import scale_amount  # noqa: E402

EX = HERE / "examples"


def ing(name, amount, unit):
    return {"name": name, "amount": amount, "unit": unit}


class GeometryTest(unittest.TestCase):
    def test_round_area_ratio_is_square_of_diameter(self):
        c = coefficients(parse_pan("20"), parse_pan("26"))
        self.assertAlmostEqual(c.volume, (26 / 20) ** 2, places=6)

    def test_round_to_rect(self):
        c = coefficients(parse_pan("d20"), parse_pan("20x30"))
        self.assertAlmostEqual(c.volume, 600 / (math.pi * 100), places=6)

    def test_height_ratio(self):
        c = coefficients(parse_pan("20"), parse_pan("20"), h1=6, h2=9)
        self.assertAlmostEqual(c.volume, 1.5)

    def test_coating_grows_slower_than_volume(self):
        c = coefficients(parse_pan("20"), parse_pan("26"))
        self.assertLess(c.surface, c.volume)

    def test_bad_spec(self):
        with self.assertRaises(ValueError):
            parse_pan("великий")


class RoundingTest(unittest.TestCase):
    def test_grams(self):
        self.assertEqual(scale_amount(ing("цукор", 150, "г"), 1.69)[0], "255 г")

    def test_eggs_whole(self):
        self.assertEqual(scale_amount(ing("яйця", 4, "шт"), 1.69)[0], "7 шт")

    def test_eggs_fraction_to_grams(self):
        out = scale_amount(ing("яйця", 3, "шт"), 0.5)[0]  # 1.5 яйця
        self.assertIn("1 шт + ~25 г", out)

    def test_spoons_quarter(self):
        self.assertEqual(scale_amount(ing("розпушувач", 1, "ч.л."), 1.69)[0], "1 ¾ ч.л.")

    def test_to_taste_not_scaled(self):
        self.assertEqual(scale_amount(ing("ваніль", None, "за смаком"), 2)[0], "за смаком")


class RulesParserTest(unittest.TestCase):
    def test_biskvit(self):
        r = parser_rules.parse_recipe((EX / "biskvit_20.txt").read_text(encoding="utf-8"))
        self.assertEqual(r["source_pan"]["a"], 20)
        types = [s["type"] for s in r["sections"]]
        self.assertEqual(types, ["base", "filling", "filling", "coating"])
        cream = {i["name"]: i for i in r["sections"][2]["ingredients"]}
        self.assertEqual(cream["Вершки 33%"]["amount"], 300)

    def test_range(self):
        i = parser_rules.parse_ingredient("500-550 г борошна")
        self.assertEqual(i["amount"], 525)
        self.assertEqual(i["unit"], "г")

    def test_instructions_skipped(self):
        r = parser_rules.parse_recipe((EX / "biskvit_20.txt").read_text(encoding="utf-8"))
        names = [i["name"] for s in r["sections"] for i in s["ingredients"]]
        self.assertFalse(any("Випікайте" in n for n in names))


FAKE_LLM = {
    "title": "Медовик",
    "source_pan": {"shape": "round", "a": 22, "b": None},
    "sections": [
        {"title": "Тісто", "type": "base", "ingredients": [
            {"name": "яйця", "amount": 3, "unit": "шт", "original": "3 яйця"},
            {"name": "борошно", "amount": 525, "unit": "г", "original": "500-550 г борошна", "note": "діапазон 500–550"},
        ]},
        {"title": "Крем", "type": "filling", "ingredients": [
            {"name": "згущене молоко", "amount": 370, "unit": "г", "original": "1 банка згущеного молока (370 г)"},
            {"name": "сметана", "amount": 900, "unit": "г", "original": "800 г сметани 20%"},  # «галюцинація»
        ]},
    ],
}


class LLMTest(unittest.TestCase):
    def _fake_response(self, content):
        return {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 700, "completion_tokens": 300}}

    def test_call_and_verify(self):
        text = (EX / "medovyk.txt").read_text(encoding="utf-8")
        content = "```json\n" + json.dumps(FAKE_LLM, ensure_ascii=False) + "\n```"
        with mock.patch.object(parser_llm, "_post", return_value=self._fake_response(content)):
            recipe, usage, _ = parser_llm.call_llm(text, base_url="http://x", api_key="k", model="m")
        self.assertEqual(usage["prompt_tokens"], 700)
        bad = parser_llm.verify_against_source(recipe, text)
        self.assertEqual(bad, 1)  # сметана 900 г не підтверджується текстом
        flags = {i["name"]: i["verified"] for s in recipe["sections"] for i in s["ingredients"]}
        self.assertFalse(flags["сметана"])
        self.assertTrue(flags["згущене молоко"])

    def test_garbage_raises(self):
        with mock.patch.object(parser_llm, "_post", return_value=self._fake_response("вибачте, не можу")):
            with self.assertRaises(parser_llm.LLMError):
                parser_llm.call_llm("x", base_url="http://x", api_key="k", model="m", retries=0)


if __name__ == "__main__":
    unittest.main()
