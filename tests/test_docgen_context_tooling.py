#!/usr/bin/env python3
"""Offline tests for the Context Service DocGen tooling.

Covers ``scripts/context_service/definition/link_transformation.py`` (pure XML edit) and the
Context Service behavior of ``scripts/docgen/docgen_template_manage.py``: file-link repair,
``update --reactivate`` and create-time validation. No org is touched.

    python tests/test_docgen_context_tooling.py
"""
import os
import sys
import types
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, os.path.join(REPO_ROOT, "scripts", "docgen"))
from _harness import Harness  # noqa: E402

import scripts.context_service.definition.link_transformation as link  # noqa: E402
import docgen_template_manage as manage  # noqa: E402

harness = Harness("docgen-context-tooling")
check = harness.check

TFRM = ("        <contextDefinitionTfrms>\n            <sourceTransformation>{}</sourceTransformation>\n"
        "            <type>dpe</type>\n        </contextDefinitionTfrms>\n")
BASE = ("<ContextDefinition>\n    <contextDefinitionVersions>\n{}        <contextMappings>x</contextMappings>\n"
        "    </contextDefinitionVersions>\n</ContextDefinition>\n")


def test_add_link_to_definition_with_no_links():
    xml = BASE.format("")
    out = link.add_link(xml, "DpeA")
    check("a link is added when none exist", link.linked_dpes(out) == ["DpeA"])
    check("the rest of the document is untouched", out.replace(out[out.index("<contextDefinitionTfrms>"):
          out.index("</contextDefinitionTfrms>") + 25], "").count("<contextMappings>x</contextMappings>") == 1)


def test_add_link_appends_after_existing_links():
    out = link.add_link(BASE.format(TFRM.format("DpeA")), "DpeB")
    check("existing links are kept, new one appended in order", link.linked_dpes(out) == ["DpeA", "DpeB"])
    check("the mappings block still follows the links", out.index("DpeB") < out.index("<contextMappings>"))


def test_add_link_refuses_duplicate_and_bad_xml():
    for label, xml, dpe in (("duplicate", BASE.format(TFRM.format("DpeA")), "DpeA"),
                            ("no version block", "<ContextDefinition/>", "DpeA")):
        try:
            link.add_link(xml, dpe)
            check(f"{label} raises", False)
        except ValueError:
            check(f"{label} raises", True)


def test_remove_link():
    xml = BASE.format(TFRM.format("DpeA") + TFRM.format("DpeB"))
    out = link.remove_link(xml, "DpeA")
    check("remove drops only the named link", link.linked_dpes(out) == ["DpeB"])
    try:
        link.remove_link(out, "DpeA")
        check("removing an unlinked DPE raises", False)
    except ValueError:
        check("removing an unlinked DPE raises", True)


def _tmpl(active):
    return {"Id": "2dt1", "Name": "T", "IsActive": active, "Status": "Active" if active else "Draft"}


def _update_args(**kw):
    base = dict(org="o", name="T", template_id=None, extract_odt=None, transform_odt=None, usage_type=None,
                mechanism=None, mapping_method=None, context_definition=None, context_mapping=None,
                context_filter=None, context_transformation="TestB4", custom_class=None, reactivate=False)
    base.update(kw)
    return types.SimpleNamespace(**base)


def _run_update(active, reactivate, edit_ok=True):
    calls = []

    def fake_update(sobject, rid, values, org):
        calls.append(values)
        return edit_ok if values.startswith("ContextTransformationName") else True

    with mock.patch.object(manage, "_resolve_template", lambda *a, **k: _tmpl(active)), \
            mock.patch.object(manage, "_sf_update", fake_update):
        try:
            manage.cmd_update(_update_args(reactivate=reactivate))
            code = 0
        except SystemExit as exc:
            code = exc.code
    return calls, code


def test_update_active_template_needs_reactivate_flag():
    calls, code = _run_update(active=True, reactivate=False)
    check("an active template is refused without --reactivate, nothing written", code == 1 and calls == [])


def test_update_reactivate_wraps_the_edit():
    calls, code = _run_update(active=True, reactivate=True)
    check("deactivate, edit, reactivate in that order",
          calls == ["IsActive=false Status=Draft", "ContextTransformationName=TestB4",
                    "IsActive=true Status=Active"] and code == 0, repr(calls))


def test_failed_edit_still_reactivates():
    calls, code = _run_update(active=True, reactivate=True, edit_ok=False)
    check("a failed edit exits non-zero but leaves the template active",
          code == 1 and calls[-1] == "IsActive=true Status=Active", repr((calls, code)))


def test_update_inactive_template_is_one_write():
    calls, code = _run_update(active=False, reactivate=False)
    check("an inactive template is edited directly", calls == ["ContextTransformationName=TestB4"] and code == 0)


def _link_run(existing_docs, create_ok=True):
    queries, created = [], []

    def fake_query(q, org):
        queries.append(q)
        if "ContentDocumentId = " in q:  # read-back after create
            return [{"Id": "x"}] if created else []
        return [{"Id": "r", "ContentDocumentId": d} for d in existing_docs]

    def fake_run(cmd, **k):
        created.append(cmd)
        out = '{"status":0,"result":{"success":%s}}' % ("true" if create_ok else "false")
        return types.SimpleNamespace(stdout=out, stderr="", returncode=0)

    with mock.patch.object(manage, "_sf_query", fake_query), mock.patch.object(manage.subprocess, "run", fake_run):
        ok = manage._ensure_content_link("2dt1", "T", "069A", "o")
    return ok, created


def test_ensure_content_link():
    ok, created = _link_run(["069A"])
    check("an existing link is left alone", ok and created == [])
    ok, created = _link_run([])
    check("a missing link is created with Name, then read back",
          ok and len(created) == 1 and "Name='T'" in " ".join(created[0]), repr(created))
    ok, created = _link_run([], create_ok=False)
    check("a failed create is reported False", ok is False)


def test_create_validates_context_options_before_upload():
    uploaded = []
    args = types.SimpleNamespace(org="o", name="T", file="f.docx", mapping_method="ContextService",
                                 context_definition=None, context_mapping=None)
    with mock.patch.object(manage, "_validate_file", lambda f: 1), \
            mock.patch.object(manage, "_find_library", lambda org: "058"), \
            mock.patch("requests.post", lambda *a, **k: uploaded.append(a)):
        try:
            manage.cmd_create(args)
            code = 0
        except SystemExit as exc:
            code = exc.code
    check("ContextService without definition and mapping exits 1 before any upload", code == 1 and not uploaded)


def test_upload_and_replace_stop_when_link_unverified():
    for fn in (manage.cmd_upload, manage.cmd_replace):
        posted = []
        args = types.SimpleNamespace(org="o", name="T", template_id=None, file="f.docx", content_doc_id=None)
        with mock.patch.object(manage, "_validate_file", lambda f: 1), \
                mock.patch.object(manage, "_resolve_template", lambda *a, **k: {"Id": "2dt1", "Name": "T", "IsActive": False}), \
                mock.patch.object(manage, "_find_library", lambda org: "058"), \
                mock.patch.object(manage, "_find_content_doc", lambda *a, **k: "069A"), \
                mock.patch.object(manage, "_ensure_content_link", lambda *a, **k: False), \
                mock.patch("requests.post", lambda *a, **k: posted.append(a)):
            try:
                fn(args)
                code = 0
            except SystemExit as exc:
                code = exc.code
        check(f"{fn.__name__} exits 1 before any upload when the link is unverified", code == 1 and not posted)


def main():
    return harness.run_groups(globals())


if __name__ == "__main__":
    sys.exit(main())
