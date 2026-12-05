#!/usr/bin/env python3
"""Build the review-injection Markdown block from the `ocr delegate` CLI.

Merges `ocr delegate preview` (file list, diff mode, background, excluded files)
and `ocr delegate rule` (resolved rule groups) into one block that a host
adapter appends to a review prompt. Output keeps the historical ocr-prepare.sh
shape — same headings, same snapshot line, same table, same rule section — plus
one `verify:` line naming the snippet locator the reviewer can call to check its
line numbers (pre-loaded with this review's `--commit`/`--from`/`--to`), one
`batches:` line naming how many review batches the file list splits into, one
`plan:` line saying whether this batch is large enough to warrant a pre-review
plan, and a `### 变更背景` section when the CLI supplies background.

The reviewed ref — `--commit`, else `--to`, else `HEAD` — drives both the
snapshot's `head` field and the locator's refs, so a commit or range review is
calibrated against the blob it actually reviewed.

`--plan` prints only that batch plan; `--batch K` prints the block for batch K
alone (its files, its one rule group), so a large diff is reviewed in pieces.

Standard library only.
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from plan import _changed_lines, plan_batches, plan_summary  # noqa: E402

HEADING = "## 本次审查注入（ocr prepare）"

VERIFY_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "verify.py")
"""Snippet locator shipped beside this module, named in the injection block."""

NO_FILES_BLOCK = HEADING + "\n\n无可审查文件（no reviewable files），跳过规则解析。\n"

USAGE = (
    "usage: %s --repo <path> [--from <ref>] [--to <ref>] "
    "[--commit <hash>] [--exclude <patterns>] [--plan | --batch <K>]"
)


class PrepareError(Exception):
    """Raised when the block cannot be built faithfully (bad repo, CLI failure)."""


def resolve_ocr_bin():
    """$OCR_BIN -> ~/.local/bin/ocr -> /tmp/npm-ocr/bin/ocr (first executable)."""
    env_bin = os.environ.get("OCR_BIN") or ""
    candidates = []
    if env_bin:
        candidates.append(env_bin)
    candidates.append(os.path.expanduser("~/.local/bin/ocr"))
    candidates.append("/tmp/npm-ocr/bin/ocr")

    for candidate in candidates:
        path = os.path.expanduser(candidate)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
        if os.sep not in path:
            found = shutil.which(path)
            if found:
                return found
    raise PrepareError("ocr binary not found (set OCR_BIN)")


def _resolve_repo(repo):
    if not repo:
        raise PrepareError("--repo is required")
    if not os.path.isdir(repo):
        raise PrepareError("not a directory: %s" % repo)
    resolved = os.path.realpath(repo)
    check = subprocess.run(
        ["git", "-C", resolved, "rev-parse", "--git-dir"],
        capture_output=True, text=True,
    )
    if check.returncode != 0:
        raise PrepareError("not a git work tree: %s" % resolved)
    return resolved


def _scope_args(from_ref, to_ref, commit, excludes):
    """Diff-scope flags forwarded verbatim to both CLI calls.

    `ocr delegate` takes one comma-separated `--exclude` and keeps only the last
    value when the flag repeats, so the patterns are joined into one flag here.
    """
    args = []
    if from_ref:
        args.extend(["--from", from_ref])
    if to_ref:
        args.extend(["--to", to_ref])
    if commit:
        args.extend(["--commit", commit])
    patterns = [excludes] if isinstance(excludes, str) else list(excludes or ())
    if patterns:
        args.extend(["--exclude", ",".join(patterns)])
    return args


def _run_cli(ocr_bin, subcommand, repo, scope, paths=()):
    cmd = [ocr_bin, "delegate", subcommand, "--format", "json", "--repo", repo]
    cmd.extend(scope)
    cmd.extend(paths)
    result = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise PrepareError(
            "%s failed (exit %d): %s"
            % (subcommand, result.returncode, (result.stderr or "").strip())
        )
    return result.stdout


def _load_json(text, what):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        raise PrepareError("failed to parse %s JSON" % what)


def _escape_cell(value):
    return str(value).replace("|", "\\|")


def _short_ref(repo, ref):
    """Abbreviated sha *ref* resolves to; `(no-head)` when it does not resolve."""
    result = subprocess.run(
        ["git", "-C", repo, "rev-parse", "--short", ref],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        return "(no-head)"
    return result.stdout.strip() or "(no-head)"


def _now():
    """Local ISO8601 with offset, same shape as `date -Iseconds`."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _file_rows(files):
    rows = []
    for item in files:
        rows.append(
            "| %s | %s | %s | %s |\n"
            % (
                _escape_cell(item.get("path", "")),
                _escape_cell(item.get("status", "")),
                item.get("insertions", 0),
                item.get("deletions", 0),
            )
        )
    return "".join(rows)


