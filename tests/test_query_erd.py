#!/usr/bin/env python3
"""The data model lookup, scripts/ai/query_erd.py: where it finds its data, what it answers, how it exits.

    python tests/test_query_erd.py

Each case runs the tool as a person does, on two small data files, in a folder shaped like the repository or in one
that holds only the tool and its data, as in the skill's folder.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))

from _harness import Harness  # noqa: E402

TOOL = REPO / "scripts/ai/query_erd.py"
ERD, CLM = "erd-data.json", "contracts-erd-data.json"


def obj(domain, **lookups):
    return {"domain": domain, "fields": {"Name": {"type": "string"}, **{
        field: {"type": "reference", "refersTo": target} for field, target in lookups.items()}}}


def link(source, target, field):
    return {"source": source, "target": target, "field": field, "type": "Lookup"}


BASE = {"metadata": {"release": "1"}, "objects": {"Toy": obj("Toys", BoxId="Box"), "Box": obj("Toys", LidId="Lid")},
        "relationships": [link("Toy", "Box", "BoxId")]}
MORE = {"metadata": {}, "objects": {"Lid": obj("Lids")}, "relationships": [link("Box", "Lid", "LidId"), link("Toy", "Box", "BoxId")]}


def place(folder, base=BASE, more=MORE):
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in ((ERD, base), (CLM, more)):
        if data is not None:
            (folder / name).write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def ask(tool, *args):
    done = subprocess.run([sys.executable, "-B", str(tool), *args], capture_output=True, text=True, cwd=tempfile.gettempdir())
    return done.returncode, done.stdout, done.stderr


def main():
    h = Harness("query erd", expected=39)
    check = h.check
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        repo, alone = tmp / "repo/scripts/ai/query_erd.py", tmp / "alone/query_erd.py"
        for tool, folder in ((repo, tmp / "repo/docs/erds"), (alone, alone.parent)):
            tool.parent.mkdir(parents=True)
            shutil.copy(TOOL, tool)
            place(folder)
        for label, tool in (("in the repository", repo), ("beside its data", alone)):
            code, out, err = ask(tool, "describe", "toy")
            check(f"{label}: an object is described, whatever the case of its name", code == 0 and "BoxId" in out and not err, out + err)
            check(f"{label}: the second file's objects are there", "Lid" in ask(tool, "domain", "Lids")[1])
            code, out, _ = ask(tool, "path", "Toy", "Lid")
            check(f"{label}: a path runs through both files", code == 0 and "Path: Toy → Lid (2 hops)" in out, out)
            out = ask(tool, "relationships", "Box")[1]
            check(f"{label}: links to and from an object are listed", "Toy.BoxId" in out and "LidId → Lid" in out, out)
            out = ask(tool, "stats")[1]
            check(f"{label}: a relationship in both files counts once", "Total Relationships: 2 " in out, out)
        for args in (["search", "toy", "name"], ["search", "TOY"], ["stats"], ["STATS"]):
            check(f"{args} is answered", ask(repo, *args)[0] == 0 and ask(repo, *args)[1])
        for command in ("domain", "search"):
            check(f"{command} takes several words as one text", "'toy name'" in ask(repo, command, "toy", "name")[1])
        code, out, err = ask(repo, "describe", "Nope")
        check("an unknown object is an answer, exit 0, and names the search command without a path",
              code == 0 and "not found" in out and 'search "Nope"' in out and "scripts/" not in out, out + err)
        for args, words in ((["describe"], "describe needs 1"), (["path", "Toy"], "path needs 2"), (["nonsense"], "invalid choice"),
                            ([], "required"), (["stats", "--target-org", "x"], "unrecognized")):
            code, out, err = ask(repo, *args)
            check(f"{args} is a wrong command: exit 2, on stderr only", code == 2 and words in err and not out, out + err)
        code, out, _ = ask(repo, "--help")
        check("--help prints the commands and the exit codes", code == 0 and "relationships Product2" in out and "Exit 0" in out, out)

        # The data beside the tool wins, so a skill's copy never reads another folder's files.
        place(repo.parent, {**BASE, "objects": {"Beside": obj("Toys")}})
        check("data beside the tool is read before docs/erds/", "not found" not in ask(repo, "describe", "Beside")[1])
        toy = BASE["objects"]["Toy"]
        for label, base, more, name in (
                ("no first file", None, MORE, ERD), ("no second file", BASE, None, CLM), ("not JSON", BASE, "{", CLM),
                ("a list", [], MORE, ERD), ("no metadata", {"objects": BASE["objects"]}, MORE, ERD), ("empty", BASE, {}, CLM),
                ("no object in it", BASE, {**MORE, "objects": {}}, CLM), ("a list of objects", {**BASE, "objects": ["Toy"]}, MORE, ERD),
                ("an object that is a list", {**BASE, "objects": {"Toy": []}}, MORE, ERD),
                ("fields that are a list", {**BASE, "objects": {"Toy": {**toy, "fields": ["Name"]}}}, MORE, ERD),
                ("a field that is a text", {**BASE, "objects": {"Toy": {**toy, "fields": {"Name": "string"}}}}, MORE, ERD),
                ("links that are no list", BASE, {**MORE, "relationships": "x"}, CLM), ("links that are numbers", BASE, {**MORE, "relationships": [1]}, CLM),
                ("a link without its field", {**BASE, "relationships": [{"source": "Toy", "target": "Box"}]}, MORE, ERD),
                ("an object in both files", BASE, {**MORE, "objects": BASE["objects"]}, CLM)):
            bare = tmp / label.replace(" ", "-") / "query_erd.py"
            place(bare.parent, base, more)
            shutil.copy(TOOL, bare)
            code, out, err = ask(bare, "stats")
            check(f"{label}: exit 2 with one message on stderr that names the file", code == 2 and not out and "cannot read the data" in err
                  and name in err and (name == CLM or CLM not in err) and "Traceback" not in err and len(err.splitlines()) == 1, out + err)
    return h.finish()


if __name__ == "__main__":
    sys.exit(main())
