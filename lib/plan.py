#!/usr/bin/env python3
"""Split a reviewable file list into ordered batches.

A large diff is reviewed in pieces: every batch holds at most `max_files` files
and `max_lines` changed lines, and never mixes two rule groups, because a
reviewer applies one group's rules at a time.

Standard library only.
"""

NO_GROUP_ID = 0
"""Group id carried by a batch made of files that no rule group claims."""

NO_GROUP_PATTERN = "-"
"""Pattern shown for such a default batch; mirrors `ocr delegate rule` output."""


class Batch(object):
    """One review unit: a contiguous slice of a single rule group's files."""

    def __init__(self, group_id, pattern, files):
        self.group_id = group_id
        self.pattern = pattern
        self.files = list(files)
        self.index = 0  # 1-based position, assigned once the whole plan is known
        self.total = 0  # how many batches the whole plan has

    @property
    def changed_lines(self):
        return sum(_changed_lines(item) for item in self.files)

    @property
    def label(self):
        return "batch %d/%d" % (self.index, self.total)


def _changed_lines(item):
    """Changed lines for a preview item; a non-numeric field counts as zero."""
    try:
        return int(item.get("insertions") or 0) + int(item.get("deletions") or 0)
    except (TypeError, ValueError):
        return 0


def _split_group(group_id, pattern, files, max_files, max_lines):
    """Slice *files* (already in order) into batches within both limits."""
    batches = []
    current = []
    lines = 0
    for item in files:
        added = _changed_lines(item)
        too_many = len(current) >= max_files
        too_long = bool(current) and lines + added > max_lines
        if current and (too_many or too_long):
            batches.append(Batch(group_id, pattern, current))
            current = []
            lines = 0
        current.append(item)
        lines += added
    if current:
        batches.append(Batch(group_id, pattern, current))
    return batches


def _attributed(files, groups):
    """Return ([(group, files)] in group order, ungrouped files).

    A file belongs to the group whose `files` list contains its path; the first
    group to claim a path wins. Group order is preserved, files stay in the
    preview order so a batch reads like the 待审文件 table.
    """
    claimed = set()
    buckets = []
    for group in groups:
        wanted = set(group.get("files") or ())
        members = []
        for item in files:
            path = item.get("path")
            if path and path in wanted and path not in claimed:
                claimed.add(path)
                members.append(item)
        buckets.append((group, members))
    leftover = [
        item for item in files
        if not (item.get("path") and item.get("path") in claimed)
    ]
    return buckets, leftover


def plan_batches(files, groups, max_files=5, max_lines=250):
    """Return the ordered batch list for *files* under *groups*.

    *files* items come from preview `reviewable_files` (path, status,
    insertions, deletions); *groups* items come from `delegate rule`
    (group_id, pattern, files). Files claimed by no group get one trailing
    default batch (group_id 0, pattern "-").
    """
    batches = []
    buckets, leftover = _attributed(files, groups)
    for position, (group, members) in enumerate(buckets, 1):
        if not members:
            continue
        batches.extend(
            _split_group(
                group.get("group_id", position),
                group.get("pattern") or NO_GROUP_PATTERN,
                members,
                max_files,
                max_lines,
            )
        )
    if leftover:
        batches.extend(
            _split_group(NO_GROUP_ID, NO_GROUP_PATTERN, leftover, max_files, max_lines)
        )
    for position, batch in enumerate(batches, 1):
        batch.index = position
        batch.total = len(batches)
    return batches


def plan_summary(batches):
    """One line per batch: `batch 1/3: pattern=**/*.go files=5 lines=180`."""
    return "".join(
        "%s: pattern=%s files=%d lines=%d\n"
        % (batch.label, batch.pattern, len(batch.files), batch.changed_lines)
        for batch in batches
    )
