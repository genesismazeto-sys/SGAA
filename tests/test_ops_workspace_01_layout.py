"""OPS-WORKSPACE-01 layout contract.

These tests are intentionally static/operational: the phase moves paths and
guards recurrence. They do not exercise application routes or database code.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WRAPPER = REPO_ROOT / "tools" / "daily_governed_backup.ps1"
LAYOUT_GUARD = REPO_ROOT / "tools" / "check_workspace_layout.ps1"
POWERSHELL = shutil.which("powershell.exe") or shutil.which("powershell") or "powershell.exe"


def _run_guard(root: Path, repo: Path, onedrive: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            POWERSHELL,
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(LAYOUT_GUARD),
            "-Root",
            str(root),
            "-RepoRoot",
            str(repo),
            "-OneDriveRoot",
            str(onedrive),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def test_wrapper_has_no_absolute_windows_paths() -> None:
    text = WRAPPER.read_text(encoding="utf-8")

    assert "$PSScriptRoot" in text
    assert "ops\\worktrees\\gf1_v20" in text
    assert "ops\\backup\\primary" in text
    assert "ops\\backup\\offplatform" in text
    assert "$env:TEMP = $Tmp" in text
    assert "$env:PGPASSFILE = $NoPasswordFile" in text
    assert "migration.lock" in text
    assert "REFUSED: workspace migration is in progress" in text
    assert not re.search(r"[A-Za-z]:\\", text), "the installed wrapper must not embed a drive path"


def test_workspace_docs_name_the_permanent_roots() -> None:
    workspace = (REPO_ROOT / "WORKSPACE.md").read_text(encoding="utf-8")
    layout = (REPO_ROOT / "docs" / "WORKSPACE_LAYOUT.md").read_text(encoding="utf-8")

    for text in (workspace, layout):
        assert "D:\\Projetos\\SGAA" in text
        assert "Informações específicas - apps\\SGAA" in text
        assert "SGAA_Historical_Custody" in text

    assert "ops\\secrets" in workspace
    assert "archive\\review" in layout


def test_layout_guard_passes_a_clean_temp_layout(tmp_path: Path) -> None:
    root = tmp_path / "D"
    repo = tmp_path / "repo"
    onedrive = tmp_path / "OneDrive"
    for path in (root, repo, onedrive):
        path.mkdir()

    result = _run_guard(root, repo, onedrive)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "WORKSPACE_LAYOUT_OK" in result.stdout


def test_layout_guard_rejects_missing_onedrive_root(tmp_path: Path) -> None:
    root = tmp_path / "D"
    repo = tmp_path / "repo"
    root.mkdir()
    repo.mkdir()

    result = _run_guard(root, repo, tmp_path / "missing-OneDrive")

    assert result.returncode == 1
    assert "OneDrive SGAA root missing" in result.stdout


def test_layout_guard_rejects_missing_repo_root(tmp_path: Path) -> None:
    root = tmp_path / "D"
    onedrive = tmp_path / "OneDrive"
    root.mkdir()
    onedrive.mkdir()

    result = _run_guard(root, tmp_path / "missing-repo", onedrive)

    assert result.returncode == 1
    assert "repository root missing" in result.stdout


def test_layout_guard_rejects_a_scattered_sgaa_root(tmp_path: Path) -> None:
    root = tmp_path / "D"
    repo = tmp_path / "repo"
    onedrive = tmp_path / "OneDrive"
    for path in (root, repo, onedrive):
        path.mkdir()
    (root / "SGAA_LEGACY").mkdir()

    result = _run_guard(root, repo, onedrive)

    assert result.returncode == 1
    assert "scattered SGAA root" in result.stdout


def test_layout_guard_rejects_runtime_directory_in_repo(tmp_path: Path) -> None:
    root = tmp_path / "D"
    repo = tmp_path / "repo"
    onedrive = tmp_path / "OneDrive"
    for path in (root, repo, onedrive):
        path.mkdir()
    (repo / "ops").mkdir()

    result = _run_guard(root, repo, onedrive)

    assert result.returncode == 1
    assert "runtime directory in repo" in result.stdout


def test_layout_guard_rejects_sensitive_file_in_onedrive(tmp_path: Path) -> None:
    root = tmp_path / "D"
    repo = tmp_path / "repo"
    onedrive = tmp_path / "OneDrive"
    for path in (root, repo, onedrive):
        path.mkdir()
    (onedrive / "live.db").write_bytes(b"not-a-real-database")

    result = _run_guard(root, repo, onedrive)

    assert result.returncode == 1
    assert "sensitive file in OneDrive" in result.stdout


def test_layout_guard_allows_the_historical_custody_exception(tmp_path: Path) -> None:
    root = tmp_path / "D"
    repo = tmp_path / "repo"
    onedrive = tmp_path / "OneDrive"
    for path in (root, repo, onedrive):
        path.mkdir()
    (root / "programas" / "SGAA_Historical_Custody").mkdir(parents=True)

    result = _run_guard(root, repo, onedrive)

    assert result.returncode == 0, result.stdout + result.stderr


def test_layout_guard_ignores_an_untracked_env(tmp_path: Path) -> None:
    root = tmp_path / "D"
    repo = tmp_path / "repo"
    onedrive = tmp_path / "OneDrive"
    for path in (root, repo, onedrive):
        path.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".env").write_text("local only\n", encoding="utf-8")

    result = _run_guard(root, repo, onedrive)

    assert result.returncode == 0, result.stdout + result.stderr


def test_layout_guard_rejects_a_tracked_env(tmp_path: Path) -> None:
    root = tmp_path / "D"
    repo = tmp_path / "repo"
    onedrive = tmp_path / "OneDrive"
    for path in (root, repo, onedrive):
        path.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".env").write_text("local only\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", ".env"], check=True)

    result = _run_guard(root, repo, onedrive)

    assert result.returncode == 1
    assert "tracked .env" in result.stdout
