# WB-проект: поиск и запуск товара (Wildberries, AM-кабинет, FBS, белый ввоз)

Одна страница: как устроен проект и как им пользоваться. Версия 1.0 (2026-11-02). Пороги, даты, бюджеты — `config/project.yaml`. Правила — `CLAUDE.md`, сценарий анализа — `/analiz`,
текущее решение — `PROJECT_STATE.md` и `python -m src.wb decide`.

## 9 команд (всё остальное — внутри них)
```bash
.venv/Scripts/python.exe -m src.wb status        # все источники: работает ли, сколько осталось, свежесть данных
.venv/Scripts/python.exe -m src.wb fbs-check     # полный ли свежий месяц в Saleflow (fbs=1) — 2 запроса
.venv/Scripts/python.exe -m src.wb collect       # докачать ниши из очереди (стоп при запасе Saleflow 50)
.venv/Scripts/python.exe -m src.wb screen        # все ниши → сегменты → копилка → мастер-список (0 запросов)
.venv/Scripts/python.exe -m src.wb check "запрос" --sid 1142   # живая выдача + ниша изнутри + строка мастер-списка
.venv/Scripts/python.exe -m src.wb analyze 1142 --query "петличный микрофон" --yuan-kw "领夹,麦克风"   # ДОСЬЕ: все источники проекта
.venv/Scripts/python.exe -m src.wb analyze --top 10   # досье по 10 лучшим кандидатам + сводка
.venv/Scripts/python.exe -m src.wb decide        # решение по товару + срок цикла поиска (go/no-go)
.venv/Scripts/python.exe -m src.wb daily         # самообучение: СПП, новички, прогнозы против факта
.venv/Scripts/python.exe -m src.wb selftest      # сквозная проверка проекта (офлайн, 0 запросов)
```

## Полное покрытие рынка (26.11) — главное правило
Новую нишу не называем, пока не проверены **все** ниши (кроме одежды, обуви, белья, магнитов): `python -m src.wb coverage` → «проверено N из M».
Сбор: `python -m src.wb collect --subjects`, затем каждый день `python -m src.wb collect --full` (≤ 450 запросов, продолжает с места остановки).
Пошагово — CLAUDE.md, раздел «С новым токеном Saleflow». Ответы пользователю — по-армянски.

## Excel по всем нишам (27.11)
`python -m src.wb excel` (или агент `excel-reporter`) → `reports/WB_<месяц>_<дата>.xlsx` и копия `wb.xlsx` в Google Drive (`config/project.yaml → excel.drive_dir`, нужен Google Drive for Desktop). Листы: ամփոփում · все ниши · сезонность (13 месяцев) · сегменты · монополия · документы · досье · источники. Нет данных — «—», не 0; `--check` пересчитывает выборку из сырых файлов.

## Как идёт работа
1. `status` → если Saleflow ❌ 401 — перевыпустить токен (saleflow.pro → в конфиг Claude Desktop и `.env`, не в чат).
2. `collect` → `screen` → `reports/niche_master_<дата>.md` (все ниши со статусами) и `reports/niche_pool_<дата>.md` (сегменты).
3. По кандидатам — `/analiz` (уникальность через Exa → живая выдача → ¥ 1688 → экономика → решение).
4. Решение только через `src.decision`; цикл поиска кончается датой `discovery_until` в `config/decision_current.yaml`.
5. Дальше: КП → образец → тестовая партия 50–100 → живая карточка → kill-критерии (`config/launch.yaml`).

## Источники (выбор инструмента — таблица в `CLAUDE.md`)
| Что | Чем | Лимит |
|---|---|---|
| Рынок WB, ниши, карточки, живая выдача | Saleflow (данные MPSTATS), `src/saleflow_stdio.py`: fbs=1, кэш 24 ч, сырой JSON в `data/raw/saleflow/` | 500/день, резерв 50 |
| Наши комиссии, тарифы, выкуп, воронка | WB Seller API (`src/wb_seller.py`, `src/wb_facts.py`), только чтение | 1 запрос/мин |
| СПП конкурентов | Evirma (`src/evirma.py`) | бесплатно |
| Цены 1688, Amazon | Bright Data (`src/brightdata_client.py`) | стоп при 100 |
| Тренды, законы, ЧЗ | Exa | бесплатно |

## Ядро кода (`src/`)
| Группа | Модули |
|---|---|
| Вход | `wb` |
| Данные | `saleflow_stdio`, `datastore`, `catalog`, `outliers`, `niche_requirements` |
| Отбор | `niche_all` (все ниши), `screen_white` (сегменты), `niche_pool` (копилка), `niche_inside`, `niche_deep` |
| Проверка идеи | `radar` (живая выдача), `product_deep` (жалобы), `brightdata_client`, `spec_find`, `global_variants` |
| Экономика | `unit_econ` (am_fbs), `white_import`, `commission`, `evirma`, `monte_carlo`, `budget_sim` |
| Решение и обучение | `decision`, `learning` |
| Запуск и слежка | `brush_report`, `brush_watch`, `tg`, `bot_actions`, `wb_seller`, `wb_facts`, `mkt`, `gallery_research`, `wb_card` |
Остальное в `src/` — вспомогательное для старых сценариев; `src/archive/` — снимки по старым моделям (не для решений).
Тесты: `python -m unittest discover -s tests` (после любых правок расчётов).

## Правила, которые не меняются
Запрет — только магниты (ЧЗ, документы, электроника — с пометкой «оформить»). Экономика — при СПП 18 / 10 / 0 %.
Цифра без источника — «—». Деньги, письма, цены в кабинете, публикации — только после «да» пользователя.
Ключи — только в `.env`; никогда в чат, отчёты и git.
