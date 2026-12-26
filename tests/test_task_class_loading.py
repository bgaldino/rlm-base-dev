#!/usr/bin/env python3
"""Every task class in cumulusci.yml, and every module of the toolkits tasks can use, loads as `cci` loads it.

`cci` makes `tasks` a package of its own that holds the repository's `tasks/` folder, adds the repository root to the
end of sys.path, but not `scripts/`, and then imports the class a task names. A
module below `scripts/` that imports a helper by its plain name (`from sf_errors import ...`) therefore works from
the command line and fails inside a build, unless it, or the task, puts `scripts/` on the path first. An import
earlier in the same process can hide that, so each module gets a process of its own; one more process loads them
all in the order of cumulusci.yml, as a build does.

Needs CumulusCI, whose own loader is used. No org, no network.
"""
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import Harness  # noqa: E402

harness = Harness("task class loading")
check = harness.check

TOOLKITS = ("scripts/expression_sets", "scripts/decision_tables")

# Run with -I, so neither the current folder, this folder nor PYTHONPATH is on the path. The two lines that add a
# folder are those of CumulusCI's BaseProjectConfig._add_tasks_directory_to_python_path and
# BaseCumulusCI._add_repo_to_path; importing its runtime is what replaces `tasks`.
LOADER = """
import importlib, json, sys
repo, names = sys.argv[1], json.load(sys.stdin)
import cumulusci.core.runtime
from cumulusci.core.utils import import_global
sys.modules["tasks"].__path__.append(repo + "/tasks")
sys.path.append(repo)
problems = {}
for name in names:
    try:
        if name.startswith("tasks."):
            import_global(name)
        else:
            importlib.import_module(name)
    except BaseException as exc:
        problems[name] = f"{type(exc).__name__}: {exc}"
print("LOADED " + json.dumps(problems))
"""


def problems_loading(names, repo=REPO):
    """{name: error} for the names that do not load in one new process."""
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run([sys.executable, "-I", "-B", "-c", LOADER, str(repo)], input=json.dumps(names),
                              capture_output=True, text=True, cwd=empty, timeout=300)
    last = next((line for line in reversed(done.stdout.splitlines()) if line.startswith("LOADED ")), None)
    if last is None:
        return {"the process": f"exit {done.returncode}: {done.stderr[-400:]}"}
    return json.loads(last[len("LOADED "):])


def test_loading():
    config = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))
    classes = list(dict.fromkeys(task["class_path"] for task in config["tasks"].values()
                                 if str(task.get("class_path", "")).startswith("tasks.")))
    by_module = {}
    for name in classes:
        by_module.setdefault(name.rpartition(".")[0], []).append(name)
    toolkit = [f"{folder.replace('/', '.')}.{path.stem}" for folder in TOOLKITS
               for path in sorted((REPO / folder).glob("*.py")) if path.stem != "__init__"]
    check("cumulusci.yml names task classes", len(classes) > 50, len(classes))
    check("each toolkit has its client among the modules", all(
        f"{folder.replace('/', '.')}._client" in toolkit for folder in TOOLKITS), toolkit)

    groups = {**by_module, **{name: [name] for name in toolkit}}
    with ThreadPoolExecutor(6) as pool:
        results = dict(zip(groups, pool.map(problems_loading, groups.values())))
    for name, problems in results.items():
        check(f"{name} loads in a process of its own", not problems, problems)

    everything = problems_loading(classes + toolkit)
    check("all of them load in one process, in the order of cumulusci.yml", not everything, everything)


def test_a_missing_path_line_is_seen():
    with tempfile.TemporaryDirectory() as folder:
        repo = Path(folder)
        (repo / "tasks").mkdir()
        (repo / "scripts/kit").mkdir(parents=True)
        (repo / "scripts/helper_x.py").write_text("VALUE = 1\n")
        (repo / "scripts/kit/_client.py").write_text("from helper_x import VALUE\n")
        (repo / "tasks/bad.py").write_text("from scripts.kit._client import VALUE\nclass T: pass\n")
        (repo / "tasks/good.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            "sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))\n"
            "from scripts.kit._client import VALUE\nclass T: pass\n")
        bad = problems_loading(["tasks.bad.T"], repo)
        check("a plain helper import without scripts/ on the path is a problem",
              "helper_x" in bad.get("tasks.bad.T", ""), bad)
        check("the same with the path line loads", problems_loading(["tasks.good.T"], repo) == {}, "")
        check("one process hides it when the good one comes first",
              problems_loading(["tasks.good.T", "tasks.bad.T"], repo) == {}, "")


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
