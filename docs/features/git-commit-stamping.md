# Git Commit Stamping

## Overview

The `stamp_git_commit` CCI task records where an org came from: the git commit, branch, dirty-tree state, CCI flow, org shape, org release, dev hub, toolchain versions and the feature flags. It stores them in the org as **Custom Metadata Type records** (`RLM_Build_Info__mdt`), so any later reader can tell which version of the repository and configuration built or last changed the org. The record format is **schema version 2**. One module, `scripts/build_stamp/`, collects, writes, reads back and parses a stamp; the CCI task, the build harness and the skills all call it.

## Why This Was Added

When debugging issues or auditing org configurations, there was no way to trace an org back to the specific git commit that produced it. Teams had to rely on memory, Slack messages, or manual notes. This metadata embeds the build provenance in the org, queryable by `read`, by SOQL and in Setup.

## How It Works

### Records

A full stamp deploys both records together. A history-only stamp deploys the first row alone.

| Record (`DeveloperName`) | What it is |
|---|---|
| `B<yyyymmddHHMMSS>_<sha8>` | A **history** record: the stamp time (UTC) and the first 8 characters of the commit, 24 characters. The writer refuses an existing name or a failed lookup. Use one writer per org because the lookup and deploy are separate. `--record-name` must be a valid API name of at most 40 characters and cannot be `Latest` in any case. The flow is in `RLM_CCIFlow__c`, not in the name. |
| `Latest` | Overwritten by each stamp that writes it, so the current build stays a lookup by name. |

