from __future__ import annotations

from pathlib import Path

import pytest

from scripts.build_harness.isolated import source as source_module
from scripts.build_harness.isolated.source import capture_source, tree_digest


@pytest.fixture(scope="module")
def _repo(tmp_path_factory, commit_fixture):
    root = tmp_path_factory.mktemp("source-repo")
    (root / ".gitignore").write_text("ignored.txt\n")
    (root / "tracked.txt").write_text("committed\n")
    return commit_fixture(root)


@pytest.fixture
def repo(_repo, copy_checkout):
    return copy_checkout(_repo)


def test_captures_commit_as_independent_regular_clone(repo: Path, git, tmp_path: Path) -> None:
    destination = tmp_path / "frozen"
    result = capture_source(repo, destination)

    assert result["commit"] == git(repo, "rev-parse", "HEAD")
    assert result["branch"] == "main"
    assert result["worktree"] == str(repo.resolve())
    assert result["changed_files"] == []
    assert result["include_local"] is False
    assert (destination / ".git").is_dir()
    assert not (destination / ".git" / "objects" / "info" / "alternates").exists()
    assert git(destination, "remote", "get-url", "origin") == "https://github.com/bgaldino/rlm-base-dev"
    assert result["digest"] == tree_digest(destination)


def test_include_local_captures_final_changes_and_omits_ignored_files(repo: Path, git, tmp_path: Path) -> None:
    (repo / "tracked.txt").write_text("modified\x00binary\n")
    (repo / "deleted.txt").write_text("gone\n")
    git(repo, "add", "deleted.txt")
    git(repo, "commit", "-m", "add delete target")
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
def test_include_local_honors_global_git_ignore(repo, git, tmp_path, monkeypatch, custom_location):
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
    assert "excludesfile" not in git(destination, "config", "--local", "--list").lower()


def test_include_local_rejects_unreadable_git_settings(repo, tmp_path, monkeypatch):
    config = tmp_path / "invalid-config"
    config.write_text("[unterminated")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    with pytest.raises(RuntimeError, match="ignore settings"):
        capture_source(repo, tmp_path / "frozen", include_local=True)
    assert not (tmp_path / "frozen").exists()


def test_read_source_file_ref_cannot_include_local(repo, git):
    profile = repo / "scripts/build_harness/scenarios.json"
    profile.parent.mkdir(parents=True, exist_ok=True)
    profile.write_text('{"scenarios": []}\n')
    git(repo, "add", "scripts/build_harness/scenarios.json")
    git(repo, "commit", "-m", "alternate profile")
    git(repo, "branch", "alternate")
    (repo / "scripts/build_harness/scenarios.json").write_text('{"scenarios": [{"scenario_id": "local"}]}\n')
    git(repo, "add", "scripts/build_harness/scenarios.json")
    git(repo, "commit", "-m", "advance current head")

    with pytest.raises(ValueError, match="include_local.*current HEAD"):
        source_module.read_source_file(repo, "alternate", True, "scripts/build_harness/scenarios.json")


def test_capture_source_accepts_head_with_local_edits(repo, tmp_path):
    profile = repo / "scripts/build_harness/scenarios.json"
    profile.parent.mkdir(parents=True, exist_ok=True)
    profile.write_text('{"scenarios": [{"scenario_id": "local"}]}\n')

    result = capture_source(repo, tmp_path / "frozen", ref="HEAD", include_local=True)

    assert result["ref"] == "HEAD"
    assert result["include_local"] is True
    assert b'"local"' in (tmp_path / "frozen/scripts/build_harness/scenarios.json").read_bytes()


def test_capture_source_accepts_current_head_sha_with_local_edits(repo, git, tmp_path):
    profile = repo / "scripts/build_harness/scenarios.json"
    profile.parent.mkdir(parents=True, exist_ok=True)
    profile.write_text('{"scenarios": []}\n')
    head = git(repo, "rev-parse", "HEAD")

    result = capture_source(repo, tmp_path / "frozen", ref=head, include_local=True)

    assert result["commit"] == head
    assert result["include_local"] is True


def test_load_profiles_filters_ids_not_accepted_by_job_spec(repo, git):
    profile = repo / "scripts/build_harness/scenarios.json"
    profile.parent.mkdir(parents=True, exist_ok=True)
    profile.write_text('{"scenarios": ['
                       '{"scenario_id":"ok-1"}, {"scenario_id":"a.b"}, '
                       '{"scenario_id":"a@1"}, {"scenario_id":""}, '
                       '{"scenario_id":"' + "x" * 101 + '"}] }')
    git(repo, "add", "scripts/build_harness/scenarios.json")
    git(repo, "commit", "-m", "profile ids")

    assert source_module.load_profiles(repo) == ["ok-1"]


def test_renames_are_reported_as_deleted_and_added_paths(repo: Path, git, tmp_path: Path) -> None:
    (repo / "old.txt").write_text("rename me")
    git(repo, "add", "old.txt")
    git(repo, "commit", "-m", "add old")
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


def test_concurrent_head_change_fails_closed(repo: Path, git, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    original = source_module._copy_commit

    def commit_after_copy(source: Path, destination: Path, commit: str, exclusions) -> None:
        original(source, destination, commit, exclusions)
        (source / "new-commit.txt").write_text("arrived during capture")
        git(source, "add", "new-commit.txt")
        git(source, "commit", "-m", "concurrent commit")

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


def test_tracked_secret_rejects_entire_clone(repo, git, tmp_path):
    (repo / ".env.production").write_text("fixture")
    git(repo, "add", ".env.production")
    git(repo, "commit", "-m", "private file fixture")
    destination = tmp_path / "frozen"
    with pytest.raises(ValueError, match="Private or generated"):
        capture_source(repo, destination)
    assert not destination.exists()


def test_tracked_nested_repository_is_not_silently_empty(repo, git, tmp_path):
    git(repo, "update-index", "--add", "--cacheinfo", "160000", git(repo, "rev-parse", "HEAD"), "vendor")
    git(repo, "commit", "-m", "gitlink fixture")
    with pytest.raises(ValueError, match="Nested Git"):
        capture_source(repo, tmp_path / "frozen")


def test_sparse_capture_uses_root_relative_directories_and_filters_local_changes(repo, git, tmp_path):
    omitted = ("docs/file", "tests/test.py", ".github/task", ".agents/example", ".claude/example",
               ".claude-plugin/example", ".codex-plugin/example", "docker/example", "scripts/erd/example",
               "scripts/doc_snapshot/example", "scripts/txn_data_harness/docs/example")
    retained = ("robot/tests/suite.robot", "nested/docs/file", "scripts/ai/example.py",
                "scripts/txn_data_harness/example.py", "skills/example/scripts/task.py")
    for rel in (*omitted, *retained):
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("tracked")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "input paths")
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
    assert git(slim, "status", "--porcelain") == ""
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


def test_excluded_tree_does_not_hide_private_git_blobs(repo, git, tmp_path):
    (repo / "docs").mkdir()
    (repo / "docs/private.pem").write_text("fixture")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "unsafe file in omitted folder")
    with pytest.raises(ValueError, match="Private or generated"):
        capture_source(repo, tmp_path / "slim")


@pytest.mark.parametrize("name", [".netrc", "id_rsa", "keys/id_ed25519.pub", "store.jks", "sub/credentials.json",
                                  "org-authurl.txt", ".ssh/config"])
def test_extra_secret_names_are_excluded(name):
    assert source_module._excluded(name)
    assert not source_module._excluded("unpackaged/post_integrations/externalCredentials/X.externalCredential-meta.xml")
