#!/usr/bin/env python3
"""Сборка снимка D:\\ai-queue в test\\ для внешнего AI-анализа (stdlib).

Сделано по образцу снимка базы Info (`D:\\info-main\\00-Общее\\tools\\build-snapshot.mjs`):
тематические срезы с разделителями `===== FILE: ... =====`, `ALL-IN-ONE.txt`,
`compact/`, `README.md` и машинный `snapshot-manifest.json`; `--check` побайтово
сверяет уже собранный снимок и целостность файлов, ничего не записывая.

01-context.txt правится вручную; остальные файлы снимка пересобираются из
исходников. Все файлы пишутся в UTF-8 без BOM с переводами строк LF.
"""
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from pathlib import Path
import json
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
TEST = ROOT / "test"
COMPACT = TEST / "compact"

SEPARATOR = "=" * 78
GENERATOR = "tools/build-test-snapshot.py"

PROJECT_FILES = [
    ".gitignore",
    "README.md",
    "agent-prompt.txt",
    "feed.ps1",
    "test-feed.ps1",
    "opencode.jsonc",
    "start-ui.cmd",
    "ui.py",
    "round.py",
    "Что доделать.txt",
    "Что сделано.txt",
]

RUNTIME_DIRS = [
    ("inbox", "runtime: входящие .txt"),
    ("done", "runtime: успешно разобранные входные .txt"),
    ("failed", "runtime: входные .txt с ошибкой"),
    ("verdicts", "runtime: вердикты по SHA-256"),
    ("prompts", "runtime: промты для Google-режима"),
    ("logs", "runtime: полные логи вызовов"),
    ("quarantine", "runtime: карточки карантинного экспорта итогов ПРИНЯТЬ"),
]

EXCLUDED_POLICY = [
    {"path": "test/**", "reason": "каталог сборки снимка и его выходы"},
    {"path": ".git/**", "reason": "служебные файлы git"},
    *({"path": name + "/**", "reason": reason} for name, reason in RUNTIME_DIRS),
    {"path": "state.tsv", "reason": "runtime: статусы прогонов по SHA-256"},
    {"path": "state.tsv.*.tmp", "reason": "runtime: временный 파일 записи state.tsv"},
    {"path": "queue-map.json", "reason": "runtime: связь файл inbox → проект и раунд"},
    {"path": "feed.lock", "reason": "runtime: блокировка запущенного feed.ps1"},
    {"path": "__pycache__/**", "reason": "кэш Python"},
    {"path": "tools/**", "reason": "инструмент сборки снимка, не содержание очереди"},
    {"path": "Анализ/**", "reason": "архив разборов проектов: не входит в снимок очереди"},
]


def read_norm(relative: str) -> str:
    """Текст файла проекта: без BOM, с LF и одним завершающим переводом строки."""
    raw = (ROOT / relative).read_bytes().decode("utf-8-sig")
    return raw.replace("\r\n", "\n").replace("\r", "\n").rstrip() + "\n"


