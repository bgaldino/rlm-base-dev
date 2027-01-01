# Decision Tables - Freshness Verdicts in Full

Detail behind the *Freshness* section of [SKILL.md](../SKILL.md). Read it when a verdict is
surprising (a Fresh table that prices wrongly, a Not comparable you did not expect), before
trusting a verdict a restricted user got, or before changing how the check decides.

## What the verdicts mean

`check_decision_table_freshness` and the **Decision Table Manager** component share one
implementation (`RLM_DecisionTableManagerController`); the task calls the same method the
component does, so they cannot disagree.

| Verdict | Means |
|---|---|
| **Fresh** | The last sync — full or incremental, whichever is later — is later than the newest change **visible to the running user** in *every* object the table reads. Scoped on purpose — see limit 3 below. The reason says which sync it rests on. One exception: an object that a source criterion reads on a related record is held to the last **full** sync, because an incremental does not apply that change; such a table reads Stale with `needsFullRefresh` until a full sync runs (`lifecycle-and-refresh.md` → *Release 264 chooses the refresh type*). |
| **Stale** | Something the table reads changed **at or after** the sync. The reason names the object that drove it, and says so explicitly when the two timestamps tie. |
| **Not comparable** | The check refused to guess — a source criterion it could not faithfully reproduce, a dependency it could not check, sharing that can hide rows of an object it reads from the running user (limit 3), or no sObject behind the table at all (`CsvUpload`, `ContextDefinition`, whose freshness is the upload or the Context Definition, not a record timestamp). Compare by hand. |
| **Unknown** | The source could not be read: no source object recorded, the object missing from this org, no permission on it, or its probe failed. |

Two limits apply to **every** verdict, by construction. A third is listed and **closed**,
so it is not reintroduced:

1. A **deleted** source row leaves no timestamp behind.
2. ✅ **Closed.** A row edited **out of** a filter takes its timestamp with it, so a
   filtered probe stops seeing it while the table still holds the copy made before the
   edit — a false Fresh. The unfiltered probe is now folded into the change comparison,
   so the edit is seen. The cost is over-reporting Stale when a row the table *excludes*
   changes, which is the sanctioned direction. A filtered table's **row count** still
   covers only matching rows; its **change comparison** covers the whole object.
3. Probes run in `USER_MODE`, so they see only rows the running user can see. ⚠ **Run the
   check as an operator with org-wide read.** A row hidden from the caller by sharing and
   modified after the sync is invisible to the probe, and the failure direction is the bad
   one — Fresh while stale. Every verdict says "visible" for this reason. The Manager is on
   the shared Home page, so a restricted persona can run it and get a verdict scoped to
   their own view. **Narrowed:** Fresh is withdrawn to Not comparable, naming the object,
   when a table reads an object whose sharing can hide rows from the caller (Private, or
   controlled by a Private master) and the caller lacks View All Data and has neither View All nor
   Modify All on the object. On 264 that is IndexRate
   and BindingObjectRateCardEntry for the salesrep persona (7 tables). Every probed object
   counts, including those a source criterion traverses. Still unchecked: restriction rules
   and external users' sharing.

   For the salesrep persona on BindingObjectRateCardEntry, Not comparable was more cautious than what
   was measured: the persona read every row tried, whether the admin owned it or, in a rolled-back test,
   another non-admin user. IndexRate rows were hidden from the persona. Some other users could not see
   BindingObjectRateCardEntry rows, so when the verdict is Not comparable, still compare by hand, as a
   user who can see every row. What decided whether a user saw a row was object read on the target, the
   record the rates are bound to. With the Rate Management run time permission, test users with object
   read on Account got every row on accounts and one without it got none; the same held for
   `BindingObjectCustomExt` and rows on a custom object [Measured: 2026-12-25, 264, one Developer scratch
   org, Account internal Read/Write, `BindingObjectCustomExt` internal Read]. [Open: compare users with
   and without object read on Contract; read as a user who can read the Account object but not the
   account the rates are bound to; repeat on an Enterprise org.] Detail:
   [revenue-cloud-permissions.md](../../../docs/references/revenue-cloud-permissions.md) → *Record sharing*.

Within what its probes can observe, the design deliberately trades coverage for not
guessing: an unnecessary refresh is cheap, a false all-clear is not. Over-refusing into
"Not comparable" is the intended failure direction.

⚠ **That is a scoped claim, not a guarantee, and the two open limits above are exactly
why.** A deleted source row is invisible to a timestamp probe, and so is a row hidden from
the caller in a way the check does not detect (limit 3: restriction rules and external users'
sharing are still unchecked), so either can leave a genuinely stale table reported **Fresh**. No
amount of refusing helps there — the check never sees the change to refuse over it. Treat
a Fresh verdict as a readiness signal about what the caller can see, not as proof the
table is current, and **do not present it as one**: it is not a substitute for refreshing
after a known data load or a deletion. The same principle settles the boundary:
a sync stamped at the **same instant** as the newest change reads **Stale**, because a
tie establishes no ordering — nothing says whether the sync's read snapshot included
that write. The reasoning behind each refusal is documented in the controller's class
header — read it there rather than re-deriving it.

## A column path can name a lookup by its relationship name

`DecisionTableParameter.FieldPath` is not always a field name. For a lookup column it can hold the
**relationship** name while `FieldName` holds the field: on `FulfillmentFalloutRules` the column has
`FieldName = FalloutQueueId` and `FieldPath = FalloutQueue` [Measured: 2026-12-24, 264, harness-built
scratch org]. The describe map is keyed by field name, so a walker that looks segments up by field
name alone reports that column as "names no field on FulfillmentFalloutRule" and the table as
**Not comparable** on an org whose parameter row stores this pair [inferred].

The check resolves a segment by field name first, then by `getRelationshipName()`, for a same-object
column, every hop and the terminal alike. A name that is neither a field nor a relationship is still
refused: do not turn that into Fresh. The live run below exercised the same-object column; the hop
and terminal cases are covered by the controller's Apex tests only.

Verified live [Measured: 2026-12-24, 264, harness-built scratch org]:

1. Query: `SELECT FieldName, FieldPath FROM DecisionTableParameter WHERE DecisionTable.DeveloperName
   = 'FulfillmentFalloutRules'` shows the `FalloutQueueId` / `FalloutQueue` pair.
2. Deploy the controller and its test, then `cci task run check_decision_table_freshness --org <alias>`:
   42 of 42 Fresh.
3. Round trip: change `FulfillmentFalloutRule.RetriesAllowed` on one row (3 to 4), read it back, rerun
   the check (Stale, reason names `FulfillmentFalloutRule`), refresh the table with
   `RLM_DecisionTableManagerController.refreshTables(new List<String>{'FulfillmentFalloutRules'}, false)`,
   wait until the table's `RefreshStatus` is `Completed` with a later sync stamp (the query and the
   wait are in the parent skill's [Org read-back](../SKILL.md#org-read-back)), rerun (Fresh), restore
   the value (4 to 3), read it back, refresh once more, wait the same way, rerun (42 of 42 Fresh).
