# Журнал решений (пишется после каждого шага /pipeline)
| Дата | Решение | Цифры | Итог |
|------|---------|-------|------|
| 2026-11-25 | Проект перестроен по образцу setup_wb_project_v2: агент skeptic, /pipeline, скиллы, шлюз skeptic в decision.py | тесты 43 OK | кисти 437: этап «образец», skeptic не запускался |
| 2026-11-25 | Добавлены config/limits.yaml, правило пробной партии ≤ 20 % (decision.trial_batch_ok), «Первый запуск» в /pipeline, тревоги wb-analyst, шаблон блока ниши | тесты 64 OK, selftest 7/7 | кисти 437: WATCHLIST, skeptic и КП ждут |
| 2026-11-26 | Починка и уборка: дубль Saleflow в .mcp.json и daily.yml (src.cloud_daily нет) удалены; лимит пробной партии 35 % + проверка в decision.py; 17 модулей → src/archive; wb-analyst под текущий товар; /reshenie; тест-сторож ссылок | тесты OK, selftest 7/7 | цикл поиска истёк 09.11 → /reshenie; Saleflow 401 с 02.11 — нужен новый токен |
