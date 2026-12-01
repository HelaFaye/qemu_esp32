#!/usr/bin/env python3
"""Extract and apply one file section from a Git-format mail patch.

The exact apply path is intentionally strict: it validates the indexed source
blob, each unified-diff hunk's declared line counts, unique old-side byte
matches, and the indexed result blob. It performs no fuzzy matching.
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path


def blob_oid(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def parse_sections(data: bytes) -> tuple[bytes, list[bytes]]:
    preamble: list[bytes] = []
    sections: list[bytes] = []
    current: list[bytes] | None = None
    for line in data.splitlines(keepends=True):
        if line.startswith(b"diff --git "):
            if current is not None:
                sections.append(b"".join(current))
            current = [line]
        elif current is None:
            preamble.append(line)
        else:
            current.append(line)
    if current is not None:
        sections.append(b"".join(current))
    return b"".join(preamble), sections


def path_for(section: bytes) -> str:
    first = section.splitlines()[0].decode("utf-8")
    match = re.fullmatch(r"diff --git a/(.+) b/(.+)", first)
    if not match or match.group(1) != match.group(2):
        raise ValueError(f"unsupported diff header: {first}")
    return match.group(1)


def extract(patch_path: Path, target: str, filtered_path: Path,
            target_path: Path) -> None:
    preamble, sections = parse_sections(patch_path.read_bytes())
    matching = [s for s in sections if path_for(s) == target]
    if len(matching) != 1:
        raise ValueError(f"expected one {target} section, found {len(matching)}")
    others = [s for s in sections if path_for(s) != target]
    if not others:
        raise ValueError("refusing to create an empty filtered patch")
    filtered_path.write_bytes(preamble + b"".join(others))
    target_path.write_bytes(matching[0])


def apply_exact(diff_path: Path, source_path: Path) -> None:
    section = diff_path.read_bytes()
    index = re.search(
        rb"^index ([0-9a-f]+)\.\.([0-9a-f]+)(?: \d+)?$", section, re.M
    )
    if index is None:
        raise ValueError("target diff lacks an index line")
    expected_old = index.group(1).decode()
    expected_new = index.group(2).decode()

    result = source_path.read_bytes()
    actual_old = blob_oid(result)
    if not actual_old.startswith(expected_old):
        raise ValueError(
            f"preimage SHA mismatch: expected {expected_old}, got {actual_old}"
        )

    lines = section.splitlines(keepends=True)
    applied = 0
    i = 0
    while i < len(lines):
        if not lines[i].startswith(b"@@ "):
            i += 1
            continue
        header = lines[i]
        match = re.match(
            rb"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", header
        )
        if match is None:
            raise ValueError(f"invalid hunk header: {header!r}")
        declared_old = int(match.group(2) or b"1")
        declared_new = int(match.group(4) or b"1")
        old_lines: list[bytes] = []
        new_lines: list[bytes] = []
        old_count = new_count = 0
        i += 1

        while i < len(lines):
            line = lines[i]
            if line.startswith((b"@@ ", b"diff --git ")):
                break
            if line.startswith(b"\\ No newline at end of file"):
                i += 1
                continue
            if line.startswith(b" "):
                old_lines.append(line[1:])
                new_lines.append(line[1:])
                old_count += 1
                new_count += 1
            elif line.startswith(b"-"):
                old_lines.append(line[1:])
                old_count += 1
            elif line.startswith(b"+"):
                new_lines.append(line[1:])
                new_count += 1
            else:
                break
            i += 1

        if (old_count, new_count) != (declared_old, declared_new):
            raise ValueError(
                f"{header.decode().strip()}: declared {declared_old}/{declared_new}, "
                f"body contains {old_count}/{new_count}"
            )

        old_block = b"".join(old_lines)
        new_block = b"".join(new_lines)
        occurrences = result.count(old_block)
        if occurrences != 1:
            raise ValueError(
                f"{header.decode().strip()}: old-side byte sequence occurs "
                f"{occurrences} times; refusing fuzzy or ambiguous edit"
            )
        result = result.replace(old_block, new_block, 1)
        applied += 1

    if applied == 0:
        raise ValueError("no hunks found in target diff")
    actual_new = blob_oid(result)
    if not actual_new.startswith(expected_new):
        raise ValueError(
            f"postimage SHA mismatch: expected {expected_new}, got {actual_new}"
        )
    source_path.write_bytes(result)
    print(f"verified {applied} exact hunks: {actual_old} -> {actual_new}")


def main() -> int:
    if len(sys.argv) == 6 and sys.argv[1] == "extract":
        extract(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]), Path(sys.argv[5]))
        return 0
    if len(sys.argv) == 4 and sys.argv[1] == "apply":
        apply_exact(Path(sys.argv[2]), Path(sys.argv[3]))
        return 0
    print(
        "usage: apply_exact_file_hunks.py extract PATCH TARGET FILTERED_PATCH TARGET_DIFF\n"
        "       apply_exact_file_hunks.py apply TARGET_DIFF TARGET_FILE",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