EMPTY_RULE = "（该规则组无规则文本；按通用判断，并在报告声明。）"
"""Rendered when a group carries no rule body, so the fallback is never silent."""

PLAN_SINGLE_FILE_LINES = 50
"""One file with this many changed lines is worth a pre-review plan."""
PLAN_GROUP_MIN_FILES = 2
"""A batch needs at least this many files to use the group threshold."""
PLAN_GROUP_LINES = 100
"""Such a batch must total this many changed lines to trigger a plan."""


def plan_required(files):
    """Mirror ocr's review-mode plan gate: one big file, or a big multi-file batch."""
    counts = [_changed_lines(item) for item in files]
    if len(files) >= PLAN_GROUP_MIN_FILES and sum(counts) >= PLAN_GROUP_LINES:
        return True
    return any(count >= PLAN_SINGLE_FILE_LINES for count in counts)


def _plan_line(files):
    return "plan: %s\n" % ("required" if plan_required(files) else "skip")


def _rule_sections(groups):
    sections = []
    for index, group in enumerate(groups, 1):
        rule = (group.get("rule") or "").strip() or EMPTY_RULE
        sections.append(
            "#### 规则组 %s · pattern=%s · files: %s\n\n%s\n\n"
            % (
                group.get("group_id", index),
                group.get("pattern") or "-",
                ", ".join(group.get("files") or []),
                rule,
            )
        )
    return "".join(sections)


def _gather(repo, from_ref, to_ref, commit, excludes):
    """Run preview (+ rule when there are files); return the shared pieces."""
    ocr_bin = resolve_ocr_bin()
    repo = _resolve_repo(repo)
    scope = _scope_args(from_ref, to_ref, commit, excludes)

    preview = _load_json(_run_cli(ocr_bin, "preview", repo, scope), "preview")
    files = preview.get("reviewable_files") or []
    groups = []
    if files:
        # `delegate rule` rejects an empty path list, hence the guard.
        paths = [item["path"] for item in files if item.get("path")]
        if not paths:
            raise PrepareError("preview reported files but yielded no paths")
        rules = _load_json(_run_cli(ocr_bin, "rule", repo, scope, paths), "rule")
        groups = rules.get("groups") or []
    return {"repo": repo, "preview": preview, "files": files, "groups": groups}


def _snapshot(ctx, commit, to_ref):
    """One line pinning repo, diff mode, the reviewed ref and the file counts."""
    preview = ctx["preview"]
    return "快照: repo=%s, mode=%s, head=%s, files=%s, excluded=%s, time=%s\n" % (
        ctx["repo"],
        preview.get("mode") or "-",
        _short_ref(ctx["repo"], commit or to_ref or "HEAD"),
        len(ctx["files"]),
        len(preview.get("excluded_files") or []),
        _now(),
    )


def _verify_line(from_ref, to_ref, commit):
    """The locator command pre-loaded with this review's refs.

    A commit or range review must calibrate against that same blob, so the
    scope flags travel with the path instead of being re-derived downstream.
    """
    line = "verify: %s" % VERIFY_PATH
    if commit:
        line += " --commit %s" % commit
    else:
        if from_ref:
            line += " --from %s" % from_ref
        if to_ref:
            line += " --to %s" % to_ref
    return line + "\n"


def _background_section(ctx):
    """The `ocr delegate preview` background (commit message / stated intent)."""
    text = (ctx["preview"].get("background") or "").strip()
    if not text:
        return ""
    return "### 变更背景\n\n%s\n\n" % text


def _batch_group(groups, batch):
    """The single rule group owning *batch*; a default batch has no rule body."""
    for position, group in enumerate(groups, 1):
        if group.get("group_id", position) == batch.group_id:
            return [group]
    return [{
        "group_id": batch.group_id,
        "pattern": batch.pattern,
        "files": [item.get("path", "") for item in batch.files],
        "rule": "",
    }]


