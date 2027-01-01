# Anonymous Apex scripts: `scripts/apex/*.apex`

Part of the `apex-authoring` skill ([`SKILL.md`](../SKILL.md)). Read this before you write or change a script under
`scripts/apex/`: what to run before a commit, the order of activation and deletion, the compile and run errors that
only anonymous Apex has, and how to name the file. It holds what differs from a class. To find out why a script or a
build step failed, use `troubleshooting`.

## Quick rules

1. **Run the script against a scratch org before you commit it**, even when you expect it to change nothing. The
   errors [below](#errors-in-anonymous-apex) show only when an org compiles or runs it. Then read back what it
   wrote ([Org read-back](../SKILL.md#org-read-back)).
2. **Keep SOQL and DML out of loops**: query once, change the list, then `update records;`, never `update record;`
   inside the loop.
3. **Read partial-success results.** Use `Database.update(records, false)` or `Database.delete(records, false)` where
   one refused row must not stop the rest, and log each refusal at the default level. A refused row that nobody reads
   comes back later as an unexplained `DELETE_FAILED` on its parent, and the default log level hides
   `LoggingLevel.FINE`.
4. **End in an uncaught exception when the work failed.** CumulusCI fails an Apex step only then; an error that is
   caught and logged passes the build. [Repo: tests/test_apex_scripts_fail_on_error.py]
5. **Set the status yourself** (`Status = 'Active'` or the object's equivalent). Don't assume that a record activates
   when it is loaded.
6. **Deactivate before you delete**, and delete in the right order ([below](#deactivation-and-deletion)).

## Activation order

Rating objects, `ProductUsageResource` (PUR) and `ProductUsageGrant` (PUG) among them, activate only in a set order.
The header of `scripts/apex/activateRatingRecords.apex` gives it, with the platform behavior behind each step. Read it
before you activate any of them.

## Deactivation and deletion

- An Active PUR, PUG or `RateCardEntry` cannot be deleted. Query the Active rows, set `Status = 'Inactive'`, update,
  then delete. `scripts/apex/deleteQbRatingData.apex` is the pattern for PUR and PUG, and
  `scripts/apex/deleteQbRatesData.apex` for `RateCardEntry`.
- A PUR cannot be deactivated while a related PUR on the same product is Active, so the first of those scripts repeats
  the update with partial success, for up to five passes. [Repo: scripts/apex/deleteQbRatingData.apex]
- Delete children before parents, the reverse of the load order. One exception is explained in the script that has it:
  a tier adjustment of an Inactive rate card entry cannot be deleted, so the entry goes first and takes its tiers with
  it. [Repo: scripts/apex/deleteQbRatesData.apex]
- Both `delete records;` and `Database.delete(records)` work in anonymous Apex.
- Some graphs, usage above all, have circular delete constraints, and no fixed order works. Loop over every object and
  stop when a round deletes nothing. Put no savepoint around the loop that rolls back on failure: it undoes every
  delete that worked and shows only the first blocker
  ([more](../../troubleshooting/references/usage-and-billing-errors.md#a-delete-of-usage-records-fails-no-matter-what-order-you-try)).

```apex
for (Integer round = 1; round <= MAX_ROUNDS; round++) {
    Integer progress = 0;
    progress += drain.run([SELECT Id FROM ChildA LIMIT :BATCH], 'ChildA');
    progress += drain.run([SELECT Id FROM ChildB LIMIT :BATCH], 'ChildB');
    if (progress == 0) { break; }
}
```

`drain` is an instance of a class the script declares; its `run` deletes with partial success, logs each refusal and
returns how many rows went. `scripts/apex/clearUsageData.apex` has all of it, with the limit on DML rows.

## Errors in anonymous Apex

| You write | What happens | Write instead |
|---|---|---|
| `throw new IllegalStateException(...)` | The type does not exist, and the built-in `Exception` is abstract | `public class MyScriptException extends Exception {}`, then throw that. `IllegalArgumentException` also works |
| `throw new System.NoDataFoundException(...)` | `Can only throw this exception type from VisualForce or Aura context`, instead of your message | Your own exception class |
| A `static` method in a class the script declares | `static can only be used on methods of a top level type`: the class is an inner type | An instance method; create the object once at the top with `new` |
| A `Date` bound to a `Datetime` field, such as `TransactionJournal.StartDate` | The types differ | Bind a `Datetime` |

## Names

Start with a verb that says what the script does, then the subject.

| Job | Pattern | Example |
|---|---|---|
| Activate | `activate{Feature}Records.apex` | `activateRatingRecords.apex` |
| Delete a plan's data | `delete{Plan}Data.apex` | `deleteQbRatingData.apex` |
| Validate | `validate{Subject}.apex` | `validateRatedUsage.apex` |
| Generate data | `consume{Subject}.apex` | `consumeUsageProfile.apex` |
| Clear generated data | `clear{Subject}Data.apex` | `clearUsageData.apex` |

## Where the rest is

| Question | Read |
|---|---|
| A semi-join on a lookup that can point to several objects | [Quick Rule 5](../SKILL.md#quick-rules) and [the measured cases](../../troubleshooting/references/usage-and-billing-errors.md#a-soql-semi-join-silently-matches-nothing) |
| The order in which to delete whole data plans | [`dependency-ordering.md`](../../repo-integration/references/dependency-ordering.md#deletion-order) |
| A CCI task that runs the script | [`new-feature-guide.md`](../../repo-integration/references/new-feature-guide.md) |
| Apex for a runner that has no checkout of this repository | `headless-org-operations` |
