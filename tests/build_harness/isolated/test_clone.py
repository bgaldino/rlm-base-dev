"""The worker checkout must remain independent of the sealed job."""

import stat
import subprocess

import pytest

from scripts.build_harness.isolated import source


@pytest.mark.parametrize("fallback", [False, True])
def test_clone_preserves_git_files_links_and_modes(tmp_path, monkeypatch, fallback):
    root, work = tmp_path / "sealed source", tmp_path / "work"
    (root / ".git").mkdir(parents=True)
    pack = root / ".git" / "fixture.pack"
    pack.write_bytes(b"data")
    script = root / "run"
    script.write_text("original")
    script.chmod(0o751)
    (root / "link").symlink_to("run")
    if fallback:
        def partial_copy(args, **kwargs):
            args[-1].mkdir()
            (args[-1] / "partial").touch()
            raise subprocess.CalledProcessError(1, args)

        monkeypatch.setattr(source.subprocess, "run", partial_copy)

    source.clone_tree(root, work)
    assert source.tree_digest(work) == source.tree_digest(root)
    assert stat.S_IMODE((work / "run").stat().st_mode) == 0o751
    assert (work / "link").is_symlink()
    for path in (pack, script):
        copied = work / path.relative_to(root)
        assert copied.read_bytes() == path.read_bytes() and not copied.samefile(path)
        copied.write_text("worker change")
    assert pack.read_bytes() == b"data" and script.read_text() == "original"
    assert not list(tmp_path.glob(".cloning-*"))


@pytest.mark.parametrize(("platform", "clone_flag"), [("linux", "--reflink=auto"), ("darwin", "-cR")])
def test_clone_does_not_replace_a_concurrent_checkout(tmp_path, monkeypatch, platform, clone_flag):
    root, work = tmp_path / "source", tmp_path / "work"
    root.mkdir()

    def race(args, **kwargs):
        assert clone_flag in args
        work.mkdir()
        (work / "keep").touch()
        args[-1].mkdir()

    monkeypatch.setattr(source.sys, "platform", platform)
    monkeypatch.setattr(source.subprocess, "run", race)
    with pytest.raises(FileExistsError):
        source.clone_tree(root, work)
    assert (work / "keep").exists()
    assert not list(tmp_path.glob(".cloning-*"))


def test_clone_failure_cleans_only_temporary_files(tmp_path, monkeypatch):
    root, work = tmp_path / "source", tmp_path / "work"
    root.mkdir()
    (root / "keep").touch()

    def fail(root, staged, **kwargs):
        staged.mkdir()
        (staged / "partial").touch()
        raise OSError("copy failed")

    monkeypatch.setattr(source.sys, "platform", "unsupported")
    monkeypatch.setattr(source.shutil, "copytree", fail)
    with pytest.raises(OSError, match="copy failed"):
        source.clone_tree(root, work)
    assert (root / "keep").exists() and not work.exists()
    assert not list(tmp_path.glob(".cloning-*"))
