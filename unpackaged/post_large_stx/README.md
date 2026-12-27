# Large Sales Transaction

The Favorite quote action, the Set Up Quote builder's background run service, and the `RLM_LargeSalesTransaction` permission set. `deploy_post_large_stx` deploys the whole folder.

| Component | What it is |
|-----------|------------|
| `RLM_FavoriteInvocable` and `RLM_FavoriteService` | Add a certified Favorite's products to a quote, in steps a background run can call |
| `RLM_SetUpQuoteAsyncService` | Runs a Set Up Quote plan batch by batch in the background, so a large quote no longer depends on the browser tab staying open |
| `RLM_SetUpQuoteRunStore` | Stores the run's row and plan and reads the quote's settlement counts. Only the service calls it |
| `RLM_Setup_Quote_Run__c` | One row per run: status, current batch, line counts and the last error. Private to the user who started it |
| `RLM_LargeSalesTransaction` | Gives a seller the classes above and read on a run's status and last error. It grants no create or edit on the run |

## How a run works

The builder does not call this service yet; until it does, the browser keeps adding lines batch by batch as before. Once connected, the builder sends the plan once. The service saves it, marks the quote Large Deal, and returns a run Id. The builder then asks for progress about every few seconds, and each ask moves the run forward by at most one step. A chain of background jobs does the same, at once after a step and on a delay while the run waits, so a run that the browser stops asking about still finishes. A run's status is Queued (the next step is due), Waiting (a batch was submitted and is being saved), Completed or Failed. Before the first batch of a run that marks the quote Large Deal, the run waits until the quote reads as a Large Deal and the platform has no async work running for it. The run is done when the quote holds the lines the plan expects. If the run's row is locked when the builder asks, the answer says the run is busy and the builder asks again. Its plan is deleted once the run ends, whether it completed or failed.

## Limits

- **One run at a time per quote.** A second run is refused until the first finishes or has been idle for two hours.
- **Batch and quote size.** A manual batch holds up to 2,000 lines and a CSV batch up to 4,000. A manual run adds up to 5,000 lines (4,999 when it has ungrouped products). Any quote holds up to 15,000.
- **A standard quote stays standard only for a CSV under 500 lines** when the builder asks to keep it. Every other run marks the quote Large Deal first.
- **Repeat Buy is not part of the background run.** The builder keeps running it in the browser.
- **The builder drives the run.** If it is closed, the background job keeps going, but it is one delayed job at a time, so progress is slower and a quiet run can take several minutes per batch. A Favorite is placed only by the background job, never by the builder.
- **A batch is sent once.** A batch the Set Up Quote service does not accept, for any reason, ends the run with a fixed message; it is never sent again, because a refused batch may already have added some of its groups or lines. Check the quote before starting a new run. The platform's text is written to the debug log only.
- **Chained background jobs are limited in scratch, Developer and Trial orgs.** The platform allows a chain of five jobs there. With the builder closed, a run gets those five jobs, a few minutes in all. A run that needs more stops with its status at Queued or Waiting and no job left; the last job's debug log shows `Maximum stack depth has been reached`. A manual run of three or more batches stopped this way, and a Favorite run, which waits 180 seconds after it asks for the save before it checks the lines, used its fifth job at the limit. Opening the builder revives a stopped run: it carries a manual or CSV run itself while it stays open, and for a Favorite run it queues a new job, but only when the user has no job of this kind running for any run. [Measured: 2026-12-27, 264, scratch, one org]
- **A Favorite's lines are checked when its run begins.** Lines changed after that and before the save make the run fail once the Favorite's lines are added.
- **Most unexpected errors end the run.** Before a batch or Favorite is sent, a locked row is tried again, and so is an error while the run only waits until the wait's time limit passes (an hour, or ten minutes for the Large Deal upgrade); the builder shows the fixed message meanwhile. Any other error a step did not expect, a lock during a Favorite's checks or at its run token, and any error after the save is requested mark the run Failed with a fixed message; the error is written to the debug log only.
- **The background job gives up after about two hours without a step.** A run that has not moved for 120 attempts (by the job or the builder) is left as it is; opening the builder continues it.
- **No history.** A finished run's row stays, but nothing prunes it, and its plan is deleted when it ends. `RLM_SetUpQuoteAsyncService.cleanupTerminalStorage()` removes any plan a finished run left behind.
