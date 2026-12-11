"""Non-overlapping migration plan and per-file custody verifier.

OPS-WORKSPACE-01 uses this read-only tool to prevent overlapping mappings and
to prove per-file custody before source cleanup. It never moves or deletes a
file.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Iterable

FIELDS = ["source_path", "size_bytes", "sha256", "target_path", "class", "gate"]


class PlanError(RuntimeError):
    """Raised when a migration plan is not exhaustive or is ambiguous."""


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _is_within(child: str | Path, parent: str | Path) -> bool:
    child_n = _norm(child)
    parent_n = _norm(parent)
    if child_n == parent_n:
        return False
    try:
        return os.path.commonpath([child_n, parent_n]) == parent_n
    except ValueError:
        return False


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iter_files(root: Path) -> Iterable[Path]:
    if root.is_file():
        yield root
        return
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for name in filenames:
            yield Path(dirpath) / name


def load_rules(path: Path) -> list[dict[str, str]]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    rules = data.get("rules")
    if not isinstance(rules, list) or not rules:
        raise PlanError("rules file must contain a non-empty 'rules' list")
    normalized: list[dict[str, str]] = []
    for index, rule in enumerate(rules, start=1):
        if not isinstance(rule, dict):
            raise PlanError(f"rule {index} is not an object")
        for key in ("source", "target", "class", "gate"):
            if not isinstance(rule.get(key), str) or not rule[key].strip():
                raise PlanError(f"rule {index} is missing {key}")
        source = Path(rule["source"]).resolve()
        target = Path(rule["target"]).resolve()
        if not source.exists():
            raise PlanError(f"rule {index} source does not exist: {source}")
        normalized.append(
            {
                "source": str(source),
                "target": str(target),
                "class": rule["class"].strip(),
                "gate": rule["gate"].strip(),
            }
        )
    return normalized


def validate_rules(rules: list[dict[str, str]]) -> None:
    for left_index, left in enumerate(rules):
        for right in rules[left_index + 1 :]:
            if _is_within(left["source"], right["source"]) or _is_within(
                right["source"], left["source"]
            ):
                raise PlanError(
                    f"overlapping sources: {left['source']} <-> {right['source']}"
                )
            if _is_within(left["target"], right["target"]) or _is_within(
                right["target"], left["target"]
            ):
                raise PlanError(
                    f"overlapping targets: {left['target']} <-> {right['target']}"
                )
            if _norm(left["target"]) == _norm(right["target"]):
                raise PlanError(f"duplicate target: {left['target']}")

    for rule in rules:
        source = Path(rule["source"])
        target = Path(rule["target"])
        if _is_within(target, source) or _is_within(source, target):
            raise PlanError(f"source/target overlap: {source} <-> {target}")
        if target.exists() and target.is_dir() and any(target.iterdir()):
            raise PlanError(f"target directory is not empty: {target}")
        if target.exists() and target.is_file():
            raise PlanError(f"target file already exists: {target}")


def build_plan(
    rules: list[dict[str, str]],
    output: Path,
    coverage_roots: list[Path] | None = None,
) -> tuple[int, int]:
    validate_rules(rules)
    rows: list[dict[str, str]] = []
    seen_targets: set[str] = set()

    for rule in rules:
        source = Path(rule["source"])
        target = Path(rule["target"])
        if source.is_file():
            files = [(source, target)]
        else:
            files = [(path, target / path.relative_to(source)) for path in iter_files(source)]

        for path, destination in files:
            key = _norm(destination)
            if key in seen_targets:
                raise PlanError(f"duplicate target leaf: {destination}")
            seen_targets.add(key)
            rows.append(
                {
                    "source_path": str(path),
                    "size_bytes": str(path.stat().st_size),
                    "sha256": _sha256(path),
                    "target_path": str(destination),
                    "class": rule["class"],
                    "gate": rule["gate"],
                }
            )

    for root in coverage_roots or []:
        for path in iter_files(root):
            matches = [
                rule
                for rule in rules
                if _norm(path) == _norm(rule["source"])
                or _is_within(path, rule["source"])
            ]
            if len(matches) != 1:
                raise PlanError(
                    f"coverage failure for {path}: {len(matches)} matching rules"
                )

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows), sum(int(row["size_bytes"]) for row in rows)


def verify_manifest(manifest: Path, require_source: bool = False) -> list[str]:
    errors: list[str] = []
    seen_targets: set[str] = set()
    with manifest.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != FIELDS:
            return [f"unexpected manifest fields: {reader.fieldnames}"]
        for index, row in enumerate(reader, start=2):
            source = Path(row["source_path"])
            target = Path(row["target_path"])
            key = _norm(target)
            if key in seen_targets:
                errors.append(f"line {index}: duplicate target {target}")
            seen_targets.add(key)

            if not target.is_file():
                errors.append(f"line {index}: missing target {target}")
                continue
            if target.stat().st_size != int(row["size_bytes"]):
                errors.append(f"line {index}: size mismatch {target}")
            if _sha256(target) != row["sha256"]:
                errors.append(f"line {index}: hash mismatch {target}")

            if require_source:
                if not source.is_file():
                    errors.append(f"line {index}: missing source {source}")
                elif _sha256(source) != row["sha256"]:
                    errors.append(f"line {index}: source hash mismatch {source}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    plan_parser = sub.add_parser("plan")
    plan_parser.add_argument("--rules", required=True, type=Path)
    plan_parser.add_argument("--output", required=True, type=Path)
    plan_parser.add_argument("--coverage-root", action="append", default=[], type=Path)

    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--manifest", required=True, type=Path)
    verify_parser.add_argument("--require-source", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            rules = load_rules(args.rules)
            files, total_bytes = build_plan(rules, args.output, args.coverage_root)
            print(f"MIGRATION_PLAN_OK files={files} bytes={total_bytes}")
            return 0
        errors = verify_manifest(args.manifest, args.require_source)
        if errors:
            for error in errors:
                print(f"MIGRATION_VERIFY_FAIL: {error}")
            return 1
        print("MIGRATION_VERIFY_OK")
        return 0
    except (PlanError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"MIGRATION_PLAN_FAIL: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
