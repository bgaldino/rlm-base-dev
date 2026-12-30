#!/usr/bin/env python3
"""Unit tests for scripts.context_service._delete.

Self-contained — no pytest (matches this repo's lightweight test convention; see
tests/test_context_apply.py). Run from the repo root with base Python:

    python tests/test_context_delete.py

Exits 0 when all checks pass, 1 otherwise.

Coverage (all offline — a fake transport, no org is touched):
  * ``plan_custom_teardown`` — refuses up front when a custom artifact has an
    **inherited** dependent (the platform will not remove it), mirroring the
    ``plan_target_deletion`` guard; and returns the ordered set when the teardown
    is clean.
  * ``execute`` — on a mid-list DELETE failure it attaches the partial-deleted
    list to the raised error (``partial_deleted``) so the operator is not blind
    to what a reverse-order teardown already removed.
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

import scripts.context_service._delete as _delete  # noqa: E402
import scripts.context_service._client as _client  # noqa: E402
from scripts.context_service.definition import (  # noqa: E402
    apply_context_plan, delete_context, describe_context, diff_context, export_context, link_transformation,
    list_context_interfaces, list_contexts, manage_context_filter, mutate_context, patch_context, trace_context,
    validate_context_plan)
from scripts.context_service.instance import (  # noqa: E402
    build_hydration_data, context_session, create_context_instance, delete_context_instance,
    persist_context_instance, query_context_instance)


harness = Harness("delete")
check = harness.check


# --------------------------------------------------------------------------- #
# Fake transport — records DELETE paths, optionally raises on one of them
# --------------------------------------------------------------------------- #

class FakeTransport:
    """Minimal Transport stand-in for the deleter.

    ``fail_on`` — a substring of a DELETE path that should raise
    ``ContextClientError`` (simulating a mid-list platform failure). Every other
    DELETE is recorded and succeeds.
    """

    def __init__(self, fail_on=None, dry_run=False):
        self.dry_run = dry_run
        self.logger = lambda *a, **k: None
        self.deleted_paths = []
        self.fail_on = fail_on

    def request(self, method, path, body=None, *, dry_run=None):
        if method == "DELETE" and self.fail_on and self.fail_on in path:
            raise _client.ContextClientError(
                "simulated platform DELETE failure",
                error_codes=["RECORD_UPDATE_FAILED"],
            )
        self.deleted_paths.append(path)
        return {}


def _deleter(transport):
    return _delete.ContextDeleter(transport)


# --------------------------------------------------------------------------- #
# Catalog fixtures (flat artifact dicts, the shape build_artifact_catalog emits)
# --------------------------------------------------------------------------- #

def _art(kind, name, art_id, *, base=None, node_id=None, attr_id=None, depth=0,
         path=None):
    """One catalog artifact. ``base`` (baseReference) truthy => inherited."""
    return {
        "kind": kind, "name": name, "id": art_id, "baseReference": base,
        "depth": depth, "path": path or f"/{kind}/{art_id}",
        "context_node_id": node_id,
        "context_attribute_id": attr_id,
        "context_mapping_id": None,
        "context_node_mapping_id": None,
        "parent_context_node_id": None,
    }


def _catalog_custom_node_with_inherited_attr():
    """A custom node carrying an INHERITED attribute (the block case).

    The node itself is custom (deletable), but the attribute on it comes from the
    standard base — the platform will not remove it, so a child->parent teardown
    would fail mid-execute. plan_custom_teardown must refuse up front.
    """
    node = _art("node", "CustomNode", "11nCustom", base=None, node_id="11nCustom")
    inh_attr = _art("attribute", "CustomNode.InheritedAttr", "11aInh",
                    base="SalesTransactionContext__stdctx/v/InheritedAttr",
                    node_id="11nCustom", attr_id="11aInh")
    return [node, inh_attr]


def _catalog_all_custom():
    """A fully custom subtree — a custom node with a custom attribute + tag.
    Nothing inherited depends on the node, so the teardown is clean."""
    node = _art("node", "CustomNode", "11nCustom", base=None, node_id="11nCustom")
    attr = _art("attribute", "CustomNode.Attr__c", "11aC", base=None,
                node_id="11nCustom", attr_id="11aC")
    tag = _art("tag", "CustomNode.Attr__c:MyTag", "11tC", base=None,
               node_id="11nCustom", attr_id="11aC")
    return [node, attr, tag]


# --------------------------------------------------------------------------- #
# A3 — plan_custom_teardown inherited-dependent pre-flight
# --------------------------------------------------------------------------- #

def test_custom_teardown_refuses_inherited_dependent():
    catalog = _catalog_custom_node_with_inherited_attr()
    raised = False
    msg = ""
    try:
        _deleter(FakeTransport()).plan_custom_teardown(catalog)
    except _delete.DeletePreflightError as exc:
        raised = True
        msg = str(exc)
    check("custom teardown with an inherited dependent raises DeletePreflightError",
          raised)
    if raised:
        check("the refusal names the offending custom artifact",
              "CustomNode" in msg)
        check("the refusal names the inherited dependent",
              "InheritedAttr" in msg)
        check("the refusal explains the platform will not remove it",
              "inherited dependent" in msg)


def test_custom_teardown_clean_returns_ordered_set():
    catalog = _catalog_all_custom()
    ordered = _deleter(FakeTransport()).plan_custom_teardown(catalog)
    kinds = [a["kind"] for a in ordered]
    check("clean custom teardown returns every custom artifact", len(ordered) == 3)
    # DELETE_ORDER is child->parent: tag before attribute before node.
    check("teardown order is child->parent (tag < attribute < node)",
          kinds.index("tag") < kinds.index("attribute") < kinds.index("node"))


def test_custom_teardown_empty_catalog_is_empty():
    check("empty catalog -> empty teardown",
          _deleter(FakeTransport()).plan_custom_teardown([]) == [])


# --------------------------------------------------------------------------- #
# B3 — execute attaches partial_deleted on a mid-list failure
# --------------------------------------------------------------------------- #

def _ordered_three():
    return [
        _art("tag", "N.A:Tag", "11t1", path="/tag/11t1"),
        _art("attr-mapping", "N.A", "11am2", path="/attr-mapping/11am2"),
        _art("attribute", "N.A", "11a3", path="/attribute/11a3"),
    ]


def test_execute_attaches_partial_deleted_on_midlist_failure():
    # Fail on the SECOND artifact: the first must already be recorded as deleted,
    # and that partial list must ride out on the raised exception.
    t = FakeTransport(fail_on="/attr-mapping/")
    raised = False
    partial = None
    try:
        _deleter(t).execute(_ordered_three())
    except _client.ContextClientError as exc:
        raised = True
        partial = getattr(exc, "partial_deleted", None)
    check("a mid-list DELETE failure re-raises ContextClientError", raised)
    check("the first artifact was actually DELETEd before the failure",
          t.deleted_paths == ["/tag/11t1"])
    check("the raised error carries a partial_deleted list", isinstance(partial, list))
    if isinstance(partial, list):
        check("partial_deleted contains exactly the already-deleted artifact",
              len(partial) == 1 and partial[0]["id"] == "11t1")
        check("partial_deleted does NOT include the failed or later artifacts",
              all(p["id"] != "11am2" and p["id"] != "11a3" for p in partial))


def test_execute_failure_on_first_has_empty_partial():
    t = FakeTransport(fail_on="/tag/")
    partial = "unset"
    try:
        _deleter(t).execute(_ordered_three())
    except _client.ContextClientError as exc:
        partial = getattr(exc, "partial_deleted", "missing")
    check("failure on the very first artifact still attaches partial_deleted",
          isinstance(partial, list))
    check("partial_deleted is empty when nothing was deleted yet",
          partial == [])


def test_execute_success_deletes_all_in_order():
    t = FakeTransport()  # nothing fails
    summary = _deleter(t).execute(_ordered_three())
    check("clean execute reports the full deleted count", summary["count"] == 3)
    check("clean execute DELETEs every artifact in the given order",
          t.deleted_paths == ["/tag/11t1", "/attr-mapping/11am2", "/attribute/11a3"])


# --------------------------------------------------------------------------- #

def test_linked_dpes_are_named():
    class Linked:
        def request(self, method, path, body=None, *, dry_run=None):
            return {"contextDefinitionTransformations": [{"name": "DpeA"}, {"name": "DpeB"}]}

    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        names = _client.warn_linked_transformations(Linked(), "11O1", "deleting it deletes them too")
    check("the linked DPE definitions are named with what happens to them",
          names == ["DpeA", "DpeB"] and "DpeA, DpeB. Deleting it deletes them too." in err.getvalue())


DETAIL = {"contextDefinitionId": "11O1", "contextDefinitionVersionList": [{
    "contextDefinitionVersionId": "11P1", "isActive": True, "contextMappings": [],
    "contextNodes": [{"contextNodeId": "11n1", "name": "Node__c", "attributes": [
        {"contextAttributeId": "11a1", "name": "Attr__c", "isTransient": False}]}]}]}


class LinkedOrg:
    """An active definition with two linked DPE definitions; it logs each call and each printed line in order.

    ``run`` puts it under the real Transport, in place of ``connect_request``. It can stand in for a transport too.
    """

    refusal = "nothing"  # a write that is answered with HTTP 200 and isSuccess false

    def __init__(self, refuse=False, fail=()):
        self.refuse, self.fail, self.events, self.dry_run = refuse, fail, [], False

    def dispatch(self, method, path, body=None, *, dry_run=False, **_kwargs):
        if path.startswith("query"):
            return {"records": []}
        if path.startswith("sobjects/"):
            self.dry_run = dry_run
            return self.sobject(method, path.split("/")[1], body=body)
        return self.request(method, path, body, dry_run=dry_run)

    def request(self, method, path, body=None, *, dry_run=None):
        dry = self.dry_run if dry_run is None else dry_run
        if method != "GET":
            active = body.get("isActive", "") if isinstance(body, dict) else ""
            self.events.append(f"{'dry ' if dry else ''}{method} {path.rsplit('/', 1)[-1]}{active}")
            self.answer(self.events[-1])
            return {"isSuccess": self.refusal not in self.events[-1]}
        if path.endswith("/context-transformations"):
            if self.refuse == "no links":  # what an org answers for a definition without links
                return {"contextDefinitionId": "11O1", "contextDefinitionTransformations": [], "isSuccess": False}
            if self.refuse == "with HTTP 200":
                return {"isSuccess": False, "message": "no access"}
            if self.refuse:
                raise _client.ContextClientError("no access", error_codes=["INSUFFICIENT_ACCESS"])
            return {} if dry else {"contextDefinitionTransformations": [{"name": "DpeA"}, {"name": "DpeB"}]}
        return DETAIL

    def answer(self, event):
        for part, exc in self.fail:
            if part in event:
                raise exc

    def sobject(self, method, sobject, record_id=None, body=None, *, dry_run=None):
        self.events.append(f"{'dry ' if self.dry_run else ''}{method} {sobject}")
        self.answer(self.events[-1])
        return {}

    def soql(self, query):
        return []

    def run(self, module, *argv):
        def printed(*args, **kwargs):
            self.events.append("print " + " ".join(map(str, args)))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(_client, "connect_request", self.dispatch), \
                mock.patch.object(module, "eprint", printed), mock.patch.object(_client, "eprint", printed):
            plan = os.path.join(tmp, "plan.json")
            with open(plan, "w", encoding="utf-8") as fh:
                json.dump({"developerName": "Ctx"}, fh)
            code = module.main(["--target-org", "o", "--context-definition-id", "11O1",
                                *(plan if a == "PLAN" else a for a in argv)])
        self.writes = [i for i, e in enumerate(self.events) if not e.startswith(("print", "dry"))]
        self.warned = [i for i, e in enumerate(self.events) if "DpeA, DpeB" in e]
        return code


TRANSIENT = ("--set-transient", "Node__c.Attr__c", "true", "--deactivate-first")
WARNING_COMMANDS = {  # command: (module, options, the options that make it write; None when it always writes)
    "delete_context.py": (delete_context, (), "--confirm"),
    "delete_context.py --custom-teardown": (delete_context, ("--custom-teardown", "--deactivate-first"), "--confirm"),
    "delete_context.py --custom-teardown, preview without --deactivate-first": (delete_context, ("--custom-teardown",), "PREVIEW"),
    "mutate_context.py --set-transient, preview without --deactivate-first": (mutate_context, TRANSIENT[:-1], "PREVIEW"),
    "delete_context.py --delete-artifact": (
        delete_context, ("--delete-artifact", "attribute", "Node__c.Attr__c", "--deactivate-first"), "--confirm"),
    "delete_context.py --delete-definition": (
        delete_context, ("--delete-definition", "--deactivate-first"), "--confirm"),
    "mutate_context.py --deactivate-first": (mutate_context, TRANSIENT, "--confirm"),
    "apply_context_plan.py --deactivate-before": (
        apply_context_plan, ("--plan-file", "PLAN", "--skip-lint", "--deactivate-before"), None),
}


def test_every_command_warns_before_it_deactivates():
    for name, (module, argv, confirm) in WARNING_COMMANDS.items():
        if confirm == "PREVIEW":  # the confirmed run is refused while the definition is active
            org = LinkedOrg()
            code = org.run(module, *argv)
            check(f"{name}: names them", code == 0 and len(org.warned) == 1 and not org.writes, repr((code, org.events)))
            continue
        org = LinkedOrg()
        code = org.run(module, *argv, *([confirm] if confirm else []))
        check(f"{name}: one warning, before the first write",
              code == 0 and len(org.warned) == 1 and org.writes and org.warned[0] < org.writes[0], repr((code, org.events)))
        if confirm:
            org = LinkedOrg()
            code = org.run(module, *argv)
            check(f"{name}: the preview names them too and writes nothing",
                  code == 0 and len(org.warned) == 1 and not org.writes, repr((code, org.events)))
        org = LinkedOrg(refuse="no links")
        code = org.run(module, *argv, *([confirm] if confirm else []))
        check(f"{name}: goes through without a warning when nothing is linked",
              code == 0 and org.writes and not any("WARNING" in e for e in org.events), repr((code, org.events)))
        for refuse in ("with an error", "with HTTP 200"):
            org = LinkedOrg(refuse=refuse)
            code = org.run(module, *argv, *([confirm] if confirm else []))
            check(f"{name}: stops without a write when the list is refused {refuse}",
                  code == 1 and not org.writes and any("neither deactivated nor deleted" in e and "no access" in e for e in org.events),
                  repr((code, org.events)))


def test_a_failed_run_says_what_it_left_inactive():
    def left(org):
        return [e for e in org.events if "did not activate it again" in e]

    refused = _client.ContextClientError("refused", error_codes=["INVALID_INPUT"])
    lost = _client.ContextClientError("no answer", returncode=1)  # as sf reports a connection that is gone
    edit = ("ContextAttribute", refused)
    org = LinkedOrg(fail=[edit])
    code = org.run(mutate_context, *TRANSIENT, "--confirm")
    check("mutate: a refused edit names the inactive definition", code == 1 and len(left(org)) == 1 and "11O1" in left(org)[0], repr(org.events))
    org = LinkedOrg(fail=[edit])
    code = org.run(mutate_context, *TRANSIENT, "--reactivate", "--confirm")
    check("mutate --reactivate: activated again, exit 1, no alarm",
          code == 1 and org.events[org.writes[-1]].endswith("true") and not left(org), repr(org.events))
    org = LinkedOrg(fail=[edit, ("11O1true", refused)])
    code = org.run(mutate_context, *TRANSIENT, "--reactivate", "--confirm")
    check("mutate --reactivate: says so when that fails", code == 1 and len(left(org)) == 1, repr(org.events))
    org = LinkedOrg(fail=[("DELETE", refused)])
    code = org.run(delete_context, "--custom-teardown", "--deactivate-first", "--confirm")
    check("delete: a refused delete names it", code == 1 and len(left(org)) == 1, repr(org.events))
    for exc in (refused, ValueError("bad plan")):
        org = LinkedOrg()
        with mock.patch.object(apply_context_plan.ContextApplier, "_apply_tags", side_effect=exc):
            code = org.run(apply_context_plan, "--plan-file", "PLAN", "--skip-lint", "--deactivate-before", "--activate")
        check(f"apply: {type(exc).__name__} names it", code == 1 and len(left(org)) == 1, repr(org.events))
    for module, cls, argv, errors in (
            (mutate_context, mutate_context.ContextMutator, (*TRANSIENT, "--confirm"),
             (mutate_context.MutatePreflightError, ValueError)),
            (delete_context, delete_context.ContextDeleter, ("--custom-teardown", "--deactivate-first", "--confirm"),
             (delete_context.DeletePreflightError, ValueError))):
        step = "execute_set_transient" if module is mutate_context else "execute"
        for error in errors:
            org = LinkedOrg()
            with mock.patch.object(cls, step, side_effect=error("stop")):
                code = org.run(module, *argv)
            check(f"{module.__name__.rsplit('.', 1)[-1]}: {error.__name__} after the deactivation is 1 and names it",
                  code == 1 and len(left(org)) == 1, repr((code, org.events)))
    said = []
    applier = apply_context_plan.ContextApplier(LinkedOrg(), logger=said.append)
    applier._set_active("11O1", False)
    applier._set_active("11O1", True)
    applier.after_failure()
    check("a context that was activated again is not named", said == [], repr(said))
    applier._set_active("11O1", False)
    with mock.patch.object(applier, "resolve_definition_id", return_value=None):
        try:
            applier.apply_plan({"developerName": "Other"})
        except ValueError:
            applier.after_failure()
    check("the context of an earlier plan that is still inactive is named", len(said) == 1 and "11O1" in said[0], repr(said))
    org = LinkedOrg()
    org.dry_run = True
    applier = apply_context_plan.ContextApplier(org, logger=said.append)
    said.clear()
    applier._set_active("11O1", False)
    applier.after_failure()
    check("a preview left nothing inactive", said == [], repr(said))
    for module, argv in ((mutate_context, (*TRANSIENT, "--confirm")),
                         (delete_context, ("--custom-teardown", "--deactivate-first", "--confirm"))):
        org = LinkedOrg(fail=[("ContextAttribute" if module is mutate_context else "DELETE", KeyboardInterrupt())])
        try:
            code = org.run(module, *argv)
        except KeyboardInterrupt:
            code = "stopped"
        check(f"{module.__name__.rsplit('.', 1)[-1]}: Ctrl-C names it", code == "stopped" and len(left(org)) == 1, repr(org.events))
    org = LinkedOrg()
    with mock.patch.object(apply_context_plan.ContextApplier, "_apply_tags", side_effect=KeyboardInterrupt):
        try:
            code = org.run(apply_context_plan, "--plan-file", "PLAN", "--skip-lint", "--deactivate-before", "--activate")
        except KeyboardInterrupt:
            code = "stopped"
    check("apply: Ctrl-C names it", code == "stopped" and len(left(org)) == 1, repr(org.events))
    org = LinkedOrg(fail=[("ContextAttribute", KeyboardInterrupt())])
    try:
        code = org.run(mutate_context, *TRANSIENT, "--reactivate", "--confirm")
    except KeyboardInterrupt:
        code = "stopped"
    check("mutate --reactivate: Ctrl-C activates it again",
          code == "stopped" and [e for e in org.events if e.startswith("PATCH")][-1].endswith("true") and not left(org),
          repr(org.events))
    org = LinkedOrg(fail=[edit, ("11O1true", KeyboardInterrupt())])
    code = org.run(mutate_context, *TRANSIENT, "--reactivate", "--confirm")
    check("Ctrl-C while it is activated again names it", code == 1 and len(left(org)) == 1, repr(org.events))
    org = LinkedOrg(fail=[edit])
    org.refusal = "11O1true"
    code = org.run(mutate_context, *TRANSIENT, "--reactivate", "--confirm")
    check("an activation refused with HTTP 200 is not called done",
          code == 1 and len(left(org)) == 1 and not any("was activated again" in e for e in org.events), repr(org.events))
    org = LinkedOrg()
    org.refusal = "11O1false"
    code = org.run(mutate_context, *TRANSIENT, "--confirm")
    check("nor is a deactivation: no edit, nothing left inactive", code == 1 and len(org.writes) == 1 and not left(org), repr(org.events))
    org = LinkedOrg()
    org.run(mutate_context, "--add-tag", "Node__c.Attr__c", "New__c")
    check("a preview of an edit that needs no deactivation says nothing about one",
          not any("WARNING" in e or "--deactivate-first" in e for e in org.events) and any("[preview]" in e for e in org.events), repr(org.events))
    org = LinkedOrg()
    org.run(mutate_context, *TRANSIENT[:-1])
    check("one that needs it names the option", any("[preview]" in e and "--deactivate-first" in e for e in org.events), repr(org.events))
    org = LinkedOrg(fail=[("11O1false", refused)])
    org.run(mutate_context, *TRANSIENT, "--confirm")
    check("a refused deactivation left nothing inactive", not left(org), repr(org.events))
    for module, argv in ((mutate_context, (*TRANSIENT, "--confirm")), (delete_context, ("--confirm",)),
                         (delete_context, ("--custom-teardown", "--deactivate-first", "--confirm"))):
        org = LinkedOrg(fail=[("11O1false", lost)])
        code = org.run(module, *argv)
        check(f"one whose answer was lost may have, and the exit is 1: {module.__name__.rsplit('.', 1)[-1]} {argv[0]}",
              code == 1 and len(org.writes) == 1 and (len(left(org)) == 1 or argv == ("--confirm",)), repr((code, org.events)))


def test_an_edit_that_changes_nothing_leaves_the_definition_alone():
    same = ("--set-transient", "Node__c.Attr__c", "false")
    for more in ((), ("--deactivate-first",), ("--deactivate-first", "--reactivate")):
        for confirm in ((), ("--confirm",)):
            org = LinkedOrg()
            code = org.run(mutate_context, *same, *more, *confirm)
            check(f"mutate no-op {' '.join(more + confirm)}: no write, and nothing about a deactivation",
                  code == 0 and not org.writes and not org.warned
                  and not any("--deactivate-first" in e or "INACTIVE" in e for e in org.events), repr((code, org.events)))
    org = LinkedOrg()
    with mock.patch.dict(DETAIL["contextDefinitionVersionList"][0], {"isActive": False}):
        code = org.run(mutate_context, *same, "--deactivate-first", "--reactivate", "--confirm")
    check("one on an inactive definition still activates it when asked",
          code == 0 and [org.events[i] for i in org.writes] == ["PATCH 11O1true"], repr((code, org.events)))


def test_what_a_preview_and_a_done_edit_say_about_the_deactivation():
    org = LinkedOrg()
    org.run(mutate_context, *TRANSIENT)
    preview = [e for e in org.events if "[preview]" in e]
    check("a preview that was given --deactivate-first does not ask for it",
          len(preview) == 1 and "--confirm" in preview[0] and "--deactivate-first" not in preview[0], repr(org.events))
    org = LinkedOrg()
    org.run(mutate_context, *TRANSIENT, "--confirm")
    check("an edit that leaves the definition inactive says so", any("11O1 is INACTIVE" in e for e in org.events), repr(org.events))
    org = LinkedOrg()
    org.run(mutate_context, *TRANSIENT, "--reactivate", "--confirm")
    check("one that activates it again does not", not any("INACTIVE" in e for e in org.events), repr(org.events))


ORG_COMMANDS = {
    delete_context: ("--developer-name", "Ctx"),
    mutate_context: ("--developer-name", "Ctx", *TRANSIENT),
    apply_context_plan: ("--plan-file", "none.json"),
    link_transformation: ("--context", "Ctx", "--list"),
    manage_context_filter: ("--context", "Ctx", "--list"),
    describe_context: ("--developer-name", "Ctx"),
    diff_context: ("--plan-file", "none.json"),
    export_context: ("--developer-name", "Ctx"),
    list_context_interfaces: (),
    list_contexts: (),
    patch_context: ("--plan-file", "none.json"),
    trace_context: ("--developer-name", "Ctx"),
    build_hydration_data: ("--record-id", "0Q0000000000000"),
    context_session: (),
    create_context_instance: (),
    delete_context_instance: ("--context-id", "x"),
    persist_context_instance: ("--context-id", "x"),
    query_context_instance: ("--context-id", "x"),
}


def test_a_deactivation_without_confirm_changes_nothing():
    for argv in ((), ("--deactivate-only",)):
        org = LinkedOrg()
        code = org.run(delete_context, *argv)
        text = "\n".join(org.events)
        check(f"{argv}: nothing is sent, and one line says so and what to pass",
              code == 0 and not org.writes and text.count("Nothing was changed") == 1 and "Pass --confirm" in text
              and "Deactivated" not in text, text)
        org = LinkedOrg()
        check(f"{argv} with --confirm deactivates", org.run(delete_context, *argv, "--confirm") == 0 and org.writes)


def test_the_org_is_named_once():
    for module, argv in ORG_COMMANDS.items():
        name = module.__name__.rsplit(".", 1)[1]
        for label, org, words in (("no org", (), "required"), ("a blank org", ("--target-org", " "), "is blank"),
                                  ("two orgs", ("--target-org", "a", "--target-org", "b"), "more than once")):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                try:
                    code = module.main([*argv, *org])
                except SystemExit as exc:
                    code = exc.code
            check(f"{name}: {label} is refused", code == 2 and words in err.getvalue(), err.getvalue()[-200:])


def test_an_option_counts_only_when_spelled_out():
    for module, argv, short in (
            (delete_context, ("--developer-name", "Ctx"), "--conf"), (mutate_context, ORG_COMMANDS[mutate_context], "--conf"),
            (manage_context_filter, ("--context", "Ctx", "--delete", "F"), "--conf"), (validate_context_plan, (), "--stric"),
            *((m, FULL_ARGV.get(m, a), "--api-vers=68.0") for m, a in ORG_COMMANDS.items()
              if m not in (delete_context, mutate_context, manage_context_filter, link_transformation)),
            (link_transformation, ("--context", "Ctx", "--dpe", "D"), "--dry")):
        org = () if module is validate_context_plan else ("--target-org", "o")
        err, sent = io.StringIO(), []
        with mock.patch.object(_client.subprocess, "run", lambda *a, **_k: sent.append(a)), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            try:
                code = module.main([*argv, *org, short])
            except SystemExit as exc:
                code = exc.code
            except Exception as exc:  # the option was taken, and the run went on to the stub
                code = repr(exc)
        check(f"{module.__name__.rsplit('.', 1)[1]}: {short} is refused before any call",
              code == 2 and not sent and "unrecognized arguments: " + short in err.getvalue(), repr((code, sent, err.getvalue()[-200:])))


def test_two_rows_with_one_name_are_told_apart_by_id():
    catalog = [{**_art("attr-mapping", "M/N.A", i, path=f"/attr-mapping/{i}"), "object": o, "baseReference": b}
               for i, o, b in (("11R1", "Quote", "Base/A"), ("11R2", "Cache", None))]
    plan = _deleter(FakeTransport()).plan_target_deletion
    try:
        plan(catalog, kind="attr-mapping", name="M/N.A")
        text = ""
    except _delete.DeletePreflightError as exc:
        text = str(exc)
    check("a name that two rows have is refused, with their ids and objects", "M/N.A 11R1 for Quote (inherited), M/N.A 11R2 for Cache" in text, text)
    detail = {"contextDefinitionVersionList": [{"contextMappings": [{"contextMappingId": "11j1", "name": "M", "contextNodeMappings": [
        {"contextNodeMappingId": "11b1", "contextNodeName": "N", "sObjectName": "Quote", "attributeMappings": [
            {"contextAttributeMappingId": "11R1", "contextAttributeName": "A"}]}]}]}]}
    check("the catalog has the object of a node mapping and of its rows",
          {a["kind"]: a.get("object") for a in _delete.build_artifact_catalog(detail, "11O1")} ==
          {"mapping": None, "node-mapping": "Quote", "attr-mapping": "Quote"})
    check("the id picks one", [a["id"] for a in plan(catalog, kind="attr-mapping", name="11R2")] == ["11R2"])
    check("an id of another kind picks nothing", _delete._match_targets(catalog, "attribute", "11R2") == [])


CREATE = ("--data", "{}", "--mapping-id", "11j1", "--context-definition-id", "11O1")
FULL_ARGV = {  # where the options above end before the first call; with a mapping id that call would be a write
    build_hydration_data: ("--developer-name", "Ctx"), context_session: CREATE, create_context_instance: CREATE,
    persist_context_instance: ("--context-id", "x", "--target-mapping-id", "11j1", "--poll-seconds", "0"),
}


def _run_with_sf(module, argv, answer):
    """(exit code, stderr, the HTTP methods sent) of a command whose every ``sf`` call gets ``answer``.

    ``answer`` is an exception, (stdout, stderr) of a call that failed, or a function of the call's text ("GET path
    body") that returns one of these or the parsed JSON of a call that succeeded; the methods are then those texts.
    """
    sent, err = [], io.StringIO()

    def run(args, input=None, **_kwargs):
        method = args[args.index("-X") + 1] if "-X" in args else " ".join(args[1:3])
        path = args[4].partition("/v68.0/")[2] if "-X" in args else ""
        got = answer
        sent.append(f"{method} {path} {input or ''}".strip() if callable(answer) else method)
        if callable(answer):
            got = answer(sent[-1])
        if isinstance(got, Exception):
            raise got
        if isinstance(got, tuple):
            return subprocess.CompletedProcess(args, 1, *got)
        return subprocess.CompletedProcess(args, 0, got if isinstance(got, str) else json.dumps(got), "")

    with tempfile.TemporaryDirectory() as folder, mock.patch.object(_client.subprocess, "run", run), \
            mock.patch.object(_client, "_answered_orgs", set()), \
            contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        plan = os.path.join(folder, "plan.json")
        with open(plan, "w", encoding="utf-8") as fh:
            json.dump({"developerName": "Ctx"}, fh)
        code = module.main([*(plan if a == "none.json" else a for a in argv), "--target-org", "nobody"])
    return code, err.getvalue(), sent


def test_no_sf_and_no_sign_in_exit_2():
    refused = json.dumps([{"errorCode": "INSUFFICIENT_ACCESS", "message": "no"}])
    expired = json.dumps([{"errorCode": "INVALID_SESSION_ID", "message": "expired"}])
    for module, argv in ORG_COMMANDS.items():
        name = module.__name__.rsplit(".", 1)[1]
        argv = [*argv, "--skip-lint"] if module is apply_context_plan else FULL_ARGV.get(module, argv)
        for label, answer, want in (("no sf", FileNotFoundError("sf"), 2),
                                    ("an org that sf does not know", ("", "No authorization information found"), 2),
                                    ("an expired sign-in", (expired, ""), 2), ("a refusal by the org", (refused, ""), 1)):
            code, err, sent = _run_with_sf(module, argv, answer)
            check(f"{name}: {label} exits {want}", code == want and sent, repr((code, err[-300:])))
            goes_on = want == 1 and module in WRITE_FIRST  # there a refusal of the added read does not stop the write
            check(f"{name}: {label}: names the org, {'sends the write' if goes_on else 'sends no write'}",
                  "Org: nobody" in err and (len(set(sent) - {"GET"}) == 1 if goes_on else
                                            set(sent) <= ({"POST"} if module is query_context_instance else {"GET"})),
                  repr((sent, err[:200])))


NO_SIGN_IN = ("", "No authorization information found")
WRITE_FIRST = {  # commands whose first call to the org would be a write, and how that write starts
    create_context_instance: (CREATE, "POST connect/contexts"),
    context_session: (CREATE, "POST connect/contexts"),
    persist_context_instance: (FULL_ARGV[persist_context_instance], "POST connect/contexts/persist-records"),
    delete_context_instance: (("--context-id", "x"), "DELETE connect/contexts/x"),
}
WRITE_ANSWER = {"isSuccess": True, "contextId": "c1", "referenceId": "r1"}


def _org(**on):
    """An org for ``_run_with_sf``: ``root``, ``write`` and ``soql`` are its answers when the default will not do."""
    def answer(call):
        if call == "GET":
            return on.get("root", {})
        if call.startswith("GET query"):
            return on.get("soql", {"records": [{"Status": "Completed", "Response": "{}"}]})
        if call.startswith("GET connect/context-definitions/"):
            return {"contextDefinitionId": "11O1", "contextDefinitionVersionList": [
                {"isActive": True, "contextMappings": [{"contextMappingId": "11j1", "isDefault": True}]}]}
        return on.get("write", WRITE_ANSWER)
    return answer


def test_the_read_before_a_first_write():
    """Through the real transport: what is sent, and which failures of the added read stop the write."""
    for module, (argv, write) in WRITE_FIRST.items():
        name = module.__name__.rsplit(".", 1)[1]
        code, err, sent = _run_with_sf(module, argv, _org())
        check(f"{name}: one GET of the API root, then the write",
              code == 0 and sent[0] == "GET" and sent[1].startswith(write) and sent.count("GET") == 1, repr((code, sent, err[-200:])))
        for label, root in (("access denied to the root", (json.dumps([{"errorCode": "API_DISABLED_FOR_ORG"}]), "")),
                            ("a server error", ("<html>503</html>", "")), ("a timeout", subprocess.TimeoutExpired("sf", 1)),
                            ("an answer that is not JSON", "<html>")):
            code, err, sent = _run_with_sf(module, argv, _org(root=root))
            check(f"{name}: {label} on that read does not stop the write",
                  code == 0 and sent[1].startswith(write) and sent.count("GET") == 1, repr((code, sent, err[-200:])))
        for label, root in (("no sign-in", NO_SIGN_IN), ("an expired sign-in", (json.dumps([{"errorCode": "INVALID_SESSION_ID"}]), ""))):
            code, err, sent = _run_with_sf(module, argv, _org(root=root))
            check(f"{name}: {label} on that read stops the run", code == 2 and sent == ["GET"], repr((code, sent, err[-200:])))
        code, err, sent = _run_with_sf(module, argv, _org(write=NO_SIGN_IN))
        check(f"{name}: a connection lost on the write itself is 1",
              code == 1 and sent[1].startswith(write), repr((code, sent, err[-200:])))
    by_definition = ("--context-definition-id", "11O1")
    for module, argv in ((create_context_instance, ("--data", "{}", *by_definition)),
                         (context_session, ("--data", "{}", *by_definition)),
                         (persist_context_instance, ("--context-id", "x", "--poll-seconds", "0", *by_definition))):
        code, err, sent = _run_with_sf(module, argv, _org())
        check(f"{module.__name__.rsplit('.', 1)[1]}: a read that answered makes the added one unnecessary",
              code == 0 and sent[0] == "GET connect/context-definitions/11O1" and sent[1].startswith("POST") and "GET" not in sent,
              repr((code, sent, err[-200:])))


def _linked(call):
    """What an org with DETAIL and no linked DPE answers ``_run_with_sf``."""
    if call.startswith("GET query"):
        return {"records": []}
    if call.startswith("GET"):
        return {"contextDefinitionTransformations": []} if call.endswith("/context-transformations") else DETAIL
    return {"isSuccess": True}


def test_what_reaches_sf_from_a_preview_and_from_a_deactivation():
    by_id = ("--context-definition-id", "11O1")
    for module, argv in ((delete_context, ()), (delete_context, ("--deactivate-only",)),
                         (delete_context, ("--delete-definition", "--deactivate-first")),
                         (delete_context, ("--custom-teardown", "--deactivate-first")), (mutate_context, TRANSIENT),
                         (apply_context_plan, ("--plan-file", "none.json", "--skip-lint", "--deactivate-before", "--dry-run"))):
        code, err, sent = _run_with_sf(module, (*argv, *by_id), _linked)
        check(f"{module.__name__.rsplit('.', 1)[1]} {' '.join(argv)}: sf gets reads only",
              code == 0 and sent and all(c.startswith("GET") for c in sent), repr((code, sent, err[-200:])))
    code, err, sent = _run_with_sf(delete_context, ("--confirm", *by_id), _linked)
    writes = [c for c in sent if not c.startswith("GET")]
    check("delete_context --confirm: one PATCH, which makes the definition inactive",
          code == 0 and len(writes) == 1 and writes[0].startswith("PATCH connect/context-definitions/11O1 ")
          and json.loads(writes[0].split(" ", 2)[2])["isActive"] in (False, "false"), repr((code, writes)))


def test_an_answer_that_reports_no_success_is_1():
    refusal = {"isSuccess": False, "message": "no"}
    for more in ((), ("--json",), ("--id-only",)):
        for label, answer in (("an empty answer", {}), ("a refusal", refusal)):
            code, err, _ = _run_with_sf(create_context_instance, (*CREATE, *more), _org(write=answer))
            check(f"create {' '.join(more)}: {label} is 1", code == 1 and "Error: create returned" in err, repr((code, err[-200:])))
    code, err, sent = _run_with_sf(context_session, (*CREATE, "--query", "--persist"), _org(write={}))
    check("context_session: no contextId stops the session, 1", code == 1 and len(sent) == 2, repr((code, sent)))
    for argv in (("--context-id", "x"), ("--clear-schema-cache", "--developer-name", "Ctx")):
        code, err, _ = _run_with_sf(delete_context_instance, argv, _org(write=refusal))
        check(f"delete_context_instance {argv[0]}: a refusal is 1", code == 1 and "Cleared" not in err, repr((code, err[-200:])))
    ok = _org()
    code, err, _ = _run_with_sf(context_session, CREATE, lambda call: refusal if call.startswith("DELETE") else ok(call))
    check("context_session: a refused cleanup is 1", code == 1 and "did not evict instance c1" in err, repr((code, err[-200:])))
    for module, argv in ((delete_context, ("--delete-definition", "--deactivate-first", "--confirm")),
                         (delete_context, ("--custom-teardown", "--deactivate-first", "--confirm"))):
        org = LinkedOrg()
        org.refusal = "DELETE"
        code = org.run(module, *argv)
        check(f"delete_context {argv[0]}: a refused delete is 1", code == 1 and any("did not delete it" in e for e in org.events),
              repr((code, org.events)))
    for module in (describe_context, trace_context):
        for more in ((), ("--json",), *((("--unmapped",),) if module is trace_context else ())):
            code, err, sent = _run_with_sf(module, ("--id", "11O9", *more), lambda _c: {"contextDefinitionId": "11O9", "isSuccess": False})
            check(f"{module.__name__.rsplit('.', 1)[1]} {' '.join(more)}: an id that is not there is 1",
                  code == 1 and "no context definition '11O9'" in err and len(sent) == 1, repr((code, sent, err[-200:])))
    for more in ((), ("--json",)):
        code, err, _ = _run_with_sf(list_context_interfaces, ("--interface", "No", *more), lambda _c: refusal)
        check(f"list_context_interfaces --interface {' '.join(more)}: a refusal is 1",
              code == 1 and "did not return interface No" in err, repr((code, err[-200:])))


def test_a_persist_whose_outcome_cannot_be_read_is_1():
    session = ("--context-id", "x", "--persist", "--target-mapping-id", "11j1", "--persist-poll-seconds", "0")
    persist = FULL_ARGV[persist_context_instance]
    for module, argv, skip in ((persist_context_instance, persist, "--no-confirm"), (context_session, session, "--no-confirm-persist")):
        name = module.__name__.rsplit(".", 1)[1]
        for label, soql in (("a lost connection", NO_SIGN_IN), ("a refusal", (json.dumps([{"errorCode": "INVALID_TYPE"}]), "")),
                            ("a timeout", subprocess.TimeoutExpired("sf", 1))):
            code, err, sent = _run_with_sf(module, argv, _org(soql=soql))
            check(f"{name}: {label} on the query for the outcome is 1 and says that it is unknown",
                  code == 1 and "its outcome is unknown" in err and sent[-1].startswith("GET query"), repr((code, sent, err[-200:])))
        code, _, sent = _run_with_sf(module, (*argv, skip), _org(soql=NO_SIGN_IN))
        check(f"{name}: {skip} sends no such query, 0", code == 0 and not any("query" in c for c in sent), repr((code, sent)))


def test_after_a_write_the_exit_is_1():
    transport = _client.Transport("o", logger=lambda *_: None)
    lost = _client.ContextClientError("lost", returncode=1)
    with mock.patch.object(_client, "connect_request", lambda *_a, **_k: {}):
        transport.request("GET", "x")
        transport.request("POST", "query-record", {}, dry_run=False)
        check("reads, a read by POST included, leave a lost connection at 2", _client.exit_code(lost, transport) == 2)
        transport.request("PATCH", "x", {})
    check("after a write a lost connection is 1", _client.exit_code(lost, transport) == 1)
    check("after a write a ValueError is 1", _client.exit_code(ValueError("x"), transport) == 1)


def test_an_unreadable_plan_is_2_and_an_invalid_one_is_1():
    files = {"not JSON": (b"{", 2), "not UTF-8": (b'{"developerName": "\xff"}', 2), "not there": (None, 2),
             "a nested file not there": (b'{"contexts": [{"planFile": "gone.json"}]}', 2),
             "a nested file not JSON": (b'{"contexts": [{"planFile": "not JSON"}]}', 2),
             "a list": (b"[]", 1), "an entry that is no object": (b'{"contexts": [1]}', 1), "no name": (b"{}", 1),
             "a nested file that is a list": (b'{"contexts": [{"planFile": "a list"}]}', 1)}
    with tempfile.TemporaryDirectory() as folder:
        for name, (content, _) in files.items():
            if content is not None:
                with open(os.path.join(folder, name), "wb") as fh:
                    fh.write(content)
        for module, more in ((apply_context_plan, ()), (apply_context_plan, ("--validate-only",)), (apply_context_plan, ("--skip-lint",)),
                             (diff_context, ()), (patch_context, ()), (validate_context_plan, None)):
            label = f"{module.__name__.rsplit('.', 1)[1]} {' '.join(more or ())}"
            for name, (_, want) in files.items():
                if "nested file that" in name and module not in (diff_context, patch_context) and more != ("--skip-lint",):
                    continue  # the linter stops with a traceback there, which is 1 too
                err, sent, path = io.StringIO(), [], os.path.join(folder, name)
                argv = [path] if more is None else ["--target-org", "o", "--plan-file", path, *more]
                with mock.patch.object(_client.subprocess, "run", lambda *a, **_k: sent.append(a)), \
                        contextlib.redirect_stderr(err), contextlib.redirect_stdout(err):
                    try:
                        code = module.main(argv)
                    except Exception as exc:
                        code = repr(exc)
                check(f"{label}: {name} is {want}", code == want and not sent, repr((code, err.getvalue()[-200:])))


def test_no_script_reads_the_org_another_way():
    folder = os.path.dirname(os.path.dirname(os.path.abspath(delete_context.__file__)))
    names = {f"{sub}/{name}" for sub in ("definition", "instance") for name in os.listdir(os.path.join(folder, sub))
             if name.endswith(".py")}
    takes_org = set()
    for name in names:
        with open(os.path.join(folder, name), encoding="utf-8") as fh:
            if re.search(r'add_argument\(\s*"--target-org"', fh.read()):
                takes_org.add(name)
    tested = {"/".join(m.__name__.split(".")[-2:]) + ".py" for m in ORG_COMMANDS}
    check("every script that takes an org is in the list above", takes_org == tested, repr(takes_org ^ tested))
    for module in (diff_context, patch_context):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                module.main(["--target-org", "a", "--source-org", "b", "--source-org", "c"])
            except SystemExit:
                pass
        check(f"{module.__name__.rsplit('.', 1)[1]}: a second --source-org is refused by its own name",
              "--source-org is given more than once" in err.getvalue(), err.getvalue()[-200:])


def main():
    return harness.run_groups(globals())


if __name__ == "__main__":
    sys.exit(main())
