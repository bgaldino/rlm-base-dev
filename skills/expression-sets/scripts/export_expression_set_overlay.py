#!/usr/bin/env python3
r"""Slice step(s) from a live Expression Set into a validated addSteps overlay (read-only).

Bridges ``trace`` and ``apply_expression_set_overlay``: given one or more step names in a live
procedure, it emits an ``addSteps`` overlay carrying those steps verbatim, with
their three dependency scopes pre-classified (via the same ``_graph`` classifier
``trace --step`` uses) so you know exactly what else must travel with the step:

* **version** dependencies → emitted into the overlay's ``addVariables`` (unless
  ``--no-variables``), so the step's Constants/Locals ship with it.
* **custom** (``__c`` / ``__r``) dependencies → emitted into
  ``externalDependencies`` (the overlay CANNOT create these; the target org must
  already define them). This is advisory metadata the validator cross-checks.
* **standard** dependencies → nothing emitted (context-supplied).

The emitted overlay is HTML-unescaped (so Formula/criteria values are engine-
ready) and run through the package's own ``validate_overlay`` before it is
written — a non-clean validation fails the export (``--allow-warnings`` to
proceed past warnings). The result is ready for
``apply_expression_set_overlay.py --overlay <file>`` against a clone.

Auth is delegated to the ``sf`` CLI (see ``_client.py``) — no tokens handled
here. ``--target-org`` is the *SF CLI* alias, never the CCI alias. Read-only
(reads the source org; writes only a local file).

Org access: reads.

Exit codes: 0 the overlay is written, also when ``--with-labels`` found the set's definition but could not read its
labels (a line on stderr says so); 1 another call failed, the org has no such set, version or step, the overlay did
not pass its validation (a warning counts without ``--allow-warnings``), or the ``--out`` file cannot be written; 2
wrong options, no ``sf`` CLI, or no connection or sign-in to the org.

Usage
-----
    # slice one step into an overlay, placed after another step
    python3 "<skill_dir>/scripts/export_expression_set_overlay.py" \
        --target-org rlm-base__beta \
        --developer-name RLM_DefaultPricingProcedure \
        --step "Apply Discount" --after "Get List Price" \
        --out /tmp/apply_discount.overlay.json

    # slice several steps, keep source sequence, print to stdout
    python3 "<skill_dir>/scripts/export_expression_set_overlay.py" \
        --target-org rlm-base__beta \
        --developer-name RLM_DefaultPricingProcedure \
        --step "Step A" --step "Step B"
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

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
    from expression_sets._graph import ExpressionSetGraph  # noqa: E402
    from expression_sets._guards import select_version  # noqa: E402
    from expression_sets._options import OneOrg  # noqa: E402
    from expression_sets._payload import unescape_value  # noqa: E402
    from expression_sets._resolve import (  # noqa: E402
        ResolveError,
        resolve_definition_id_by_es_id,
        resolve_expression_set_id,
        resolve_target_row,
    )
    from expression_sets._schema import validate_overlay  # noqa: E402
    from expression_sets._tooling import capture_labels  # noqa: E402
    from export_expression_set import fetch_definition  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


def build_overlay(
    definition: dict,
    step_names: List[str],
    *,
    version_api_name: Optional[str] = None,
    after: Optional[str] = None,
    include_variables: bool = True,
) -> dict:
    """Slice the named steps into an addSteps overlay with scoped dependencies.

    Raises ``ExpressionSetClientError`` if a named step is absent. The overlay's
    ``addSteps`` carry the steps verbatim (HTML-unescaped); the first step gets a
    ``placement.afterStep`` if ``--after`` was given; version-scoped dependencies
    become ``addVariables``; custom-scoped become ``externalDependencies``.
    """
    versions = definition.get("versions") or []
    # The named version; a one-version definition gives its only version. With
    # several and none named, refuse rather than slice from the first.
    version = select_version(versions, version_api_name)
    if not version:
        raise ExpressionSetClientError(
            "Definition has no matching version." if version_api_name or not versions
            else f"Definition has {len(versions)} versions; name the source version.")
    version_api_name = version.get("apiName")

    steps_by_name: Dict[str, dict] = {
        s.get("name"): s for s in (version.get("steps") or []) if isinstance(s, dict)
    }
    variables_by_name: Dict[str, dict] = {
        v.get("name"): v for v in (version.get("variables") or []) if isinstance(v, dict)
    }
    missing = [n for n in step_names if n not in steps_by_name]
    if missing:
        raise ExpressionSetClientError(
            f"Step(s) not found in the definition: {', '.join(missing)}."
        )

    graph = ExpressionSetGraph(definition, version_api_name)

    add_steps: List[dict] = []
    version_deps: set = set()
    custom_deps: set = set()
    for i, name in enumerate(step_names):
        step = unescape_value(steps_by_name[name])
        step = {k: v for k, v in step.items() if k != "_depth"}
        if i == 0 and after:
            step["placement"] = {"afterStep": after}
        add_steps.append(step)
        closure = graph.step_closure(name)
        for c in closure["consumes"]:
            if c["scope"] == "version":
                version_deps.add(c["name"])
            elif c["scope"] == "custom":
                custom_deps.add(c["name"])

    overlay: dict = {"addSteps": add_steps}
    if include_variables and version_deps:
        overlay["addVariables"] = [
            unescape_value(variables_by_name[n])
            for n in sorted(version_deps)
            if n in variables_by_name
        ]
    if custom_deps:
        # The validator's externalDependencies block is an OBJECT with
        # customFields / contextNodes / contextFields / note. Custom-scoped refs
        # (``__c`` / ``__r``) are custom fields the target org must already
        # define — route them to customFields. The note documents intent.
        overlay["externalDependencies"] = {
            "customFields": sorted(custom_deps),
            "note": (
                "Custom fields consumed by the sliced step(s). The overlay CANNOT "
                "create these — the target org must already define them, mapped "
                "into the bound ContextDefinition."
            ),
        }
    return overlay


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--target-org", action=OneOrg, required=True,
        help="SF CLI alias/username (e.g. rlm-base__beta) — NOT the CCI alias.",
    )
    ident = parser.add_mutually_exclusive_group(required=True)
    ident.add_argument("--developer-name", help="ExpressionSetDefinition DeveloperName.")
    ident.add_argument("--expression-set-id", help="Runtime ExpressionSet Id (prefix 9QL).")
    parser.add_argument("--step", action="append", dest="steps", required=True,
                        metavar="NAME", help="Step name to slice (repeatable).")
    parser.add_argument("--after", help="Place the first sliced step after this step "
                                        "(placement.afterStep) in the target.")
    parser.add_argument("--version", dest="version_api_name",
                        help="Source version apiName (default: the executing version).")
    parser.add_argument("--no-variables", action="store_true",
                        help="Do NOT emit version-scoped deps into addVariables.")
    parser.add_argument("--with-labels", action="store_true",
                        help="Join each sliced step's readable label (from the Tooling "
                             "Metadata — Connect can't serialize it) into a top-level "
                             "'labels' block, so the overlay is self-describing and "
                             "apply_expression_set_overlay can restore the label after "
                             "the Connect PATCH clobbers it.")
    parser.add_argument("--allow-warnings", action="store_true",
                        help="Write the overlay even if validation emits warnings "
                             "(errors always fail).")
    parser.add_argument("--out", help="Output file path (default: stdout).")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    args = parser.parse_args(argv)

    try:
        es_id = args.expression_set_id
        if not es_id:
            es_id = resolve_expression_set_id(
                args.developer_name,
                target_org=args.target_org, api_version=args.api_version,
            )
        definition = fetch_definition(es_id, args.target_org, args.api_version)
        # The named version, else the one that executes; never the GET's first
        # (which can be a draft on a multi-version set). The GET's block is found by
        # VersionNumber, as its apiName can be a stale clone name.
        row = resolve_target_row(es_id, args.version_api_name,
                                 target_org=args.target_org,
                                 api_version=args.api_version, logger=eprint)
        block = select_version(definition.get("versions") or [], row.get("ApiName"),
                               row.get("VersionNumber"))
        if block is None:
            raise ExpressionSetClientError(
                f"Version '{row.get('ApiName')}' (v{row.get('VersionNumber')}) not found "
                "in the definition.")
        # Slice exactly the block found by number (a stale name could repeat
        # another version's), the same block the labels come from.
        overlay = build_overlay(
            dict(definition, versions=[block]), args.steps,
            after=args.after,
            include_variables=not args.no_variables,
        )
        if args.with_labels:
            # Labels live only in the Tooling Metadata (Connect can't serialize
            # them). Use the source version (explicit or the executing one) and capture its
            # readable labels via the STABLE ExpressionSetDefinitionId (9QA) +
            # versionNumber — the ESDV DeveloperName is rewritten by a Connect PATCH,
            # so an ApiName lookup can miss a Connect-mutated set. Then keep only the
            # sliced steps' labels.
            version = block
            version_api_name = version.get("apiName")
            version_number = version.get("versionNumber")
            transport = Transport(
                target_org=args.target_org, api_version=args.api_version,
                dry_run=True, logger=eprint,
            )
            es_def_id = None
            try:
                es_def_id = resolve_definition_id_by_es_id(
                    es_id, target_org=args.target_org, api_version=args.api_version
                )
            except ResolveError as exc:
                eprint(f"Warning: falling back to unstable ApiName label lookup ({exc}).")
            all_labels = capture_labels(
                transport, version_api_name, eprint,
                es_def_id=es_def_id, version_number=version_number,
            )
            sliced = set(args.steps)
            labels = {n: l for n, l in all_labels.items() if n in sliced}
            if labels:
                overlay["labels"] = labels
    except (ExpressionSetClientError, ResolveError) as exc:
        eprint(f"Error: {exc}")
        return exit_code(exc)

    validation = validate_overlay(overlay)
    if not validation.passed:
        eprint("Overlay validation FAILED — not written:\n")
        eprint(validation.format_report())
        return 1
    if validation.warnings:
        eprint(validation.format_report())
        if not args.allow_warnings:
            eprint("\nWarnings present; re-run with --allow-warnings to write anyway.")
            return 1

    # Report the scope breakdown to stderr so --out stdout stays clean JSON.
    ext_fields = (overlay.get("externalDependencies") or {}).get("customFields", [])
    eprint(f"Sliced {len(overlay['addSteps'])} step(s); "
           f"addVariables={len(overlay.get('addVariables', []))}, "
           f"externalDependencies.customFields={len(ext_fields)}, "
           f"labels={len(overlay.get('labels', {}))}.")
    if ext_fields:
        eprint("  externalDependencies.customFields (target org MUST define these — "
               "overlay cannot create them):")
        for d in ext_fields:
            eprint(f"    - {d}")

    payload = json.dumps(overlay, indent=2)
    if args.out:
        Path(args.out).write_text(payload + "\n", encoding="utf-8")
        eprint(f"Wrote {args.out}.")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
