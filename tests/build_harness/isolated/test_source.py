from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from scripts.build_harness.isolated import source as source_module
from scripts.build_harness.isolated.source import capture_source, tree_digest


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, check=True, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull},
    )
    return result.stdout.strip()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.name", "Test")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "config", "commit.gpgsign", "false")
    (root / ".gitignore").write_text("ignored.txt\n")
    (root / "tracked.txt").write_text("committed\n")
    _git(root, "add", ".")
    _git(root, "commit", "-m", "initial")
    return root


def test_captures_commit_as_independent_regular_clone(repo: Path, tmp_path: Path) -> None:
    destination = tmp_path / "frozen"
    result = capture_source(repo, destination)

    assert result["commit"] == _git(repo, "rev-parse", "HEAD")
    assert result["branch"] == "main"
    assert result["worktree"] == str(repo.resolve())
    assert result["changed_files"] == []
    assert result["include_local"] is False
    assert (destination / ".git").is_dir()
    assert not (destination / ".git" / "objects" / "info" / "alternates").exists()
    assert _git(destination, "remote", "get-url", "origin") == "https://github.com/bgaldino/rlm-base-dev"
    assert result["digest"] == tree_digest(destination)


def test_include_local_captures_final_changes_and_omits_ignored_files(repo: Path, tmp_path: Path) -> None:
    (repo / "tracked.txt").write_text("modified\x00binary\n")
    (repo / "deleted.txt").write_text("gone\n")
    _git(repo, "add", "deleted.txt")
    _git(repo, "commit", "-m", "add delete target")
    (repo / "deleted.txt").unlink()
    (repo / "new.bin").write_bytes(b"\x00\xffpayload")
    (repo / "new-exec").write_text("#!/bin/sh\nexit 0\n")
    (repo / "new-exec").chmod(0o755)
    (repo / "ignored.txt").write_text("private local value")

    destination = tmp_path / "frozen"
    result = capture_source(repo, destination, include_local=True)

    assert (destination / "tracked.txt").read_bytes() == b"modified\x00binary\n"
    assert not (destination / "deleted.txt").exists()
    assert (destination / "new.bin").read_bytes() == b"\x00\xffpayload"
    assert (destination / "new-exec").stat().st_mode & 0o111
    assert not (destination / "ignored.txt").exists()
    assert result["changed_files"] == ["deleted.txt", "new-exec", "new.bin", "tracked.txt"]
    assert result["digest"] == tree_digest(destination)


@pytest.mark.parametrize("custom_location", [False, True])
def test_include_local_honors_global_git_ignore(repo, tmp_path, monkeypatch, custom_location):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("GIT_CONFIG_GLOBAL")
    config = tmp_path / ".gitconfig"
    if custom_location:
        config = tmp_path / "other-config"
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    config.write_text("[core]\n    excludesFile = ~/global ignores\n")
    (tmp_path / "global ignores").write_text("private.json\ntracked.txt\n")
    (repo / "private.json").write_text("private")
    (repo / "tracked.txt").write_text("updated")
    (repo / "visible.json").write_text("visible")

    destination = tmp_path / "frozen"
    result = capture_source(repo, destination, include_local=True)
    assert result["changed_files"] == ["tracked.txt", "visible.json"]
    assert not (destination / "private.json").exists()
    assert (destination / "tracked.txt").read_text() == "updated"
    assert "excludesfile" not in _git(destination, "config", "--local", "--list").lower()


def test_include_local_rejects_unreadable_git_settings(repo, tmp_path, monkeypatch):
    config = tmp_path / "invalid-config"
    config.write_text("[unterminated")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    with pytest.raises(RuntimeError, match="ignore settings"):
        capture_source(repo, tmp_path / "frozen", include_local=True)
    assert not (tmp_path / "frozen").exists()


def test_renames_are_reported_as_deleted_and_added_paths(repo: Path, tmp_path: Path) -> None:
    (repo / "old.txt").write_text("rename me")
    _git(repo, "add", "old.txt")
    _git(repo, "commit", "-m", "add old")
    (repo / "old.txt").rename(repo / "new.txt")

    result = capture_source(repo, tmp_path / "frozen", include_local=True)

    assert result["changed_files"] == ["new.txt", "old.txt"]
    assert not (tmp_path / "frozen" / "old.txt").exists()
    assert (tmp_path / "frozen" / "new.txt").read_text() == "rename me"


def test_local_changes_are_rejected_for_non_head_ref(repo: Path, tmp_path: Path) -> None:
    (repo / "tracked.txt").write_text("local")
    with pytest.raises(ValueError, match="current HEAD"):
        capture_source(repo, tmp_path / "frozen", ref="main", include_local=True)


