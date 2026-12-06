"""Журнал запусків (evidence/runs.jsonl) і статистика для звіту."""
import csv
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # папка mkr1/
EVIDENCE = ROOT / "evidence"
LOG_PATH = EVIDENCE / "runs.jsonl"
BEFORE_PATH = EVIDENCE / "before.csv"


def append_run(record, path=LOG_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_runs(path=LOG_PATH):
    if not path.exists():
        return []
    runs = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            runs.append(json.loads(line))
    return [r for r in runs if not r.get("test")]


def load_before(path=BEFORE_PATH):
    """CSV: date,recipe,from,to,minutes,errors — ручні заміри «до»."""
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("minutes") or "").strip()]
    return rows


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def _f(x, fmt="{:.1f}", dash="—"):
    return dash if x is None else fmt.format(x)


def stats_markdown(runs, before):
    n = len(runs)
    llm = [r for r in runs if r.get("mode") == "llm"]
    fb = [r for r in runs if r.get("fallback")]
    checked = [r for r in runs if r.get("minutes_with_check") is not None]
    ings = sum(r.get("n_ingredients", 0) for r in checked)
    fixes = sum(r.get("user_fixes", 0) for r in checked)
    tok_in = _mean([r.get("tokens_in") for r in llm])
    tok_out = _mean([r.get("tokens_out") for r in llm])
    cost = _mean([r.get("cost_usd") for r in llm])

    L = ["## Статистика використання (з evidence/runs.jsonl)", ""]
    L += ["| Показник | Значення |", "|---|---|"]
    L.append(f"| Запусків усього | {n} |")
    L.append(f"| Різних рецептів | {len({r.get('input_sha') for r in runs})} |")
    if runs:
        L.append(f"| Період | {runs[0]['ts'][:10]} — {runs[-1]['ts'][:10]} |")
    L.append(f"| Розбір через LLM / резервний парсер | {len(llm)} / {n - len(llm)} |")
    L.append(f"| Автоматичний перехід на резервний парсер (збій API) | {len(fb)} |")
    L.append(f"| Середній час розбору LLM, с | {_f(_mean([r.get('parse_seconds') for r in llm]))} |")
    L.append(f"| Середні токени (вхід / вихід) | {_f(tok_in, '{:.0f}')} / {_f(tok_out, '{:.0f}')} |")
    L.append(f"| Вартість одного прогону, $ | {_f(cost, '{:.5f}')} |")
    L.append(f"| Непідтверджених кількостей (⚠️) усього | {sum(r.get('n_unverified', 0) for r in runs)} |")
    if checked:
        L.append(f"| Запусків з ручною перевіркою | {len(checked)} |")
        L.append(f"| Виправлень вручну / інгредієнтів | {fixes} / {ings} ({100 * fixes / max(ings, 1):.1f}%) |")

    before_min = _mean([float(r["minutes"]) for r in before])
    before_err = _mean([float(r["errors"]) for r in before if (r.get("errors") or "").strip()])
    after_min = _mean([r["minutes_with_check"] for r in checked])
    after_err = _mean([r.get("user_fixes", 0) for r in checked])
    L += ["", "## До / після", "", "| Показник | До AI | Після AI |", "|---|---|---|"]
    L.append(f"| Кількість замірів | {len(before)} | {len(checked)} |")
    L.append(f"| Час на один рецепт, хв (з перевіркою) | {_f(before_min)} | {_f(after_min)} |")
    L.append(f"| Помилок / виправлень на рецепт | {_f(before_err)} | {_f(after_err)} |")
    if before_min and after_min is not None:
        L.append(f"| Економія часу | — | {100 * (1 - after_min / before_min):.0f}% |")
    L.append(f"| Вартість одного прогону | 0 | {_f(cost, '${:.5f}', '0 / н.д.')} |")
    return "\n".join(L) + "\n"


def plot(runs, before, out_path):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    checked = [r for r in runs if r.get("minutes_with_check") is not None]
    if not checked and not before:
        return None
    fig, ax = plt.subplots(figsize=(8, 4))
    if before:
        ax.plot(range(1, len(before) + 1), [float(r["minutes"]) for r in before], "o-", color="#c0504d", label="До AI (вручну)")
    if checked:
        ax.plot(range(1, len(checked) + 1), [r["minutes_with_check"] for r in checked], "o-", color="#4f81bd", label="Після AI (з перевіркою)")
    ax.set_xlabel("Рецепт №")
    ax.set_ylabel("Хвилин на перерахунок")
    ax.set_ylim(bottom=0)
    from matplotlib.ticker import MaxNLocator
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.grid(alpha=0.3)
    ax.legend()
    ax.set_title("Час перерахунку рецепту: до і після")
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path
