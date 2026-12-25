# Очередь разбора D:\ai-queue

Репозиторий: https://github.com/elips0675-web/Aiqueue (ветка `master`).

Локальная очередь: `feed.ps1` берёт входящие `.txt` из `inbox\`, запускает
OpenCode в режиме только чтения и раскладывает результат по папкам.

## Структура

- `agent-prompt.txt` — системный промт разбора (UTF-8 без BOM).
- `feed.ps1` — раздатчик очереди (UTF-8 с BOM, Windows PowerShell 5.1):
  межпроцессная блокировка `feed.lock` (занято дольше `-LockWaitSeconds`,
  по умолчанию 30 с → exit 75), запись `state.tsv` через `state.tsv.<PID>.tmp`,
  `-OnlyFile <имя>` обрабатывает только указанный файл `inbox\`, при повторе
  файла с тем же SHA-256 обновляет `file`/`updated_at`, а для уже успешного
  дубля добавляет строку-ссылку на существующие вердикт, промт и лог без
  повторного вызова OpenCode.
- `test-feed.ps1` — автотест очереди с подменным `opencode.cmd` (UTF-8 с BOM):
  синтаксис, `-SyncOnly`, маркеры и markdown-обёртка, `-` вместо промта,
  ветка `--file`, дубликат по SHA-256 (строка-ссылка), `-OnlyFile` и дубль в
  другом раунде без обработки чужих файлов, повтор после ошибки, занятый
  `feed.lock` (exit 75); работает во временном каталоге и не вызывает LLM.
- `opencode.jsonc` — проектный конфиг OpenCode: агент `queue-readonly` (только
  чтение для очереди), агент `google-ai` (браузерный MCP `browse` для «Режима
  ИИ Google» без API-ключей) и read-only MCP-сервер базы знаний `mcp-kb`
  (`D:/info-main/00-Общее/tools/mcp-kb-server.mjs`).
- `ui.py`, `start-ui.cmd` — локальный веб-интерфейс `http://127.0.0.1:8765/`:
  `/` — экран архива разборов (таблица, фильтры, модалки, форма сохранения,
  действия раунда и экспорт итога `ПРИНЯТЬ` в карантин), `/queue` — очередь и
  `state.tsv`. Оба экрана опрашивают `GET /api/job`. Корень по умолчанию
  `D:\ai-queue`, переопределяется переменной окружения `AI_QUEUE_ROOT`.
- `round.py` — тонкая CLI-обёртка над функциями `ui.py` (`save_round_prompt`,
  `start_round_run`, `round_result`, `save_round_analysis`): `step` сохраняет
  ответ Google в `Промты гугл\<N>\<base>.txt` и с `--run` запускает
  `feed.ps1`, `chat` показывает итог раунда, сохраняет анализ модели
  (`--model`, `--text-file`) и копирует промт/вердикт в буфер обмена
  (`--copy prompt|verdict`); буфер передаётся через PowerShell в UTF-8/Base64.
- `quarantine\` — карточки карантинного экспорта только итогов `ПРИНЯТЬ`
  (`<SHA-256 входа>.md`: дата, проект, раунд, SHA-256 входа, ссылка на
  `.verdict.txt`); повтор по SHA-256 отклоняется, `Анализ\` и внешние
  документы не изменяются (runtime, в git не входит).
- `inbox\` — входящие `.txt`; `done\` — успешно разобранные; `failed\` — ошибки.
- `verdicts\<BaseName>.verdict.txt`, `prompts\<BaseName>.google.txt` — результаты.
- `logs\` — полный лог вызова; `state.tsv` — статусы прогонов по SHA-256;
  `feed.lock` — только пока идёт `feed.ps1` (в git и снимок не входит).
- `Анализ\<ДДММГГ>\Проекты\<проект>\` — архив разборов: `Вход\` (исходные
  `.txt`), `Вердикт opencode\<N>\`, `Промты гугл\`, `Анализ ИИ чатов\Анализ <модель>\`;
  поддерживается плоская схема (во всех папках этапов одно базовое имя файла)
  и вложенные раунды: `Промты гугл\<N>\<base>.txt` (ответ Google),
  `Вердикт opencode\<N>\<base>.verdict.txt|.log|.google.txt`,
  `Анализ ИИ чатов\Анализ <модель>\<base>.txt`. Пустые файлы (0 байт) строку
  не создают. `ui.py` читает архив и синхронизирует в него вердикт, промт и лог
  из очереди; `queue-map.json` (runtime, в git не входит) связывает файл
  `inbox\` с проектом и раундом без угадывания по имени.
- `Что доделать.txt` — только открытые пункты; `Что сделано.txt` — журнал закрытых фактов.

## Запуск и проверка

```powershell
# интерфейс: архив разборов (/) и очередь (/queue) на http://127.0.0.1:8765/
D:\ai-queue\start-ui.cmd

