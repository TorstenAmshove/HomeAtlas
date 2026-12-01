"""Manual notes on KNX graph nodes (#275, ADR-0030): the one place that defines the note limit and the cleaning.

Pure (stdlib only), so both the DB layer (`db/knx.py`, which stores the cleaned text) and the pure graph
module (`knx_graph.apply_notes`, which redacts and bounds the text) can import it without importing each other.
"""
from __future__ import annotations

import re
import unicodedata

NOTE_MAX = 1000
REASON_MAX = 500  # reason of an acknowledged finding (#276, ADR-0033)
_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")


def clean_note(text: object) -> str:
    """Strips the text, turns CRLF into LF and tabs into spaces, drops the other control characters except newlines,
    plus invisible format characters (zero-width, bidi overrides). Does NOT bound the length: callers compare with NOTE_MAX."""
    value = str(text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    value = _CONTROL.sub("", value)
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Cf")
    return value.strip()
