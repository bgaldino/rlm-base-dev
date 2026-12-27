"""Offline checks for scripts/ai/check_helper_imports.py: shared helpers have one import name.

Run: python tests/test_check_helper_imports.py   (stdlib only; no org, no network)
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# The shared scrub (tests/test_claude_hooks.py): drop what would aim git at another repository or
# inject config, and keep the ceiling and discovery variables, which only narrow where git looks.
for _var in [v for v in os.environ
             if v in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                      "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX",
                      "GIT_NAMESPACE", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT")
             or v.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))]:
    os.environ.pop(_var)

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts" / "ai"))
import check_helper_imports as chi  # noqa: E402

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("check helper imports")
check = harness.check
HELPERS = {"sf_errors", "soql_literal"}


def hits(source, rel="tasks/x.py"):
    return chi.names_in(rel, source, HELPERS)


print("package forms are found")
for label, source, rel in [
    ("from scripts.<helper> import", "from scripts.sf_errors import a", "tasks/x.py"),
    ("from scripts import <helper>", "from scripts import sf_errors as e", "tasks/x.py"),
    ("import scripts.<helper>", "import scripts.sf_errors", "tasks/x.py"),
    ("inside a function", "def f():\n    from scripts.sf_errors import a", "tasks/x.py"),
    ("inside a try fallback", "try:\n    import sf_errors\nexcept ImportError:\n    import scripts.sf_errors", "tasks/x.py"),
    ("from ..<helper> import, one folder down", "from ..sf_errors import a", "scripts/pkg/x.py"),
    ("from .. import <helper>", "from .. import sf_errors", "scripts/pkg/x.py"),
    ("from ...<helper> import, two folders down", "from ...sf_errors import a", "scripts/pkg/sub/x.py"),
    ("from .<helper> import, beside the helper", "from .sf_errors import a", "scripts/x.py"),
    ("a module name in a string", 'importlib.import_module("scripts.sf_errors")', "tests/x.py"),
    ("a patch target in a string", 'mock.patch("scripts.sf_errors.sf_error_detail")', "tests/x.py"),
]:
    got = hits(source, rel)
    check(label, [name for _, name in got] == ["sf_errors"], got)
check("the line is the import's own", hits("import os\n\nfrom scripts.sf_errors import a") == [(3, "sf_errors")])
check("two helpers in one import are two findings", len(hits("from scripts import sf_errors, soql_literal")) == 2)

print("everything else is left alone")
for label, source, rel in [
    ("the plain name", "from sf_errors import a\nimport soql_literal", "tasks/x.py"),
    ("a package under scripts/", "from scripts.txn_data_harness.auth import a\nimport scripts.txn_data_harness", "tests/x.py"),
    ("from scripts import <package>", "from scripts import txn_data_harness", "tests/x.py"),
    ("a relative import inside a package", "from .sf_errors import a", "scripts/pkg/x.py"),
    ("a relative import outside scripts/", "from ..sf_errors import a", "tasks/pkg/x.py"),
    ("prose and paths in a string", '"see scripts.sf_errors for more"\n"scripts/sf_errors.py"', "tasks/x.py"),
    ("prose that starts with the dotted name", '"""scripts.sf_errors.sf_error_detail describes a failed call."""', "tasks/x.py"),
    ("a longer name that starts the same", "from scripts.sf_errors_old import a", "tasks/x.py"),
]:
    check(label, hits(source, rel) == [], hits(source, rel))

print("over a tree")
with tempfile.TemporaryDirectory() as tmp:
    files = {
        "scripts/__init__.py": "",
        "scripts/new_helper.py": "",
        "scripts/pkg/inner.py": "from ..new_helper import a\n",
        "tasks/good.py": "from new_helper import a\n",
        "tasks/bad.py": "from scripts.new_helper import a\n",
        "tasks/broken.py": "def (:\n",
    }
    for rel, text in files.items():
        path = Path(tmp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    out = chi.findings(tmp, [*files, "tasks/deleted.py"])
    check("a helper the script does not name is covered", any(o.startswith("tasks/bad.py:1: ") for o in out), out)
    check("a relative import is found", any(o.startswith("scripts/pkg/inner.py:1: ") for o in out), out)
    check("a file that cannot be read is a finding, not a pass",
          any(o.startswith("tasks/broken.py: cannot be read") for o in out), out)
    check("nothing else is reported", len(out) == 3, out)
    real_names_in = chi.names_in

    def unreadable(*_):
        raise PermissionError("denied")

    chi.names_in = unreadable
    try:
        out = chi.findings(tmp, ["tasks/good.py"])
    finally:
        chi.names_in = real_names_in
    check("a file the system will not open is a finding, not a crash",
          len(out) == 1 and out[0].startswith("tasks/good.py: cannot be read") and "denied" in out[0], out)

print("the command")
script = str(REPO / "scripts/ai/check_helper_imports.py")
real = subprocess.run([sys.executable, script], capture_output=True, text=True)
check("the repository is clean", real.returncode == 0, real.stdout + real.stderr)
check("an unknown argument is a tool error", subprocess.run([sys.executable, script, "--x"], capture_output=True).returncode == 2)


def command(root):
    """(exit code, stdout, stderr) of the check run over the repository at `root`."""
    out, err, real_root = io.StringIO(), io.StringIO(), chi.REPO
    chi.REPO = Path(root)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = chi.main([])
    finally:
        chi.REPO = real_root
    return code, out.getvalue(), err.getvalue()


with tempfile.TemporaryDirectory() as tmp:
    code, _, err = command(tmp)
    check("a folder that is not a repository is a tool error", code == 2 and "git ls-files failed" in err, (code, err))
    subprocess.run(["git", "init", "-q", tmp], check=True)
    code, _, err = command(tmp)
    check("a repository with no Python file is a tool error, not a pass", code == 2 and "nothing was checked" in err, (code, err))
    for rel in ("scripts/new_helper.py", "scripts/pkg/bad.py", "robot/deep/bad.py", "bad.py"):
        path = Path(tmp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("from scripts.new_helper import a\n" if path.name == "bad.py" else "", encoding="utf-8")
    subprocess.run(["git", "-C", tmp, "add", "-A"], check=True)
    code, out, _ = command(tmp)
    check("a finding exits 1", code == 1, (code, out))
    found = [line.split(": uses")[0] for line in out.splitlines() if ": uses" in line]
    check("bad imports are reported by path and line, in any folder",
          found == ["bad.py:1", "robot/deep/bad.py:1", "scripts/pkg/bad.py:1"], out)
    (Path(tmp) / "new.py").write_text("import scripts.new_helper\n", encoding="utf-8")
    (Path(tmp) / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
    (Path(tmp) / "ignored.py").write_text("import scripts.new_helper\n", encoding="utf-8")
    _, out, _ = command(tmp)
    check("a new file is checked before it is added, and an ignored one is not",
          "new.py:1: uses" in out and "ignored.py" not in out, out)
with tempfile.TemporaryDirectory() as empty:
    no_git = subprocess.run([sys.executable, script], env={"PATH": empty}, capture_output=True, text=True)
check("a machine without git is a tool error, not a finding",
      no_git.returncode == 2 and "cannot run git" in no_git.stderr, no_git.stderr)

sys.exit(harness.finish())
