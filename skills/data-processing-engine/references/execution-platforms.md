# How a DPE definition runs: platforms, modes and limits

Read this when you choose `definitionRunMode` and `executionPlatformType`, or explain a limit. Parent:
[SKILL.md](../SKILL.md). Limits can be raised for an org, so read the Help article named here before you rely on one.

## Choose

| | On demand | Batch, CRM Analytics | Batch, Data 360 |
|---|---|---|---|
| `definitionRunMode`, `executionPlatformType` | `OnDemand`, `CORE` | `Batch`, `CRMA` | `Batch`, `CDP` |
| Good for | A small calculation now, or a document's totals | Complex work on org data, forecasts | Large volumes, Data 360 objects |
| Reads | Objects, CSV files, contexts | Objects, analytics datasets | Objects, CSV files, data lake and data model objects, calculated insights |
| Writes | Objects, JSON | Objects, analytics datasets | Objects, data lake and data model objects |
| Not available | Forecast; standard deviation and variance | Context data sources | Forecast; a Developer Edition org with a namespace |

[Help: ind.dpe_runtimes, ind.dpe_on_demand_nodes]

A context data source needs `OnDemand` and `CORE`: with `Batch` and `CRMA` the deploy is refused
[Measured: 2026-12-27, 264, Enterprise scratch org].

## Licenses and permissions

- Help lists Professional, Enterprise, Unlimited and Developer editions. Batch processing comes with any of some twenty
  products, Revenue Management among them; on-demand processing with Financial Services, Revenue Management and CSV Data
  Management. The definition's runtime can also require Data Pipelines or Data 360 [Help: ind.dpe_editions].
- An on-demand run needs the permission **Run Data Processing Engine Definitions On Demand** (permission set
  `RunDpeDefinitionsOnDemand`, license `DPEOnDemandPsl`). Without it the run is refused with "You don't have access to
  run the data processing engine definition in realtime". Help exempts the Revenue Transaction Management process type
  in a Revenue Management org [Help: ind.dpe_on_demand_run], but there a user without the permission was refused for
  that type too [Measured: 2026-12-27, 264, Enterprise scratch org]. Assign the permission.
- Generating a document that uses a transformation does not need that permission: the same user, before the assignment,
  could do that [Measured: 2026-12-27, 264, Enterprise scratch org]. The user was an admin who held the
  `DataProcessingEnginePsl` license; a user without it was not tried.

## Limits

**CRM Analytics and Data 360** [Help: ind.dpe_limits]: 50 active definitions in an org; 500 nodes, 50 data source nodes and 500
fields in a node; 50 conditions in a filter; 10 group-by fields; 1,600 characters of `CASE` conditions.

**On demand** [Help: ind.dpe_on_demand_limits]:

| | Synchronous | Asynchronous |
|---|---|---|
| Processing time | 10 s | 60 s |
| Runs at the same time | 5 | 1 |
| CSV file | 6 MB | 12 MB |

Both: 25 nodes, 50,000 input records after filtering, 10,000 records written, 14 MB of context JSON, 5 CSV sources.

**CRM Analytics** [Help: ind.dpe_limits]: 20 writeback nodes; 10 million rows and 30 hours a month; one recipe at a
time; 1 GB written to Salesforce in 24 hours. A job is not started when the org is over a limit.

**Data 360** [Help: ind.dpe_limits]: 5 writeback nodes, 5 CSV source nodes, 75 MB for a CSV file.

## Watching a run

- `BatchJob` holds the status, and `BatchJobPart` the parts. `run_dpe.py` waits and prints the failed parts.
- Setup > Monitor Workflow Services lists batch runs and asynchronous on-demand runs, not synchronous ones
  [Help: ind.dpe_on_demand_run]. The failed records file is there too.
- An on-demand writeback is all or none: one bad record means that nothing is written [Help: ind.dpe_on_demand_nodes].
- The dev guide says that two simultaneous runs with the same inputs are not allowed
  [Dev guide: dpe-actions-run-data-processing-engine]; two on-demand ones both completed
  [Measured: 2026-12-27, 264, Enterprise scratch org]. Do not count on the platform to stop a double run.
- **Generate Data Preview** in the builder does not cover context sources, subtypes or composite writebacks, and its
  result is not the real output [Help: ind.dpe_data_preview, ind.dpe_on_demand_data_preview].