# только зарегистрировать новые файлы из inbox\ в state.tsv
powershell -NoProfile -ExecutionPolicy Bypass -File D:\ai-queue\feed.ps1 -SyncOnly

# полный разбор inbox\
powershell -NoProfile -ExecutionPolicy Bypass -File D:\ai-queue\feed.ps1

# синтаксис feed.ps1
[System.Management.Automation.Language.Parser]::ParseFile('D:\ai-queue\feed.ps1', [ref]$null, [ref]$errors)

# автотест очереди (временный каталог, подменный opencode.cmd, без LLM)
powershell -NoProfile -ExecutionPolicy Bypass -File D:\ai-queue\test-feed.ps1

# синтаксис интерфейса и CLI раундов
python -m py_compile D:\ai-queue\ui.py D:\ai-queue\round.py

# CLI раунда: сохранить ответ Google, запустить OpenCode и показать итог
python D:\ai-queue\round.py --root D:\ai-queue step --project "Ai queue" --round 2 --base 2 --text-file answer.txt --run
python D:\ai-queue\round.py --root D:\ai-queue chat --project "Ai queue" --round 1 --base 1 --copy prompt
python D:\ai-queue\round.py --root D:\ai-queue chat --project "Ai queue" --round 1 --base 1 --model deepseek --text-file analysis.txt
```

API интерфейса (локально, `127.0.0.1`): `GET /api/archive` — строки архива
(плоские и раунды: `round`, `input`, `opencode`, `prompt`, `models`),
`GET /api/job` — фоновая задача `{id, running, mode, started_at, finished_at,
output, project, dateKey, round, base, file, result}`. Все `POST` требуют
`Content-Type: application/json` (иначе 415), тело не больше 5 МБ (иначе 413);
переданный `Origin` допускается только `http://127.0.0.1:8765` или
`http://localhost:8765` (иначе 403).

