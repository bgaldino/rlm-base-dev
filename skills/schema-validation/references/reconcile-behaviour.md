# How the ERD reconcile decides, and how its failures read

Read this before a `--patch` run, live or from a snapshot, when a describe errors or an object reads not found, or when
traversal in `query_erd.py` stops short. It holds what `--patch` corrects and what it leaves to a hand edit, who must run
a live reconcile and why, the retry and abort behaviour, and the casing and `refersTo` rules.

Other things the same refresh (262 → 264) had to fix by hand, worth checking rather than
assuming:

- **`--patch` now reconciles fields the ERD already has.** It used to be add-only at
  field granularity (a wrong `refersTo`, `relationshipName` or `type` survived every
  run, which left about 1,100 `type` contradictions). `erd_reconcile.py` now corrects
  `type`, the adjudicable `properties` flags (Create, Update, Nillable), `refersTo`,
  `relationshipName` and `relationshipType`, then re-syncs the `relationships` rows
  (a row survives only while its source field names its target; the resync covers the whole
  ERD) [Repo: scripts/erd/erd_reconcile.py]. A master-detail is never flattened without
  `cascadeDelete` evidence: a source that lacks it can only turn a nillable
  master-detail into Lookup [Repo: scripts/erd/erd_reconcile.py]. That a master-detail
  field is never nillable is the rule the code relies on [inferred]. `description` is not reconciled. The
  offline form is `--snapshot scripts/erd/schema_diff/264-schema.json --patch`;
  `tests/erd/test_erd_field_gate.py` fails when any covered field disagrees with the
  snapshot. The 9 ERD objects the snapshot lacks are listed in
  `264-uncovered-objects.txt`; their PDF-derived metadata cannot be adjudicated
  offline (a describe from an org where they exist settles it). The committed snapshot is one
  `extract_schema.py` capture of a fresh 264 default build. It records `cascadeDelete` but reports it
  false on every one of its 3,958 fields, so it cannot settle a master-detail offline
  [Repo: scripts/erd/schema_diff/264-schema.json]; no sidecar file is merged over it
  [Repo: scripts/erd/erd_reconcile.py]. Its polymorphic `refersTo` lists name the org's custom
  objects only if the capturing org had any, so capture from an org with none. The Knowledge article
  types `Knowledge__ka` and `Knowledge__kav` do appear in them: they come with Lightning Knowledge, not
  with a custom object, so they stay [inferred]. A polymorphic field's
  targets depend on the org's features, so once the ERD lists more than one target the reconcile
  keeps the sorted union and a narrower describe never drops one, even a describe naming a single
  target; a single-target reference takes the source's sorted list. Removing a retired target, or
  narrowing a wrongly polymorphic list, is a hand edit [Repo: scripts/erd/erd_reconcile.py].
- **Who runs a live reconcile, and how its failures read.** `relationshipType` comes from the describe's
  `cascadeDelete` (Master-Detail when true; Lookup for a nillable reference; a required reference with
  `cascadeDelete: false` keeps its ERD value, because a fresh 264 default build reported false on
  every field it captured, master-detail-like ones such as `QuoteLineItem.QuoteId` included
  [Measured: 2026-11-29, 264, scratch, one fresh default build]), and the Create, Update and Nillable
  flags from `createable`, `updateable` and `nillable` [Repo: scripts/erd/erd_reconcile.py]. Describe
  reports `createable` and `updateable` for the running user, field-level security included
  [inferred], and a user without read access to an object got `NOT_FOUND` for it
  [Measured: 2026-11-19, 264, scratch, one org; decision-tables/references/refresh-permissions.md]. So
  run a reconcile as a System Administrator on a full build of the release; a restricted user's run records
  that user's access as schema. Only the platform's own answer counts as not found: an error named `NOT_FOUND`
  or `INVALID_TYPE`, or the message "The requested resource does not exist". Every other failure (timeout,
  dropped connection, output that is not JSON) is retried, three attempts with backoff by default
  (`--attempts`, `--timeout`), and an object still failing is listed as errored, apart from the not-found
  ones, on the console and in the report. An errored object makes the run exit 1 and `--patch` writes nothing;
  the orphan cleanup and the schema extractor refuse the same way [Repo: scripts/erd/sf_describe.py]. Before
  any scan each of the three describes `Account` once and aborts (exit 1, nothing written) when it reads not
  found, because an sf apiVersion above the org's or a user who cannot read objects makes REST answer
  not-found for every object; a login error named in `FATAL_NAMES` (`INVALID_SESSION_ID`, `NamedOrgNotFound`,
  `NoOrgFound`, `NoAuthInfoFound`) is not retried, and after the first one no further `sf` call is made
  against that org (beyond describes already in flight), so a session that expires mid-scan costs no call per
  object, while any other failure of the `Account` canary aborts after the retries (which name sf reports for
  an expired login is [Open: check by running the validator against an org whose login has expired]), and the
  cleanup also refuses when an org reads every object as not found, printing per-org not-found counts
  [Repo: scripts/erd/sf_describe.py `check_org`]. `--concurrency` defaults to 4 in all three because each
  describe is its own `sf` process [inferred]. An ERD object gated by an org setting carries `gatedBy` (and a
  `note` with its evidence) and is reported as absent as expected, not as missing; the nine objects a default
  264 build does not describe (tags, Field Service, asset sharing, price tracking, the pricing pilot and data
  translation) all carry one [Repo: docs/erds/erd-data.json]. `--verbose` and the report list each
  drifted field with its ERD and org values.
- **The Mermaid files are generated**, not maintained: `build_mermaid.py` writes them
  from `erd-data.json` (run by `build_erds.py`), and the gate fails on a stale file or an invalid comment line. A field key whose casing
  differs from the platform name is a gate failure and `--patch` renames it.
- **Casing is now checked.** Object describe is case-insensitive, so a wrong-cased
  ERD key used to read as present. `validate_erd_against_org.py` now reports a key whose
  describe name differs and exits non-zero; the three keys the 264 refresh carried
  wrong (`PriceBook2`, `PriceBookEntry`, `PricingAPIExecution`) were renamed with their
  edges, diagrams and snapshots. Newer Revenue Cloud objects really are `PriceBookRateCard`
  and `PriceBookEntryDerivedPrice` (capital B); the legacy `Pricebook2`/`PricebookEntry` are
  lowercase, so never normalise by pattern.
- **`refersTo` must match an ERD node key exactly.** `query_erd.build_relationship_index`
  tests `ref in erd["objects"]`, which is case-sensitive, so a target that is right in
  API terms but spelled differently from the node key (a `PricebookEntry` target against a node keyed
  `PriceBookEntry`, as the ERD once had) makes traversal stop silently rather than error. The same applies to
  a target carrying a parenthetical like `Invoice (the master object)`.
