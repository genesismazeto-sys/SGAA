"""Fail-closed archive and manifest verifier for OPS-WORKSPACE-01.

This is a read-only operator tool. It verifies a SHA-256 manifest and inspects
ZIP archives, including nested ZIPs, for forbidden names. It never extracts or
deletes anything.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

FORBIDDEN = re.compile(
    r"(?i)(^\.env|\.db$|\.db-wal$|\.db-shm$|\.dump$|\.dpapi$|^pgpass|^passsb|client_secret)"
)
ARCHIVE_SUFFIXES = {".zip"}
UNSUPPORTED_ARCHIVE_SUFFIXES = {".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz"}
MAX_NESTED_BYTES = 64 * 1024 * 1024
MAX_DEPTH = 3


class VerificationError(RuntimeError):
    """Raised when a fail-closed archive or manifest check cannot pass."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_manifest(root: Path, manifest: Path, require_complete: bool = False) -> list[str]:
    errors: list[str] = []
    listed: set[str] = set()
    for line in manifest.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            errors.append(f"malformed manifest line: {line}")
            continue
        expected, rel = parts
        rel = rel.replace("\\", "/")
        listed.add(rel)
        target = root / Path(rel)
        if not target.is_file():
            errors.append(f"missing manifest file: {rel}")
            continue
        actual = sha256_file(target)
        if actual.lower() != expected.lower():
            errors.append(f"hash mismatch: {rel}")
    if require_complete:
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            rel = path.relative_to(root).as_posix()
            if rel == manifest.name:
                continue
            if rel not in listed:
                errors.append(f"unlisted file: {rel}")
    return errors


def _inspect_zip_bytes(data: bytes, label: str, depth: int) -> list[str]:
    if depth > MAX_DEPTH:
        return [f"archive nesting too deep: {label}"]
    errors: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                name = PurePosixPath(info.filename.replace("\\", "/"))
                if FORBIDDEN.search(name.name):
                    errors.append(f"forbidden name in archive {label}: {info.filename}")
                if info.flag_bits & 0x1:
                    errors.append(f"encrypted archive member cannot be verified: {label}:{info.filename}")
                    continue
                if name.suffix.lower() in UNSUPPORTED_ARCHIVE_SUFFIXES:
                    errors.append(f"unsupported nested archive: {label}:{info.filename}")
                if name.suffix.lower() in ARCHIVE_SUFFIXES:
                    if info.file_size > MAX_NESTED_BYTES:
                        errors.append(f"nested archive too large to verify: {label}:{info.filename}")
                        continue
                    errors.extend(_inspect_zip_bytes(archive.read(info), f"{label}:{info.filename}", depth + 1))
    except (zipfile.BadZipFile, OSError) as exc:
        errors.append(f"unreadable archive {label}: {exc}")
    return errors


def scan_archives(root: Path) -> list[str]:
    errors: list[str] = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        suffix = path.suffix.lower()
        if suffix in UNSUPPORTED_ARCHIVE_SUFFIXES:
            errors.append(f"unsupported archive format cannot be verified: {path}")
        elif suffix in ARCHIVE_SUFFIXES:
            errors.extend(_inspect_zip_bytes(path.read_bytes(), str(path), 0))
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args(argv)

    if not args.root.is_dir():
        print(f"ARCHIVE_VERIFY_FAIL: missing root: {args.root}")
        return 1

    errors: list[str] = []
    if args.manifest:
        if not args.manifest.is_file():
            print(f"ARCHIVE_VERIFY_FAIL: missing manifest: {args.manifest}")
            return 1
        errors.extend(verify_manifest(args.root, args.manifest, args.require_complete))
    errors.extend(scan_archives(args.root))

    if errors:
        for error in errors:
            print(f"ARCHIVE_VERIFY_FAIL: {error}")
        return 1
    print("ARCHIVE_VERIFY_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
