#!/usr/bin/env python
"""Offline checks for scripts/ai/build_skills_zip.py.

The zip is the install route for a person who cannot or will not clone the repo, so it must
hold one folder per skill at the top level, only what git lists, no symlinks (an unzip
without symlink support must still work), and the same bytes every time it is built.

Run: python tests/test_build_skills_zip.py   (stdlib only; no org, no network)
"""

import os
import stat
import subprocess
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "ai"))

import build_skills_zip as bsz  # noqa: E402
from _harness import Harness  # noqa: E402

ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def write(root, rel, text="x\n"):
    path = Path(root, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def tree(root):
    """Two skills, a sub-file, a nested scripts/ file, a loose README and a gitignored file."""
    for name in ("alpha", "beta"):
        write(root, f"skills/{name}/SKILL.md", f"---\nname: {name}\n---\n")
    write(root, "skills/alpha/guide.md")
    write(root, "skills/alpha/scripts/x.py", "print(1)\n")
    write(root, "skills/README.md")
    write(root, "skills/loose/notes.md")  # a folder with no SKILL.md is not a skill
    write(root, "skills/alpha/node_modules/pkg/index.js")
    write(root, "LICENSE.txt", "Apache License\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True, env=ENV)
    # The throwaway repo's own ignore list, kept outside the tree so it is not itself a file.
    ignore = Path(root, ".git", "ignore-list.txt")
    ignore.write_text("node_modules/\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "config", "core.excludesFile", str(ignore)],
                   check=True, env=ENV)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, env=ENV)


def test_untracked_and_ignored_files_are_left_out():
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        write(root, "skills/alpha/untracked.md")
        write(root, "skills/gamma/SKILL.md", "---\nname: gamma\n---\n")
        with zipfile.ZipFile(bsz.build(Path(root), Path(out), "1.0.0")) as zf:
            names = zf.namelist()
        check("an untracked file in a skill is left out", "alpha/untracked.md" not in names, names)
        check("an untracked skill is left out", not any(n.startswith("gamma") for n in names), names)
        check("tracked files stay", "alpha/SKILL.md" in names, names)


def test_executable_bit_comes_from_git():
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        git = ["git", "-C", root]
        subprocess.run(git + ["update-index", "--chmod=+x", "skills/alpha/scripts/x.py"],
                       check=True, env=ENV)
        # On disk the bits say the opposite of git's record for both files.
        os.chmod(Path(root, "skills/alpha/scripts/x.py"), 0o644)
        os.chmod(Path(root, "skills/alpha/guide.md"), 0o755)
        with zipfile.ZipFile(bsz.build(Path(root), Path(out), "1.0.0")) as zf:
            mode = {i.filename: i.external_attr >> 16 for i in zf.infolist()}
        check("git's 100755 makes an entry executable even if the disk bit is off",
              mode["alpha/scripts/x.py"] == 0o100755, oct(mode["alpha/scripts/x.py"]))
        check("git's 100644 makes an entry plain even if the disk bit is on",
              mode["alpha/guide.md"] == 0o100644, oct(mode["alpha/guide.md"]))
    with TemporaryDirectory() as root:
        write(root, "f.txt")
        os.chmod(Path(root, "f.txt"), 0o755)
        check("with no git mode the disk bit is the fallback",
              bsz._is_executable(Path(root), "f.txt", None)
              and not bsz._is_executable(Path(root), "f.txt", "100644"))


def test_release_workflow_pins_safety_properties():
    """Pin what the release workflow must keep (this reads the text, it does not parse the YAML): name, job, triggers, rerun and prerelease handling, and no ${{ }} in a script."""
    text = Path(HERE, "..", ".github", "workflows", "skills-zip.yml").read_text(encoding="utf-8")
    lines = text.splitlines()
    check("the workflow name is unchanged", "name: Build skills zip" in lines)
    check("the job id is skills-zip", "  skills-zip:" in lines)
    check("it triggers on a manual dispatch and a skills-v tag only",
          "  workflow_dispatch:" in lines and '      - "skills-v*"' in lines
          and "  pull_request:" not in lines and "  schedule:" not in lines)
    check("the checkout does not persist credentials", "persist-credentials: false" in text)
    check("there is a concurrency group", "\nconcurrency:\n  group: skills-zip-" in text)
    check("the tag is checked against main before a release",
          "merge-base --is-ancestor" in text and "refs/remotes/origin/main" in text)
    check("a rerun on an existing tag uploads to the release instead of failing",
          'gh release view "$TAG"' in text and 'gh release upload "$TAG" "$ZIP" --clobber' in text
          and text.index("gh release view") < text.index("gh release create"))
    check("a version containing a hyphen is a prerelease",
          "*-*) flags+=(--prerelease)" in text and '"${flags[@]}"' in text)
    check("a rerun sets the prerelease flag again to match the version, after the upload",
          'gh release edit "$TAG" "--prerelease=$prerelease"' in text
          and 'prerelease=true' in text and 'prerelease=false' in text
          and text.index('gh release upload') < text.index('gh release edit')
          < text.index('gh release create'))
    release = text[text.index("Attach the zip to a release"):]
    check("the release step reads tag and zip folder from env, quoted",
          "TAG: ${{ github.ref_name }}" in release and "ZIP_DIR: ${{ runner.temp }}/skills" in release
          and "$TAG" in release and '"$ZIP"' in release)
    build_job, release_job = text.split("\n  release:\n")
    check("the build job, which a manual run uses, has read-only contents",
          "contents: read" in build_job and "contents: write" not in build_job)
    check("only the tag-push release job has contents: write",
          release_job.count("contents: write") == 1 and "github.event_name == 'push'" in release_job
          and "needs: skills-zip" in release_job and text.count("contents: write") == 1)
    bad, in_run, indent = [], False, 0
    for line in lines:
        stripped = line.lstrip()
        width = len(line) - len(stripped)
        if in_run and stripped and width <= indent:
            in_run = False
        if in_run and "${{" in line:
            bad.append(line)
        if stripped.startswith("run:"):
            if "${{" in line:
                bad.append(line)
            in_run, indent = stripped.rstrip().endswith("|"), width
    check("no ${{ }} expression inside a run: block", not bad, bad)


def test_layout():
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        path = bsz.build(Path(root), Path(out), "1.2.3")
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            check("the file is named for the version", path.name == "rlm-base-skills-1.2.3.zip",
                  path.name)
            check("skill ids and the license are the top level",
                  {n.split("/")[0] for n in names} == {"alpha", "beta", "LICENSE.txt"}, names)
            check("the license sits at the archive root with the repository's bytes",
                  zf.read("LICENSE.txt") == b"Apache License\n", names)
            check("the license has the fixed timestamp and a plain mode",
                  zf.getinfo("LICENSE.txt").date_time == (1980, 1, 1, 0, 0, 0)
                  and zf.getinfo("LICENSE.txt").external_attr >> 16 == 0o100644)
            check("SKILL.md, a sub-file and a nested file are kept",
                  all(n in names for n in ("alpha/SKILL.md", "alpha/guide.md",
                                           "alpha/scripts/x.py", "beta/SKILL.md")), names)
            check("loose files and a folder without SKILL.md are left out",
                  not any(n.startswith(("README", "loose", "NOTICE")) for n in names), names)
            check("a gitignored file is left out",
                  not any("node_modules" in n for n in names), names)
            check("no absolute or parent-relative names",
                  not any(n.startswith(("/", "..")) or "/../" in n for n in names), names)
            check("no entry is a symlink",
                  all(not stat.S_ISLNK(i.external_attr >> 16) for i in zf.infolist()))
            check("each file appears once", len(names) == len(set(names)), names)
            check("content round-trips", zf.read("alpha/scripts/x.py") == b"print(1)\n")


def test_reproducible():
    with TemporaryDirectory() as root, TemporaryDirectory() as one, TemporaryDirectory() as two:
        tree(root)
        a = bsz.build(Path(root), Path(one), "1.0.0").read_bytes()
        os.utime(Path(root, "skills/alpha/guide.md"), (1, 1))
        b = bsz.build(Path(root), Path(two), "1.0.0").read_bytes()
        check("two builds of one tree are byte-identical", a == b)


def can_symlink():
    with TemporaryDirectory() as d:
        try:
            os.symlink("x", Path(d, "l"))
            return True
        except (OSError, NotImplementedError):
            return False


def test_license_and_notice():
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        write(root, "NOTICE", "notice\n")
        subprocess.run(["git", "-C", root, "add", "-A"], check=True, env=ENV)
        with zipfile.ZipFile(bsz.build(Path(root), Path(out), "1.0.0")) as zf:
            names = zf.namelist()
            check("a tracked NOTICE joins the license at the root",
                  {n.split("/")[0] for n in names} == {"alpha", "beta", "LICENSE.txt", "NOTICE"}
                  and zf.read("NOTICE") == b"notice\n", names)
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        subprocess.run(["git", "-C", root, "rm", "-q", "--cached", "LICENSE.txt"], check=True,
                       env=ENV)
        refused("a license git does not track", root, out, "LICENSE.txt")
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        subprocess.run(["git", "-C", root, "rm", "-q", "-f", "LICENSE.txt"], check=True, env=ENV)
        refused("a missing license", root, out, "LICENSE.txt")
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        write(root, "NOTICE", "untracked\n")
        refused("an untracked NOTICE", root, out, "NOTICE")
    if not can_symlink():
        print("  skip: symlinks cannot be created here")
        return
    for name in ("LICENSE.txt", "NOTICE"):
        with TemporaryDirectory() as root, TemporaryDirectory() as out:
            tree(root)
            write(root, "real.txt", "real\n")
            if name == "LICENSE.txt":
                Path(root, name).unlink()
            os.symlink("real.txt", Path(root, name))
            subprocess.run(["git", "-C", root, "add", "-A"], check=True, env=ENV)
            refused(f"a symlinked {name}", root, out, name)


def test_symlink_in_any_parent_is_refused():
    """A tracked skill folder swapped for a link, unstaged, still lists its children as regular
    files; every step from the repository root down to the file must be a real folder."""
    if not can_symlink():
        print("  skip: symlinks cannot be created here")
        return
    import shutil
    for label, rel in (("a skill folder", "skills/alpha"),
                       ("the skills root", "skills"),
                       ("a nested folder", "skills/alpha/scripts")):
        with TemporaryDirectory() as root, TemporaryDirectory() as out, \
                TemporaryDirectory() as elsewhere:
            tree(root)
            shutil.copytree(Path(root, rel), Path(elsewhere, "copy"))
            shutil.rmtree(Path(root, rel))
            os.symlink(Path(elsewhere, "copy"), Path(root, rel))
            refused(f"{label} replaced by a link", root, out, rel)
            try:
                bsz.refuse_links_and_gaps(Path(root))
                check(f"{label}: the shared guard refuses too", False)
            except ValueError as exc:
                check(f"{label}: the shared guard refuses too", "is a symlink" in str(exc), str(exc))


def refused(label, root, out, needle):
    """build() into a folder that does not exist yet must raise ValueError naming needle."""
    target = Path(out, "dist")
    try:
        bsz.build(Path(root), target, "1.0.0")
        check(f"{label}: refused", False)
    except ValueError as exc:
        check(f"{label}: refused, naming it", needle in str(exc), str(exc))
    check(f"{label}: no zip and no output folder is left", not target.exists(),
          os.listdir(out))


def test_refusals_write_nothing():
    cases = {
        "a link to a file": ("alpha/link.md", "guide.md"),
        "a link to a folder": ("alpha/dirlink", "scripts"),
        "a dangling link": ("alpha/dangling.md", "nowhere.md"),
        "a symlinked skill folder": ("linked", "alpha"),
    }
    for label, (rel, dest) in cases.items():
        with TemporaryDirectory() as root, TemporaryDirectory() as out:
            tree(root)
            os.symlink(dest, Path(root, "skills", rel))
            refused(label, root, out, rel)
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        subprocess.run(["git", "-C", root, "add", "-A"], check=True, env=ENV)
        os.unlink(Path(root, "skills/alpha/guide.md"))
        refused("a file git lists that is gone from disk", root, out, "alpha/guide.md")
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        write(root, "skills/alpha/SKILL.md")  # a folder that is not a git work tree
        try:
            bsz.build(Path(root), Path(out), "1.0.0")
            check("outside a git checkout the build is refused", False)
        except ValueError as exc:
            check("outside a git checkout the build says it needs one", "git" in str(exc), str(exc))
        check("nothing is written outside a git checkout", list(Path(out).iterdir()) == [])
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        for bad in ("", "../x", "1/2", "a b"):
            try:
                bsz.build(Path(root), Path(out), bad)
                check(f"version {bad!r} is refused", False)
            except ValueError:
                check(f"version {bad!r} is refused", True)


def test_tracked_file_replaced_on_disk_is_refused():
    """The file lister keeps only paths that are files on disk, so a tracked file replaced by a
    folder, a link to a folder or a broken link would drop out of the zip unnoticed (for
    SKILL.md, a whole skill). The guard must stop the build and name the path."""
    cases = [("alpha/SKILL.md", "an empty folder"), ("alpha/guide.md", "a folder with a file")]
    if can_symlink():
        cases += [("alpha/SKILL.md", "a link to a folder"), ("alpha/guide.md", "a broken link")]
    for rel, what in cases:
        with TemporaryDirectory() as root, TemporaryDirectory() as out:
            tree(root)  # tree() stages everything, so the path is tracked
            path = Path(root, "skills", rel)
            path.unlink()
            if what == "a link to a folder":
                os.symlink("scripts", path)
            elif what == "a broken link":
                os.symlink("nowhere.md", path)
            else:
                path.mkdir()
                if what == "a folder with a file":
                    write(root, f"skills/{rel}/inner.md")
            refused(f"tracked {rel} replaced by {what}", root, out, rel)
            try:
                bsz.refuse_links_and_gaps(Path(root))
                check(f"tracked {rel} replaced by {what}: the shared guard refuses", False)
            except ValueError as exc:
                check(f"tracked {rel} replaced by {what}: the shared guard refuses",
                      rel in str(exc), str(exc))


def test_git_tracked_symlink_modes_refused():
    """With core.symlinks=false git checks a link out as a plain file holding its target, so
    the working tree alone cannot tell; the index mode (120000) can. A 160000 entry is a
    submodule."""
    for mode, label, needle in (("120000", "a path git tracks as a symlink", "tracks it as a symlink"),
                                ("160000", "a submodule entry", "submodule")):
        with TemporaryDirectory() as root, TemporaryDirectory() as out:
            tree(root)
            write(root, "skills/alpha/fake.md", "guide.md")  # a regular file on disk
            blob = subprocess.run(["git", "-C", root, "hash-object", "-w",
                                   "skills/alpha/fake.md"], capture_output=True,
                                  text=True, check=True, env=ENV).stdout.strip()
            subprocess.run(["git", "-C", root, "update-index", "--add", "--cacheinfo",
                            f"{mode},{blob},skills/alpha/fake.md"], check=True, env=ENV)
            check(f"{label}: the file on disk is not a symlink",
                  not Path(root, "skills/alpha/fake.md").is_symlink())
            refused(label, root, out, "alpha/fake.md")
            try:
                bsz.refuse_links_and_gaps(Path(root))
                check(f"{label}: the shared guard refuses with its own message", False)
            except ValueError as exc:
                check(f"{label}: the shared guard refuses with its own message",
                      needle in str(exc), str(exc))


def test_a_non_utf8_file_name_is_a_clean_refusal():
    """git prints names as raw bytes; one that is not UTF-8 stops the build with a ValueError
    (a one-line CLI error), not a UnicodeDecodeError traceback."""
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        blob = subprocess.run(["git", "-C", root, "hash-object", "-w", "--stdin"], input=b"x\n",
                              capture_output=True, check=True, env=ENV).stdout.decode().strip()
        name = b"skills/alpha/bad-\xff.md"
        subprocess.run([b"git", b"-C", os.fsencode(root), b"update-index", b"--add",
                        b"--cacheinfo", b"100644," + blob.encode() + b"," + name],
                       check=True, env=ENV)
        refused("a non-UTF-8 file name", root, out, "not valid UTF-8")
        script = os.path.join(HERE, "..", "scripts", "ai", "build_skills_zip.py")
        run = subprocess.run([sys.executable, script, "--out", out, "--version", "2.0.0",
                              "--root", root], capture_output=True, text=True)
        check("the CLI exits 1 with one error line and no traceback",
              run.returncode == 1 and "Traceback" not in run.stderr
              and len(run.stderr.strip().splitlines()) == 1, run.stderr)


def force_add(root, rel):
    """Write `rel`, which the throwaway repo ignores, and make git track it all the same."""
    ignore = Path(root, ".git", "ignore-list.txt")
    ignore.write_text("node_modules/\n__pycache__/\n*.pyc\n", encoding="utf-8")
    write(root, rel)
    subprocess.run(["git", "-C", root, "add", "-f", "--", rel], check=True, env=ENV)
    listed = subprocess.run(["git", "-C", root, "ls-files", "--", rel], check=True, env=ENV,
                            capture_output=True, text=True).stdout
    check(f"fixture: git tracks {rel}", listed == rel + "\n", listed)


def test_tracked_nested_cache_refused_before_output():
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        rel = "skills/alpha/scripts/lib/__pycache__/marker.txt"  # not bytecode: the folder decides
        force_add(root, rel)
        refused("a tracked file in a nested cache folder", root, out, f"{rel} is in a __pycache__ folder")


def test_tracked_standalone_pyc_refused_before_output():
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        rel = "skills/alpha/scripts/helper.pyc"
        force_add(root, rel)
        refused("a tracked .pyc outside any cache folder", root, out, f"{rel} is Python bytecode")
        script = os.path.join(HERE, "..", "scripts", "ai", "build_skills_zip.py")
        run = subprocess.run([sys.executable, script, "--out", str(Path(out, "dist")), "--version", "2.0.0",
                              "--root", root], capture_output=True, text=True)
        check("the CLI exits 1, names the .pyc and writes nothing",
              run.returncode == 1 and rel in run.stderr and not Path(out, "dist").exists(), run.stdout + run.stderr)


def test_ignored_local_cache_is_absent_from_zip():
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        for rel in ("skills/alpha/x.pyc.md", "skills/alpha/__pycache__old/x.md"):
            force_add(root, rel)  # look-alikes: neither is bytecode or in a cache folder
        cache = Path(root, "skills/alpha/scripts/lib/__pycache__/helper.pyc")
        write(root, cache.relative_to(root), "local\n")
        with zipfile.ZipFile(bsz.build(Path(root), Path(out), "1.0.0")) as zf:
            names = zf.namelist()
        check("an ignored local cache stays out of the zip, and the rest ships",
              not any("__pycache__/" in n or n.endswith(".pyc") for n in names)
              and {"alpha/SKILL.md", "alpha/scripts/x.py", "alpha/x.pyc.md", "alpha/__pycache__old/x.md"} <= set(names), names)
        check("the local cache is left as it was", cache.read_text() == "local\n")


def test_cli():
    with TemporaryDirectory() as root, TemporaryDirectory() as out:
        tree(root)
        script = os.path.join(HERE, "..", "scripts", "ai", "build_skills_zip.py")
        run = subprocess.run([sys.executable, script, "--out", out, "--version", "2.0.0",
                              "--root", root], capture_output=True, text=True)
        want = str(Path(out, "rlm-base-skills-2.0.0.zip"))
        check("the CLI prints the path it wrote", run.returncode == 0 and run.stdout.strip() == want,
              run.stdout + run.stderr)
        run = subprocess.run([sys.executable, script, "--out", out], capture_output=True, text=True)
        check("--version is required", run.returncode != 0)


if __name__ == "__main__":
    harness = Harness("build_skills_zip", expected=103)
    check = harness.check
    sys.exit(harness.run_groups(globals()))
