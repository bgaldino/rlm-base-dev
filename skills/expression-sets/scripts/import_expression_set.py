#!/usr/bin/env python3
r"""Create or replace a whole BRE Expression Set from a JSON file (MUTATING).

The write half of the export→import round trip. Reads a definition JSON (the
shape ``export_expression_set.py`` writes), auto-detects **create vs replace**
against the target org, and runs the full deactivate→mutate→reactivate lifecycle
via ``_lifecycle.LifecycleEngine``:

* **replace** (the set already exists) → Connect **PATCH**. The version-level
  ``id`` is KEPT but REWRITTEN to the *target* org's version id (an export from a
  source org carries the source id); string leaves are HTML-unescaped. The active
  version is deactivated (with the procedure-plan cascade) before the PATCH and
  reactivated after — unless the PATCH fails, in which case the version is left
  DEACTIVATED (a failed PATCH is not atomic; re-enabling a half-mutated procedure
  is worse than leaving it offline).

  On a set with **several versions** the replace proceeds only when the payload
  carries exactly one version, it is the version the import targets, and no other
  version shares its label; anything else is **refused before any write**
  (``_guards.import_target_refusal``, the shape measured to succeed on 264,
  2026-11-24). To change one step's formula on such a set use
  ``set_step_formula.py``.
* **create** (the set is new) → Connect **POST**. The version-level ``id`` is
  STRIPPED (a source-org id makes the server reject/mis-bind the new version);
  the created version is then activated/deactivated per ``--no-activate``.

**Preview by default.** Without ``--confirm`` the tool resolves ids, validates,
and logs the exact mutation sequence but performs NO write (the transport runs in
dry-run). Re-run with ``--confirm`` to apply.

Quick Rule 8 — never mutate a shipped procedure. Import into a disposable clone
(rename ``apiName``/``developerName`` in the JSON first), never over a
production expression set.

Auth is delegated to the ``sf`` CLI (see ``_client.py``) — no tokens handled
here. ``--target-org`` is the *SF CLI* alias, never the CCI alias.

Org access: deletes.
(A replace overwrites the whole set, and no copy is kept.)

Exit codes: 0 imported, submitted (``--no-wait``) or previewed, also when the labels before the change could not be
read, which a line on stderr says; 1 refused, a check or another call failed, or restoring the labels it had read
failed; 2 wrong options, an input file that cannot be read, is no JSON object or names no set, no ``sf`` CLI, or no
connection or sign-in to the org. A connection or sign-in lost after a write was sent gives 1. With ``--no-activate``
or ``--no-wait`` the labels of the version that it switches are left for a later relabel, which a line on stderr
says; that is no failure.

Usage
-----
    # preview (no mutation)
    python3 "<skill_dir>/scripts/import_expression_set.py" \
        --target-org rlm-base__beta --input-file /tmp/clone.json

    # apply
    python3 "<skill_dir>/scripts/import_expression_set.py" \
        --target-org rlm-base__beta --input-file /tmp/clone.json --confirm
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from expression_sets._client import (  # noqa: E402
        DEFAULT_API_VERSION,
        ExpressionSetClientError,
        Transport,
        eprint,
        exit_code,
    )
    from expression_sets._lifecycle import LifecycleEngine, LifecycleError  # noqa: E402
    from expression_sets._options import OneOrg  # noqa: E402
    from expression_sets._payload import (  # noqa: E402
        normalize_html_entities,
        payload_labels,
        rewrite_version_id,
        strip_readonly_fields,
    )
    from expression_sets._resolve import (  # noqa: E402
        ResolveError,
        resolve_definition_id,
        resolve_expression_set_id,
        resolve_version_by_es_id,
        list_versions,
    )
    from expression_sets._guards import (  # noqa: E402
        NO_ACTIVATION_CLI,
        import_target_refusal,
        null_rank_reactivation_refusal,
    )
    from expression_sets._schema import validate_definition  # noqa: E402
    from expression_sets._tooling import (  # noqa: E402
        capture_version_labels,
        restore_version_labels,
    )
finally:
    sys.dont_write_bytecode = _no_bytecode


def _developer_name(payload: dict) -> str:
    name = payload.get("apiName") or payload.get("developerName")
    if not name:
        raise ExpressionSetClientError(
            "Input JSON must contain an 'apiName' (or 'developerName') field."
        )
    return name


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--target-org", action=OneOrg, required=True,
        help="SF CLI alias/username (e.g. rlm-base__beta) — NOT the CCI alias.",
    )
    parser.add_argument("--input-file", required=True,
                        help="Definition JSON (the shape export_expression_set.py writes).")
    parser.add_argument("--no-activate", action="store_true",
                        help="Leave the version DEACTIVATED after import (default: activate).")
    parser.add_argument("--no-cascade", action="store_true",
                        help="Do NOT cascade-deactivate referencing procedure-plan versions.")
    parser.add_argument("--no-preserve-labels", action="store_true",
                        help="Do NOT auto-restore step labels after a REPLACE. By "
                             "default the readable labels the Connect PATCH clobbers "
                             "are captured beforehand and re-applied afterwards via a "
                             "second deactivate→Tooling PATCH→reactivate cycle. (A "
                             "'labels' block in the input is applied after a "
                             "create or replace unless this is set.)")
    parser.add_argument("--no-wait", action="store_true",
                        help="Submit and return without waiting for reactivation (exit 0); "
                             "the output names the activate_expression_set.py --wait "
                             "command that finishes it. Step labels are not restored.")
    parser.add_argument("--confirm", action="store_true",
                        help="Actually perform the import. Without it, only PREVIEWS.")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--json", action="store_true", help="Emit a result summary as JSON.")
    args = parser.parse_args(argv)

    input_path = Path(args.input_file)
    if not input_path.exists():
        eprint(f"Error: input file not found: {input_path}")
        return 2

    try:
        payload = json.loads(input_path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        eprint(f"Error: could not read input JSON: {exc}")
        return 2
    if not isinstance(payload, dict):
        eprint("Error: the input must be a JSON object.")
        return 2

    try:
        api_name = _developer_name(payload)
    except ExpressionSetClientError as exc:
        eprint(f"Error: {exc}")
        return 2

    # Pre-flight: validate the full definition before any create/replace.
    validation = validate_definition(payload)
    if not validation.passed:
        eprint("Definition validation FAILED — not imported:\n")
        eprint(validation.format_report())
        return 1
    if validation.warnings:
        eprint(validation.format_report() + "\n")

    preview = not args.confirm
    activate_after = not args.no_activate
    cascade = not args.no_cascade
    preserve_labels = not args.no_preserve_labels
    file_labels = payload_labels(payload)
    # Default = nothing to restore (preview, create, --no-preserve-labels,
    # --no-activate, or an empty restore map all leave this untouched → ok). A
    # performed REPLACE restore overwrites it; its `ok` gates the exit code below.
    restore_result = {"ok": True, "changed": [], "error": None}
    transport = Transport(
        target_org=args.target_org, api_version=args.api_version,
        dry_run=preview, logger=eprint,
    )
    engine = LifecycleEngine(transport, logger=eprint)

    try:
        # Auto-detect create vs replace.
        try:
            es_def_id = resolve_definition_id(
                api_name, target_org=args.target_org, api_version=args.api_version
            )
            mode = "replace"
        except ResolveError:
            es_def_id = None
            mode = "create"

        eprint(f"Import '{api_name}' → mode={mode}, activate_after={activate_after}, "
               f"cascade={cascade}, {'PREVIEW' if preview else 'CONFIRM'}")

        result = {"action": "import", "expressionSet": api_name, "mode": mode,
                  "dryRun": preview}

        if mode == "replace":
            es_id = resolve_expression_set_id(
                api_name, target_org=args.target_org, api_version=args.api_version
            )
            versions = list_versions(es_id, target_org=args.target_org,
                                     api_version=args.api_version)
            esv = resolve_version_by_es_id(
                es_id, target_org=args.target_org, api_version=args.api_version,
                logger=eprint,
            )
            # On a multi-version set, refuse a PATCH that would rebind the
            # payload's version onto another one, before ANY write (the
            # ResourceInitializationType alignment below is a write too).
            refusal = import_target_refusal(api_name, versions, esv, payload)
            if refusal:
                eprint(f"\nREFUSED: {refusal}")
                return 1
            # Guardrail: warn if user intended CREATE but only changed version apiName
            version_api_name_live = esv.get("ApiName")
            version_api_name_incoming = payload.get("versions", [{}])[0].get("apiName")
            if version_api_name_incoming and version_api_name_live != version_api_name_incoming:
                eprint(
                    f"\n⚠️  WARNING: REPLACE mode detected (found existing ExpressionSet '{api_name}'), "
                    f"but version apiName '{version_api_name_incoming}' differs from active version '{version_api_name_live}'."
                )
                eprint(
                    "    If you intended to CREATE a new Expression Set (clone), you must change the TOP-LEVEL apiName."
                )
                eprint(
                    "    For CREATE: change all three name fields (top-level apiName, top-level name, version apiName)."
                )
                eprint(
                    "    Continuing with REPLACE (will attempt to change version apiName, which may fail)...\n"
                )
            # A replace is a full-graph Connect PATCH — it resets step labels to
            # their spaceless names (Connect has no label field) on EVERY version
            # of the set. Capture each version's readable labels (best-effort,
            # non-fatal) so they can be re-applied afterwards. (An import
            # definition JSON is Connect-shaped and carries NO labels, so the
            # target-org snapshot is the only source; create/POST starts
            # label-less, so nothing to do.)
            versions = versions or [esv]
            # A top-level "labels" block in the input (export_expression_set.py
            # --with-labels writes one) layers onto the version the PATCH targets.
            restore_maps = capture_version_labels(
                transport, versions if preserve_labels else [], eprint,
                es_def_id=es_def_id,
                extra_labels=file_labels if preserve_labels else None,
                extra_version=esv if preserve_labels else None,
            )
            if restore_maps:
                eprint(f"Will restore step labels on {len(restore_maps)} version(s) "
                       f"after the PATCH ({sum(len(m) for _, _, m in restore_maps)} "
                       f"label(s)) via a relabel cycle per version. "
                       f"--no-preserve-labels to skip.")
            elif not preserve_labels:
                eprint("--no-preserve-labels: clobbered step labels will NOT be "
                       "restored. Set them afterwards with relabel_expression_set.py "
                       "(--auto derives best-effort labels from the step names; add "
                       "--no-activate for an inactive version).")
            # Before any write: a null-Rank active version could not be reactivated.
            refusal = null_rank_reactivation_refusal(esv, activate_after, NO_ACTIVATION_CLI,
                                                     target_org=args.target_org,
                                                     es_api_name=api_name)
            if refusal:
                eprint(f"\nREFUSED: {refusal}")
                return 1
            engine.ensure_resource_initialization_type(
                es_id, payload.get("resourceInitializationType")
            )

            def mutate():
                patch_payload = strip_readonly_fields(payload)
                patch_payload = rewrite_version_id(patch_payload, esv["Id"])
                patch_payload = normalize_html_entities(patch_payload)
                engine.patch_definition(es_id, patch_payload)
                engine.log(f"PATCHed expression set {es_id}.")

            engine.run_mutation(
                es_def_id=es_def_id, esv=esv, mutate=mutate,
                activate_after=activate_after, cascade=cascade, verb="Import",
                wait_reactivation=not args.no_wait,
            )
            # Restore clobbered labels (a relabel cycle per version). Inactive
            # versions are relabelled in place; the toggled version is skipped
            # under --no-activate (its relabel needs the reactivation). A restore
            # failure is non-fatal (the replace already applied) but is surfaced
            # at the CLI boundary (exit code + JSON) below.
            restore_result = restore_version_labels(
                engine, restore_maps, es_id=es_id, es_def_id=es_def_id,
                cascade=cascade,
                skip_version_id=(None if activate_after and not engine.pending_wait
                                 else esv.get("Id")),
                deferred_wait=bool(engine.pending_wait),
            )
            if restore_result.pop("skipped") and not preview:
                eprint(f"Note: {'--no-wait' if engine.pending_wait else '--no-activate'} set — "
                       "the toggled version's labels were left un-restored; the relabel "
                       "command printed above restores them.")
            result["expressionSetId"] = es_id
            result["versionId"] = esv["Id"]
        else:  # create
            create_payload = strip_readonly_fields(payload, for_create=True)
            create_payload = normalize_html_entities(create_payload)
            if preview:
                engine.log(f"[preview] Would POST-create expression set '{api_name}'.")
            else:
                post_result = engine.post_definition(create_payload)
                es_id = post_result.get("id") if isinstance(post_result, dict) else None
                if not es_id:
                    raise LifecycleError(
                        "Connect POST returned no expression set id; the create may "
                        f"not have committed. Response: {post_result!r}"
                    )
                engine.log(f"Created expression set {api_name} (Id: {es_id}).")
                esv = resolve_version_by_es_id(
                    es_id, target_org=args.target_org, api_version=args.api_version,
                    logger=eprint,
                )
                desired = activate_after
                if bool(esv.get("IsActive")) is not desired:
                    engine.set_version_active(esv["Id"], desired)
                    engine.confirm_or_defer(None, esv, active=desired,
                                            defer=args.no_wait, name=api_name)
                result["expressionSetId"] = es_id
                result["versionId"] = esv["Id"]
                # A clone starts label-less (POST has no label field): apply the
                # input's "labels" block through Tooling, in place (no cycle needed
                # while inactive; the shared relabel core toggles an active version).
                if file_labels and preserve_labels:
                    new_def_id = resolve_definition_id(
                        api_name, target_org=args.target_org,
                        api_version=args.api_version)
                    restore_result = restore_version_labels(
                        engine, [(esv.get("ApiName"), esv["Id"], file_labels)],
                        es_id=es_id, es_def_id=new_def_id, cascade=cascade,
                        skip_version_id=esv["Id"] if engine.pending_wait else None,
                        deferred_wait=bool(engine.pending_wait),
                    )
                    restore_result.pop("skipped", None)
            if preview and file_labels and preserve_labels:
                engine.log(f"[preview] Would apply {len(file_labels)} step label(s) "
                           "from the input's 'labels' block after the create.")

    except (ExpressionSetClientError, ResolveError, LifecycleError) as exc:
        eprint(f"\nFAILED: {exc}")
        return exit_code(exc, transport)

    restore_ok = restore_result.get("ok", True)
    result["labelRestore"] = restore_result
    if preview:
        eprint("\n[preview] No mutation performed. Re-run with --confirm to apply.")
    elif restore_ok:
        eprint(f"\nImport complete for '{api_name}'.")
    else:
        eprint(f"\nImport applied for '{api_name}', but step-label RESTORE FAILED "
               f"({restore_result.get('error')}). Check version and procedure-plan "
               f"activation states, then run the relabel command printed above for "
               f"each version whose restore failed.")
    if engine.pending_wait:
        result["pendingWait"] = engine.pending_wait
    if args.json:
        print(json.dumps(result, indent=2))
    return 0 if restore_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
