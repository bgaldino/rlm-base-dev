#!/usr/bin/env python3
"""setup-workshop-pack.sh picks where the pack goes; from a plugin install it must be told.

The script defaults the pack to a folder beside the Foundations clone. A plugin install keeps
its copy of the repository inside the agent's plugin folder, with no git data, so "beside" is a
folder the user never sees and that a plugin update can remove. Run from such a copy with no
pack folder, the script stops and asks for one. A clone keeps the default.

The workbook checksum cannot be met by a test file, so these runs stop at that check: reaching
it shows the location check passed. Stdlib only; no network.

Run with: python tests/test_setup_workshop_pack.py
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bash" / "setup-workshop-pack.sh"


class SetupWorkshopPack(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "cache" / "install"
        (self.root / "scripts" / "bash").mkdir(parents=True)
        self.script = self.root / "scripts" / "bash" / SCRIPT.name
        shutil.copy2(SCRIPT, self.script)
        self.workbook = self.tmp / "book.xlsx"
        self.workbook.write_bytes(b"not the workbook")

    def run_script(self, *args):
        return subprocess.run(["bash", str(self.script), *args], capture_output=True, text=True,
                              cwd=self.tmp, timeout=60)

    def test_plugin_install_without_a_pack_folder_is_refused(self):
        done = self.run_script(str(self.workbook))
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("second argument", done.stderr)
        self.assertNotIn("not the workshop workbook", done.stderr)
        self.assertFalse((self.root.parent / "qb-workshop-pack").exists(),
                         "nothing may be created beside the install")

    def test_plugin_install_with_a_pack_folder_goes_on_to_the_workbook_check(self):
        done = self.run_script(str(self.workbook), str(self.tmp / "pack"))
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("not the workshop workbook", done.stderr)
        self.assertNotIn("second argument", done.stderr)

    def test_a_clone_keeps_the_default_location(self):
        (self.root / ".git").mkdir()
        done = self.run_script(str(self.workbook))
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("not the workshop workbook", done.stderr)
        self.assertNotIn("second argument", done.stderr)

    def test_a_worktree_counts_as_a_clone(self):
        (self.root / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
        done = self.run_script(str(self.workbook))
        self.assertIn("not the workshop workbook", done.stderr)


if __name__ == "__main__":
    unittest.main()
