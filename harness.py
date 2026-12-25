#!/usr/bin/env python3
"""Muse Coding Harness.

A small, open source coding harness that lets a supervising assistant
(for example Muse) delegate the heavy coding loop to any
OpenAI compatible model endpoint, such as NVIDIA NIM or OpenRouter.

The supervisor writes one clear task. The worker model reads files,
proposes edits and runs the agreed check command inside a jailed
workspace. The supervisor reviews the final diff. Nothing is merged,
deployed or published by this harness.

Credits: BitsServer IT Lab and Kamran Ahmad.
License: MIT.
"""

import argparse
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

MAX_FILE_BYTES = 200_000
BLOCKED_PARTS = {".env", ".git", "node_modules", "__pycache__"}
BLOCKED_SUFFIXES = (".pem", ".key", ".p12", ".pfx")

SYSTEM_PROMPT = """You are a coding worker inside a supervised harness.
Reply with exactly one JSON object per turn, no markdown fences.
Allowed actions:
{"action": "read", "path": "relative/path"}
{"action": "list", "path": "relative/dir"}
{"action": "write", "path": "relative/path", "content": "full new file content"}
{"action": "replace", "path": "relative/path", "old": "exact old text", "new": "new text"}
{"action": "run_check"}
{"action": "done", "summary": "what changed and proof"}
Rules: stay inside the workspace, never read secrets, make the smallest
change that solves the task, run the check before done, and stop with
done only when the check passes or you are truly blocked."""


class HarnessError(Exception):
    pass


def safe_path(root: Path, rel: str) -> Path:
    if not rel or os.path.isabs(rel):
        raise HarnessError("path must be relative")
    target = (root / rel).resolve()
    if root.resolve() not in target.parents and target != root.resolve():
        raise HarnessError("path escapes workspace")
    parts = set(Path(rel).parts)
    if parts & BLOCKED_PARTS or rel.endswith(BLOCKED_SUFFIXES):
        raise HarnessError("path is blocked")
    return target


def do_read(root: Path, rel: str) -> str:
    path = safe_path(root, rel)
    data = path.read_bytes()[:MAX_FILE_BYTES]
    return data.decode("utf-8", errors="replace")


def do_list(root: Path, rel: str) -> str:
    path = safe_path(root, rel or ".")
    names = sorted(p.name + ("/" if p.is_dir() else "") for p in path.iterdir())
    return "\n".join(names[:200])


def do_write(root: Path, rel: str, content: str) -> str:
    path = safe_path(root, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return f"wrote {rel} ({len(content)} chars)"


def do_replace(root: Path, rel: str, old: str, new: str) -> str:
    path = safe_path(root, rel)
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise HarnessError(f"old text must match exactly once, found {text.count(old)}")
    path.write_text(text.replace(old, new), encoding="utf-8")
    return f"replaced text in {rel}"


def do_run_check(root: Path, check_cmd: str, timeout: int = 600) -> str:
    if not check_cmd:
        return "no check command configured"
    proc = subprocess.run(
        check_cmd, shell=True, cwd=root, capture_output=True, text=True, timeout=timeout
    )
    out = (proc.stdout + proc.stderr)[-8000:]
    return f"exit {proc.returncode}\n{out}"


def call_model(base_url: str, api_key: str, model: str, messages: list) -> str:
    body = json.dumps({"model": model, "messages": messages, "temperature": 0.2}).encode()
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode())
    return data["choices"][0]["message"]["content"]


def parse_action(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise HarnessError("model did not return a JSON action")
    return json.loads(text[start : end + 1])


def run(root: Path, task: str, check_cmd: str, max_steps: int, model_fn) -> dict:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Task:\n{task}\n\nCheck command: {check_cmd or 'none'}"},
    ]
    log = []
    for step in range(1, max_steps + 1):
        reply = model_fn(messages)
        messages.append({"role": "assistant", "content": reply})
        try:
            action = parse_action(reply)
            kind = action.get("action")
            if kind == "done":
                log.append({"step": step, "action": kind, "summary": action.get("summary", "")})
                return {"done": True, "summary": action.get("summary", ""), "log": log}
            if kind == "read":
                result = do_read(root, action["path"])
            elif kind == "list":
                result = do_list(root, action.get("path", "."))
            elif kind == "write":
                result = do_write(root, action["path"], action["content"])
            elif kind == "replace":
                result = do_replace(root, action["path"], action["old"], action["new"])
            elif kind == "run_check":
                result = do_run_check(root, check_cmd)
            else:
                raise HarnessError(f"unknown action {kind}")
        except Exception as exc:  # send the error back so the worker can fix it
            result = f"ERROR: {exc}"
        log.append({"step": step, "action": action.get("action") if 'action' in locals() else "parse", "result": result[:500]})
        messages.append({"role": "user", "content": f"Result:\n{result}"})
    return {"done": False, "summary": "step limit reached", "log": log}


def main() -> int:
    parser = argparse.ArgumentParser(description="Muse Coding Harness")
    parser.add_argument("--workspace", required=True, help="jailed workspace directory")
    parser.add_argument("--task", required=True, help="task text for the worker model")
    parser.add_argument("--check", default="", help="check command, for example: npm test")
    parser.add_argument("--max-steps", type=int, default=30)
    parser.add_argument("--base-url", default=os.environ.get("HARNESS_BASE_URL", ""))
    parser.add_argument("--model", default=os.environ.get("HARNESS_MODEL", ""))
    parser.add_argument("--api-key-env", default="HARNESS_API_KEY",
                        help="name of the environment variable holding the API key")
    args = parser.parse_args()

    api_key = os.environ.get(args.api_key_env, "")
    if not args.base_url or not args.model or not api_key:
        print("Set HARNESS_BASE_URL, HARNESS_MODEL and the API key environment variable.")
        print("Example NVIDIA NIM: HARNESS_BASE_URL=https://integrate.api.nvidia.com/v1")
        print("Example OpenRouter: HARNESS_BASE_URL=https://openrouter.ai/api/v1")
        return 2

    root = Path(args.workspace).resolve()
    result = run(root, args.task, args.check, args.max_steps,
                 lambda msgs: call_model(args.base_url, api_key, args.model, msgs))
    print(json.dumps(result, indent=2))
    return 0 if result["done"] else 1


if __name__ == "__main__":
    sys.exit(main())