def test_escaping_local_symlink_fails_and_removes_partial_capture(repo: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.write_text("not captured")
    (repo / "escape").symlink_to(outside)
    destination = tmp_path / "frozen"

    with pytest.raises(ValueError, match="escapes"):
        capture_source(repo, destination, include_local=True)

    assert not destination.exists()


def test_private_paths_are_omitted(repo: Path, tmp_path: Path) -> None:
    for rel in (".env.prod", ".sf/state.json", ".sfdx/auth.json", ".cumulusci/orgs.json", "private.key", "cert.pem"):
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("secret")

    destination = tmp_path / "frozen"
    capture_source(repo, destination, include_local=True)

    for rel in (".env.prod", ".sf/state.json", ".sfdx/auth.json", ".cumulusci/orgs.json", "private.key", "cert.pem"):
        assert not (destination / rel).exists()


def test_concurrent_worktree_edit_fails_closed(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (repo / "tracked.txt").write_text("before")
    original = source_module._apply_local_changes

    def edit_after_copy(source: Path, destination: Path, paths: list[str]) -> None:
        original(source, destination, paths)
        (source / "tracked.txt").write_text("during capture")

    monkeypatch.setattr(source_module, "_apply_local_changes", edit_after_copy)
    destination = tmp_path / "frozen"

    with pytest.raises(RuntimeError, match="source changed"):
        capture_source(repo, destination, include_local=True)

    assert not destination.exists()


def test_concurrent_head_change_fails_closed(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original = source_module._copy_commit

    def commit_after_copy(source: Path, destination: Path, commit: str, exclusions) -> None:
        original(source, destination, commit, exclusions)
        (source / "new-commit.txt").write_text("arrived during capture")
        _git(source, "add", "new-commit.txt")
        _git(source, "commit", "-m", "concurrent commit")

    monkeypatch.setattr(source_module, "_copy_commit", commit_after_copy)
    destination = tmp_path / "frozen"

    with pytest.raises(RuntimeError, match="HEAD changed"):
        capture_source(repo, destination)

    assert not destination.exists()


def test_existing_destination_is_never_reused(repo: Path, tmp_path: Path) -> None:
    destination = tmp_path / "frozen"
    destination.mkdir()
    with pytest.raises(FileExistsError):
        capture_source(repo, destination)
    assert list(destination.iterdir()) == []


def test_digest_detects_content_mode_and_link_changes(tmp_path: Path) -> None:
    root = tmp_path / "tree"
    root.mkdir()
    path = root / "file"
    path.write_text("one")
    first = tree_digest(root)
    path.write_text("two")
    second = tree_digest(root)
    path.chmod(0o755)
    third = tree_digest(root)
    (root / "link").symlink_to("file")
    fourth = tree_digest(root)

    assert len({first, second, third, fourth}) == 4


def test_digest_rejects_escaping_links(tmp_path: Path) -> None:
    root = tmp_path / "tree"
    root.mkdir()
    (root / "escape").symlink_to(tmp_path / "secret")
    with pytest.raises(ValueError, match="escapes"):
        tree_digest(root)


def test_tracked_secret_rejects_entire_clone(repo, tmp_path):
    (repo / ".env.production").write_text("fixture")
    _git(repo, "add", ".env.production")
    _git(repo, "commit", "-m", "private file fixture")
    destination = tmp_path / "frozen"
    with pytest.raises(ValueError, match="Private or generated"):
        capture_source(repo, destination)
    assert not destination.exists()


def test_tracked_nested_repository_is_not_silently_empty(repo, tmp_path):
    _git(repo, "update-index", "--add", "--cacheinfo", "160000", _git(repo, "rev-parse", "HEAD"), "vendor")
    _git(repo, "commit", "-m", "gitlink fixture")
    with pytest.raises(ValueError, match="Nested Git"):
        capture_source(repo, tmp_path / "frozen")


def test_sparse_capture_uses_root_relative_directories_and_filters_local_changes(repo, tmp_path):
    omitted = ("docs/file", "tests/test.py", ".github/task", ".agents/example", ".claude/example",
               ".claude-plugin/example", ".codex-plugin/example", "docker/example", "scripts/erd/example",
               "scripts/doc_snapshot/example", "scripts/txn_data_harness/docs/example")
    retained = ("robot/tests/suite.robot", "nested/docs/file", "scripts/ai/example.py",
                "scripts/txn_data_harness/example.py", "skills/example/scripts/task.py")
    for rel in (*omitted, *retained):
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("tracked")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "input paths")
    (repo / "docs/file").write_text("local")
    (repo / "docs/new").write_text("new")
    (repo / "scripts/erd/new").write_text("new")
    slim = tmp_path / "slim"
    result = capture_source(repo, slim, include_local=True)
    assert result["changed_files"] == []
    omitted_dirs = {str(Path(name).parent) for name in omitted}
    assert omitted_dirs.issubset(result["excluded_directories"])
    assert not any((slim / name).exists() for name in omitted_dirs)
    assert all((slim / name).is_file() for name in retained)
    assert _git(slim, "status", "--porcelain") == ""
    custom = tmp_path / "custom"
    custom.write_text("# example\n\nnested/docs/\n")
    alt = tmp_path / "alt"
    plan = capture_source(repo, alt, exclude_file=custom, include_local=True)
    assert plan["excluded_directories"] == ["nested/docs"] and not (alt / "nested/docs").exists()
    assert (alt / "docs/file").read_text() == "local"
    assert (alt / "docs/new").read_text() == "new"
    assert (alt / "scripts/erd/new").read_text() == "new"
    full = tmp_path / "full"
    assert capture_source(repo, full, exclude_file=None)["excluded_directories"] == []
    assert (full / "docs/file").read_text() == "tracked"
    assert all((full / name).is_file() for name in omitted)


@pytest.mark.parametrize("bad", ["/", "../secrets", "foo/../bar", "foo//bar", ".git", "a/.GIT", "a*", "!foo"])
def test_exclusion_patterns_cannot_inject_git_rules(tmp_path, bad):
    file = tmp_path / "exclude"
    file.write_text(bad)
    with pytest.raises(ValueError, match="Invalid directory"):
        source_module.read_exclusions(file)


def test_excluded_tree_does_not_hide_private_git_blobs(repo, tmp_path):
    (repo / "docs").mkdir()
    (repo / "docs/private.pem").write_text("fixture")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "unsafe file in omitted folder")
    with pytest.raises(ValueError, match="Private or generated"):
        capture_source(repo, tmp_path / "slim")
