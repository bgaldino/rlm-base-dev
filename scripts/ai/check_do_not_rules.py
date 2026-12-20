#!/usr/bin/env python3
"""Fail on the AGENTS.md "DO NOT — Safety Guards" items a script can check (todo 532).

Seven of the nine items describe what the tree must not contain, so each is checked as a state of
the tree rather than as a pattern in a diff: no base ref is needed, every gate mode (`--base`,
`--all`, `--changed-files-from`) runs the same check, and a violation cannot sit in the tree
unnoticed because it arrived some other way. Each finding prints the file, the line where there is
one, and the AGENTS.md item it breaks.

1. `unpackaged/post_ux/` must equal a fresh assembly of `templates/` (`ux_tool.py assemble`, the
   assembler that `assemble_and_deploy_ux` and the drift flows run). Only the manifest's
   `assembled_at` timestamp may differ. A hand edit fails, and so does a template change committed
   without its regenerated output.
2. No `layoutAssignments` or `applicationVisibilities` in a `force-app/` profile.
3. No `actionOverrides` in a `force-app/` object file.
4. No SFDMU object entry with `operation: Insert` and `deleteOldData: true`, except the ones in
   APPROVED_INSERT_DELETE. With the user's explicit approval, add the pair there with the reason:
   the approval is then on the record in the PR that makes the change.
5. No line in a `.py` or `.sh` file that names an access token together with a target org
   (`--target-org`, `target_org`), comment lines aside. Narrow on purpose; `tests/` and this
   file are not scanned, since they spell the violation out.
6. No `EmailTemplatePage` flexipage under `templates/flexipages/`.
7. No email address but the placeholder in an `rlm.network-meta.xml`.

The other two items are review-only (scripts/ai/README.md says why).

With no argument it checks items 2-7 (stdlib only); `--post-ux` checks item 1, which runs the
assembler and so needs PyYAML. pr_gate.py runs them as two checks: `do_not_rules` on every change,
`post_ux_generated` when the assembler's inputs or output change.

Exit 0 when clean, 1 on any finding, 2 when the check cannot run (git or the assembler fails), so
a tool error never reads as a verdict.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import sfdmu_export  # noqa: E402  stdlib-only: the one parser of how SFDMU reads a plan

RULES = {
    1: "DO NOT edit files in unpackaged/post_ux/ — edit templates/ instead",
    2: "DO NOT add layoutAssignment or applicationVisibilities to force-app/ profiles — use "
       "templates/profiles/",
    3: "DO NOT add object .object-meta.xml files with actionOverrides to force-app/ — they belong "
       "in templates/objects/",
    4: "DO NOT change operation: Upsert to operation: Insert + deleteOldData: true without explicit "
       "user approval (see SFDMU rules)",
    5: "DO NOT pass access_token to sf CLI commands — use org_config.username as --target-org",
    6: "DO NOT add EmailTemplatePage flexipages to templates/flexipages/ — they cannot deploy via "
       "Metadata API",
    7: "DO NOT commit real emails in rlm.network-meta.xml — use the placeholder; the deploy task puts "
       "the org's address in the package it sends",
}

POST_UX = "unpackaged/post_ux"
# Written next to the output by the drift tooling and gitignored; never assembled.
POST_UX_LOCAL = {"drift_report.json", "retrieve_scope.json"}
MANIFEST = "assembly_manifest.json"

# (export.json path, object API name) pairs that carry Insert + deleteOldData with approval.
APPROVED_INSERT_DELETE = {
    # Both predate this check (todo 532): the mfg-aaf forecast facts reload in full.
    ("datasets/sfdmu/mfg/en-US/mfg-aaf/export.json", "AdvAcctForecastSetPartner"),
    ("datasets/sfdmu/mfg/en-US/mfg-aaf/export.json", "AdvAccountForecastFact"),
}

# tasks/rlm_community.py's placeholder_email default, which the patch task swaps at deploy time.
NETWORK_PLACEHOLDER = "rlm-network-sender@example.com"

PROFILE_TAGS = re.compile(r"<(layoutAssignments|applicationVisibilities)\b")
ACTION_OVERRIDES = re.compile(r"<actionOverrides\b")
EMAIL_TEMPLATE_PAGE = re.compile(r"<type>\s*EmailTemplatePage\s*</type>")
TOKEN_TO_ORG = re.compile(r"access_token.*target.org|target.org.*access_token", re.IGNORECASE)
# Rule 5 reads prose too, so the file that states the rule cannot be scanned for it.
TOKEN_RULE_EXEMPT = {"scripts/ai/check_do_not_rules.py"}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def finding(rule, where):
    return f"{where}: AGENTS.md DO NOT item {rule}: {RULES[rule]}"


def lines_matching(root, rel, pattern, skip_comments=False):
    with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as fh:
        for n, line in enumerate(fh, 1):
            if skip_comments and line.lstrip().startswith("#"):
                continue
            if pattern.search(line):
                yield n, line


def insert_delete_findings(root, rel):
    """Rule 4 for one export.json: unapproved objects with Insert + deleteOldData."""
    try:
        with open(os.path.join(root, rel), encoding="utf-8") as fh:
            plan = json.load(fh)
    except ValueError:
        return []  # a malformed plan is the dataset validators' finding, not this rule's
    out = []
    for object_set in sfdmu_export.normalize_object_sets(plan if isinstance(plan, dict) else {}):
        for obj in object_set.get("objects") or ():
            if not isinstance(obj, dict):
                continue
            if (sfdmu_export.resolve_operation(obj.get("operation")) == "insert"
                    and sfdmu_export.is_js_truthy(obj.get("deleteOldData"))):
                name = sfdmu_export.extract_object_name(obj.get("query") or "")
                if (rel, name) not in APPROVED_INSERT_DELETE:
                    out.append(finding(4, f"{rel} ({name})") + ". With that approval, add the "
                               "pair to APPROVED_INSERT_DELETE in scripts/ai/check_do_not_rules.py.")
    return out


def tree_findings(root, paths):
    """Rules 2-7 over `paths` (repo-relative, `/`-separated) under `root`."""
    out = []
    for rel in sorted(paths):
        if not os.path.isfile(os.path.join(root, rel)):
            continue  # deleted in the working tree
        name = rel.rsplit("/", 1)[-1]
        if rel.startswith("force-app/") and name.endswith(".profile-meta.xml"):
            out += [finding(2, f"{rel}:{n}") for n, _ in lines_matching(root, rel, PROFILE_TAGS)]
        if rel.startswith("force-app/") and name.endswith(".object-meta.xml"):
            out += [finding(3, f"{rel}:{n}") for n, _ in lines_matching(root, rel, ACTION_OVERRIDES)]
        if name == "export.json":
            out += insert_delete_findings(root, rel)
        if (name.endswith((".py", ".sh")) and not rel.startswith("tests/")
                and rel not in TOKEN_RULE_EXEMPT):
            out += [finding(5, f"{rel}:{n}")
                    for n, _ in lines_matching(root, rel, TOKEN_TO_ORG, skip_comments=True)]
        if rel.startswith("templates/flexipages/"):
            out += [finding(6, f"{rel}:{n}")
                    for n, _ in lines_matching(root, rel, EMAIL_TEMPLATE_PAGE)]
        if name == "rlm.network-meta.xml":
            out += [finding(7, f"{rel}:{n}") + f" (found {email})"
                    for n, line in lines_matching(root, rel, EMAIL)
                    for email in EMAIL.findall(line) if email != NETWORK_PLACEHOLDER]
    return out


def post_ux_findings(root, paths, fresh):
    """Rule 1: where the post_ux files among `paths` under `root` differ from the fresh assembly
    in the directory `fresh`."""
    prefix = POST_UX + "/"
    have = {p[len(prefix):]: os.path.join(root, p) for p in paths if p.startswith(prefix)
            and p.rsplit("/", 1)[-1] not in POST_UX_LOCAL and os.path.isfile(os.path.join(root, p))}
    want = {}
    for base, _, names in os.walk(fresh):
        for name in names:
            path = os.path.join(base, name)
            want[os.path.relpath(path, fresh).replace(os.sep, "/")] = path
    out = []
    for rel in sorted(set(have) | set(want)):
        where = f"{POST_UX}/{rel}"
        if rel not in want:
            out.append(finding(1, where) + " (the assembler does not produce this file)")
        elif rel not in have:
            out.append(finding(1, where) + " (the assembler produces this file; it is missing)")
        elif rel == MANIFEST:
            with open(have[rel], encoding="utf-8") as a, open(want[rel], encoding="utf-8") as b:
                old, new = json.load(a), json.load(b)
            old.pop("assembled_at", None)
            new.pop("assembled_at", None)
            if old != new:
                out.append(finding(1, where) + " (differs from a fresh assembly)")
        else:
            with open(have[rel], "rb") as a, open(want[rel], "rb") as b:
                if a.read() != b.read():
                    out.append(finding(1, where) + " (differs from a fresh assembly of templates/)")
    return out


def assemble(out_dir):
    """Run the assembler into `out_dir`; (exit code, output)."""
    proc = subprocess.run([sys.executable, "scripts/ux/ux_tool.py", "assemble", "--output-path",
                           out_dir], cwd=REPO, capture_output=True, text=True, errors="replace")
    return proc.returncode, proc.stdout + proc.stderr


def main(argv):
    post_ux = argv == ["--post-ux"]
    if argv and not post_ux:
        print("usage: check_do_not_rules.py [--post-ux]")
        return 2
    # Tracked files plus untracked ones not ignored, read from the working tree, so a local run
    # before a commit sees what the commit will hold.
    proc = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                          cwd=REPO, capture_output=True)
    if proc.returncode:
        print(f"check_do_not_rules: git ls-files failed: "
              f"{proc.stderr.decode('utf-8', 'replace').strip()}")
        return 2
    paths = {p for p in proc.stdout.decode("utf-8", "surrogateescape").split("\0") if p}

    if post_ux:
        with tempfile.TemporaryDirectory() as tmp:
            # Under unpackaged/post_ux so the manifest's `dest` paths match the committed ones.
            fresh = os.path.join(tmp, *POST_UX.split("/"))
            code, out = assemble(fresh)
            if code:
                print(f"check_do_not_rules: the UX assembler failed (exit {code}), so item 1 has "
                      f"no verdict:\n{out.strip()[-2000:]}")
                return 2
            errors = post_ux_findings(REPO, paths, fresh)
        scope = "item 1"
    else:
        errors = tree_findings(REPO, paths)
        scope = "items 2-7"

    for e in errors:
        print(f"  [ERROR] {e}")
    if post_ux and errors:
        print("  Regenerate post_ux: python scripts/ux/ux_tool.py assemble (or cci task run "
              "assemble_and_deploy_ux -o deploy false), then commit the result.")
    print(f"check_do_not_rules: AGENTS.md DO NOT {scope} over {len(paths)} file(s); "
          f"{len(errors)} finding(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
