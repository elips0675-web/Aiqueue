#!/usr/bin/env python3
"""Тонкая CLI-обёртка над функциями ui.py для раундов Google <-> OpenCode.

Примеры:
  python round.py --root D:\\ai-queue step --project "Ai queue" --round 2 --base 2 --text-file answer.txt --run
  python round.py chat --project "Ai queue" --round 1 --base 1 --copy prompt
  python round.py chat --project "Ai queue" --round 1 --base 1 --model deepseek --text-file analysis.txt
"""
from pathlib import Path
import argparse
import base64
import json
import os
import subprocess
import sys
import time

ROOT_ARG = None


def _extract_root(argv):
    global ROOT_ARG
    if "--root" in argv:
        i = argv.index("--root")
        if i + 1 >= len(argv):
            raise SystemExit("--root требует путь")
        ROOT_ARG = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    return argv


def _clipboard_ps(script: str) -> bytes:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Sta", "-ExecutionPolicy", "Bypass",
             "-EncodedCommand", encoded],
            capture_output=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Буфер обмена недоступен: {exc}") from exc
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Буфер обмена: код {proc.returncode}: {err}")
    return proc.stdout


def clipboard_set(text: str):
    payload = base64.b64encode(str(text).encode("utf-8")).decode("ascii")
    script = (
        "$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + payload + "')); "
        "Set-Clipboard -Value $t"
    )
    _clipboard_ps(script)


def clipboard_get() -> str:
    script = (
        "$t = Get-Clipboard -Raw; if ($null -eq $t) { $t = '' }; "
        "[Console]::Out.Write([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($t)))"
    )
    raw = _clipboard_ps(script).decode("ascii", errors="strict").strip()
    text = base64.b64decode(raw).decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _read_text_source(path: str) -> str:
    if not path:
        raise ValueError("Укажите --text-file или --from-clipboard")
    if path == "-":
        data = sys.stdin.buffer.read()
    else:
        data = Path(path).read_bytes()
    text = data.decode("utf-8-sig")
    if not text.strip():
        raise ValueError("Пустой текст")
    return text


def _wait_job(ui):
    while True:
        with ui.JOB_LOCK:
            job = dict(ui.CURRENT_JOB)
        if not job.get("running"):
            return job
        time.sleep(0.2)


def _print_chat(res: dict, saved_analysis: dict = None):
    print(f"Проект: {res.get('project', '')}")
    print(f"Дата: {res.get('dateKey', '')}")
    print(f"Раунд: {res.get('round', '')}")
    print(f"Файл: {res.get('base', '')}")
    print(f"Статус: {res.get('status', '')}")
    print(f"Вердикт: {res.get('verdict_short', '')}")
    print(f"Вердикт opencode: {res.get('verdict_path', '')}")
    print(f"Промт Google: {res.get('google_prompt_path', '')}")
    if res.get("log_path"):
        print(f"Лог: {res.get('log_path')}")
    if saved_analysis:
        print(f"Анализ сохранён: {saved_analysis.get('path', '')}")


def cmd_step(args, ui):
    text = _read_text_source(args.text_file)
    code, result = ui.save_round_prompt(
        args.project, args.date_key, args.round, args.base, text, run=bool(args.run)
    )
    if code not in (200, 202):
        print(result.get("message") or f"HTTP {code}")
        return 1
    print(result.get("message") or f"HTTP {code}")
    if not args.run:
        if result.get("path"):
            print(f"Сохранено: {result['path']}")
        return 0
    job = _wait_job(ui)
    output = job.get("output") or ""
    res = job.get("result")
    if res is None:
        try:
            base = result.get("base") or args.base or str(args.round)
            res = ui.round_result(args.project, result.get("dateKey") or args.date_key,
                                  result.get("round") or args.round, base)
        except (OSError, ValueError, TypeError):
            res = None
    if output:
        print(output)
    if res:
        _print_chat(res)
    if args.copy:
        value = (res or {}).get("google_prompt" if args.copy == "prompt" else "verdict") or ""
        if not value:
            print(f"Нет текста для буфера обмена: {args.copy}")
            return 1
        clipboard_set(value)
        print(f"Скопировано в буфер обмена: {args.copy}")
    return 0 if "exit=0" in output else 1


def cmd_chat(args, ui):
    n = ui.parse_round_no(args.round)
    base = ui.sanitize_base(args.base, n)
    if not base:
        raise ValueError("Укажите имя файла раунда")
    res = ui.round_result(args.project, args.date_key, n, base)
    saved = None
    if args.model:
        text = _read_text_source(args.text_file)
        code, info = ui.save_round_analysis(
            args.project, res.get("dateKey") or args.date_key, n, base, args.model, text
        )
        if code != 200:
            print(info.get("message") or f"HTTP {code}")
            return 1
        saved = info
    if args.copy:
        value = res.get("google_prompt" if args.copy == "prompt" else "verdict") or ""
        if not value:
            print(f"Нет текста для буфера обмена: {args.copy}")
            return 1
        clipboard_set(value)
    if args.json:
        print(json.dumps({"round": res, "analysis": saved, "copied": args.copy or ""},
                         ensure_ascii=False, indent=2))
    else:
        _print_chat(res, saved)
        if args.copy:
            print(f"Скопировано в буфер обмена: {args.copy}")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="CLI раундов Google <-> OpenCode (через ui.py)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def add_common(p):
        p.add_argument("--project", required=True)
        p.add_argument("--round", required=True)
        p.add_argument("--base", default=None)
        p.add_argument("--date-key", dest="date_key", default=None)

    step = sub.add_parser("step", help="сохранить ответ Google и при --run запустить OpenCode")
    add_common(step)
    step.add_argument("--text-file", dest="text_file", required=True, help="файл или - (stdin)")
    step.add_argument("--run", action="store_true")
    step.add_argument("--copy", choices=("prompt", "verdict"), default=None)
    step.set_defaults(func=cmd_step)

    chat = sub.add_parser("chat", help="показать итог раунда, сохранить анализ модели, скопировать в буфер")
    add_common(chat)
    chat.add_argument("--copy", choices=("prompt", "verdict"), default=None)
    chat.add_argument("--model", default=None, help="deepseek|qwen|kimi|claude")
    chat.add_argument("--text-file", dest="text_file", default=None, help="текст анализа модели")
    chat.add_argument("--json", action="store_true")
    chat.set_defaults(func=cmd_chat)
    return parser


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    argv = list(sys.argv[1:] if argv is None else argv)
    argv = _extract_root(argv)
    if ROOT_ARG:
        os.environ["AI_QUEUE_ROOT"] = str(Path(ROOT_ARG).resolve())
    args = build_parser().parse_args(argv)
    script_dir = str(Path(__file__).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    import ui  # noqa: E402 - после установки AI_QUEUE_ROOT
    try:
        return args.func(args, ui)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
