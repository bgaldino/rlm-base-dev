# Scratch Org Definition Files

Standard scratch-org definitions live here (`orgs/*.json`) and in `orgs/internal/`
for instance-specific shapes. Trialforce template pointers are separate — see
[`orgs/tfid/README.md`](tfid/README.md).

**Building your own scratch org?** Use `ent`, or `dev` for a Developer Edition org. The
[build harness](../docs/guides/build-harness.md#before-the-first-build) creates and builds one
(scenario `ent-default` or `dev-default`; the org lasts one day unless you raise `days`); `cci org scratch ent <alias>` only registers one, which
CumulusCI creates, unbuilt, on first use. The files in `orgs/internal/` pin a Salesforce instance, which
needs a Dev Hub that can create orgs there (assume yours cannot), and
the `orgs/tfid/*` files point at Trialforce templates you cannot create orgs from without
access to them. The instance-pinned and template rows in the tables below are for maintainers.

Most files are wired to a CCI org alias under `orgs:` in `cumulusci.yml`
(`cci org scratch <alias> <name>`). Two are not: `feature.json` and `release.json`, CumulusCI's
built-in org names:

| File | Wired to a CCI alias? |
|------|----------------------|
| `beta.json`, `dev.json`, `ent.json`, `ent-mfg.json` | Yes (`beta`, `dev`, `ent`, `ent-mfg`) |
| `orgs/internal/*.json` | Yes (`dev-r0`, `dev-r1`, `dev-sb0`, `ent-r0`, `ent-r1`, `ent-sb0`, `ent-sb0-jp`, `ent-sdb*`, `ent-datacloud`) |
| `feature.json`, `release.json` | Not under `orgs:` — these are CumulusCI's built-in org names, resolved by convention |

## Which shape to use

Most shapes share `ent.json`'s Revenue Cloud settings and differ only in edition, a feature or two,
or a pinned `instance`. Every `orgs/internal/*.json` file except `ent-datacloud`, `ent-sdb39` and `ent-sb0-jp` is
its base file (`ent.json` or `dev.json`) plus `instance`. `ent-datacloud` carries
different *settings*, not just features, so don't treat it as "ent plus a feature". Compare any
two with `diff <(jq -S 'del(.instance)' a.json) <(jq -S 'del(.instance)' b.json)`.

| Shape | Edition | Differs from `ent.json` (ignoring `instance`) | Use it when |
|---|---|---|---|
| `ent` (`ent.json`) | Enterprise | — | The default shape for a full build. |
| `beta`, `feature`, `release` | Enterprise | Nothing: identical | Building under one of those org names. |
| `dev` (`dev.json`) | Developer | Edition; no `SalesCloudEinstein` | You need a Developer Edition org. Builds detect it through `org_config.org_type` (AGENTS.md → PR Review Focus Areas → Edition flags). |
| `ent-r0`, `ent-r1`, `ent-sb0`, `ent-sdb6`, `ent-sdb9`, `ent-sdb27` | Enterprise | Nothing; each pins an `instance` | You need a particular instance, for example one already on the release you're testing. This repo's live verifications are usually built on `ent-sb0`. |
| `ent-sb0-jp` | Enterprise | Pins `ent-sb0`'s `instance`; `country` `JP`, so the org's corporate currency is JPY | Verifying the `qb/ja` data plans, which price in JPY. |
| `ent-sdb39` | Enterprise | Pins an `instance`; adds `LargeTransactionPilot` | You are a maintainer comparing large deals with the `LargeTransactionPilot` feature on this instance. Your Dev Hub must be able to create orgs on the instance; assume yours cannot. A `large_stx` build doesn't need the feature. A pilot scratch feature can be limited to some Dev Hubs, so yours may not be able to create an org with it. This shape and its instance were not tested; the feature was, by adding it to a copy of the `ent` shape (with `"release": "previous"` to get 264). There it didn't change which steps work for a large deal of 10 lines at quantity 1: with and without it, the shipped default pricing procedure was refused and a ListPrice-only procedure could price the deal in these runs (two of five runs with the feature stopped on a queueing error). On both, the platform refused to create billing schedules for the large order [Measured: 2026-12-24, 264, scratch builds of the `ent` shape with and without the feature]. Billing does not start by itself either, because the `large_stx` flow skips Submit Order for a large deal ([build guide](../docs/guides/prepare-rlm-org-build-guide.md), Large Sales Transaction). |
| `ent-datacloud` | Enterprise | No `instance`; adds `CustomerDataPlatform`, `CustomerDataPlatformLite` and `customerDataPlatformSettings`; **lacks** `agentPlatformSettings`, `industriesSettings` and `omniStudioSettings` | Data Cloud (Data 360) work. |
| `dev-r0`, `dev-r1`, `dev-sb0` | Developer | As `dev`; each pins an `instance` | The `dev` shape on a particular instance. |
| `ent-mfg` (`ent-mfg.json`) | Enterprise | Adds `IndustriesManufacturing`, `IndustriesManufacturingCmty`, `IndustriesMfgRebates` and `IndustriesMfgTargets`; same settings | Manufacturing (mfg) work only. See [The manufacturing shape](#the-manufacturing-shape). |

## The manufacturing shape

`ent-mfg` is `ent.json` plus four Manufacturing features. A feature can only be chosen when the org is
created, so sales agreements, rebates and account targets need this shape.

## Building on the release before the Dev Hub's

A shape that pins no `instance` gives an org on its Dev Hub's release. While the Dev Hub is one release ahead
of this repo's active release (`salesforce_release_active` in `.claude/skill-manifest.yml`), add
`"release": "previous"` to the shape in a scratch copy, and don't commit it: the Salesforce CLI's definition
schema allows the option only during a release transition period. For a build harness run, make that edit in
the build's own clone, because the harness reads the shape from the working tree. Check what you got with
`sf org display --target-org <sf_alias>` (`Api Version`).

## The Unified Promotions settings

Every shape that lists the `GlobalPromotionsMgmtBasic` feature also turns on three
`industriesUnifiedPromotionsSettings` fields: `enableUnifiedPromotions`, `enableGlobalPromotionsEvaluation`
and `enableGlobalPromotionsProductCatalogManagement`. The fields can be set only on an org that has that
feature [Platform behaviour, traced].

**Leave the fourth, `enableGlobalPromotionsForRevenueCloud`, out of every shape.** With it on, a person cannot open
the product configurator on a default build: Configure stops with "We couldn't show promotions because there's no
active Promotions Rule Library." On a built org Configure opened once this one setting was off, and was blocked again
once it was back on: on a bundle from the quote line, and on a simple product from the catalog. The evaluation and
Product Catalog Management settings made no difference when each was turned off alone [Measured: 2026-12-26 and
2026-12-27, 264, one default Enterprise scratch build]. On an org created without the setting, Configure opened on a
bundle from both places [Measured: 2026-12-27, 264, one default Enterprise and one default Developer scratch build].
No build step opens the configurator, and `verify_quote_to_cash` goes through the API, so a passing build doesn't show
the block.

The settings bring standard permission sets with them. With all four on, a new org had `PromotionDesignerBasic`,
`DataCloudSegmentAccessForPromotionDesigner` and `RevPromotionsManagement`; with none on, only `PromotionViewer`
[Measured: 2026-12-20, 264, bare scratch orgs from `ent.json` and `dev.json` with `release: previous` added, since
neither file pins a release]. Turning the fourth off on a built org took `RevPromotionsManagement` away and left the
others [Measured: 2026-12-26, 264, one default Enterprise scratch build]. An org created with the other three on
had `PromotionViewer`, `PromotionDesignerBasic` and `DataCloudSegmentAccessForPromotionDesigner`, and no
`RevPromotionsManagement` [Measured: 2026-12-27, 264, fresh default build from `ent.json` with
`release: previous` added]. The settings make the
sets available; they assign nothing and create no promotion, context or rule library. That setup stays in the
on-demand `prepare_promotions` flow, whose step 2 deploys all four settings, or, with the `tso` flag on, step 3 the other three. That flow also gives the org the
default promotions library that the configurator then needs, and changes the org's default pricing procedure; with the `tso`
flag on it creates no default library and does not change the procedure. Read the
warning in `skills/promotions/SKILL.md` before you run it.
`orgs/tfid/*.json` files are template pointers with no `settings`, so this does not apply there.

## The `MaxBundleDepth:5` feature value

Every `features` array in this directory (and `config/project-scratch-def.json`)
carries `MaxBundleDepth:5`. It raises the PCM `MaxBundleDepth` org value from its
scratch-org default of 3 to 5 (the highest value this repo uses; the platform ceiling was not traced) so the
**QuantumBit - OmniRack DC42 Series** bundle's 6-product, 5-link nesting (in
the `qb-pcm` SFDMU plan) loads in full. Without it, 56 of this plan's 234
`ProductRelatedComponent` rows (per the plan's tracked record count — see
`datasets/sfdmu/qb/en-US/qb-pcm/README.md`) fail with
`bundle or set levels would exceed 3`; SFDMU logs the failure and the build
carries on, so the gap is easy to miss. Live-verified against a fresh scratch org
in [PR #516](https://github.com/bgaldino/rlm-base-dev/pull/516) (234/234 rows
loaded, no depth error). `orgs/tfid/*.json` files are template pointers with no
`features` array, so the value does not apply there; see
`skills/troubleshooting/references/data-and-deploy-errors.md` → **SFDMU Data Loading Errors** for the
failure mode and `datasets/sfdmu/qb/en-US/qb-pcm/README.md` for the dataset side.

If you add a new scratch org definition under `orgs/`, carry this value forward —
no Setup UI or Metadata API surface was found to raise it after the org is built,
so a persistent org (sandbox, DE) that still needs it probably needs a Salesforce
Support case rather than a repo change.
