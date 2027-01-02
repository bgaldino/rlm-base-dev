#!/usr/bin/env python3
"""Every task class in cumulusci.yml, and every module of the toolkits tasks can use, loads as `cci` loads it.

`cci` makes `tasks` a package of its own that holds the repository's `tasks/` folder, adds the repository root to the
end of sys.path, but neither `scripts/` nor a skill's `scripts/`, and then imports the class a task names. A
module there that imports a helper by its plain name (`from sf_errors import ...`) therefore works from
the command line and fails inside a build, unless it, or the task, puts the helper's folder on the path first. An
import earlier in the same process can hide that, so each module gets a process of its own; one more process loads
them all in the order of cumulusci.yml, as a build does.

In that one process every folder that a task has put on the path stays there, and Python takes the first match. So
a name that two folders define would give one task the other's code, without an error. The second test refuses that.

Needs CumulusCI, whose own loader is used. No org, no network.
"""
import importlib.util
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402

harness = Harness("task class loading")
check = harness.check

#: (the folder of a package that tasks use or can use, the folder that has to be on the path for it)
TOOLKITS = (("skills/context-service/scripts/context_service", "skills/context-service/scripts"),
            ("skills/decision-tables/scripts/decision_tables", "skills/decision-tables/scripts"),
            ("skills/expression-sets/scripts/expression_sets", "skills/expression-sets/scripts"))
#: This interpreter's own folders: its (virtual) environment, and where it keeps its libraries and installs packages.
INSTALLED = tuple(dict.fromkeys(Path(folder).resolve() for folder in (
    sys.prefix, *(sysconfig.get_path(kind) for kind in ("stdlib", "platstdlib", "purelib", "platlib")))))
#: How `scripts/ai/sync_skill_copies.py` begins the line that it adds to a copy.
MARK = b"# GENERATED COPY of "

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
sys.path[:0] = sys.argv[2:]
for name in names:
    try:
        if name.startswith("tasks."):
            import_global(name)
        else:
            importlib.import_module(name)
    except BaseException as exc:
        problems[name] = f"{type(exc).__name__}: {exc}"
print("PATH " + json.dumps(sys.path))
print("LOADED " + json.dumps(problems))
"""


def load(names, repo=REPO, first=()):
    """({name: error} for the names that do not load in one new process, its sys.path at the end).

    `first`: folders on the path from the start, as a script beside the module would have them."""
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run([sys.executable, "-I", "-B", "-c", LOADER, str(repo), *map(str, first)],
                              input=json.dumps(names), capture_output=True, text=True, cwd=empty, timeout=300)
    lines = done.stdout.splitlines()[-2:]
    if len(lines) != 2 or not lines[1].startswith("LOADED "):
        return {"the process": f"exit {done.returncode}: {done.stderr[-400:]}"}, []
    return json.loads(lines[1][len("LOADED "):]), json.loads(lines[0][len("PATH "):])


def problems_loading(names, repo=REPO, first=()):
    return load(names, repo, first)[0]


def task_classes():
    config = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))
    return list(dict.fromkeys(task["class_path"] for task in config["tasks"].values()
                              if str(task.get("class_path", "")).startswith("tasks.")))


def folders_in(path, repo, installed=INSTALLED):
    """The folders of the repository on a sys.path, in its order.

    The interpreter's own folders are left out when they lie inside it: a virtual environment can, and what is
    installed there is not the repository's. An environment that is the checkout's own folder leaves out its
    libraries only. Every other folder counts, wherever a task finds it, so a clash between two skills is never left
    out: no skill lies in an interpreter's folder."""
    root = Path(repo).resolve()
    own = [folder for folder in installed if root in folder.parents]
    found = (Path(entry).resolve() for entry in path)
    return list(dict.fromkeys(f for f in found if f.is_dir() and (f == root or root in f.parents)
                              and not any(folder == f or folder in f.parents for folder in own)))


def code(path):
    """A module's lines, without the line that marks it as a generated copy.

    That line stands first, or second after a `#!` line, and only there is it left out: anywhere else it is
    content like any other."""
    lines = path.read_bytes().split(b"\n")
    at = 1 if lines[0].startswith(b"#!") else 0
    if lines[at:] and lines[at].startswith(MARK):
        del lines[at]
    return lines


