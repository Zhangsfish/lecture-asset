"""Only named product captures may leave the ephemeral Xcode result directory."""
import hashlib
import json
from pathlib import Path
import re
import struct
import sys


def attachments(node):
    if isinstance(node, list):
        for child in node:
            yield from attachments(child)
    elif isinstance(node, dict):
        if "exportedFileName" in node:
            yield node
        for child in node.values():
            yield from attachments(child)


def export(lang, source, out):
    if lang not in ("en", "zh-hans"):
        raise ValueError("Unexpected language")
    destination = out / lang
    destination.mkdir()
    expected = {f"store-{lang}-{stage}" for stage in ("selection", "review", "ready", "pdf")}
    records = {}
    for item in attachments(json.loads((source / "manifest.json").read_text())):
        label = item.get("suggestedHumanReadableName", item.get("name", ""))
        name = next((n for n in expected if re.match(re.escape(n) + r"(?![a-zA-Z-])", label)), None)
        if name is None:
            continue
        path = source / item["exportedFileName"]
        if path.resolve().parent != source.resolve() or path.is_symlink() or name in records:
            raise ValueError("Ambiguous preview attachment")
        data = path.read_bytes()
        if data[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II", data[16:24]) != (1320, 2868):
            raise ValueError("Unexpected PNG format or dimensions")
        (destination / f"{name}.png").write_bytes(data)
        records[name] = hashlib.sha256(data).hexdigest()
    (destination / "SHA256SUMS").write_text("".join(
        f"{digest}  {name}.png\n" for name, digest in sorted(records.items())))
    if expected - records.keys():
        raise SystemExit(f"Missing Release captures: {sorted(expected - records.keys())}")


if __name__ == "__main__":
    export(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
