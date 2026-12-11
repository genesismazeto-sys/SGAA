"""Negative controls for the OPS-WORKSPACE-01 M1-M6 corrections."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("powershell.exe") or shutil.which("powershell") or "powershell.exe"
ICACLS = shutil.which("icacls.exe") or shutil.which("icacls") or "icacls.exe"


def _load(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _rules(tmp_path: Path, entries: list[tuple[str, str]]) -> Path:
    path = tmp_path / "rules.json"
    path.write_text(
        json.dumps(
            {
                "rules": [
                    {"source": source, "target": target, "class": "test", "gate": "G2"}
                    for source, target in entries
                ]
            }
        ),
        encoding="utf-8",
    )
    return path


def test_planner_rejects_overlapping_sources(tmp_path: Path) -> None:
    planner = _load("workspace_migration_plan", REPO_ROOT / "tools" / "workspace_migration_plan.py")
    source = tmp_path / "source"
    (source / "child").mkdir(parents=True)
    rules = planner.load_rules(
        _rules(tmp_path, [(str(source), str(tmp_path / "a")), (str(source / "child"), str(tmp_path / "b"))])
    )
    try:
        planner.validate_rules(rules)
    except planner.PlanError as exc:
        assert "overlapping sources" in str(exc)
    else:
        raise AssertionError("overlapping sources were accepted")


def test_planner_rejects_duplicate_targets(tmp_path: Path) -> None:
    planner = _load("workspace_migration_plan", REPO_ROOT / "tools" / "workspace_migration_plan.py")
    left = tmp_path / "left.txt"
    right = tmp_path / "right.txt"
    left.write_text("left", encoding="utf-8")
    right.write_text("right", encoding="utf-8")
    rules = planner.load_rules(
        _rules(tmp_path, [(str(left), str(tmp_path / "target")), (str(right), str(tmp_path / "target"))])
    )
    try:
        planner.validate_rules(rules)
    except planner.PlanError as exc:
        assert "duplicate target" in str(exc)
    else:
        raise AssertionError("duplicate target was accepted")


def test_planner_rejects_uncovered_files(tmp_path: Path) -> None:
    planner = _load("workspace_migration_plan", REPO_ROOT / "tools" / "workspace_migration_plan.py")
    source = tmp_path / "source"
    (source / "sub").mkdir(parents=True)
    (source / "root.txt").write_text("root", encoding="utf-8")
    (source / "sub" / "child.txt").write_text("child", encoding="utf-8")
    rules = planner.load_rules(_rules(tmp_path, [(str(source / "sub"), str(tmp_path / "target"))]))
    try:
        planner.build_plan(rules, tmp_path / "manifest.csv", [source])
    except planner.PlanError as exc:
        assert "coverage failure" in str(exc)
    else:
        raise AssertionError("uncovered root file was accepted")


def test_planner_plan_and_verify_roundtrip_and_tamper(tmp_path: Path) -> None:
    planner = _load("workspace_migration_plan", REPO_ROOT / "tools" / "workspace_migration_plan.py")
    source = tmp_path / "source.txt"
    source.write_bytes(b"custody-bytes")
    target = tmp_path / "target.txt"
    rules = planner.load_rules(_rules(tmp_path, [(str(source), str(target))]))
    manifest = tmp_path / "manifest.csv"
    files, _ = planner.build_plan(rules, manifest)
    assert files == 1
    shutil.copy2(source, target)
    assert planner.verify_manifest(manifest, require_source=True) == []
    target.write_bytes(b"tampered")
    assert any("hash mismatch" in error for error in planner.verify_manifest(manifest))


def test_archive_verifier_rejects_nested_sensitive_archive(tmp_path: Path) -> None:
    verifier = _load("verify_archive_contents", REPO_ROOT / "tools" / "verify_archive_contents.py")
    inner = tmp_path / "inner.zip"
    with zipfile.ZipFile(inner, "w") as archive:
        archive.writestr(".env", "secret")
    outer = tmp_path / "outer.zip"
    with zipfile.ZipFile(outer, "w") as archive:
        archive.write(inner, "inner.zip")
    errors = verifier.scan_archives(tmp_path)
    assert any("forbidden name" in error for error in errors), errors


def test_archive_verifier_rejects_manifest_mismatch_and_extra_file(tmp_path: Path) -> None:
    verifier = _load("verify_archive_contents", REPO_ROOT / "tools" / "verify_archive_contents.py")
    root = tmp_path / "archive"
    root.mkdir()
    (root / "a.txt").write_text("a", encoding="utf-8")
    digest = hashlib.sha256(b"a").hexdigest()
    manifest = root / "SHA256SUMS.txt"
    manifest.write_text(f"{digest}  a.txt\n", encoding="utf-8")
    assert verifier.verify_manifest(root, manifest, require_complete=True) == []
    (root / "extra.txt").write_text("extra", encoding="utf-8")
    assert any("unlisted file" in error for error in verifier.verify_manifest(root, manifest, True))
    (root / "a.txt").write_text("changed", encoding="utf-8")
    assert any("hash mismatch" in error for error in verifier.verify_manifest(root, manifest))


def _run_acl(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            POWERSHELL,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(REPO_ROOT / "tools" / "verify_custody_acl.ps1"),
            "-Path",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def test_custody_acl_accepts_restrictive_directory(tmp_path: Path) -> None:
    path = tmp_path / "custody"
    path.mkdir()
    subprocess.run(
        [
            ICACLS,
            str(path),
            "/inheritance:r",
            "/grant:r",
            f"{Path.home().name}:(OI)(CI)F",
            "*S-1-5-18:(OI)(CI)F",
            "*S-1-5-32-544:(OI)(CI)F",
        ],
        check=True,
        capture_output=True,
    )
    result = _run_acl(path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CUSTODY_ACL_OK" in result.stdout


def test_custody_acl_rejects_broad_users_allow(tmp_path: Path) -> None:
    path = tmp_path / "custody"
    path.mkdir()
    subprocess.run(
        [ICACLS, str(path), "/inheritance:r", "/grant:r", "*S-1-5-32-545:(OI)(CI)RX"],
        check=True,
        capture_output=True,
    )
    result = _run_acl(path)
    assert result.returncode == 1
    assert "broad allow ACE" in result.stdout


def test_pg_mapping_uses_the_pgsql_leaf_not_the_extract_parent() -> None:
    text = (REPO_ROOT / "docs" / "WORKSPACE_LAYOUT.md").read_text(encoding="utf-8")
    assert "`D:\\SGAA_PG\\pg17_extract\\pgsql` | `ops\\pg\\pg17`" in text
    assert "| `D:\\SGAA_PG\\pg17_extract` | `ops\\pg\\pg17` |" not in text


def test_worktree_move_repair_preserves_ignored_material(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)

    worktree = tmp_path / "wt"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", str(worktree)], check=True)
    ignored = worktree / "cache" / "keep.txt"
    ignored.parent.mkdir()
    ignored.write_text("ignored custody\n", encoding="utf-8")
    exclude = repo / ".git" / "info" / "exclude"
    exclude.write_text(exclude.read_text(encoding="utf-8") + "\ncache/\n", encoding="utf-8")
    assert "!! cache/" in subprocess.run(
        ["git", "-C", str(worktree), "status", "--porcelain", "--ignored"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    moved = tmp_path / "wt-moved"
    worktree.rename(moved)
    subprocess.run(["git", "-C", str(repo), "worktree", "repair", str(moved)], check=True)

    assert (moved / "cache" / "keep.txt").read_text(encoding="utf-8") == "ignored custody\n"
    assert "!! cache/" in subprocess.run(
        ["git", "-C", str(moved), "status", "--porcelain", "--ignored"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
