#!/usr/bin/env python
"""Offline checks for scripts/ai/check_docs_entry_paths.py.

The check keeps three things the docs sweep settled from drifting back: every guide is listed
in the docs index, the retired name of the hosted MCP product stays where its retirement is
described, and a clone command stays in the pages that own cloning. Each rule is tried here on
a throwaway repository, in both directions. The real tree is the gate check's own job: it
runs on every change, so this suite reads no repository file.

Run: python tests/test_check_docs_entry_paths.py   (stdlib only; no org, no network)
"""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "ai"))

import check_docs_entry_paths as cdp  # noqa: E402
from _harness import Harness  # noqa: E402

RETIRED = "Headless 360"
PAGE = "notes/page.md"                      # an ordinary page, in no list
GUIDE = cdp.GUIDES + "/extra-guide.md"      # a guide the good tree does not have
ALLOWED = tuple(dict.fromkeys(cdp.RETIRED_NAME_ALLOWED + cdp.CLONE_ALLOWED))


def index_for(files):
    """An index that links every guide directly under the guides folder."""
    names = [rel[len(cdp.GUIDES) + 1:] for rel in files
             if rel.startswith(cdp.GUIDES + "/") and "/" not in rel[len(cdp.GUIDES) + 1:]]
    return "".join(f"| x | [x](guides/{name}) |\n" for name in sorted(names))


def good():
    """Every allowed path as a plain file, one ordinary page, and an index that lists the guides."""
    files = {rel: "Text.\n" for rel in ALLOWED}
    files[PAGE] = "Start here. A regular `git clone` also works.\n"
    files[cdp.INDEX] = index_for(files)
    return files


GOOD = good()


