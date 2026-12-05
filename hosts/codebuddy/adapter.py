#!/usr/bin/env python3
"""PreToolUse hook: inject the ocr prepare block into reviewer Agent calls.

Fires on tool_name=Agent with tool_input.subagent_type == "reviewer".
Requires the task prompt to declare the target repo as `repo=<path>`.
Appends the "## 本次审查注入" block to the prompt.

Optional scope tokens name a diff other than the work tree; each may also be
written `--from=...` style:

    from=<ref>         diff starts at <ref>
    to=<ref>           diff ends at <ref> (defaults to HEAD when `from` is given)
    commit=<sha>       review that single commit against its parent
    exclude=<pattern>  drop matching paths; repeatable, every occurrence kept

`from`, `to` and `commit` are single-valued: when a prompt repeats one, the
last occurrence wins (`exclude` accumulates instead). A `batch=K` (or
`batch=K/N`) token in the prompt narrows the injected block to that batch.

Fail-open: any problem prints {} and the Agent call proceeds unchanged.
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

SCOPE_VALUE = r"[A-Za-z0-9_./*?\[\]~^@{},:!-]+"
"""Value charset for scope tokens: covers git refs (`HEAD~2`, `@{u}`) and glob
patterns, and stops at whitespace or CJK punctuation so a task sentence such as
`commit=abc123 只审该提交` keeps only `abc123`."""

SCOPE_TOKENS = tuple(
    (
        name,
        re.compile(
            r"(?<![A-Za-z0-9_])(?:--)?%s=\s*[\"']?(%s)" % (name, SCOPE_VALUE)
        ),
    )
    for name in ("from", "to", "commit", "exclude")
)
"""`from=`, `to=`, `commit=`, `exclude=` with an optional `--` prefix and an
optional surrounding quote; the lookbehind keeps `myfrom=` out."""

VALUE_TAIL = ",.:;"
"""Sentence punctuation a task sentence leaves right after a token's value."""


def strip_value_tail(value):
    """Drop trailing sentence punctuation from a matched value.

    `commit=HEAD.` ends a sentence, not a ref: the charset keeps `,`/`.`/`:`/`;`
    because refs and brace globs need them mid-value (`HEAD~2..HEAD`,
    `**/*.{py,sh}`, `@{u}`), so only the tail is cleaned. A value that was
    nothing but punctuation becomes empty and is dropped by the caller.
    """
    return value.rstrip(VALUE_TAIL)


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


def parse_scope(prompt):
    """Scope tokens named by the prompt.

    Returns `{"from": ref|None, "to": ref|None, "commit": sha|None,
    "exclude": [pattern, ...]}`. Values are tail-stripped of sentence
    punctuation and empties dropped. Single-valued tokens take the last
    occurrence; `exclude` keeps every occurrence in prompt order.
    """
    text = prompt or ""
    scope = {"from": None, "to": None, "commit": None, "exclude": []}
    for name, token in SCOPE_TOKENS:
        values = [strip_value_tail(value) for value in token.findall(text)]
        values = [value for value in values if value]
        if not values:
            continue
        if name == "exclude":
            scope["exclude"] = values
        else:
            scope[name] = values[-1]
    return scope


def has_scope(scope):
    """True when any scope token was named; callers keep the log quiet otherwise."""
    return bool(scope["from"] or scope["to"] or scope["commit"] or scope["exclude"])


def scope_args(scope):
    """Flags for prepare.py, which accepts them in any order and any repetition."""
    if not scope:
        return []
    args = []
    for name in ("from", "to", "commit"):
        value = scope.get(name)
        if value:
            args.extend(["--" + name, value])
    for pattern in scope.get("exclude") or ():
        args.extend(["--exclude", pattern])
    return args


def run_prepare(repo, batch_no=None, scope=None):
    cmd = [sys.executable, PREPARE, "--repo", repo]
    cmd.extend(scope_args(scope))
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
    scope = parse_scope(prompt)
    if has_scope(scope):
        log(
            "scope: from=%s to=%s commit=%s exclude=%s"
            % (
                scope["from"] or "-",
                scope["to"] or "-",
                scope["commit"] or "-",
                ",".join(scope["exclude"]) or "-",
            )
        )

    try:
        result = run_prepare(repo, batch_no, scope)
        if batch_no is not None and failed(result):
            # A batch the plan does not have must not cost the reviewer its block.
            log(
                "fallback: --batch %d failed (exit %s): %s"
                % (batch_no, result.returncode, (result.stderr or "").strip()[:200])
            )
            batch_no = None
            result = run_prepare(repo, scope=scope)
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
