"""SillyTavern PNG character card importer.

The SillyTavern PNG format stores the character card as base64-encoded JSON
in a tEXt chunk (keyword 'chara', or 'ccv3' for character-book variants).
This module parses that chunk out of any PNG and normalizes the fields we care
about. No dependencies beyond the stdlib.
"""
import base64
import json
import struct

CHARA_KEYS = ("chara", "ccv3")


def _iter_chunks(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    pos = 8
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        yield ctype, body
        pos += 12 + length


def extract_card_json(data):
    """Return the parsed card JSON from a character-card PNG."""
    for ctype, body in _iter_chunks(data):
        if ctype == b"tEXt":
            keyword, _, text = body.partition(b"\x00")
            if keyword.decode("latin-1") in CHARA_KEYS:
                return json.loads(base64.b64decode(text).decode("utf-8"))
    raise ValueError("no chara/ccv3 tEXt chunk found")


def import_card(data, source_name="card.png"):
    """Import a character-card PNG into our normalized card dict."""
    raw = extract_card_json(data)
    field = raw.get("data") or {}

    def pick(key, default=""):
        # Cards store fields under "data"; some exporters also mirror them
        # at the top level. Prefer data, fall back to top level.
        val = field.get(key)
        if val is None:
            val = raw.get(key)
        return default if val is None else val

    return {
        "source": source_name,
        "name": pick("name") or "Unknown",
        "description": pick("description"),
        "personality": pick("personality"),
        "scenario": pick("scenario"),
        "first_message": pick("first_message"),
        "alternate_greetings": pick("alternate_greetings") or [],
        "tags": pick("tags") or [],
        "mes_example": pick("mes_example"),
        "raw": raw,
    }


def import_card_file(path):
    with open(path, "rb") as fh:
        return import_card(fh.read(), source_name=path)
