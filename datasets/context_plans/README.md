# Context plans

Additive **context-plan JSON** consumed by the `manage_context_definition` /
`apply_context_*` CumulusCI tasks (class `rlm_context_service.ManageContextDefinition`)
and by `ExtendStandardContext`. Each plan declares the attributes, mappings, and
tags this repo layers onto a Revenue Cloud **Context Definition** — e.g. adding
`RLM_Approval__c` to the Sales Transaction context and mapping it to
`QuoteLineItem.RLM_Approval__c`.

## What this format is (and is not)

The **plan-JSON format is this repo's own** — it is **not** a Salesforce-native
artifact. The platform has no context *import* format; our CCI task reads a plan
and drives the standard Connect / SObject-REST APIs to apply it. Two other
formats exist and are distinct:

- **MDAPI `.contextDefinition`** — the platform's *tracked-metadata* format. The repo
  keeps only reference-only, pre-264 snapshots of it, in
  `docs/references/context-definitions/`; nothing deploys them. Deploys a definition as one atomic unit; can't express "add just these
  N artifacts" and can't set activation/default-mapping. Different layer.
- **Connect / SObject-REST payloads** — the platform *runtime* wire format. The
  CCI task builds these from a plan; you do not hand-author them.

Plan JSON is the granular, source-controlled, additive layer that sits above
both. It is **additive-only**: a plan adds/upserts artifacts onto a base — there
is no per-artifact delete directive (deactivation is whole-version, via
`deactivate_before`).

## Layout

```
<PlanName>/
  manifest.json            # lists one or more contexts (developerName + planFile)
  contexts/<plan>.json     # the additive plan for one definition
archive/                   # retired plans; skipped by the validator unless --include-archive
```

A `manifest.json` points at each plan file:

```json
{ "contexts": [
  { "developerName": "RLM_SalesTransactionContext",
    "planFile": "contexts/approvals.json" } ] }
```

Current plans: **Approvals**, **Billing**, **ConstraintEngineNodeStatus**,
**ContractPricing**, **DocGen** (`create: true` — a net-new custom definition),
**mfg**, **PartnerAccount**, **PrmPricing**, **Promotions**. Six extend
`RLM_SalesTransactionContext` (`Approvals`, `ConstraintEngineNodeStatus`,
`ContractPricing`, `mfg`, `PartnerAccount`, `PrmPricing`); `Billing`, `DocGen`
and `Promotions` target their own definitions (`Promotions` extends
`ExtendedCartEligiblePromotion`, applied only by the on-demand `prepare_promotions` flow). `mfg` is applied by
`prepare_manufacturing`, with the `mfg` and `mfg_core` flags on. `ContractPricing` is the only one applied in `prepare_core`
(`extend_context_definitions` step 3), because the base pricing procedure
references its tag and is first deployed right after.

## Schema, enums, limits, `__c` rule — see the skill

The **authoritative** plan-file schema (every recognized key, the `dataType` /
`fieldType` enums, the three mapping types, the scoped `__c`-suffix rule, and the
guardrail limits) lives in the context-service skill so there is a single source
of truth:

- **`skills/context-service/references/data-model-and-api.md`** → *Repo plan-file
  format*, *Guardrail limits* — the schema tables.
- **`skills/context-service/references/authoring-and-lifecycle.md`** → extend vs
  clone, activation/deactivation, versioning, upgrade/Sync, gotchas.
- **`skills/context-service/SKILL.md`** → Quick Rules, DO NOT, task +
  script routing.

## Working with plans

```bash
# Lint (offline — no org). Must be 0 errors before applying.
python skills/context-service/scripts/validate_context_plan.py \
  datasets/context_plans/Approvals/manifest.json

# Inspect / compare a live definition (read-only)
python skills/context-service/scripts/describe_context.py --target-org <sf_alias> --developer-name <name>
python skills/context-service/scripts/diff_context.py --target-org <sf_alias> \
  --plan-file datasets/context_plans/Approvals/manifest.json

# Apply (mutates the org) — via the CCI task, not a script
cci task run manage_context_definition -o plan_file datasets/context_plans/Approvals/manifest.json --org <cci_alias>
```

`diff_context.py` and `patch_context.py` (both read-only) can compare a plan
against an org and extract the drift back into a plan-JSON patch — see
`skills/context-service/references/toolkit-scripts.md`. **Editing a plan?** Re-run the validator, and if you
add/rename recognized keys, update the schema table in `data-model-and-api.md`
in the same change (per `skills/doc-consistency/SKILL.md`).