def prepare(repo, from_ref=None, to_ref=None, commit=None, excludes=None):
    """Return the injection block for *repo* as a Markdown string.

    *excludes* is a comma-separated pattern string or a sequence of patterns
    (one `--exclude` flag per pattern, as the shell script forwarded them).
    """
    ctx = _gather(repo, from_ref, to_ref, commit, excludes)
    if not ctx["files"]:
        return NO_FILES_BLOCK

    batches = plan_batches(ctx["files"], ctx["groups"])
    return (
        HEADING + "\n\n"
        + _snapshot(ctx, commit, to_ref)
        + _verify_line(from_ref, to_ref, commit)
        + ("batches: %d\n" % len(batches))
        + _plan_line(ctx["files"])
        + "\n"
        + _background_section(ctx)
        + "### 待审文件\n| path | status | + | - |\n|---|---|---|---|\n"
        + _file_rows(ctx["files"])
        + "\n### 规则\n\n"
        + _rule_sections(ctx["groups"])
    )


def plan_block(repo, from_ref=None, to_ref=None, commit=None, excludes=None):
    """Return only the batch plan: a `batches: N` count plus one line per batch."""
    ctx = _gather(repo, from_ref, to_ref, commit, excludes)
    batches = plan_batches(ctx["files"], ctx["groups"])
    return "batches: %d\n" % len(batches) + plan_summary(batches)


def prepare_batch(repo, batch_no, from_ref=None, to_ref=None, commit=None,
                  excludes=None):
    """Return the block for batch *batch_no* alone: its files, its one rule group."""
    ctx = _gather(repo, from_ref, to_ref, commit, excludes)
    if not ctx["files"]:
        return NO_FILES_BLOCK

    batches = plan_batches(ctx["files"], ctx["groups"])
    if not 1 <= batch_no <= len(batches):
        raise PrepareError(
            "batch %d out of range (1..%d)" % (batch_no, len(batches))
        )
    batch = batches[batch_no - 1]
    return (
        HEADING + "\n\n"
        + _snapshot(ctx, commit, to_ref)
        + _verify_line(from_ref, to_ref, commit)
        + ("batch: %d/%d\n" % (batch.index, batch.total))
        + _plan_line(batch.files)
        + "\n"
        + _background_section(ctx)
        + "### 待审文件\n| path | status | + | - |\n|---|---|---|---|\n"
        + _file_rows(batch.files)
        + "\n### 规则\n\n"
        + _rule_sections(_batch_group(ctx["groups"], batch))
    )


def _parse_argv(argv):
    repo = None
    from_ref = to_ref = commit = None
    excludes = []
    plan = False
    batch_no = None
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("-h", "--help"):
            print(USAGE % os.path.basename(sys.argv[0]))
            raise SystemExit(0)
        if arg == "--plan":
            plan = True
            index += 1
            continue
        if arg == "--batch":
            if index + 1 >= len(argv):
                raise PrepareError("missing value for --batch")
            value = argv[index + 1]
            if not (value.isdigit() and int(value) >= 1):
                raise PrepareError("--batch expects a positive integer, got: %s" % value)
            batch_no = int(value)
            index += 2
            continue
        if arg in ("--repo", "--from", "--to", "--commit", "--exclude"):
            if index + 1 >= len(argv):
                raise PrepareError("missing value for %s" % arg)
            value = argv[index + 1]
            if arg == "--repo":
                repo = value
            elif arg == "--from":
                from_ref = value
            elif arg == "--to":
                to_ref = value
            elif arg == "--commit":
                commit = value
            else:
                excludes.append(value)
            index += 2
            continue
        raise PrepareError("unknown argument: %s" % arg)
    if plan and batch_no is not None:
        raise PrepareError("--plan and --batch are mutually exclusive")
    return repo, from_ref, to_ref, commit, excludes or None, plan, batch_no


def main(argv):
    try:
        repo, from_ref, to_ref, commit, excludes, plan, batch_no = _parse_argv(argv)
        if plan:
            sys.stdout.write(plan_block(repo, from_ref, to_ref, commit, excludes))
        elif batch_no is not None:
            sys.stdout.write(
                prepare_batch(repo, batch_no, from_ref, to_ref, commit, excludes)
            )
        else:
            sys.stdout.write(prepare(repo, from_ref, to_ref, commit, excludes))
    except PrepareError as exc:
        print("ocr-prepare: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