`Latest` is written by `prepare_rlm_org` and by any stamp that is not history-only (`cci task run stamp_git_commit` and `write` without `--history-only` also overwrite it, with their own flow value such as `manual`). The flows `prepare_snapshot_org` (a snapshot repair) and `prepare_ux` write a **history record only**, with their own `RLM_CCIFlow__c` value. That is how to answer "was `prepare_ux` re-run after the main build?": read the history, newest first. A snapshot keeps the source history. A pre-v2 copy needs [the support bundle upgrade](../../skills/build-harness/references/run-artifacts-and-flakes.md#checking-a-stamp) before it can add history or deploy the new UX layout.

### Fields

**Object:** `RLM_Build_Info__mdt` (source in `unpackaged/post_build_support/`, deployed on every build by `deploy_post_build_support`, the first step of `prepare_utils`). Every field is `RLM_<PascalCase>__c`, and a test enforces the pattern. Every Text field is Text(255). The type keeps its name, because a rename would also break the layout, the profiles and the UX assembly.

| Field | Type | Holds |
|---|---|---|
| `RLM_SchemaVersion__c` | Number(3,0) | `2`. A record without it is a v1 record. |
| `RLM_Commit__c` | Text(255) | Full 40-character SHA; the short form is derived |
| `RLM_Branch__c` | Text(255) | Branch name; a detached HEAD shows the tag, or `detached@<short sha>` |
| `RLM_DirtyTree__c` | Checkbox | `true` when the working tree had uncommitted changes when the stamp was written |
| `RLM_CCIFlow__c` | Text(255) | The CCI flow or task that wrote the stamp (`manual` when run by hand) |
| `RLM_OrgShape__c` | Text(255) | Org definition name only (for example `beta`) |
| `RLM_OrgRelease__c` | Text(255) | Salesforce release of the org: the numeric release name when the org reports one (for example `266.1`), else the season name (for example `Summer '26`); `unknown` when it cannot be read |
| `RLM_OriginalOrgId__c` | Text(255) | Id of the org the stamp was written in. A snapshot or copy keeps it |
| `RLM_DevHubOrgId__c` | Text(255) | Id of the dev hub org, for scratch orgs only. Never the dev hub username |
| `RLM_StartedAt__c` | DateTime | When the build started (harness runs; empty otherwise) |
| `RLM_StampedAt__c` | DateTime | When the stamp was written |
| `RLM_Payload__c` | LongTextArea | The JSON payload below |

### Payload

`RLM_Payload__c` holds the same facts plus the detail that does not fit a scalar field, as one JSON object that `jq` reads directly. The shape is `scripts/build_stamp/payload.schema.json` (JSON Schema draft 2020-12, `schema_version` is `2`). Example:

```json
{
  "schema_version": 2,
  "git": {
    "commit": "abc1234def5678abc1234def5678abc1234def56",
    "short": "abc1234",
    "branch": "feature/x",
    "dirty": true,
    "dirty_count": 2,
    "dirty_paths": [
      "force-app/a.cls",
      "docs/b.md"
    ],
    "diff_sha256": "0000000000000000000000000000000000000000000000000000000000000001",
    "start_commit": "abc1234def5678abc1234def5678abc1234def56",
    "commit_drift": false,
    "dirty_at_start": false
  },
  "flags": {
    "billing": true,
    "qb": false
  },
  "org": {
    "original_org_id": "00DXX0000000001AAA",
    "dev_hub_org_id": "00DXX0000000002AAA",
    "release": "Summer '26",
    "shape": "beta",
    "org_type": "Developer Edition",
    "instance": "CS1",
    "created": "2026-11-19T00:01:00Z",
    "expires": "2026-11-26"
  },
  "toolchain": {
    "python": "3.13.1",
    "cci": "4.0.0",
    "sf": "2.140.6",
    "sfdmu": "5.6.4",
    "api_version": "68.0"
  },
  "run": {
    "flow": "prepare_rlm_org",
    "started_at": "2026-11-19T00:00:00Z",
    "stamped_at": "2026-11-19T02:30:15Z",
    "run_id": "20261119T000000Z-abc",
    "scenario": "ent-default"
  },
  "truncated": []
}
```

| Section | Holds |
|---|---|
| `git` | `commit`, `short`, `branch`, `dirty`; when dirty, `dirty_count`, the first 50 repo-relative `dirty_paths` and `diff_sha256` (of `git diff HEAD`: tracked changes only); with a harness run, `start_commit`, `commit_drift` and `dirty_at_start` |
| `flags` | Only boolean switches from `project.custom`, including disabled switches. Older records may also contain other scalar values. |
| `org` | `original_org_id`, `dev_hub_org_id`, `release`, `shape`, `org_type`, `instance`, `is_sandbox`; for scratch orgs `created` and `expires`; `unresolved` names the org lookups that raised (`org_display`, `organization`, `dev_hub_org_id`). A value that cannot be resolved is left out or empty, not an error. A failed release lookup is not listed in `unresolved`: `release` reads `unknown` |
| `toolchain` | `python`, `cci`, `sf`, `sfdmu` and `api_version` |
| `run` | `flow`, `started_at`, `stamped_at`; from the harness `run_id` and `scenario`; in GitHub Actions a run URL |
| `truncated` | Sections dropped to fit (see Truncation) |

Git remote URLs and absolute paths are never recorded. The one URL recorded is the GitHub Actions run URL (`run.github_run_url`).

### Dirty tree and commit drift

- Git is read with `git -C <repo root>`, from the project's root, not the process's working directory.
- The dirty check uses `git status --porcelain -z`. `unpackaged/post_ux/` is excluded because the build regenerates it.
- A build lasts hours and the stamp is written at the end. The harness therefore passes the commit and dirty state from the start of the run. When the start commit differs from the stamped commit, the payload records both and sets `commit_drift: true`: the org was built across a checkout or commit.
- A dirty stamp says which files (first 50) and a hash of their tracked changes, so two dirty builds with different edits can be told apart. Untracked files are listed but not hashed.

### Truncation

- Each Text value is cut to 255 characters, ending in `…`. The full value stays in the payload.
- The payload is never cut mid-JSON. When it is too long (the platform limit is assumed to be 32768 characters; confirm on a live deploy), whole sections are dropped in a fixed order, `toolchain`, then `git.dirty_paths`, then `flags`, and named in `"truncated"`.

### The script

Run from the repository root, with a Python that has the repository's dependencies (`--flags-from` and reading a v1 record parse YAML with PyYAML); `<sf_alias_or_username>` is an `sf` alias, not a CCI alias.

```bash
# Latest record (table), the same as JSON, or every record newest first
python -m scripts.build_stamp read --target-org <sf_alias_or_username>
python -m scripts.build_stamp read --target-org <sf_alias_or_username> --json
python -m scripts.build_stamp read --target-org <sf_alias_or_username> --record all --json

# Assert one value: the exit code is the check
python -m scripts.build_stamp read --target-org <sf_alias_or_username> --json | jq -e '.flags.pde == true'

# Write by hand, with flags from cumulusci.yml; --dry-run prints the payload and XML with no org call
python -m scripts.build_stamp write --target-org <sf_alias_or_username> --flow manual --flags-from cumulusci.yml
python -m scripts.build_stamp write --target-org <sf_alias_or_username> --flow manual --dry-run
```

`write` collects, deploys the history record and `Latest` (only the history record with `--history-only`), then **reads them back**. For each record it compares every scalar field and separately compares the complete JSON object sent after truncation, including the flags, toolchain and run ID. A missing field or malformed payload fails verification. Exit 0 means written and read back; 1 means failed (deploy failed, mismatch, or unverified under `--strict`); 2 means written but the read-back could not be completed. `--history-only` leaves `Latest` alone; `--out <file>` also saves the intended payload. `read --json` prints the payload plus `record_name`, `source_schema` and `notes`.

`read` compares the stamped org Id with the org's current Id. A difference is reported as "snapshot/copy of build <id>".

### CCI task

**Task:** `stamp_git_commit` (class `tasks.rlm_stamp_commit.StampGitCommit`), a thin wrapper over the module. Options: `flow_name`, `fail_on_error`, `record_name`, `history_only`. It logs `RLM_BUILD_STAMP` with the record names and verdict. The harness receives the intended payload, queried rows, verdict and differences in a new file for each attempt. The `prepare_rlm_org` flow runs it as its `stamp_git_commit` step, with `flow_name: prepare_rlm_org`; `prepare_snapshot_org` runs `stamp_snapshot_org` (history only) before its readiness wait, and `prepare_ux` runs it as its last step, as history only. `stamp_git_commit` and `stamp_snapshot_org` are also one-step flows, because the build harness refuses a step that sets options; stamp by hand with `cci task run stamp_git_commit`.

**Non-fatal by default:** a failed write is logged as a warning, so the flow it ends keeps its result. Set `fail_on_error` to stop instead. The exit code of the task proves nothing either way: read the stamp back (`read`) as the owning skill says. The task needs the type from `deploy_post_build_support`; on an org that never had it the history-name lookup before the deploy fails, so nothing is deployed and the stamp cannot land.

```bash
cci task run stamp_git_commit --org beta
cci task run stamp_git_commit -o flow_name my_custom_flow --org beta
```

Setup shows the records under **Setup > Custom Metadata Types > RLM Build Info > Manage Records**.

## Record format

Parsers can rely on the examples below: a test (`tests/build_stamp/test_stamp_doc_examples.py`) fails when a block here differs from its file in `tests/fixtures/build_stamp/`.

### v1 (before schema versions)

Record file `v1_record.md-meta.xml`: one record named `Latest`, a short and a full hash, the flags as flat YAML.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<CustomMetadata xmlns="http://soap.sforce.com/2006/04/metadata" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema">
    <label>Latest</label>
    <protected>false</protected>
    <values>
        <field>RLM_Commit_Hash__c</field>
        <value xsi:type="xsd:string">abc1234</value>
    </values>
    <values>
        <field>RLM_Full_Commit_Hash__c</field>
        <value xsi:type="xsd:string">abc1234def5678abc1234def5678abc1234def56</value>
    </values>
    <values>
        <field>RLM_Branch__c</field>
        <value xsi:type="xsd:string">feature/x</value>
    </values>
    <values>
        <field>RLM_Dirty_Tree__c</field>
        <value xsi:type="xsd:boolean">false</value>
    </values>
    <values>
        <field>RLM_Build_Timestamp__c</field>
        <value xsi:type="xsd:dateTime">2026-11-19T02:30:15Z</value>
    </values>
    <values>
        <field>RLM_CCI_Flow__c</field>
        <value xsi:type="xsd:string">prepare_rlm_org</value>
    </values>
    <values>
        <field>RLM_Org_Definition__c</field>
        <value xsi:type="xsd:string">beta (scratch, orgs/beta.json)</value>
    </values>
    <values>
        <field>RLM_Feature_Flags__c</field>
        <value xsi:type="xsd:string">billing: true
qb: false</value>
    </values>
</CustomMetadata>
```

The row `sf data query --json` returns for it (`result.records[0]`), file `v1_row.json`:

```json
{
  "attributes": {
    "type": "RLM_Build_Info__mdt",
    "url": "/services/data/v66.0/sobjects/RLM_Build_Info__mdt/m00000000000000AAA"
  },
  "DeveloperName": "Latest",
  "RLM_Commit_Hash__c": "abc1234",
  "RLM_Full_Commit_Hash__c": "abc1234def5678abc1234def5678abc1234def56",
  "RLM_Branch__c": "feature/x",
  "RLM_Dirty_Tree__c": false,
  "RLM_Build_Timestamp__c": "2026-11-19T02:30:15.000+0000",
  "RLM_CCI_Flow__c": "prepare_rlm_org",
  "RLM_Org_Definition__c": "beta (scratch, orgs/beta.json)",
  "RLM_Feature_Flags__c": "billing: true\nqb: false"
}
```

### v2

Record file `v2_latest.md-meta.xml` (a history record has the same fields and the label `B<yyyymmddHHMMSS>_<sha8>`, as in `v2_history.md-meta.xml`):

```xml
<?xml version="1.0" encoding="UTF-8"?>
<CustomMetadata xmlns="http://soap.sforce.com/2006/04/metadata" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema">
    <label>Latest</label>
    <protected>false</protected>
    <values>
        <field>RLM_SchemaVersion__c</field>
        <value xsi:type="xsd:double">2</value>
    </values>
    <values>
        <field>RLM_Commit__c</field>
        <value xsi:type="xsd:string">abc1234def5678abc1234def5678abc1234def56</value>
    </values>
    <values>
        <field>RLM_Branch__c</field>
        <value xsi:type="xsd:string">feature/x</value>
    </values>
    <values>
        <field>RLM_DirtyTree__c</field>
        <value xsi:type="xsd:boolean">true</value>
    </values>
    <values>
        <field>RLM_CCIFlow__c</field>
        <value xsi:type="xsd:string">prepare_rlm_org</value>
    </values>
    <values>
        <field>RLM_OrgShape__c</field>
        <value xsi:type="xsd:string">beta</value>
    </values>
    <values>
        <field>RLM_OrgRelease__c</field>
        <value xsi:type="xsd:string">Summer '26</value>
    </values>
    <values>
        <field>RLM_OriginalOrgId__c</field>
        <value xsi:type="xsd:string">00DXX0000000001AAA</value>
    </values>
    <values>
        <field>RLM_DevHubOrgId__c</field>
        <value xsi:type="xsd:string">00DXX0000000002AAA</value>
    </values>
    <values>
        <field>RLM_StartedAt__c</field>
        <value xsi:type="xsd:dateTime">2026-11-19T00:00:00Z</value>
    </values>
    <values>
        <field>RLM_StampedAt__c</field>
        <value xsi:type="xsd:dateTime">2026-11-19T02:30:15Z</value>
    </values>
    <values>
        <field>RLM_Payload__c</field>
        <value xsi:type="xsd:string">{"schema_version":2,"git":{"commit":"abc1234def5678abc1234def5678abc1234def56","short":"abc1234","branch":"feature/x","dirty":true,"dirty_count":2,"dirty_paths":["force-app/a.cls","docs/b.md"],"diff_sha256":"0000000000000000000000000000000000000000000000000000000000000001","start_commit":"abc1234def5678abc1234def5678abc1234def56","commit_drift":false,"dirty_at_start":false},"flags":{"billing":true,"qb":false},"org":{"original_org_id":"00DXX0000000001AAA","dev_hub_org_id":"00DXX0000000002AAA","release":"Summer '26","shape":"beta","org_type":"Developer Edition","instance":"CS1","created":"2026-11-19T00:01:00Z","expires":"2026-11-26"},"toolchain":{"python":"3.13.1","cci":"4.0.0","sf":"2.140.6","sfdmu":"5.6.4","api_version":"68.0"},"run":{"flow":"prepare_rlm_org","started_at":"2026-11-19T00:00:00Z","stamped_at":"2026-11-19T02:30:15Z","run_id":"20261119T000000Z-abc","scenario":"ent-default"},"truncated":[]}</value>
    </values>
</CustomMetadata>
```

The row `sf data query --json` returns for it, file `v2_row.json`:

```json
{
  "attributes": {
    "type": "RLM_Build_Info__mdt",
    "url": "/services/data/v66.0/sobjects/RLM_Build_Info__mdt/m00000000000000AAA"
  },
  "DeveloperName": "Latest",
  "RLM_SchemaVersion__c": 2,
  "RLM_Commit__c": "abc1234def5678abc1234def5678abc1234def56",
  "RLM_Branch__c": "feature/x",
  "RLM_DirtyTree__c": true,
  "RLM_CCIFlow__c": "prepare_rlm_org",
  "RLM_OrgShape__c": "beta",
  "RLM_OrgRelease__c": "Summer '26",
  "RLM_OriginalOrgId__c": "00DXX0000000001AAA",
  "RLM_DevHubOrgId__c": "00DXX0000000002AAA",
  "RLM_StartedAt__c": "2026-11-19T00:00:00.000+0000",
  "RLM_StampedAt__c": "2026-11-19T02:30:15.000+0000",
  "RLM_Payload__c": "{\"schema_version\":2,\"git\":{\"commit\":\"abc1234def5678abc1234def5678abc1234def56\",\"short\":\"abc1234\",\"branch\":\"feature/x\",\"dirty\":true,\"dirty_count\":2,\"dirty_paths\":[\"force-app/a.cls\",\"docs/b.md\"],\"diff_sha256\":\"0000000000000000000000000000000000000000000000000000000000000001\",\"start_commit\":\"abc1234def5678abc1234def5678abc1234def56\",\"commit_drift\":false,\"dirty_at_start\":false},\"flags\":{\"billing\":true,\"qb\":false},\"org\":{\"original_org_id\":\"00DXX0000000001AAA\",\"dev_hub_org_id\":\"00DXX0000000002AAA\",\"release\":\"Summer '26\",\"shape\":\"beta\",\"org_type\":\"Developer Edition\",\"instance\":\"CS1\",\"created\":\"2026-11-19T00:01:00Z\",\"expires\":\"2026-11-26\"},\"toolchain\":{\"python\":\"3.13.1\",\"cci\":\"4.0.0\",\"sf\":\"2.140.6\",\"sfdmu\":\"5.6.4\",\"api_version\":\"68.0\"},\"run\":{\"flow\":\"prepare_rlm_org\",\"started_at\":\"2026-11-19T00:00:00Z\",\"stamped_at\":\"2026-11-19T02:30:15Z\",\"run_id\":\"20261119T000000Z-abc\",\"scenario\":\"ent-default\"},\"truncated\":[]}"
}
```

### Field mapping, v1 to v2

| v1 field | v2 field |
|---|---|
| (none) | `RLM_SchemaVersion__c` |
| `RLM_Commit_Hash__c`, `RLM_Full_Commit_Hash__c` | `RLM_Commit__c` (the full SHA) |
| `RLM_Branch__c` | `RLM_Branch__c` (unchanged) |
| `RLM_Dirty_Tree__c` | `RLM_DirtyTree__c` |
| `RLM_CCI_Flow__c` | `RLM_CCIFlow__c` |
| `RLM_Org_Definition__c` (`beta (scratch, orgs/beta.json)`) | `RLM_OrgShape__c` (`beta`) |
| `RLM_Build_Timestamp__c` | `RLM_StampedAt__c`; `RLM_StartedAt__c` is new |
| `RLM_Feature_Flags__c` (flat YAML) | `RLM_Payload__c`, key `flags` (a JSON object) |
| (none) | `RLM_OrgRelease__c`, `RLM_OriginalOrgId__c`, `RLM_DevHubOrgId__c`, `RLM_Payload__c` sections `git`, `org`, `toolchain`, `run` |

## v1 compatibility and what the change cost

`read` parses both schemas, so it works on every org built before schema v2: a record without `RLM_SchemaVersion__c` is read as v1 (the YAML flags become the `flags` object, the old org definition string becomes the shape) and `notes` says so. The costs accepted when the fields changed:

- A saved query that names the old fields fails on a fresh org, which does not have them. Use `read --json`.
- An org built before schema v2 keeps its old fields. After a rebuild a `Latest` record carries both sets, and the old ones hold stale values. `read` ignores them whenever `RLM_SchemaVersion__c` is set, and adds a note that stale v1 fields are present. A query that names the v1 fields on such an org returns the stale values.
- `stamp_git_commit` is still a one-step flow (the build and the harness run it by name), but it now stamps with `flow_name: prepare_rlm_org`. To stamp by hand use `cci task run stamp_git_commit`, which takes `flow_name` and the other options.
- The delete of a field is not a deploy step: the build never pushes destructive changes, which is why the old fields stay in older orgs.

## Robustness

- **XML:** records are built with `xml.etree.ElementTree`, which escapes every value (branch names with `&`, `<`, `>`).
- **Read-back:** `write` queries the stored records and compares them. A deploy that returned success without a record is a mismatch, not a pass.
- **Non-fatal task:** see above; git and file errors in the module still raise `BuildStampError`.