def names_that_hide(folders):
    """The top-level names that more than one of `folders` defines, unless it does not matter which one is loaded.

    It does not matter in one case only: the files are generated copies of one source, or that source, so they are
    equal but for the line that marks a copy. That is why contents are compared and not whole files, and why
    nothing else is let through: do not loosen this to a list of allowed names or to files that are nearly equal.
    With any difference in the code, one task runs with the code meant for another, and nothing says so. A package
    has no such copy, so two of one name always count."""
    places = {}
    for folder in folders:
        for path in sorted(folder.iterdir()):
            # What `git pull` leaves of a folder that moved holds no Python file: it is no package that hides one.
            if path.suffix == ".py" or (path.is_dir() and path.name != "_shared" and any(path.rglob("*.py"))):
                places.setdefault(path.stem, []).append(path)
    return {name: [str(p) for p in paths] for name, paths in places.items() if len(paths) > 1 and (
        any(p.is_dir() for p in paths) or any(code(p) != code(paths[0]) for p in paths[1:]))}


def test_loading():
    classes = task_classes()
    by_module = {}
    for name in classes:
        by_module.setdefault(name.rpartition(".")[0], []).append(name)
    toolkit = {}  # module: the folders it needs on the path
    for folder, on_path in TOOLKITS:
        package = str(Path(folder).relative_to(on_path)).replace("/", ".")
        found = {f"{package}.{path.stem}": [REPO / on_path] if on_path else []
                 for path in sorted((REPO / folder).glob("*.py")) if path.stem != "__init__"}
        check(f"{folder} has its client among the modules", f"{package}._client" in found, sorted(found))
        toolkit.update(found)
    check("cumulusci.yml names task classes", len(classes) > 50, len(classes))

    groups = {**by_module, **{name: [name] for name in toolkit}}
    with ThreadPoolExecutor(6) as pool:
        results = dict(zip(groups, pool.map(
            lambda key: problems_loading(groups[key], first=toolkit.get(key, ())), groups)))
    for name, problems in results.items():
        check(f"{name} loads in a process of its own", not problems, problems)

    # No task uses the decision table toolkit, so none puts its folder on the path. A task that lacks a line of its
    # own for a toolkit has failed above, in a process without these folders.
    folders = dict.fromkeys(folder for needed in toolkit.values() for folder in needed)
    everything = problems_loading(classes + list(toolkit), first=folders)
    check("all of them load in one process, in the order of cumulusci.yml", not everything, everything)


def test_no_name_hides_another():
    problems, path = load(task_classes())
    folders = folders_in(path, REPO)
    skills = [f for f in folders if REPO / "skills" in f.parents]
    used = {"/".join(f.relative_to(REPO).parts[:3]) + "/" for f in skills}
    check("the task classes put the scripts of two skills or more on the path", not problems and len(used) > 1, used)
    check("no two folders on the path define one name with different code", not names_that_hide(folders),
          names_that_hide(folders))
    own = {p.stem for f in skills for p in f.iterdir() if p.suffix == ".py" or any(p.glob("*.py"))}
    check("no script or package of these skills has the name of a standard library module",
          not own & sys.stdlib_module_names, own & sys.stdlib_module_names)
    spec = importlib.util.spec_from_file_location("pr_gate", REPO / "scripts/ai/pr_gate.py")
    gate = importlib.util.module_from_spec(spec)
    sys.modules["pr_gate"] = gate
    spec.loader.exec_module(gate)
    triggers = next(c["triggers"] for c in gate.CHECKS if c["name"] == "task_class_loading")
    check("the gate runs this suite when the scripts of one of them change", used <= set(triggers), used - set(triggers))