def write_norm(path: Path, text: str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.replace("\r\n", "\n").encode("utf-8")
    path.write_bytes(data)
    return len(data)


def run_git(*args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    except OSError:
        return None


def git_branch() -> str:
    out = run_git("symbolic-ref", "--short", "HEAD")
    if out is not None and out.returncode == 0 and out.stdout.strip():
        return out.stdout.strip()
    return "master"


def today() -> str:
    return datetime.now().strftime("%d.%m.%Y")


def today_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def estimate_tokens(text: str) -> int:
    """Та же эвристика, что в снимке Info: кириллица/2.2 + прочее/3.6."""
    cyrillic = len(re.findall(r"[\u0400-\u04FF]", text))
    other = max(0, len(text) - cyrillic)
    return int(round(cyrillic / 2.2 + other / 3.6))


def file_meta(relative: str) -> dict:
    p = ROOT / relative
    raw = p.read_bytes()
    text = raw.decode("utf-8-sig")
    lines = text.replace("\r\n", "\n").count("\n")
    if not text.endswith("\n"):
        lines += 1
    return {
        "rel": relative,
        "bytes": len(raw),
        "bom": raw.startswith(b"\xef\xbb\xbf"),
        "lines": lines,
        "sha256": sha256(raw).hexdigest(),
    }


def section_file(relative: str) -> str:
    return "===== FILE: " + relative + " =====\n\n" + read_norm(relative)


def group_body(title: str, files: list[str], stamp: str, note: str | None = None) -> str:
    lines = ["# " + title, "", stamp, ""]
    if note:
        lines += [note, ""]
    lines += ["Состав (" + str(len(files)) + "):"]
    lines += ["- `" + rel + "`" for rel in files]
    lines.append("")
    lines.append("")
    body = "\n\n".join(section_file(rel) for rel in files)
    return "\n".join(lines) + body.rstrip() + "\n"


def build_structure() -> str:
    date = today()
    branch = git_branch()
    git_line = "Ветка git: `" + branch + "`."

    lines = [
        "# Структура снимка D:\\ai-queue",
        "",
        "Срез: " + date + ". " + git_line,
        "",
        "## Файлы проекта (" + str(len(PROJECT_FILES)) + ")",
        "",
        "| Файл | Байт | Строк | BOM | SHA-256 |",
        "|---|---:|---:|---|---|",
    ]
    for rel in PROJECT_FILES:
        meta = file_meta(rel)
        lines.append(
            "| `{rel}` | {bytes} | {lines} | {bom} | `{sha}` |".format(
                rel=meta["rel"],
                bytes=meta["bytes"],
                lines=meta["lines"],
                bom="да" if meta["bom"] else "нет",
                sha=meta["sha256"],
            )
        )

    lines += ["", "## Служебные файлы", ""]
    if (ROOT / GENERATOR).exists():
        meta = file_meta(GENERATOR)
        lines.append(
            "- `{rel}` — {bytes} байт, {lines} строк, BOM: {bom} "
            "(генератор снимка, в тела файлов не входит)".format(
                rel=meta["rel"], bytes=meta["bytes"], lines=meta["lines"],
                bom="да" if meta["bom"] else "нет",
            )
        )
    else:
        lines.append("- генератор снимка отсутствует")
    lines.append("- `test/01-context.txt` — ручная проза контекста (в структуру не входит)")
    lines.append("- `test/snapshot-manifest.json` — машинное описание снимка")
    lines += ["", "## Runtime-данные (в снимок не входят)", ""]
    for name, _reason in RUNTIME_DIRS:
        p = ROOT / name
        if p.is_dir():
            files = [x for x in p.rglob("*") if x.is_file()]
            lines.append("- `" + name + "/` — " + ("пусто" if not files else f"{len(files)} файл(ов)"))
        else:
            lines.append("- `" + name + "/` — отсутствует")
    state = ROOT / "state.tsv"
    if state.exists():
        meta = file_meta("state.tsv")
        state_lines = (ROOT / "state.tsv").read_bytes().decode("utf-8-sig").splitlines()
        lines.append(
            "- `state.tsv` — {bytes} байт, BOM: {bom}, строк: {lines} "
            "(только шапка, строк данных: {data})".format(
                bytes=meta["bytes"],
                bom="да" if meta["bom"] else "нет",
                lines=meta["lines"],
                data=max(0, len([x for x in state_lines if x.strip()]) - 1),
            )
        )
        lines.append("  Шапка: `" + (state_lines[0] if state_lines else "") + "`")
    else:
        lines.append("- `state.tsv` — отсутствует")
    lock = ROOT / "feed.lock"
    lines.append(
        "- `feed.lock` — " + (
            "отсутствует (очередь не запущена)" if not lock.exists()
            else f"присутствует ({lock.stat().st_size} байт; feed.ps1 запущен или не закрыт)"
        )
    )

    lines += ["", "## Архив разборов (Анализ/, в снимок не входит)", ""]
    analysis = ROOT / "Анализ"
    if not analysis.is_dir():
        lines.append("- `Анализ/` — отсутствует")
    else:
        date_dirs = sorted((p for p in analysis.iterdir() if p.is_dir()), key=lambda p: p.name)
        if not date_dirs:
            lines.append("- `Анализ/` — пусто")
        for date_dir in date_dirs:
            lines.append("- `Анализ/" + date_dir.name + "/`")
            projects_dir = date_dir / "Проекты"
            if not projects_dir.is_dir():
                lines.append("  - `Проекты/` — отсутствует")
                continue
            projects = sorted((p for p in projects_dir.iterdir() if p.is_dir()), key=lambda p: p.name)
            for project in projects:
                files = [f for f in project.rglob("*") if f.is_file()]
                lines.append(
                    "  - `Проекты/" + project.name + "/` — файлов: " + str(len(files))
                )
                subdirs = sorted(
                    (p.relative_to(project).as_posix() for p in project.rglob("*") if p.is_dir()),
                )
                for rel in subdirs:
                    lines.append("    - `" + rel + "/`")

    lines += [
        "",
        "## Файлы снимка `test/`",
        "",
        "- `README.md` — описание снимка, таблица файлов и порядок обновления",
        "- `01-context.txt` — контекст, архитектура, проверки, вопросы аудитору",
        "- `02-structure.txt` — этот файл",
        "- `03-feed.txt` — `feed.ps1` и автотест `test-feed.ps1`",
        "- `04-ui.txt` — `ui.py`, `start-ui.cmd`, `round.py`",
        "- `05-agent-config.txt` — `agent-prompt.txt`, `opencode.jsonc`",
        "- `06-docs.txt` — `README.md`, `Что доделать.txt`, `Что сделано.txt`, `.gitignore`",
        "- `ALL-IN-ONE.txt` — всё одним файлом",
        "- `snapshot-manifest.json` — источники, исключения, покрытие, выходы и SHA-256",
        "- `compact/01-context.txt` — копия контекста",
        "- `compact/02-code.txt` — `feed.ps1`, `test-feed.ps1`, `ui.py`, `start-ui.cmd`, `round.py`",
        "- `compact/03-config-docs.txt` — конфиг, промт и документация",
        "",
        "Runtime-папки и `state.tsv` в снимок не включены (только описание выше).",
        "",
    ]
    return "\n".join(lines)


def build_all_in_one(stamp: str, names: list[str], sources: dict[str, str]) -> str:
    header = [
        "# D:\\ai-queue — ALL-IN-ONE для AI-анализа",
        "",
        stamp,
        "",
        "Внутри: контекст, структура, feed.ps1 и test-feed.ps1, ui.py + start-ui.cmd + round.py,"
        " agent-prompt.txt + opencode.jsonc, README.md + планы/журнал + .gitignore.",
        "Файлы разделены, чтобы каждый был понятен.",
        "",
        "Состав:",
    ] + ["- " + name for name in names]
    parts = []
    for name in names:
        content = sources[name].rstrip("\n")
        parts.append(SEPARATOR + "\n" + name + "\n" + SEPARATOR + "\n\n" + content)
    return "\n".join(header) + "\n\n" + "\n\n".join(parts) + "\n"


def output_entry(file: str, kind: str, text: str, documents: int | None) -> dict:
    data = text.encode("utf-8")
    return {
        "file": file,
        "kind": kind,
        "documents": documents,
        "chars": len(text),
        "tokens": estimate_tokens(text),
        "sha256": sha256(data).hexdigest(),
    }


def build_outputs() -> tuple[dict[str, str], dict]:
    """Возвращает Map «имя файла → текст» и данные манифеста (без его текста)."""
    context_path = TEST / "01-context.txt"
    if not context_path.exists():
        raise SystemExit("нет test/01-context.txt — сначала создайте контекст")
    read_norm("test/01-context.txt")

    date = today()
    stamp = "Срез: " + date + "."

    outputs: dict[str, str] = {}
    outputs["01-context.txt"] = read_norm("test/01-context.txt")
    outputs["02-structure.txt"] = build_structure()
    outputs["03-feed.txt"] = group_body(
        "Раздатчик очереди feed.ps1 и автотест test-feed.ps1",
        ["feed.ps1", "test-feed.ps1"], stamp,
    )
    outputs["04-ui.txt"] = group_body(
        "Локальный веб-интерфейс и CLI раундов",
        ["ui.py", "start-ui.cmd", "round.py"], stamp,
    )
    outputs["05-agent-config.txt"] = group_body(
        "Системный промт и конфиг OpenCode", ["agent-prompt.txt", "opencode.jsonc"], stamp,
    )
    outputs["06-docs.txt"] = group_body(
        "Документация, планы и журнал",
        ["README.md", "Что доделать.txt", "Что сделано.txt", ".gitignore"],
        stamp,
    )

    names = [
        "01-context.txt",
        "02-structure.txt",
        "03-feed.txt",
        "04-ui.txt",
        "05-agent-config.txt",
        "06-docs.txt",
    ]
    outputs["ALL-IN-ONE.txt"] = build_all_in_one(stamp, names, outputs)

    # Компактный вариант: 3 файла
    outputs["compact/01-context.txt"] = outputs["01-context.txt"]
    outputs["compact/02-code.txt"] = group_body(
        "Компакт: код очереди (feed.ps1, test-feed.ps1, ui.py, start-ui.cmd, round.py)",
        ["feed.ps1", "test-feed.ps1", "ui.py", "start-ui.cmd", "round.py"], stamp,
    )
    outputs["compact/03-config-docs.txt"] = group_body(
        "Компакт: конфиг, промт и документация",
        ["agent-prompt.txt", "opencode.jsonc", "README.md",
         "Что доделать.txt", "Что сделано.txt", ".gitignore"],
        stamp,
    )

    slice_docs = {
        "02-structure.txt": 0,
        "03-feed.txt": 2,
        "04-ui.txt": 3,
        "05-agent-config.txt": 2,
        "06-docs.txt": 4,
    }
    rows = []
    for name in ["01-context.txt", *names[1:], "ALL-IN-ONE.txt"]:
        kind = "context" if name == "01-context.txt" else "all-in-one" if name == "ALL-IN-ONE.txt" else "slice"
        docs = None if kind == "context" else len(PROJECT_FILES) if kind == "all-in-one" else slice_docs[name]
        rows.append(output_entry(name, kind, outputs[name], docs))
    compact_rows = [
        output_entry(name, "compact", outputs[name], docs)
        for name, docs in [
            ("compact/01-context.txt", None),
            ("compact/02-code.txt", 5),
            ("compact/03-config-docs.txt", 6),
        ]
    ]

    in_slices = set()
    for files in [
        ["feed.ps1", "test-feed.ps1"],
        ["ui.py", "start-ui.cmd", "round.py"],
        ["agent-prompt.txt", "opencode.jsonc"],
        ["README.md", "Что доделать.txt", "Что сделано.txt", ".gitignore"],
    ]:
        in_slices.update(files)
    orphaned = [rel for rel in PROJECT_FILES if rel not in in_slices]
    state = ROOT / "state.tsv"
    state_data_rows = 0
    if state.exists():
        state_lines = state.read_bytes().decode("utf-8-sig").splitlines()
        state_data_rows = max(0, len([x for x in state_lines if x.strip()]) - 1)

    excluded = []
    for rule in EXCLUDED_POLICY:
        excluded.append({"path": rule["path"], "reason": rule["reason"]})
    for path in sorted(ROOT.glob("*.txt")):
        if path.name not in PROJECT_FILES:
            excluded.append({
                "path": path.name,
                "reason": f"вне списка источников снимка ({path.stat().st_size} байт)",
            })

    branch = git_branch()

    manifest = {
        "schema": 1,
        "generator": GENERATOR,
        "format": "снимок в стиле D:\\info-main\\00-Общее\\tools\\build-snapshot.mjs",
        "label": "D:\\ai-queue — очередь разбора .txt",
        "root": str(ROOT),
        "out": "test",
        "date": today_iso(),
        "dateHuman": date,
        "git": {
            "branch": branch,
        },
        "sources": [
            {
                "path": meta["rel"],
                "bytes": meta["bytes"],
                "lines": meta["lines"],
                "bom": meta["bom"],
                "sha256": meta["sha256"],
            }
            for meta in (file_meta(rel) for rel in PROJECT_FILES)
        ],
        "tools": [dict(path=GENERATOR, **{k: v for k, v in file_meta(GENERATOR).items() if k != "rel"})]
        if (ROOT / GENERATOR).exists() else [],
        "runtime": {
            "stateDataRows": state_data_rows,
            "stateHeaderOnly": state_data_rows == 0,
            "dirs": {
                name: len([x for x in (ROOT / name).rglob("*") if x.is_file()])
                if (ROOT / name).is_dir() else 0
                for name, _reason in RUNTIME_DIRS
            },
        },
        "excluded": excluded,
        "coverage": {
            "sources": len(PROJECT_FILES),
            "inSlices": len(in_slices),
            "orphaned": orphaned,
            "duplicated": [],
        },
        "outputs": rows,
        "compactOutputs": compact_rows,
        "readme": {"file": "README.md", "manual": True},
        "manifest": {"file": "snapshot-manifest.json"},
    }
    return outputs, manifest


def render_manifest(manifest: dict) -> str:
    return json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"


def build_all() -> dict[str, str]:
    outputs, manifest = build_outputs()
    outputs["snapshot-manifest.json"] = render_manifest(manifest)
    return outputs


def check_integrity(name: str, text: str) -> list[str]:
    problems: list[str] = []
    if not text:
        problems.append("файл пуст")
        return problems
    if not text.endswith("\n"):
        problems.append("нет завершающего перевода строки (файл обрезан)")
    if text.startswith("\ufeff"):
        problems.append("BOM в UTF-8 файле")
    if name.endswith(".txt"):
        marker = "===== FILE:"
        lines = text.split("\n")
        markers = [i for i, line in enumerate(lines) if line.startswith(marker)]
        if markers:
            tail = "\n".join(lines[markers[-1] + 1:]).strip()
            if not tail:
                problems.append("последний блок «===== FILE:» без содержимого")
        open_fence = False
        for line in lines:
            if line.startswith("```"):
                open_fence = not open_fence
        if open_fence:
            problems.append("незакрытый код-блок в конце файла")
    return problems


def run_check() -> int:
    expected = build_all()
    problems: list[str] = []

    for rel, text in expected.items():
        path = TEST / rel
        if not path.exists():
            problems.append(f"{rel}: файла нет")
            continue
        actual = path.read_bytes()
        want = text.encode("utf-8")
        if actual != want:
            problems.append(
                f"{rel}: отличается от пересборки (на диске {len(actual)} байт, ожидается {len(want)})"
            )
        try:
            actual_text = actual.decode("utf-8")
        except UnicodeDecodeError:
            problems.append(f"{rel}: не UTF-8")
            continue
        for item in check_integrity(rel, actual_text):
            problems.append(f"{rel}: {item}")

    readme = TEST / "README.md"
    if not readme.exists():
        problems.append("README.md: файла нет")
    else:
        raw = readme.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            problems.append("README.md: BOM в UTF-8 файле")
        try:
            readme_text = raw.decode("utf-8")
            if not readme_text.endswith("\n"):
                problems.append("README.md: нет завершающего перевода строки")
        except UnicodeDecodeError:
            problems.append("README.md: не UTF-8")

    allowed = set(expected) | {"README.md"}
    if TEST.exists():
        for path in sorted(TEST.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(TEST).as_posix()
            if rel not in allowed and re.match(r"^\d\d-.*\.txt$", path.name):
                problems.append(f"{rel}: лишний файл прошлой нарезки")

    if problems:
        print("ОШИБКА: снимок не актуален или повреждён:")
        for item in problems:
            print("  - " + item)
        return 1

    print(f"OK: снимок актуален ({len(expected)} файлов + README.md), дата {today_iso()}.")
    for rel in expected:
        print("  " + rel)
    return 0


def main() -> int:
    if "--check" in sys.argv[1:]:
        return run_check()

    outputs = build_all()
    TEST.mkdir(parents=True, exist_ok=True)
    COMPACT.mkdir(parents=True, exist_ok=True)
    written = []
    for rel, text in outputs.items():
        written.append((rel, write_norm(TEST / rel, text)))
    print("Снимок собран: " + str(TEST))
    for rel, size in written:
        print(f"  test/{rel}: {size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
