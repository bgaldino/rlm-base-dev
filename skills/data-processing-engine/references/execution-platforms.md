# DPE execution platforms: Core, CRM Analytics, Data Cloud

Read when choosing `executionPlatformType` for a new definition, migrating one, or explaining a limit. Parent: [data-processing-engine](../SKILL.md)

> Provenance: internal Slack threads and engineering docs, relayed by the repo owner 2026-12-17. [Open: not re-verified on an org except where marked **Measured**.] Check before sharing with customers. Questions: #dpe-queries.

| | Core | CRM Analytics | Data Cloud (Data 360) |
|---|---|---|---|
| `executionPlatformType` | `CORE` | `CRMA` | `CDP` |
| Where it runs | Inside the org, near-real-time | Outside the org, as a CRM Analytics recipe | Outside the org, as a Data 360 batch transform |
| How it starts | On demand, sync or async | Batch or scheduled | Batch or scheduled |
| Data sync | None; reads org data directly | DPE starts a Bulk API sync and waits for it | Continuous streaming every 2-10 minutes; DPE can't start or check it |
| Typical scale | Small, transaction-sized | About 1-2M records per incremental sync | Highest volume |
| Status | Active | End of sale; no new features since 256 | Strategic; new features land here from 260 |

**Picking one.** Core for small, near-real-time runs fired by a flow or API call (CSV quote-line import, Context Service
transforms). Data Cloud for high-volume batch and anything new. CRM Analytics only for existing definitions; plan to
move them (download the definition file, change the platform fields, re-upload).

## Core

- Two run modes: `Batch` and `OnDemand`. On Core, an on-demand run is fired by a platform event, not queued as a
  background Apex job. **Measured:** a Context datasource needs `CORE` + `OnDemand`
  ([context-service-transforms.md](context-service-transforms.md)).
- The running user needs the **DPE On Demand** permission set license (`DPEOnDemandAccess`) on top of the org's
  Data Processing Engine license, and the run follows that user's sharing rules.
- Normal heap and CPU limits apply; design around them (a CSV-import template had to).
- One team hit a cap of about 100 written records per run (`MAX_WRITES_D_P_E_ON_DEMAND`), and found that one bad
  record failed the whole job instead of being logged as a partial error as Data Cloud does.
- Missing: Forecast node; COALESCE, ARRAYJOIN and SUM formulas; standard-deviation and variance aggregates.
  Filters are plain database queries, so multi-select picklists match whole values only.

## CRM Analytics

- DPE starts the data sync itself and waits, so every record created before the job started is included. Syncs are
  capped at 3 objects at a time.
- Only here: CRM Analytics datasets as source or destination, the Forecast node, MAX/MIN/MOD formulas, multi-value
  fields, shared entities. Runs use Sonic license credits at no extra cost.

## Data Cloud

- Needs `executionPlatformType: CDP`, a `dataSpaceApiName` (one data space only), `executionPlatformObjectType` (for
  example `DataLakeObject`), and a Data Cloud Admin user.
- Only here: data lake objects, data model objects, CSV files and Calculated Insights as sources; data lake and data
  model objects as destinations; MD5, COLLECT_SET, COALESCE, ARRAY_JOIN and UUID formulas.
- Gotchas: streaming sync means scheduling a delay so new records arrive before the job starts; one job can't read
  and write the same object (split it in two); billed in consumption credits and needs a separate Data Cloud license.
- Performance (Q4 testing): one Fundraising job ran 2.4x slower than on CRM Analytics at 3.08M records but finished
  in under 13 minutes; another ran slightly faster.