def test_which_names_hide():
    source, mark = b"#!/usr/bin/env python3\nVALUE = 1\n", MARK + b"scripts/helper.py. Do not edit.\n"
    copy = source.replace(b"python3\n", b"python3\n" + mark)
    plain, plain_copy = b"VALUE = 1\n", mark + b"VALUE = 1\n"
    cases = (  # (what, a file's content in one folder, in the other, whether the name hides another)
        ("a copy beside its source", source, copy, False),
        ("a copy beside its source, neither with a #! line", plain, plain_copy, False),
        ("two copies that differ in the marking line only", copy, copy.replace(b"Do not edit", b"Change the source"), False),
        ("a copy with one line of code changed", source, copy.replace(b"1", b"2"), True),
        ("two copies, one with a line of code changed", copy, copy.replace(b"1", b"2"), True),
        ("two files of one name, neither a copy", plain, b"VALUE = 2\n", True),
        ("a line like the marking one, but further down in one file", plain, plain + mark, True),
        ("a second marking line in one copy", plain_copy, mark + plain_copy, True),
    )
    with tempfile.TemporaryDirectory() as td:
        one, two = Path(td) / "one", Path(td) / "two"
        one.mkdir(), two.mkdir()
        for what, left, right, hides in cases:
            (one / "helper.py").write_bytes(left)
            (two / "helper.py").write_bytes(right)
            check(f"{what} {'is a clash' if hides else 'is allowed'}", bool(names_that_hide([one, two])) == hides)
        for folder in (one, two):
            (folder / "helper.py").unlink()
            (folder / "kit").mkdir()
            (folder / "kit/__init__.py").write_bytes(b"")
        check("one package in two folders is a clash, equal or not", list(names_that_hide([one, two])) == ["kit"])
        (two / "kit/__init__.py").unlink()
        (two / "kit/__pycache__").mkdir()
        (two / "kit/__pycache__/old.pyc").write_bytes(b"x")
        check("a folder that holds only __pycache__ is none", not names_that_hide([one, two]))
        (two / "kit.py").write_bytes(b"")
        check("a module and a package of one name are a clash", list(names_that_hide([one, two])) == ["kit"])


def test_which_folders_count():
    """A virtual environment inside the checkout is the interpreter's, not the repository's; all else on the path counts."""
    for what, own in (("environment", sys.prefix), ("folder of installed packages", sysconfig.get_path("purelib"))):
        found = folders_in([own], Path(sys.prefix).resolve().parent)
        check(f"this interpreter's {what} is left out of a checkout around it", found == [], found)
    with tempfile.TemporaryDirectory() as folder:
        repo = Path(folder).resolve()
        env = repo / "any-name"
        packages = env / "lib/packages"
        # an installed package can add a folder of its own, and pip keeps the source of an editable one in src/
        vendored, editable = packages / "kit/_vendor", env / "src/kit"
        one, two, scripts = repo / "skills/one/scripts", repo / "skills/two/scripts", repo / "scripts"
        for path, text in ((packages / "robot/__init__.py", "INSTALLED = 1"), (vendored / "helper.py", "INSTALLED = 1"),
                           (editable / "tests/__init__.py", "INSTALLED = 1"), (repo / "robot/resources/keywords.py", ""),
                           (repo / "tests/test_one.py", ""), (repo / "tasks/one.py", ""), (scripts / "__init__.py", ""),
                           (scripts / "shared.py", "VALUE = 1"), (one / "helper.py", "VALUE = 1")):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text + "\n")
        two.mkdir(parents=True)

        def hidden(installed=(env, packages), left_out=()):
            on_path = (one, two, scripts, packages, vendored, editable, repo)
            return sorted(names_that_hide(folders_in([str(f) for f in on_path if f not in left_out], repo, installed)))
        check("packages installed inside the repository hide none of its names", hidden() == [], hidden())
        for name, what in (("helper", "a module of another skill"), ("shared", "a module in scripts/"),
                           ("robot", "a folder of the repository's root"), ("tasks", "the folder of the tasks"),
                           ("scripts", "a package of the repository's root")):
            (two / f"{name}.py").write_text("VALUE = 2\n")
            check(f"a skill's module with the name of {what} is still a clash", hidden() == [name], hidden())
            at_root = hidden(installed=(repo, packages), left_out=(editable,))
            check(f"the same for {what} when the environment is the checkout's own folder", at_root == [name], at_root)
            (two / f"{name}.py").unlink()


def test_a_left_over_folder_hides_nothing():
    """After the move, `git pull` leaves `scripts/expression_sets/__pycache__` behind, and tasks put `scripts/` first."""
    with tempfile.TemporaryDirectory() as folder:
        repo = Path(folder)
        for path in ("tasks", "scripts/kit/__pycache__", "skills/one/scripts/kit"):
            (repo / path).mkdir(parents=True)
        (repo / "skills/one/scripts/kit/__init__.py").write_text("")
        (repo / "skills/one/scripts/kit/_guards.py").write_text("VALUE = 1\n")
        (repo / "tasks/uses.py").write_text(
            "import sys\nfrom pathlib import Path\nROOT = Path(__file__).resolve().parents[1]\n"
            "sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'skills/one/scripts')]\n"
            "from kit._guards import VALUE\nclass T: pass\n")
        check("a package is found behind a left-over folder of its name", problems_loading(["tasks.uses.T"], repo) == {},
              problems_loading(["tasks.uses.T"], repo))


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
