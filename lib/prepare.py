#!/usr/bin/env python3
"""Build the review-injection Markdown block from the `ocr delegate` CLI.

Merges `ocr delegate preview` (file list + diff mode) and `ocr delegate rule`
(resolved rule groups) into one block that a host adapter appends to a review
prompt. Output keeps the historical ocr-prepare.sh shape — same headings, same
snapshot line, same table, same rule section — plus one `verify:` line naming
the snippet locator the reviewer can call to check its line numbers.

Standard library only.
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime

HEADING = "## 本次审查注入（ocr prepare）"

VERIFY_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "verify.py")
"""Snippet locator shipped beside this module, named in the injection block."""

NO_FILES_BLOCK = HEADING + "\n\n无可审查文件（no reviewable files），跳过规则解析。\n"

USAGE = (
    "usage: %s --repo <path> [--from <ref>] [--to <ref>] "
    "[--commit <hash>] [--exclude <patterns>]"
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
    """Diff-scope flags forwarded verbatim to both CLI calls."""
    args = []
    if from_ref:
        args.extend(["--from", from_ref])
    if to_ref:
        args.extend(["--to", to_ref])
    if commit:
        args.extend(["--commit", commit])
    patterns = [excludes] if isinstance(excludes, str) else list(excludes or ())
    for pattern in patterns:
        args.extend(["--exclude", pattern])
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


def _short_head(repo):
    result = subprocess.run(
        ["git", "-C", repo, "rev-parse", "--short", "HEAD"],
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


def _rule_sections(groups):
    sections = []
    for index, group in enumerate(groups, 1):
        sections.append(
            "#### 规则组 %s · pattern=%s · files: %s\n\n%s\n\n"
            % (
                group.get("group_id", index),
                group.get("pattern") or "-",
                ", ".join(group.get("files") or []),
                (group.get("rule") or "").strip(),
            )
        )
    return "".join(sections)


def prepare(repo, from_ref=None, to_ref=None, commit=None, excludes=None):
    """Return the injection block for *repo* as a Markdown string.

    *excludes* is a comma-separated pattern string or a sequence of patterns
    (one `--exclude` flag per pattern, as the shell script forwarded them).
    """
    ocr_bin = resolve_ocr_bin()
    repo = _resolve_repo(repo)
    scope = _scope_args(from_ref, to_ref, commit, excludes)

    preview = _load_json(_run_cli(ocr_bin, "preview", repo, scope), "preview")
    files = preview.get("reviewable_files") or []
    if not files:
        return NO_FILES_BLOCK

    # `delegate rule` rejects an empty path list, hence the early return above.
    paths = [item["path"] for item in files if item.get("path")]
    if not paths:
        raise PrepareError("preview reported files but yielded no paths")

    rules = _load_json(_run_cli(ocr_bin, "rule", repo, scope, paths), "rule")

    snapshot = "快照: repo=%s, mode=%s, head=%s, files=%s, time=%s\n" % (
        repo,
        preview.get("mode") or "-",
        _short_head(repo),
        len(files),
        _now(),
    )
    return (
        HEADING + "\n\n"
        + snapshot
        + ("verify: %s\n\n" % VERIFY_PATH)
        + "### 待审文件\n| path | status | + | - |\n|---|---|---|---|\n"
        + _file_rows(files)
        + "\n### 规则\n\n"
        + _rule_sections(rules.get("groups") or [])
    )


def _parse_argv(argv):
    repo = None
    from_ref = to_ref = commit = None
    excludes = []
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("-h", "--help"):
            print(USAGE % os.path.basename(sys.argv[0]))
            raise SystemExit(0)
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
    return repo, from_ref, to_ref, commit, excludes or None


def main(argv):
    try:
        repo, from_ref, to_ref, commit, excludes = _parse_argv(argv)
        sys.stdout.write(prepare(repo, from_ref, to_ref, commit, excludes))
    except PrepareError as exc:
        print("ocr-prepare: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
