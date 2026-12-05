#!/usr/bin/env python3
"""PreToolUse hook: inject the ocr prepare block into reviewer Agent calls.

Fires on tool_name=Agent with tool_input.subagent_type == "reviewer".
Requires the task prompt to declare the target repo as `repo=<path>`.
Appends the "## 本次审查注入" block to the prompt. A `batch=K` (or `batch=K/N`)
token in the prompt narrows the injected block to that batch. Fail-open: any
problem prints {} and the Agent call proceeds unchanged.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

LIB_DIR = Path(__file__).resolve().parents[2] / "lib"
PREPARE = str(LIB_DIR / "prepare.py")
sys.path.insert(0, str(LIB_DIR))

from inject import inject, has_mark  # noqa: E402  (after sys.path bootstrap)

LOG = os.path.expanduser("~/.local/state/ocr-review-hook.log")
TIMEOUT = 20

BATCH_TOKEN = re.compile(r"(?<![A-Za-z0-9_])batch=(\d+)(?:/(\d+))?(?![A-Za-z0-9_])")
"""`batch=K` or `batch=K/N`; the word boundaries keep `mybatch=` out."""


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a") as fh:
            fh.write("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), msg))
    except OSError:
        pass


def passthrough():
    print("{}")
    sys.exit(0)


def subprocess_env():
    """Hook processes start with a minimal PATH that often lacks node, which the
    ocr CLI needs. Append the newest fnm node bin dir when node is unreachable."""
    env = dict(os.environ)
    if shutil.which("node", path=env.get("PATH", "")):
        return env
    bins = sorted(Path.home().glob(".local/share/fnm/node-versions/*/installation/bin"))
    if bins:
        env["PATH"] = "%s:%s" % (bins[-1], env.get("PATH", ""))
    return env


def parse_batch(prompt):
    """Batch number named by `batch=K`/`batch=K/N`, or None when absent or bogus."""
    match = BATCH_TOKEN.search(prompt or "")
    if not match:
        return None
    number = int(match.group(1))
    total = match.group(2)
    if number < 1 or (total is not None and number > int(total)):
        log("fallback: bad batch token %r" % match.group(0))
        return None
    return number


def run_prepare(repo, batch_no=None):
    cmd = [sys.executable, PREPARE, "--repo", repo]
    if batch_no is not None:
        cmd.extend(["--batch", str(batch_no)])
    return subprocess.run(
        cmd, capture_output=True, text=True, timeout=TIMEOUT, env=subprocess_env(),
    )


def failed(result):
    return result.returncode != 0 or not result.stdout.strip()


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        passthrough()

    if payload.get("tool_name") not in ("Agent", "Task"):
        passthrough()
    tool_input = payload.get("tool_input") or {}
    if tool_input.get("subagent_type") != "reviewer":
        passthrough()

    prompt = tool_input.get("prompt") or ""
    if has_mark(prompt):
        passthrough()

    # Path charset stops at CJK/punctuation so `repo=/x）只审…` keeps only /x.
    match = re.search(r"(?:--repo[= ]|repo=)\s*[\"']?([A-Za-z0-9_./~-]+)", prompt)
    if not match:
        log("skip: no repo= in prompt")
        passthrough()
    repo = match.group(1)

    batch_no = parse_batch(prompt)

    try:
        result = run_prepare(repo, batch_no)
        if batch_no is not None and failed(result):
            # A batch the plan does not have must not cost the reviewer its block.
            log(
                "fallback: --batch %d failed (exit %s): %s"
                % (batch_no, result.returncode, (result.stderr or "").strip()[:200])
            )
            batch_no = None
            result = run_prepare(repo)
    except Exception as exc:
        log("skip: prepare failed for %s: %s" % (repo, exc))
        passthrough()

    if failed(result):
        log(
            "skip: prepare exit=%s repo=%s err=%s"
            % (result.returncode, repo, (result.stderr or "").strip()[:200])
        )
        passthrough()

    block = result.stdout.rstrip()
    new_prompt = inject(prompt, block)

    # Full tool_input is returned so the change is correct whether the host
    # merges modifiedInput into tool_input or replaces it wholesale.
    modified = dict(tool_input)
    modified["prompt"] = new_prompt

    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            # The host reads `updatedInput` (see executePreToolUseHooks in
            # codebuddy.js: modifiedInput: eu.hookSpecificOutput?.updatedInput),
            # while the docs name it `modifiedInput`. Emit both.
            "updatedInput": modified,
            "modifiedInput": modified,
        }
    }
    where = "" if batch_no is None else " batch=%d" % batch_no
    log("inject:%s repo=%s bytes=%d" % (where, repo, len(block)))
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