def problems(files, untracked=()):
    """find_problems on a throwaway repository holding `files` (path -> text)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    with TemporaryDirectory() as root:
        subprocess.run(["git", "init", "-q", root], check=True, env=env)
        for rel, text in files.items():
            path = Path(root, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(text, bytes):
                path.write_bytes(text)
            else:
                path.write_text(text, encoding="utf-8")
        tracked = [rel for rel in files if rel not in untracked]
        subprocess.run(["git", "-C", root, "add", "--", *tracked], check=True, env=env)
        return cdp.find_problems(root)


def with_file(rel, text):
    files = dict(GOOD)
    files[rel] = text
    return files


def test_good_tree():
    check("the good tree has no problems", problems(GOOD) == [], problems(GOOD))


def test_unlisted_guide():
    got = problems(with_file(GUIDE, "New.\n"))
    check("a guide the index does not link is reported",
          len(got) == 1 and got[0].startswith(f"{GUIDE}: not linked"), got)
    files = with_file(GUIDE, "New.\n")
    files[cdp.INDEX] = index_for(files)
    check("linking it clears the report", problems(files) == [], problems(files))
    got = problems(with_file(cdp.GUIDES + "/sub/extra.md", "Extra.\n"))
    check("a page in a subfolder of the guides is not required in the index", got == [], got)
    got = problems(with_file(GUIDE, "Draft.\n"), untracked=(GUIDE,))
    check("an untracked guide is not reported", got == [], got)
    files = {k: v for k, v in GOOD.items() if k != cdp.INDEX}
    got = problems(files)
    check("a missing index is reported once, by name",
          got == [f"{cdp.INDEX}: missing or unreadable, so no guide is listed"], got)


def test_retired_name():
    got = problems(with_file(PAGE, f"Use {RETIRED} to connect.\n"))
    check("the retired name in a guide is reported with its line",
          len(got) == 1 and got[0].startswith(f"{PAGE}:1:"), got)
    got = problems(with_file("conf/build.yml", f"# the {RETIRED.upper()}  server\n"))
    check("it is found in a non-Markdown file, whatever the case",
          len(got) == 1 and got[0].startswith("conf/build.yml:1:"), got)
    got = problems(with_file("conf/build.yml", "servers: [platform/headless-360]\n"))
    check("the server's API name, with a hyphen, is not the product name", got == [], got)
    for rel in cdp.RETIRED_NAME_ALLOWED:
        got = problems(with_file(rel, f"The {RETIRED} MCP Server retires.\n"))
        check(f"{rel} may name it", got == [], got)
    got = problems(with_file(cdp.RETIRED_NAME_SKIPPED[0] + "264/help.md", f"{RETIRED} overview.\n"))
    check("a frozen Salesforce snapshot is skipped", got == [], got)
    got = problems(with_file("assets/logo.png", b"\xff\xfe\x00" + RETIRED.encode()))
    check("a file that is not UTF-8 is skipped", got == [], got)


def test_clone_command():
    got = problems(with_file(PAGE, "```bash\ngit clone https://example.com/r.git\n```\n"))
    check("a clone block outside the owning pages is reported with its line",
          len(got) == 1 and got[0].startswith(f"{PAGE}:2:"), got)
    got = problems(with_file(PAGE, "Run `git clone <url>` first.\n"))
    check("a clone command in a code span is reported", len(got) == 1, got)
    got = problems(with_file(PAGE, "    $ git clone <url>\n"))
    check("an indented command with a prompt is reported", len(got) == 1, got)
    got = problems(with_file(PAGE, "```bash\ngit clone -c core.symlinks=true ...\n```\n"))
    check("a clone with an option is reported", len(got) == 1, got)
    got = problems(with_file(PAGE, "git clone git@example.com:o/r.git\n"))
    check("a clone of an ssh address is reported", len(got) == 1, got)
    for text in ("A regular `git clone` works.\n", "a native git clone turns links into files\n",
                 "Clone the repository first.\n", "`git clone`\n",
                 "Builds run from a regular\ngit clone with a `.git` directory, not a worktree.\n",
                 "On Windows, a native\ngit clone turns links into text files.\n"):
        got = problems(with_file(PAGE, text))
        check(f"prose is not a command: {text.strip()!r}", got == [], got)
    for rel in cdp.CLONE_ALLOWED:
        got = problems(with_file(rel, "```bash\ngit clone <url>\n```\n"))
        check(f"{rel} may hold a clone command", got == [], got)
    got = problems(with_file("scripts/setup.sh", "git clone https://example.com/r.git\n"))
    check("only Markdown is read for clone commands", got == [], got)


def test_stale_allowance():
    for rel in ALLOWED:
        files = {k: v for k, v in GOOD.items() if k != rel}
        files[cdp.INDEX] = index_for(files)
        got = problems(files)
        check(f"an allowed path that is gone is reported: {rel}",
              len(got) == 1 and got[0].startswith(f"{rel}: allowed in"), got)


def run_cli(files):
    """The script's exit code and output on a throwaway repository holding `files`."""
    script = os.path.join(HERE, "..", "scripts", "ai", "check_docs_entry_paths.py")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    with TemporaryDirectory() as root:
        subprocess.run(["git", "init", "-q", root], check=True, env=env)
        for rel, text in files.items():
            path = Path(root, rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        subprocess.run(["git", "-C", root, "add", "--", *files], check=True, env=env)
        run = subprocess.run([sys.executable, script, "--root", root],
                             capture_output=True, text=True)
        return run.returncode, run.stdout + run.stderr


def test_cli():
    script = os.path.join(HERE, "..", "scripts", "ai", "check_docs_entry_paths.py")
    code, out = run_cli(GOOD)
    check("the CLI exits 0 on a tree with no problems", code == 0, out)
    code, out = run_cli(with_file(PAGE, f"Use {RETIRED} to connect.\n"))
    check("the CLI exits 1 and prints the problem", code == 1 and f"{PAGE}:1:" in out, out)
    with TemporaryDirectory() as empty:
        run = subprocess.run([sys.executable, script, "--root", empty],
                             capture_output=True, text=True)
        check("the CLI exits 2 where git cannot list files",
              run.returncode == 2 and "cannot list tracked files" in run.stderr,
              run.stdout + run.stderr)


if __name__ == "__main__":
    harness = Harness("check_docs_entry_paths")
    check = harness.check
    sys.exit(harness.run_groups(globals()))
