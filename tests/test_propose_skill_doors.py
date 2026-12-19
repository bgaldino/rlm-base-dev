#!/usr/bin/env python
"""Offline checks for scripts/ai/propose_skill_doors.py, the first-pass door proposal.

`propose(text)` reads a skill's markdown and returns the `full_doors` value its commands imply:
`build` for anything that builds or flows an org (cci, the build harness), `workstation` for
anything that runs a local tool (sf, python scripts, sfdmu), else `knowledge`. Only fenced code,
inline code and lines that begin with a command count, and only whole words, so prose and look-alike words never raise a label.

Run: python tests/test_propose_skill_doors.py   (stdlib only; no org, no network)
"""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "ai"))

import propose_skill_doors as prop  # noqa: E402
from _harness import Harness  # noqa: E402


def test_commands_set_the_door():
    check("cci in inline code is build", prop.propose("run `cci flow run x`"), "build")
    check("a bare command line is build",
          prop.propose("python scripts/build_harness/harness.py run"), "build")
    check("a bare repo script line is workstation",
          prop.propose("python scripts/ai/query_erd.py"), "workstation")
    check("a bare sf line is workstation", prop.propose("sf data query -q ..."), "workstation")
    check("the build harness in a fence is build",
          prop.propose("```bash\npython scripts/build_harness/harness.py run\n```"), "build")
    check("a repo script in a fence is workstation",
          prop.propose("```\npython scripts/ai/query_erd.py\n```"), "workstation")
    check("sf in inline code is workstation", prop.propose("`sf data query -q ...`"), "workstation")
    check("build wins over workstation",
          prop.propose("`sf org list` then `cci task run y`"), "build")


def test_no_false_hits():
    check("words and prose are knowledge",
          prop.propose("Plain guidance, sfdmu and scientific words"), "knowledge")
    check("sf inside a word is not sf", prop.propose("`transfer` and `sfdmu_plan`"), "knowledge")
    check("cci in a path segment word is not cci", prop.propose("`.cursor/skills/cci-orchestration/x.md`"), "knowledge")
    check("cci in prose outside code is ignored", prop.propose("Ask whether cci is installed."),
          "knowledge")
    check("empty text is knowledge", prop.propose(""), "knowledge")


def test_proposals_read_sub_files():
    with TemporaryDirectory() as root:
        skills = Path(root, ".cursor/skills")
        (skills / "a").mkdir(parents=True)
        (skills / "b").mkdir()
        (skills / "a/SKILL.md").write_text("# A\n\nprose only\n", encoding="utf-8")
        (skills / "a/more.md").write_text("```\ncci task run z\n```\n", encoding="utf-8")
        (skills / "b/SKILL.md").write_text("# B\n\nprose only\n", encoding="utf-8")
        rows = prop.proposals(skills)
        check("a sub-file's command raises its skill", rows, [("a", "build"), ("b", "knowledge")])


if __name__ == "__main__":
    harness = Harness("propose_skill_doors", expected=14)
    check = harness.equal
    sys.exit(harness.run_groups(globals()))
