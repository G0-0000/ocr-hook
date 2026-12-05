#!/usr/bin/env python3
"""Locate a quoted code snippet inside a repository file.

A reviewer reports findings with line numbers copied by eye, which drift by a
few lines. This module finds where the quoted code really sits, so the host can
rewrite the reported range with a deterministic answer instead of trusting the
model's count.

The text searched is chosen by `--side` plus the review's refs: the new side is
the work tree, or `--to`/`--commit` when the review targets a ref rather than
the work tree — a lone `--from` means the range `from..HEAD`, so its new side is
`HEAD`; the old side is `--from`, or the `--commit` parent, or `HEAD`.

Matching is line-wise and whitespace-tolerant: both sides are stripped before
comparison, and blank lines at the snippet's edges are ignored, so indentation
and reflowed spacing do not break a genuine match.

Standard library only.
"""

import os
import subprocess
import sys

SIDES = ("new", "old")

USAGE = (
    "usage: %s --repo <git root> --file <relative path> --snippet <text> "
    "[--side new|old] [--hint <line>] [--commit <sha> | --from <ref> [--to <ref>]]"
)


class VerifyError(Exception):
    """Raised for unusable input (bad repo/path, unreadable file, empty snippet)."""


def _resolve_repo(repo):
    if not repo:
        raise VerifyError("--repo is required")
    if not os.path.isdir(repo):
        raise VerifyError("not a directory: %s" % repo)
    return os.path.realpath(repo)


def _repo_path(path):
    """Normalise *path* to a relative path, refusing escapes from the work tree."""
    if not path:
        raise VerifyError("--file is required")
    relative = os.path.normpath(path)
    if os.path.isabs(relative):
        raise VerifyError("--file must be relative: %s" % path)
    if relative == ".." or relative.startswith(".." + os.sep):
        raise VerifyError("--file escapes repo: %s" % path)
    return relative


def _git_show(repo, ref, label, path):
    """Return blob *path* at *ref* (empty ref = the index)."""
    result = subprocess.run(
        ["git", "-C", repo, "show", "%s:%s" % (ref, path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()
        raise VerifyError(
            "cannot read %s:%s (%s)"
            % (label, path, detail[0] if detail else "git show failed")
        )
    return result.stdout


def _read_target(repo, path, target, side, new_ref, old_ref):
    """Return the text to search: `old_ref` (default HEAD) or the new side.

    The new side is the work tree unless the review targeted a ref, in which
    case that ref is read — a commit's own lines are not the work tree's.
    """
    if side == "old":
        ref = old_ref or "HEAD"
        return _git_show(repo, ref, ref, path)
    if new_ref:
        return _git_show(repo, new_ref, new_ref, path)
    try:
        with open(target, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError as exc:
        # Deleted from the work tree: fall back to the index copy.
        if not os.path.exists(target):
            return _git_show(repo, "", "index", path)
        raise VerifyError("cannot read %s: %s" % (target, exc.strerror or exc))


def _snippet_lines(snippet):
    lines = [line.strip() for line in (snippet or "").splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    if not lines:
        raise VerifyError("empty snippet")
    return lines


def _matches(haystack, needle):
    """Start offsets (0-based) where every *needle* line equals the file line."""
    width = len(needle)
    starts = []
    for start in range(len(haystack) - width + 1):
        if haystack[start:start + width] == needle:
            starts.append(start)
    return starts


def locate(repo, file, snippet, side="new", hint=None, new_ref=None, old_ref=None):
    """Find *snippet* in *file*, returning a 1-based inclusive ``(start, end)``.

    ``side="new"`` searches the work-tree file (index copy when deleted), or
    *new_ref* when the review targeted a ref; ``side="old"`` searches *old_ref*,
    defaulting to ``HEAD``. When the snippet matches more than once, the
    occurrence whose first line is nearest *hint* wins, else the first. Returns
    ``None`` when the snippet does not occur; raises :class:`VerifyError` when
    the input cannot be used at all.
    """
    if side not in SIDES:
        raise VerifyError("unknown --side: %s" % side)
    repo = _resolve_repo(repo)
    relative = _repo_path(file)
    text = _read_target(
        repo, relative, os.path.join(repo, relative), side, new_ref, old_ref
    )
    needle = _snippet_lines(snippet)
    haystack = [line.strip() for line in text.splitlines()]

    starts = _matches(haystack, needle)
    if not starts:
        return None
    if hint is None or len(starts) == 1:
        start = starts[0]
    else:
        start = min(starts, key=lambda offset: (abs(offset + 1 - hint), offset))
    return (start + 1, start + len(needle))


def _parse_argv(argv):
    options = {
        "repo": None, "file": None, "snippet": None, "side": "new", "hint": None,
        "commit": None, "from": None, "to": None,
    }
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("-h", "--help"):
            print(USAGE % os.path.basename(sys.argv[0]))
            raise SystemExit(0)
        if arg not in (
            "--repo", "--file", "--snippet", "--side", "--hint",
            "--commit", "--from", "--to",
        ):
            raise VerifyError("unknown argument: %s" % arg)
        if index + 1 >= len(argv):
            raise VerifyError("missing value for %s" % arg)
        options[arg[2:]] = argv[index + 1]
        index += 2
    if options["hint"] is not None:
        try:
            options["hint"] = int(options["hint"])
        except ValueError:
            raise VerifyError("--hint must be a line number: %s" % options["hint"])
    if options["commit"] and (options["from"] or options["to"]):
        raise VerifyError("--commit and --from/--to are mutually exclusive")
    return options


def main(argv):
    try:
        options = _parse_argv(argv)
        if options["commit"]:
            # A commit review compares it against its parent.
            new_ref = options["commit"]
            old_ref = options["commit"] + "^"
        else:
            # `--to` defaults to HEAD upstream, so `from..HEAD` is the range and
            # the new side must be HEAD too, not a possibly-dirty work tree.
            new_ref = options["to"] or ("HEAD" if options["from"] else None)
            old_ref = options["from"]
        found = locate(
            options["repo"], options["file"], options["snippet"],
            options["side"], options["hint"], new_ref, old_ref,
        )
    except VerifyError as exc:
        print("ocr-verify: %s" % exc, file=sys.stderr)
        return 1
    if found is None:
        print("not found")
        return 2
    print("%d %d" % found)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