- `POST /api/archive/save` (`project`, `slug`, `text`, `run`) — сохранить `.txt`
  в `Анализ\<ДДММГГ>\Проекты\<проект>\Вход` и `inbox\`, затем `state.tsv`:
  `run: false` → синхронно `feed.ps1 -SyncOnly`, ответ 200; `run: true` →
  фоновая задача `feed.ps1` + `sync_archive_from_queue()`, ответ 202
  `{job_id, message}`; если задача уже идёт — 409.
- `POST /api/round/prompt` (`project`, `dateKey?`, `round`, `base?`, `text`, `run?`) —
  сохранить ответ Google в `Промты гугл\<N>\<base>.txt` (по умолчанию
  `base = N`): 200, а при `run: true` — фоновый запуск этого раунда
  (`/api/round/run`), ответ 202/409.
- `POST /api/round/analysis` (`project`, `dateKey?`, `round?`, `base?`, `model`,
  `text`) — сохранить анализ модели в
  `Анализ ИИ чатов\Анализ <модель>\<base>.txt`; модель `deepseek|qwen|kimi|claude`.
- `POST /api/round/run` (`project`, `dateKey?`, `round`, `base?`) — положить
  `Промты гугл\<N>\<base>.txt` в `inbox\` (запись в `queue-map.json`),
  запустить `feed.ps1 -OnlyFile <файл>` фоново и разложить результат в
  `Вердикт opencode\<N>\`: `.verdict.txt`, `.log`, `.google.txt`; 202/409.
- `POST /api/round/next` (`project`, `dateKey?`, `fromRound?`, `text`, `run?`) —
  сохранить ответ Google в `Промты гугл\<N+1>\<N+1>.txt` (следующий раунд).
- `POST /api/quarantine/export` (`project`, `dateKey?`, `round?`, `base`,
  `confirm: true`) — карточка карантина
  `quarantine\<SHA-256 входа>.md` только для вердикта `ПРИНЯТЬ` (ссылка на
  `.verdict.txt`, дата, проект, раунд, SHA-256 входа); без `confirm: true` —
  400, не `ПРИНЯТЬ` — 400, повтор по SHA-256 — 409 без новой карточки.
- `GET /api/state`, `POST /api/save`, `POST /api/run` — очередь: `run: true` и
  `/api/run` работают так же фоново (202/409), `run: false` синхронно
  регистрирует файл (200). Пока задача идёт, второй запуск получает 409.
- `GET /api/file?path=...` — файлы из `verdicts\`, `prompts\`, `logs\`,
  `done\`, `inbox\`, `failed\`.
- Сохранение файлов, `next_filename()` и синхронизация архива защищены
  общей блокировкой `SAVE_LOCK`; состояние фоновой задачи — `JOB_LOCK`.
  Задача одна за раз; её исключение не оставляет `running=true` и попадает в
  `output`.

По умолчанию запускается `opencode run --agent queue-readonly --model opencode/deepseek-v4.1-flash-free`
без `--auto`; агент `queue-readonly` запрещает запись, shell и выход за пределы каталога.
База знаний проверяется через read-only MCP-сервер `mcp-kb` (инструменты
`search_docs`, `get_doc`, `list_docs`, `related_docs`, `check_project`); в
`===GOOGLE_PROMPT===` агент передаёт только пути/заголовки документов и вопросы
без больших цитат из базы. Если сервер недоступен, агент пишет «поиск по базе
не вызывался».

Без ключей и без `ui.py`: агент `google-ai` (`opencode run --agent google-ai
--model opencode/deepseek-v4.1-flash-free "..."`) работает с «Режимом ИИ
Google» через глобальный браузерный MCP `browse` в реальном Chrome
(`tools.browse.*`). Прямой адрес `https://www.google.com/aimode/` в регионе
отдаёт 404, поэтому агент открывает `https://www.google.com/`, нажимает кнопку
«Режим ИИ», вводит вопрос в поле «Спросите Google» и читает ответ (итоговый
URL содержит `udm=50`). Запись, shell, webfetch и выход за каталог агенту
запрещены; `queue-readonly` не изменён.

## Ведение документации

Правило: один источник правды без дублей.

- Правила и команды — в `README.md` (этот файл).
- Открытые задачи по скрипту — в `Что доделать.txt`.
- Закрытые факты с доказательством — в `Что сделано.txt`.
- Статусы прогона входных `.txt` — только в `state.tsv`; каждый входной файл
  не дублируется в бэклоге и журнале.

Формат бэклога: `- [ ] P1.001 — <короткая задача> | доказательство: <команда или файл>`.
В шапке `Что доделать.txt` — дата среза и счётчик `открыто / закрыто`; закрытые
пункты в бэклоге не копятся. Формат журнала: `ДД.ММ.ГГГГ — ID — короткий факт (доказательство)`.

Ритуал закрытия пункта:

1. Сначала зелёная проверка: `[System.Management.Automation.Language.Parser]::ParseFile`
   и `test-feed.ps1` (проверка очереди: снимает markdown-обёртку и проверяет
   маркеры); для `ui.py` — `python -m py_compile ui.py` и HTTP-проверки без
   вызова LLM (коды 200/202/400/403/404/409/413 и `/api/job`, временные
   артефакты удаляются, `state.tsv` восстанавливается).
2. Затем перенос пункта из `Что доделать.txt` в верх `Что сделано.txt` с датой,
   ID, фактическим выводом команды и проверкой.
3. Пункт удаляется из `Что доделать.txt` целиком, счётчик в его шапке пересчитывается.
4. Критерии приёмки не пишутся в прошедшем времени до реального выполнения
   и вывода команды (урок инцидента AG-2026-003).
