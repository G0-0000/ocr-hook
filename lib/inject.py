"""Pure prompt-manipulation helpers for the ocr-hook adapters.

No I/O, no subprocesses: given the incoming prompt and the prepared block,
decide whether the block belongs in the prompt and where.
"""

MARK = "本次审查注入"
"""Substring that marks an already-injected prompt; kept ASCII-safe free so it
cannot collide with ordinary review instructions."""


def has_mark(prompt):
    """True when *prompt* already carries the injection marker."""
    return MARK in (prompt or "")


def inject(prompt, block):
    """Append *block* to *prompt* after one blank line.

    Idempotent: a prompt that already contains MARK is returned unchanged, and
    an empty block leaves the prompt untouched. The result always ends with a
    single newline, matching the on-host rendering of a prompt body.
    """
    if not block:
        return prompt or ""
    if has_mark(prompt):
        return prompt
    return prompt.rstrip() + "\n\n" + block.rstrip() + "\n"
