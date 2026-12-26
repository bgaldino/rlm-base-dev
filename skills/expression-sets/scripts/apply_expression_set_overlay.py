#!/usr/bin/env python3
r"""Apply a declarative overlay to a live BRE Expression Set (MUTATING).

Merges an overlay (``addSteps`` / ``removeSteps`` / ``updateSteps`` /
``reorderSteps`` / ``addVariables`` / ``removeVariables``) into a live expression
set's active version via a full-graph Connect PATCH, run through the
deactivate→mutate→reactivate lifecycle (``_lifecycle.LifecycleEngine``).

The safety design mirrors the CCI task exactly — **every local check runs BEFORE
any deactivation**, so a bad overlay never leaves a version toggled off:

1. Validate the overlay shape.
2. GET the live definition and cross-check placement/update/reorder/remove
   targets against it (a typo'd target fails locally).
3. Simulate the merge on that snapshot and validate the merged graph. Existing
   addSteps entries must match; use updateSteps for edits and reorderSteps for
   movement. Content conflicts fail before lifecycle writes.
4. Align ``ResourceInitializationType``.
5. Only then: deactivate (with the procedure-plan cascade) → re-GET → merge →
   validate → PATCH → verify → reactivate. A failed PATCH leaves the version
   DEACTIVATED (not atomic; never reactivated over a corrupted definition).

**Preview by default.** Without ``--confirm`` the tool runs steps 1–3 (all local,
no org mutation) and logs the plan; the transport is in dry-run so nothing is
written. Re-run with ``--confirm`` to apply.

Quick Rule 8 — apply to a disposable clone, never a shipped procedure.

Auth is delegated to the ``sf`` CLI (see ``_client.py``) — no tokens handled
here. ``--target-org`` is the *SF CLI* alias, never the CCI alias.

Org access: deletes.
(A step or variable that the overlay removes or changes is overwritten, and no copy is kept.)

Exit codes: 0 applied, submitted (``--no-wait``) or previewed, also when the labels before the change or the
version's final state could not be read, which a line on stderr says; 1 refused, a check or another call failed, the
org has no such set or version, or restoring the version or the labels it had read failed; 2 wrong options, an
overlay file that cannot be read or is no JSON object, no ``sf`` CLI, or no connection or sign-in to the org. A
connection or sign-in lost after a write was sent gives 1. With ``--no-activate`` or ``--no-wait`` the labels of the
version that it switches are left for a later relabel, which a line on stderr says; that is no failure.

Usage
-----
    # preview the merge (no mutation)
    python3 "<skill_dir>/scripts/apply_expression_set_overlay.py" \
        --target-org rlm-base__beta \
        --expression-set RLM_MyClone --overlay /tmp/add_step.overlay.json

    # apply
    python3 "<skill_dir>/scripts/apply_expression_set_overlay.py" \
        --target-org rlm-base__beta \
        --expression-set RLM_MyClone --overlay /tmp/add_step.overlay.json --confirm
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
    from expression_sets._guards import (  # noqa: E402
        NO_ACTIVATION_CLI,
        null_rank_reactivation_refusal,
        other_active_versions_refusal,
        version_name_collision_refusal,
    )
    from expression_sets._lifecycle import LifecycleEngine, LifecycleError  # noqa: E402
    from expression_sets._overlay import (  # noqa: E402
        OverlayError,
        apply_overlay,
        overlay_labels,
        find_version,
    )
    from expression_sets._options import OneOrg  # noqa: E402
    from expression_sets._payload import (  # noqa: E402
        normalize_html_entities,
        strip_readonly_fields,
    )
    from expression_sets._resolve import (  # noqa: E402
        ResolveError,
        resolve_definition_id,
        resolve_expression_set_id,
        resolve_version_by_es_id,
        list_versions,
    )
    from expression_sets._schema import (  # noqa: E402
        validate_definition,
        overlay_step_content_errors,
        validate_overlay_against_definition,
    )
    from expression_sets._tooling import (  # noqa: E402
        capture_version_labels,
        restore_version_labels,
    )
finally:
    sys.dont_write_bytecode = _no_bytecode


def _report(result, label):
    """Print a ValidationResult; return True if it passed (errors are fatal)."""
    if result.warnings:
        eprint(f"{label} warnings:\n{result.format_report()}\n")
    if not result.passed:
        eprint(f"{label} FAILED:\n{result.format_report()}")
    return result.passed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--target-org", action=OneOrg, required=True,
        help="SF CLI alias/username (e.g. rlm-base__beta) — NOT the CCI alias.",
    )
    parser.add_argument("--overlay", required=True, help="Overlay JSON file.")
    parser.add_argument("--expression-set", dest="es_api_name",
                        help="ExpressionSetDefinition DeveloperName (else read from "
                             "the overlay's expressionSetApiName).")
    parser.add_argument("--version", dest="version_api_name",
                        help="Target version apiName (else the overlay's versionApiName, "
                             "else the executing version).")
    parser.add_argument("--no-verify", action="store_true",
                        help="Skip the post-PATCH verification re-GET.")
    parser.add_argument("--no-preserve-labels", action="store_true",
                        help="Do NOT auto-restore step labels after the PATCH. By "
                             "default the readable labels the Connect PATCH clobbers "
                             "are captured beforehand and re-applied afterwards (plus "
                             "any labels the overlay carries), via a second "
                             "deactivate→Tooling PATCH→reactivate cycle.")
    parser.add_argument("--no-activate", action="store_true",
                        help="Leave the version DEACTIVATED after apply.")
    parser.add_argument("--no-cascade", action="store_true",
                        help="Do NOT cascade-deactivate referencing procedure-plan versions.")
    parser.add_argument("--no-wait", action="store_true",
                        help="Submit and return without waiting for reactivation (exit 0); "
                             "the output names the activate_expression_set.py --wait "
                             "command that finishes it. Step labels are not restored.")
    parser.add_argument("--confirm", action="store_true",
                        help="Actually apply the overlay. Without it, only PREVIEWS.")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--json", action="store_true", help="Emit a result summary as JSON.")
    args = parser.parse_args(argv)

    overlay_path = Path(args.overlay)
    if not overlay_path.exists():
        eprint(f"Error: overlay file not found: {overlay_path}")
        return 2
    try:
        overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        eprint(f"Error: could not read overlay JSON: {exc}")
        return 2
    if not isinstance(overlay, dict):
        eprint("Error: the overlay must be a JSON object.")
        return 2

    es_api_name = args.es_api_name or overlay.get("expressionSetApiName")
    if not es_api_name:
        eprint("Error: --expression-set required (or set expressionSetApiName in the overlay).")
        return 2
    version_api_name = args.version_api_name or overlay.get("versionApiName")

    preview = not args.confirm
    activate_after = not args.no_activate
    cascade = not args.no_cascade
    verify = not args.no_verify
    preserve_labels = not args.no_preserve_labels
    # Default = nothing to restore (preview, --no-preserve-labels, --no-activate, or
    # an empty restore map all leave this untouched → ok). A performed restore
    # overwrites it, and its `ok` gates the exit code / success message below.
    restore_result = {"ok": True, "changed": [], "error": None}
    transport = Transport(
        target_org=args.target_org, api_version=args.api_version,
        dry_run=preview, logger=eprint,
    )
    engine = LifecycleEngine(transport, logger=eprint)

    try:
        es_id = resolve_expression_set_id(
            es_api_name, target_org=args.target_org, api_version=args.api_version
        )
        es_def_id = resolve_definition_id(
            es_api_name, target_org=args.target_org, api_version=args.api_version
        )
        esv = resolve_version_by_es_id(
            es_id, target_org=args.target_org, api_version=args.api_version, logger=eprint
        )
        # With no version named, edit the version the lifecycle cycles: the
        # executing one. The GET lists versions lowest first, so its first entry
        # can be a draft (measured on 264, 2026-11-25: an overlay with no version
        # edited the draft v1 while reporting the active v2).
        if not version_api_name:
            version_api_name = esv.get("ApiName")
        elif version_api_name != esv.get("ApiName"):
            eprint(f"WARNING: the overlay edits {version_api_name}, but "
                   f"{esv.get('ApiName')} is the executing version (highest Rank among "
                   "active versions in their date window; earliest created among null "
                   "Ranks), so pricing does not run the edited version.")

        versions = list_versions(es_id, target_org=args.target_org,
                                 api_version=args.api_version) or [esv]
        # The GET's block is matched by VersionNumber: its apiName can be a stale
        # clone name.
        version_number = next((v.get("VersionNumber") for v in versions
                               if v.get("ApiName") == version_api_name), None)

        # ---- local pre-flights (BEFORE any deactivation) ----------------- #
        preflight_def = engine.get_definition(es_id)
        # Cross-check against exactly the block the run edits (found by number), so a
        # stale GET name that repeats another version's cannot pick the wrong one.
        preflight_block = find_version(
            preflight_def.get("versions") or [], version_api_name,
            version_number=version_number, error_cls=OverlayError)
        cross = validate_overlay_against_definition(
            overlay, dict(preflight_def, versions=[preflight_block]))
        if not _report(cross, "Overlay cross-check"):
            return 1
        simulated = apply_overlay(preflight_def, overlay, version_api_name=version_api_name,
                                  version_number=version_number, error_cls=OverlayError)
        # Validate the merge in the SAME shape it will be sent — normalized
        # (HTML-unescaped). Validating the raw GET here instead would emit an
        # HTML-entity warning for every pre-existing escaped value in the
        # untouched steps (dozens on a real procedure), none of which the overlay
        # introduced and all of which the send normalizes away.
        if not _report(validate_definition(normalize_html_entities(simulated)),
                       "Simulated merge"):
            return 1

        eprint(f"Apply overlay → '{es_api_name}' (es_id={es_id}, version={esv.get('ApiName')}), "
               f"activate_after={activate_after}, cascade={cascade}, "
               f"{'PREVIEW' if preview else 'CONFIRM'}")

        # A full-graph Connect PATCH resets step labels to their spaceless names
        # (Connect has no label field) on EVERY version it sends, which is every
        # version of the set. Capture each version's readable labels (best-effort,
        # non-fatal) so they can be re-applied afterwards. The overlay's own labels
        # go only to the version it edits: --version can name a draft while
        # another version is active, and esv (active-first) is only the version
        # the lifecycle toggles. --no-preserve-labels opts out.
        label_esv = esv
        if version_api_name and version_api_name != esv.get("ApiName"):
            label_esv = next((v for v in versions
                              if v.get("ApiName") == version_api_name), None)
            if label_esv is None and preserve_labels:
                eprint(f"Note: no ExpressionSetVersion named '{version_api_name}'; "
                       "the overlay's step labels will not be applied.")
        ov_labels = overlay_labels(overlay) if preserve_labels and label_esv else {}
        restore_maps = capture_version_labels(
            transport, versions if preserve_labels else [], eprint,
            es_def_id=es_def_id, extra_labels=ov_labels, extra_version=label_esv,
        )
        if restore_maps:
            eprint(f"Will restore step labels on {len(restore_maps)} version(s) after "
                   f"the PATCH ({sum(len(m) for _, _, m in restore_maps)} label(s), "
                   f"overlay-supplied {len(ov_labels)}) via a relabel cycle per "
                   f"version. --no-preserve-labels to skip.")
        elif not preserve_labels:
            eprint("--no-preserve-labels: step labels the Connect PATCH clobbers "
                   "will NOT be restored. Set them afterwards per version with "
                   "relabel_expression_set.py (--auto derives best-effort labels from "
                   "the step names; add --no-activate for an inactive version).")

        # Before any write: a null-Rank active version could not be reactivated, the
        # PATCH must not rewrite another active version, and the versions it sends
        # need unique names.
        refusal = (null_rank_reactivation_refusal(esv, activate_after, NO_ACTIVATION_CLI,
                                                  target_org=args.target_org,
                                                  es_api_name=es_api_name)
                   or other_active_versions_refusal(es_api_name, versions, esv,
                                                    target_org=args.target_org)
                   or version_name_collision_refusal(es_api_name, versions, simulated))
        if refusal:
            raise LifecycleError(refusal)
        engine.ensure_resource_initialization_type(
            es_id, preflight_def.get("resourceInitializationType")
        )

        def mutate():
            # Re-GET post-deactivation so the PATCH reflects the deactivated
            # state; re-merge + re-validate as a last guard against drift.
            definition = engine.get_definition(es_id)
            modified = apply_overlay(definition, overlay,
                                     version_api_name=version_api_name,
                                     version_number=version_number, error_cls=OverlayError)
            merged = validate_definition(modified)
            if not merged.passed:
                raise LifecycleError(
                    "Merged definition failed validation post-deactivation:\n"
                    + merged.format_report()
                )
            patch_payload = normalize_html_entities(strip_readonly_fields(modified))
            engine.patch_definition(es_id, patch_payload)
            engine.log(f"PATCHed expression set {es_id}.")
            if verify and not preview:
                _verify(engine, es_id, overlay, version_api_name, patch_payload,
                        version_number=version_number)

        engine.run_mutation(
            es_def_id=es_def_id, esv=esv, mutate=mutate,
            activate_after=activate_after, cascade=cascade, verb="Overlay apply",
            wait_reactivation=not args.no_wait,
        )

        # The Connect PATCH above clobbered labels; restore them now (a second
        # deactivate→Tooling PATCH→reactivate cycle). Only meaningful when the
        # version was reactivated (activate_after) — a relabel needs the same
        # deactivate window and would leave it off again otherwise. Non-fatal: the
        # overlay already applied, so a restore failure is reported, not raised —
        # but it IS surfaced at the CLI boundary (exit code + JSON) so an operator
        # never reads "Successfully applied" over a version whose labels are stale.
        # Inactive versions (drafts) are relabelled in place, even with
        # --no-activate; the version the lifecycle toggled needs the reactivation.
        restore_result = restore_version_labels(
            engine, restore_maps, es_id=es_id, es_def_id=es_def_id, cascade=cascade,
            skip_version_id=(None if activate_after and not engine.pending_wait
                             else esv.get("Id")),
            deferred_wait=bool(engine.pending_wait),
        )
        if restore_result.pop("skipped") and not preview:
            eprint(f"Note: {'--no-wait' if engine.pending_wait else '--no-activate'} set — "
                   "the toggled version's labels were left un-restored; the relabel "
                   "command printed above restores them.")

    except (ExpressionSetClientError, ResolveError, LifecycleError, OverlayError) as exc:
        eprint(f"\nFAILED: {exc}")
        return exit_code(exc, transport)

    restore_ok = restore_result.get("ok", True)
    final_active = None
    if not preview and not engine.pending_wait:
        # Report where the run left the version: a passed lifecycle is not proof it is on.
        try:
            rows = [v for v in list_versions(es_id, target_org=args.target_org,
                                             api_version=args.api_version)
                    if v.get("Id") == esv.get("Id")]
            final_active = bool(rows[0].get("IsActive")) if rows else None
        except (ExpressionSetClientError, ResolveError) as exc:
            eprint(f"Could not read the version's final IsActive: {exc}")
        eprint(f"Final ExpressionSetVersion {esv.get('ApiName')} IsActive={final_active}"
               + ("" if final_active is not False or not activate_after else
                  "  <-- NOT active although activation was requested; activate it with "
                  "activate_expression_set.py --activate --confirm."))
    if preview:
        eprint("\n[preview] No mutation performed. Re-run with --confirm to apply.")
    elif restore_ok:
        eprint(f"\nSuccessfully applied overlay {args.overlay} to {es_api_name}.")
    else:
        eprint(f"\nApplied overlay {args.overlay} to {es_api_name}, but step-label "
               f"RESTORE FAILED ({restore_result.get('error')}). Check version and "
               f"procedure-plan activation states, then run the relabel command "
               f"printed above for each version whose restore failed.")
    if args.json:
        print(json.dumps({"action": "apply_overlay", "expressionSet": es_api_name,
                          "expressionSetId": es_id, "dryRun": preview,
                          "finalIsActive": final_active,
                          "pendingWait": engine.pending_wait,
                          "labelRestore": restore_result}, indent=2))
    if final_active is False and activate_after:
        return 1
    return 0 if restore_ok else 1


def _verify(engine: LifecycleEngine, es_id: str, overlay: dict, version_api_name, expected,
            version_number=None):
    """Verify the full step graph in the target version, rejecting unexpected steps."""
    definition = engine.get_definition(es_id)
    versions = definition.get("versions") or []
    if not versions:
        raise LifecycleError("Verification failed: post-PATCH definition returned no versions.")
    version = find_version(versions, version_api_name, version_number=version_number,
                           error_cls=LifecycleError)
    expected_version = find_version(expected.get("versions", []), version_api_name,
                                    version_number=version_number,
                                    error_cls=LifecycleError)
    errors = overlay_step_content_errors(overlay, expected_version, version)
    if errors:
        raise LifecycleError("Verification failed: " + "; ".join(errors))
    engine.log("Verified overlay step content and removals against the merged payload.")


if __name__ == "__main__":
    raise SystemExit(main())
