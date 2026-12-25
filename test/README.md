# Папка `test` — снимок `D:\ai-queue` для внешнего AI-анализа

Самодостаточный срез очереди `D:\ai-queue` для разбора в веб-чатах без доступа
к диску. Срез: **25.12.2026**. Репозиторий:
https://github.com/elips0675-web/Aiqueue (ветка `master`). В `Что доделать.txt`
открытых пунктов нет (все P1.011–P1.014 и P2.001–P2.002 закрыты).

| Файл | Что внутри |
|---|---|
| `01-context.txt` | Назначение, архитектура, проверенные факты, особенности и вопросы аудитору |
| `02-structure.txt` | Структура проекта, размеры, SHA-256, BOM и строки файлов |
| `03-feed.txt` | `feed.ps1` и автотест `test-feed.ps1` целиком |
| `04-ui.txt` | `ui.py`, `start-ui.cmd` и `round.py` целиком |
| `05-agent-config.txt` | `agent-prompt.txt` и `opencode.jsonc` целиком |
| `06-docs.txt` | `README.md`, `Что доделать.txt`, `Что сделано.txt`, `.gitignore` |
| `ALL-IN-ONE.txt` | Всё перечисленное одним файлом для одного вложения |
| `snapshot-manifest.json` | Машинное описание снимка: источники, исключения, покрытие, выходы и SHA-256 |
| `compact/` | Компактный вариант на 3 файла: `01-context.txt`, `02-code.txt`, `03-config-docs.txt` |

Рядом лежит `deepseek_архив разборов.html` — исходный HTML-макет экрана архива
(демо-данные, кнопки-заглушки). В сборку снимка он не входит; рабочий экран
реализован в `ui.py`.

## Как пользоваться

1. Загрузить `ALL-IN-ONE.txt` (один файл) или `01-context.txt`, а затем
   нужные файлы `02`–`06`.
2. Если в чате лимит на число вложений — загрузить три файла из `compact/`:
   контекст, код и конфигурацию/документацию.
3. Вопросы для аудита перечислены в конце `01-context.txt`.

## Что в снимок не входит

- `.git/` и служебные файлы git.
- Runtime-данные: содержимое `inbox/`, `done/`, `failed/`, `verdicts/`,
  `prompts/`, `logs/`, `quarantine/`, строки `state.tsv` (сейчас `done/`,
  `verdicts/`, `logs/` — по 1 файлу, `inbox/`, `failed/`, `prompts/`,
  `quarantine/` пусты, в `state.tsv` 1 строка данных), `queue-map.json`,
  `feed.lock`, `state.tsv.*.tmp`, `__pycache__/`.
- Архив разборов `Анализ/` (рабочие `.txt` проектов, включая `Ai queue`;
  исключён и в `.gitignore`).
- Секреты и `.env` (в проекте их нет).
- Прочие файлы вне источников из `snapshot-manifest.json` (`tools/`,
  посторонние `.txt` в корне — они перечислены в `excluded[]`).

## Как обновить и проверить

Файл `01-context.txt` правится вручную. Остальные файлы снимка пересобираются
из исходников одной командой из `D:\ai-queue`:

```powershell
python -B tools\build-test-snapshot.py
python -B tools\build-test-snapshot.py --check
```

Скрипт заново пишет `02-structure.txt`, `03-feed.txt`, `04-ui.txt`,
`05-agent-config.txt`, `06-docs.txt`, `ALL-IN-ONE.txt`, `snapshot-manifest.json`
и `compact/01..03`, беря текущие файлы проекта и дату среза. Файлы снимка
сохраняются в UTF-8 без BOM; `--check` побайтово сверяет все выходы с
пересборкой, проверяет целостность (обрыв, пустой блок, незакрытый код) и
лишние файлы прошлой нарезки, ничего не записывая.

Формат повторяет снимок базы Info `D:\info-main\00-Общее` (`build-snapshot.mjs`):
срезы с разделителями `===== FILE: ... =====`, `ALL-IN-ONE.txt`, `compact/`,
`README.md` и `snapshot-manifest.json`.
