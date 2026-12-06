# Докази використання

| Файл / папка | Як з'являється |
|---|---|
| `runs.jsonl` | автоматично, рядок на кожен запуск `scale_cake.py scale` |
| `runs/<дата>_<рецепт>/input.*`, `output.md` | автоматично: вхідний рецепт і результат |
| `before.csv` | вручну: заміри часу **до** AI (`date,recipe,from,to,minutes,errors`) |
| `stats.md`, `before_after.png` | `python solution/scale_cake.py stats --plot` |
| `screenshots/` | вручну: скріншоти терміналу, фото торта |
