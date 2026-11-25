# Журнал решений (пишется после каждого шага /pipeline)
| Дата | Решение | Цифры | Итог |
|------|---------|-------|------|
| 2026-11-25 | Проект перестроен по образцу setup_wb_project_v2: агент skeptic, /pipeline, скиллы, шлюз skeptic в decision.py | тесты 43 OK | кисти 437: этап «образец», skeptic не запускался |
| 2026-11-25 | Добавлены config/limits.yaml, правило пробной партии ≤ 20 % (decision.trial_batch_ok), «Первый запуск» в /pipeline, тревоги wb-analyst, шаблон блока ниши | тесты 64 OK, selftest 7/7 | кисти 437: WATCHLIST, skeptic и КП ждут |
