#!/usr/bin/env python3
"""Перерахунок рецепту торту на іншу форму (діаметр/розмір/висоту) за допомогою LLM.

Приклади:
  python scale_cake.py scale examples/biskvit_20.txt --to 26
  python scale_cake.py scale --image photo.jpg --from 20 --to 16 --feedback
  python scale_cake.py scale examples/medovyk.txt --from 22 --to 20x30 --no-llm
  python scale_cake.py stats --plot
"""
import argparse
import hashlib
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import evidence_log  # noqa: E402
import parser_llm  # noqa: E402
import parser_rules  # noqa: E402
from geometry import coefficients, pan_from_dict, parse_pan  # noqa: E402
from scaler import render_markdown, scale_recipe  # noqa: E402


def load_env(path=HERE / ".env"):
    """Мінімальний завантажувач .env (щоб не тягнути python-dotenv)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def ask_int(prompt, default=0):
    try:
        s = input(prompt).strip()
        return int(s) if s else default
    except (ValueError, EOFError):
        return default


def cmd_scale(args):
    t_start = time.perf_counter()
    if not args.file and not args.image:
        sys.exit("Вкажіть файл з рецептом або --image фото.jpg")
    text = Path(args.file).read_text(encoding="utf-8") if args.file else None
    raw = text.encode("utf-8") if text else Path(args.image).read_bytes()
    sha = hashlib.sha256(raw).hexdigest()[:10]

    base_url = os.environ.get("LLM_BASE_URL")
    api_key = os.environ.get("LLM_API_KEY", "")
    model = os.environ.get("LLM_MODEL")
    use_llm = not args.no_llm
    if use_llm and not (base_url and model):
        print("⚠️  LLM не налаштовано (.env: LLM_BASE_URL, LLM_MODEL) — використовую резервний парсер.", file=sys.stderr)
        use_llm = False
    if args.image and not use_llm:
        sys.exit("Для фото потрібна LLM з підтримкою зображень (vision).")

    mode, usage, parse_s, fallback, err = "rules", {}, 0.0, False, None
    if use_llm:
        try:
            recipe, usage, parse_s = parser_llm.call_llm(
                text=text, image_path=args.image, base_url=base_url, api_key=api_key, model=model
            )
            mode = "llm"
        except parser_llm.LLMError as e:
            err = str(e)
            print(f"⚠️  Помилка LLM: {e}", file=sys.stderr)
            if not text:
                sys.exit("Фото без LLM не розібрати. Спробуйте пізніше або введіть рецепт текстом.")
            print("    → резервний парсер без AI.", file=sys.stderr)
            fallback = True
    if mode == "rules":
        t0 = time.perf_counter()
        recipe = parser_rules.parse_recipe(text)
        parse_s = time.perf_counter() - t0
        if not recipe["sections"]:
            sys.exit("Не вдалося знайти інгредієнти.")

    n_unverified = parser_llm.verify_against_source(recipe, text) if (mode == "llm" and text) else 0

    # Форма: явно задана --from має пріоритет над знайденою в рецепті
    src = parse_pan(args.src) if args.src else pan_from_dict(recipe.get("source_pan"))
    if src is None:
        src = parse_pan(input("У рецепті не знайдено розмір форми. Введіть вихідний (напр. 20): "))
    else:
        print(f"Вихідна форма: {src}" + ("" if args.src else " (знайдено в рецепті)"))
    dst = parse_pan(args.to)
    coef = coefficients(src, dst, args.h1, args.h2)

    warnings = scale_recipe(recipe, coef)
    meta = {"mode": "LLM" if mode == "llm" else "резервний парсер (без AI)", "model": model if mode == "llm" else None,
            "parse_seconds": parse_s}
    md = render_markdown(recipe, src, dst, coef, warnings, meta)
    print()
    print(md)

    n_ing = sum(len(s["ingredients"]) for s in recipe["sections"])
    record = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "input": Path(args.file or args.image).name,
        "input_sha": sha,
        "input_type": "image" if args.image else "text",
        "mode": mode,
        "model": model if mode == "llm" else None,
        "fallback": fallback,
        "error": err,
        "from": str(src),
        "to": str(dst),
        "k_volume": round(coef.volume, 4),
        "k_surface": round(coef.surface, 4),
        "n_sections": len(recipe["sections"]),
        "n_ingredients": n_ing,
        "n_unverified": n_unverified,
        "n_warnings": len(warnings),
        "parse_seconds": round(parse_s, 2),
        "tokens_in": usage.get("prompt_tokens"),
        "tokens_out": usage.get("completion_tokens"),
    }
    p_in = float(os.environ.get("LLM_PRICE_IN_PER_M", 0) or 0)
    p_out = float(os.environ.get("LLM_PRICE_OUT_PER_M", 0) or 0)
    if mode == "llm":
        record["cost_usd"] = round(((record["tokens_in"] or 0) * p_in + (record["tokens_out"] or 0) * p_out) / 1e6, 6)

    if args.feedback:
        input("Перевірте результат (звірте кілька рядків, як робите зазвичай) і натисніть Enter… ")
        record["minutes_with_check"] = round((time.perf_counter() - t_start) / 60, 2)
        record["user_fixes"] = ask_int("Скільки рядків довелося виправити вручну? [0]: ")
        note = input("Коментар (необов'язково): ").strip()
        if note:
            record["user_note"] = note
    record["seconds_total"] = round(time.perf_counter() - t_start, 1)

    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
        print(f"Збережено: {args.output}")
    if not args.no_save:
        run_dir = evidence_log.EVIDENCE / "runs" / f"{datetime.now():%Y%m%d_%H%M%S}_{Path(args.file or args.image).stem}"
        run_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy(args.file or args.image, run_dir / ("input" + Path(args.file or args.image).suffix))
        (run_dir / "output.md").write_text(md, encoding="utf-8")
        record["run_dir"] = str(run_dir.relative_to(evidence_log.ROOT))
        evidence_log.append_run(record)
        print(f"📁 Доказ запуску: {record['run_dir']}  (лог: evidence/runs.jsonl)")


def cmd_stats(args):
    runs = evidence_log.load_runs()
    before = evidence_log.load_before()
    md = evidence_log.stats_markdown(runs, before)
    print(md)
    out = evidence_log.EVIDENCE / "stats.md"
    out.write_text(md, encoding="utf-8")
    print(f"Збережено: {out.relative_to(evidence_log.ROOT)}")
    if args.plot:
        p = evidence_log.plot(runs, before, evidence_log.EVIDENCE / "before_after.png")
        print(f"Графік: {p.relative_to(evidence_log.ROOT)}" if p else "Графік не побудовано (немає даних або matplotlib).")


def main():
    load_env()
    ap = argparse.ArgumentParser(description="Перерахунок рецепту торту на іншу форму (AI).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scale", help="перерахувати рецепт")
    s.add_argument("file", nargs="?", help="текстовий файл з рецептом (.txt/.md)")
    s.add_argument("--image", help="фото рецепту (потрібна vision-модель)")
    s.add_argument("--from", dest="src", help="вихідна форма: 20, d20, 20x30 (якщо нема в рецепті)")
    s.add_argument("--to", required=True, help="нова форма: 26, d26, 20x30")
    s.add_argument("--h1", type=float, help="висота торту за рецептом, см")
    s.add_argument("--h2", type=float, help="бажана висота торту, см")
    s.add_argument("--no-llm", action="store_true", help="без AI, лише регулярні вирази")
    s.add_argument("--feedback", action="store_true", help="заміряти час з перевіркою і записати к-сть виправлень")
    s.add_argument("-o", "--output", help="зберегти результат у .md")
    s.add_argument("--no-save", action="store_true", help="не записувати в evidence/")
    s.set_defaults(func=cmd_scale)

    st = sub.add_parser("stats", help="статистика для звіту (до/після)")
    st.add_argument("--plot", action="store_true", help="побудувати графік evidence/before_after.png")
    st.set_defaults(func=cmd_stats)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
