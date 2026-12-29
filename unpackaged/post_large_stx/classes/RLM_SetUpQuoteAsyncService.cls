/**
 * Runs a large Set Up Quote plan (a manual selection, a CSV, or a Favorite) as a series of
 * batches the platform saves in the background, and reports progress to the builder.
 *
 * The browser drives the run: it calls startRun once, then continueRun until the status is
 * Completed or Failed. A chain of background jobs also advances the run (at once after a step,
 * after a delay while it waits), so a closed browser does not strand it; a Favorite run is
 * placed only by that job. The run's state lives on a
 * Set Up Quote Run row (RLM_Setup_Quote_Run__c), written only by RLM_SetUpQuoteRunStore after
 * this class has confirmed, as the running user, that the quote may be edited. The plan is
 * kept in a file owned by the user and deleted when the run ends.
 *
 * Run status: Queued (the next batch, or the Favorite's next step, is due), Waiting (a batch
 * was submitted and its lines are being saved), Completed, Failed.
 *
 * Limits, by design:
 * - a run is one quote and one mode; Repeat Buy is not run here;
 * - a plan holds at most MAX_BATCHES batches, MANUAL batches up to 2,000 lines, CSV batches
 *   up to 4,000, a Favorite up to 5,000, a quote up to 15,000;
 * - a run is not resumed once it has failed; start a new one;
 * - a batch the Set Up Quote service does not accept ends the run; it is never sent again,
 *   because a refused batch may already have added some groups or lines (check the quote
 *   before starting a new run);
 * - the background job is one chain of delayed jobs; where the platform allows only a few
 *   chained jobs (Developer and trial orgs) it can stop early, and the browser then carries
 *   a MANUAL or CSV run alone and starts a new job for a Favorite run (placed only by the
 *   job); with the browser closed, such a run waits until the builder is opened again;
 * - the builder starts a new job only when the user has no job of this class running, for any
 *   run, and two builders asking at once can start two chains (a Favorite is still placed once);
 * - a Favorite's lines are checked against the quote when its run begins, not again at the
 *   save; lines changed between the two make the run fail after the save;
 * - before the save is requested, a locked row is tried again, and so is an error while the
 *   run only waits until the wait's time limit passes (the builder is answered with the fixed
 *   message meanwhile); any other error a step does not expect, a lock during a Favorite's checks or
 *   at its run token, and any error after the save is requested end the run (Failed);
 * - the job gives up after MAX_JOB_ATTEMPTS attempts (about two hours) in which the run took no
 *   step;
 * - before the first batch of a run that marks the quote Large Deal, the run waits until the
 *   quote reads as a Large Deal and the platform has no async work running for it;
 * - the platform's own error text is logged, never shown.
 */
public with sharing class RLM_SetUpQuoteAsyncService {
    public static final String MODE_MANUAL = 'MANUAL';
    public static final String MODE_CSV = 'CSV';
    public static final String MODE_FAVORITE = 'FAVORITE';

    private static final Integer PLAN_VERSION = 1;
    private static final Integer MAX_BATCHES = 50;
    private static final Integer MANUAL_BATCH_LIMIT = 2000;
    private static final Integer CSV_BATCH_LIMIT = 4000;
    private static final Integer MANUAL_TOTAL_LIMIT = 5000;
    private static final Integer MANUAL_UNGROUPED_TOTAL_LIMIT = 4999;
    private static final Integer STANDARD_CSV_BELOW = 500;
    private static final Integer GRACE_SECONDS = 10;
    private static final Integer FAVORITE_GRACE_SECONDS = 180;
    private static final Integer QUIET_SECONDS = 30;
    private static final Integer WAIT_TIMEOUT_SECONDS = 3600;
    private static final Integer UPGRADE_TIMEOUT_SECONDS = 600;
    @TestVisible private static final Integer MAX_JOB_ATTEMPTS = 120;
    private static final Integer CLEANUP_BATCH = 50;

    @TestVisible
    private static final String GENERIC_MESSAGE =
        'The Set Up Quote builder could not complete this request. Ask an administrator to check the debug log.';
    private static final String BATCH_FAILED_MESSAGE =
        'The Set Up Quote builder could not add one of the batches to the quote. Ask an administrator to check the debug log.';
    private static final String SAVE_FAILED_MESSAGE =
        'The platform reported an error while saving the quote lines. Any lines it did save stay on the quote. Ask an administrator to check the quote\'s error log.';
    private static final String BAD_PLAN_MESSAGE = 'The plan for this run is not valid. Rebuild it in the Set Up Quote builder.';

    /** A refusal whose message is safe to show the user. */
    public class RunException extends Exception {}

    public class BatchPlan {
        public String kind;
        public String inputJson;
        public String favoriteDeveloperName;
        public Integer targetCount;
        public Integer expectedLineDelta;
        public Integer expectedLineRemoval;
        public Integer expectedGroupCount;
    }

    public class RunPlan {
        public Integer version;
        public String mode;
        public String quoteId;
        public Integer startingLineCount;
        public Integer expectedLineCount;
        public Boolean preserveStandardQuote;
        public List<BatchPlan> batches;
    }

    /** A run's moving parts, kept as JSON on the run row. */
    public class RunState {
        public Integer totalBatches = 1;
        public Integer startingLineCount = 0;
        public Integer expectedAfterBatch = 0;
        public Integer expectedGroupCount = 0;
        public Datetime submittedAt;
        public Datetime queuedAt;
        public Boolean upgradePending = false;
        public Datetime upgradeSubmittedAt;
        public String favoriteStep;
        public String favoriteToken;
    }

    @TestVisible
    private class Outcome {
        public RLM_Setup_Quote_Run__c run;
        public RunState state;
        public RLM_SetUpQuoteRunStore.Settlement settlement;
        /** True when the run has more work due now, so the next step should not wait. */
        public Boolean immediate = false;
        /** True once the platform has been asked to save lines: a later surprise fails the run rather than resubmitting. */
        public Boolean dispatched = false;
        /** True when this step saved the run (a new status, batch or Favorite step). */
        public Boolean progressed = false;
    }

    /** The one place a batch is handed to the Set Up Quote service, so a test can stand in for it. */
    public interface BatchGateway {
        String submit(String inputJson);
    }

    public class PlatformBatchGateway implements BatchGateway {
        public String submit(String inputJson) {
            return RLM_SetUpQuoteInvocable.runSetUpQuoteFromLWC(inputJson);
        }
    }

    /** The one place a quote is marked Large Deal, so a test can stand in for it. */
    public interface LargeDealPatcher {
        void patch(Id quoteId);
    }

    public class PlatformLargeDealPatcher implements LargeDealPatcher {
        public void patch(Id quoteId) {
            RevSalesTrxn.RecordResource headerRecord = new RevSalesTrxn.RecordResource(Quote.getSObjectType(), 'PATCH', quoteId);
            headerRecord.fieldValues = new Map<String, Object>{ 'IsLargeDeal' => true };
            RevSalesTrxn.GraphRequest graph = new RevSalesTrxn.GraphRequest(
                'SetupQuoteLargeDealUpgrade',
                new List<RevSalesTrxn.RecordWithReferenceRequest>{
                    new RevSalesTrxn.RecordWithReferenceRequest('refHeader', headerRecord)
                }
            );
            RevSalesTrxn.PlaceSalesTransactionResponse response = RevSalesTrxn.PlaceSalesTransactionExecutor.execute(
                graph,
                RevSalesTrxn.PricingPreferenceEnum.SKIP,
                RevSalesTrxn.ConfigurationExecutionEnum.SKIP,
                new RevSalesTrxn.ConfigurationOptionsInput(),
                null,
                null,
                RevSalesTrxn.TaxPreferenceEnum.SKIP,
                null
            );
            if (response == null || !response.isSuccess) {
                throw new RunException('The quote could not be marked as a Large Deal. Ask an administrator to check the debug log.');
            }
        }
    }

    @TestVisible private static BatchGateway batchGateway = new PlatformBatchGateway();
    @TestVisible private static LargeDealPatcher largeDealPatcher = new PlatformLargeDealPatcher();
    /** Test seams: replace the settle waits, which a test cannot sit through. */
    @TestVisible private static Integer graceSecondsOverride;
    @TestVisible private static Integer quietSecondsOverride;
    /** Thrown at the start of the next step, to stand in for an error the step did not expect. */
    @TestVisible private static Exception stepFailure;
    /** The attempt number of the last job this transaction queued; null when none. */
    @TestVisible private static Integer queuedAttempt;

    // ---- entry points ----

    /**
     * Validates the plan, stores it, creates the run and hands it to the background job.
     * Returns the status envelope; a refusal comes back as success=false with a message.
     */
    @AuraEnabled(cacheable=false)
    public static String startRun(String planJson) {
        Savepoint beforeStart = null;
        try {
            RunPlan plan = parsePlan(planJson);
            Id quoteId = (Id) plan.quoteId;
            RLM_SetUpQuoteRunStore.requireEditAccess(quoteId);
            Integer actualStartingCount = [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :quoteId WITH USER_MODE];
            if (actualStartingCount != plan.startingLineCount) {
                throw new RunException('The quote\'s lines changed after the plan was made. Rebuild the plan and run it again.');
            }
            if (plan.mode == MODE_CSV) {
                refuseUnaddableCsvRows(plan, quoteId);
            }
            Boolean favorite = plan.mode == MODE_FAVORITE;
            String favoriteName = favorite ? RLM_FavoriteService.normalizeFavoriteName(plan.batches[0].favoriteDeveloperName) : null;
            Boolean needsLargeDeal = !(plan.mode == MODE_CSV && plan.preserveStandardQuote == true)
                && !RLM_SetUpQuoteRunStore.isLargeDeal(quoteId);

            beforeStart = Database.setSavepoint();
            if (!favorite) {
                ensureQuotePriceBook(quoteId);
            } else {
                // Fills the Price Book when it is missing, and refuses a recipe that is not certified.
                RLM_FavoriteService.prepareMissingQuoteContext(quoteId, favoriteName);
                if (!needsLargeDeal) {
                    RLM_FavoriteService.assertCapacity(
                        RLM_FavoriteService.validateForQuote(quoteId, favoriteName),
                        plan.batches[0].targetCount
                    );
                }
            }

            RunState state = new RunState();
            state.totalBatches = plan.batches.size();
            state.startingLineCount = plan.startingLineCount;
            state.expectedAfterBatch = plan.startingLineCount;
            state.queuedAt = Datetime.now();
            state.upgradePending = needsLargeDeal;
            state.upgradeSubmittedAt = state.upgradePending ? Datetime.now() : null;

            ContentVersion payload = new ContentVersion(
                Title = 'Set Up Quote run plan ' + String.valueOf(Datetime.now().getTime()),
                PathOnClient = 'set-up-quote-run.json',
                VersionData = Blob.valueOf(JSON.serialize(plan))
            );
            insert as user payload;
            RLM_Setup_Quote_Run__c run = RLM_SetUpQuoteRunStore.createRun(
                quoteId, plan.mode, plan.expectedLineCount, JSON.serialize(state), String.valueOf(payload.Id)
            );
            if (needsLargeDeal) {
                largeDealPatcher.patch(quoteId);
            }
            // A Favorite is placed only by the job, so a run it cannot reach is refused up front.
            Boolean enqueued = tryEnqueue(run.Id, 0, favorite && !state.upgradePending, stepMark(run));
            if (!enqueued && favorite) {
                throw new RunException('The background job could not be started. Try again in a few minutes.');
            }
            cleanupBestEffort();
            Outcome out = new Outcome();
            out.run = RLM_SetUpQuoteRunStore.loadRun(run.Id, false);
            out.state = state;
            return envelope(out);
        } catch (Exception e) {
            if (beforeStart != null) {
                Database.rollback(beforeStart);
            }
            return errorEnvelope(e);
        }
    }

    /**
     * Each batch checks its own rows only when it is sent, after earlier batches have saved theirs.
     * The rows of every batch are checked together here, before the run writes anything, by the
     * rules the batches apply to the quote as it is at the start. Each batch's rows are read once and
     * only the distinct ones are kept, so a long file of repeated rows is checked in little memory.
     */
    private static void refuseUnaddableCsvRows(RunPlan plan, Id quoteId) {
        RLM_SetUpQuoteInvocable.CsvRowCheck rows = new RLM_SetUpQuoteInvocable.CsvRowCheck();
        for (BatchPlan batch : plan.batches) {
            Object batchRows = ((Map<String, Object>) JSON.deserializeUntyped(batch.inputJson)).get('csvImportLineItemsJson');
            if (batchRows == null || String.isBlank(String.valueOf(batchRows))) continue;
            Object parsed;
            try {
                parsed = JSON.deserializeUntyped(String.valueOf(batchRows));
            } catch (Exception e) {
                throw new RunException(BAD_PLAN_MESSAGE);
            }
            if (!(parsed instanceof List<Object>)) {
                throw new RunException(BAD_PLAN_MESSAGE);
            }
            rows.add((List<Object>) parsed);
        }
        if (rows.size() == 0) {
            return;
        }
        try {
            RLM_SetUpQuoteInvocable.checkCsvRowsForQuote(quoteId, rows);
        } catch (RLM_SetUpQuoteInvocable.RLM_SetUpQuoteException e) {
            throw new RunException(e.getMessage());
        }
    }

    /**
     * A quote with no price book cannot be configured, so the run gives it the standard one, as the
     * builder's own save does when it picks a price book entry. A quote that has one is left alone.
     */
    private static void ensureQuotePriceBook(Id quoteId) {
        Quote row = [SELECT Id, Pricebook2Id FROM Quote WHERE Id = :quoteId WITH USER_MODE LIMIT 1];
        if (row.Pricebook2Id != null) {
            return;
        }
        try {
            row.Pricebook2Id = RLM_ProductCatalogPbeService.resolveStandardPricebook2Id();
        } catch (RLM_ProductCatalogPbeService.ProductCatalogPbeException e) {
            throw new RunException('The quote has no price book and the standard price book was not found. Set a price book on the quote, then run again.');
        }
        update as user row;
    }

    /** Advances the run one step if work is due, and returns its status envelope. */
    @AuraEnabled(cacheable=false)
    public static String continueRun(Id runId) {
        try {
            Outcome out = advance(runId, false);
            // Only the job places a Favorite: when its chain has stopped (the platform's chain
            // limit, or an error the job could not catch), the builder starts a new one.
            if (out.run.RLM_Mode__c == MODE_FAVORITE && !isTerminal(out.run.RLM_Status__c) && !hasLiveJob()) {
                tryEnqueue(runId, 0, false, stepMark(out.run));
            }
            return envelope(out);
        } catch (Exception e) {
            return isLockError(e) ? busyEnvelope(runId) : errorEnvelope(e);
        }
    }

    /** Returns the run's status envelope without advancing it. */
    @AuraEnabled(cacheable=false)
    public static String getRunStatus(Id runId) {
        try {
            RLM_Setup_Quote_Run__c run = RLM_SetUpQuoteRunStore.loadRun(runId, false);
            if (run == null) {
                throw new RunException('This run was not found.');
            }
            Outcome out = new Outcome();
            out.run = run;
            out.state = readState(run);
            return envelope(out);
        } catch (Exception e) {
            return isLockError(e) ? busyEnvelope(runId) : errorEnvelope(e);
        }
    }

    /**
     * Deletes the stored plan of the running user's finished runs (a run normally deletes its
     * own when it ends) and clears the run's pointer to it. Returns how many runs it cleaned.
     */
    public static Integer cleanupTerminalStorage() {
        List<RLM_Setup_Quote_Run__c> rows = RLM_SetUpQuoteRunStore.finishedRunsWithPayload(CLEANUP_BATCH);
        if (rows.isEmpty()) {
            return 0;
        }
        List<String> versionIds = new List<String>();
        Set<Id> runIds = new Set<Id>();
        for (RLM_Setup_Quote_Run__c row : rows) {
            versionIds.add(row.RLM_Payload_Content_Version_Id__c);
            runIds.add(row.Id);
        }
        if (!deletePayloadFiles(versionIds)) {
            return 0;
        }
        RLM_SetUpQuoteRunStore.clearPayloadPointers(runIds);
        return rows.size();
    }

    // ---- plan ----

    private static RunPlan parsePlan(String planJson) {
        if (String.isBlank(planJson)) {
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        RunPlan plan;
        try {
            plan = (RunPlan) JSON.deserialize(planJson, RunPlan.class);
        } catch (Exception e) {
            System.debug(LoggingLevel.WARN, 'Set Up Quote plan could not be read: ' + e.getMessage());
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        return validatePlan(plan);
    }

    @TestVisible
    private static RunPlan validatePlan(RunPlan plan) {
        if (plan == null || plan.version != PLAN_VERSION || String.isBlank(plan.mode)) {
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        if (plan.mode == 'REPEAT_BUY') {
            throw new RunException('Repeat Buy is not run in the background. Run it from the Set Up Quote builder.');
        }
        if (plan.mode != MODE_MANUAL && plan.mode != MODE_CSV && plan.mode != MODE_FAVORITE) {
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        Id quoteId = parseId(plan.quoteId);
        if (quoteId == null || quoteId.getSObjectType() != Quote.SObjectType) {
            throw new RunException('A valid quote Id is required.');
        }
        if (plan.preserveStandardQuote == true && plan.mode != MODE_CSV) {
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        Integer batchCount = plan.batches == null ? 0 : plan.batches.size();
        if (batchCount == 0 || batchCount > MAX_BATCHES || (plan.mode == MODE_FAVORITE && batchCount != 1)) {
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        if (plan.startingLineCount == null || plan.startingLineCount < 0 || plan.expectedLineCount == null) {
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        Integer total = plan.startingLineCount;
        Integer added = 0;
        Boolean anyUngrouped = false;
        for (BatchPlan batch : plan.batches) {
            if (batch == null) {
                throw new RunException(BAD_PLAN_MESSAGE);
            }
            if (plan.mode == MODE_FAVORITE) {
                RLM_FavoriteService.validateRequestedCount(batch.targetCount);
                batch.expectedLineDelta = batch.targetCount;
                batch.expectedLineRemoval = 0;
            } else {
                assertBatchInput(batch.inputJson, quoteId);
            }
            Integer delta = batch.expectedLineDelta == null ? 0 : batch.expectedLineDelta;
            Integer removal = batch.expectedLineRemoval == null ? 0 : batch.expectedLineRemoval;
            Integer batchLimit = plan.mode == MODE_CSV ? CSV_BATCH_LIMIT : MANUAL_BATCH_LIMIT;
            if (delta < 0 || removal < 0 || (plan.mode != MODE_FAVORITE && delta > batchLimit)) {
                throw new RunException(
                    'A batch holds up to ' + batchLimit + ' lines. Split the selection into smaller batches.'
                );
            }
            total += delta - removal;
            added += delta;
            if (plan.mode == MODE_MANUAL && ungroupedCount(batch.inputJson) > 0) {
                anyUngrouped = true;
            }
        }
        if (total != plan.expectedLineCount || total < 0) {
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        if (plan.mode == MODE_MANUAL && added > (anyUngrouped ? MANUAL_UNGROUPED_TOTAL_LIMIT : MANUAL_TOTAL_LIMIT)) {
            throw new RunException(
                'A manual selection adds up to ' + (anyUngrouped ? MANUAL_UNGROUPED_TOTAL_LIMIT : MANUAL_TOTAL_LIMIT)
                + ' lines in one run. Use a CSV or a Favorite for more.'
            );
        }
        if (plan.preserveStandardQuote == true && total >= STANDARD_CSV_BELOW) {
            throw new RunException(
                'A CSV that keeps the quote standard holds fewer than ' + STANDARD_CSV_BELOW + ' lines. Mark the quote Large Deal for more.'
            );
        }
        if (total > RLM_FavoriteService.LARGE_DEAL_QUOTE_LINE_LIMIT) {
            throw new RunException(
                'A quote holds up to ' + RLM_FavoriteService.LARGE_DEAL_QUOTE_LINE_LIMIT + ' lines. This plan would reach ' + total + '.'
            );
        }
        return plan;
    }

    /** A batch sent on the run's behalf must name the run's quote and must not carry a create, Repeat Buy or delete request. */
    private static void assertBatchInput(String inputJson, Id quoteId) {
        Map<String, Object> input;
        try {
            input = String.isBlank(inputJson) ? null : (Map<String, Object>) JSON.deserializeUntyped(inputJson);
        } catch (Exception e) {
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        if (input == null || parseId(String.valueOf(input.get('quoteId'))) != quoteId || input.get('isCreate') == true) {
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        for (String key : new List<String>{ 'repeatBuyAssignmentsJson', 'groupsToDeleteJson' }) {
            if (input.get(key) != null && String.isNotBlank(String.valueOf(input.get(key)))) {
                throw new RunException(BAD_PLAN_MESSAGE);
            }
        }
    }

    private static Integer ungroupedCount(String inputJson) {
        try {
            Map<String, Object> input = (Map<String, Object>) JSON.deserializeUntyped(inputJson);
            Object value = input.get('ungroupedProductCount');
            return value == null ? 0 : Integer.valueOf(value);
        } catch (Exception e) {
            return 0;
        }
    }

    private static RunPlan loadPlan(RLM_Setup_Quote_Run__c run) {
        Id versionId = parseId(run.RLM_Payload_Content_Version_Id__c);
        if (versionId == null) {
            throw new RunException('The plan for this run is no longer available. Start a new run.');
        }
        List<ContentVersion> versions = [SELECT VersionData FROM ContentVersion WHERE Id = :versionId WITH USER_MODE LIMIT 1];
        if (versions.isEmpty()) {
            throw new RunException('The plan for this run is no longer available. Start a new run.');
        }
        return (RunPlan) JSON.deserialize(versions[0].VersionData.toString(), RunPlan.class);
    }

    // ---- the engine ----

    /**
     * Does the work that is due for the run, if any, and returns where it stands. A browser
     * call (fromJob false) submits and settles MANUAL and CSV batches; a Favorite's steps run
     * only from the job.
     */
    @TestVisible
    private static Outcome advance(Id runId, Boolean fromJob) {
        Outcome out = new Outcome();
        out.run = RLM_SetUpQuoteRunStore.loadRun(runId, false);
        if (out.run == null) {
            throw new RunException('This run was not found.');
        }
        out.state = readState(out.run);
        String status = out.run.RLM_Status__c;
        if (isTerminal(status)) {
            return out;
        }
        Boolean favorite = out.run.RLM_Mode__c == MODE_FAVORITE;
        try {
            if (stepFailure != null) {
                Exception failure = stepFailure;
                stepFailure = null;
                throw failure;
            }
            if (status == RLM_SetUpQuoteRunStore.QUEUED) {
                if (favorite) {
                    if (fromJob) {
                        stepFavorite(out);
                    }
                } else {
                    submitBatch(out);
                }
            } else if (status == RLM_SetUpQuoteRunStore.WAITING) {
                settle(out);
            }
        } catch (RunException e) {
            finish(out, RLM_SetUpQuoteRunStore.FAILED, e.getMessage());
        } catch (RLM_FavoriteService.FavoriteConfigurationException e) {
            finish(out, RLM_SetUpQuoteRunStore.FAILED, e.getMessage());
        } catch (RLM_SetUpQuoteRunStore.StoreException e) {
            System.debug(LoggingLevel.ERROR, 'Set Up Quote run store: ' + e.getMessage());
            finish(out, RLM_SetUpQuoteRunStore.FAILED, GENERIC_MESSAGE);
        } catch (Exception e) {
            Boolean onlyWaiting = status == RLM_SetUpQuoteRunStore.WAITING || out.state.upgradePending == true;
            Boolean waitOver = status == RLM_SetUpQuoteRunStore.WAITING
                ? secondsSince(out.state.submittedAt) > WAIT_TIMEOUT_SECONDS
                : out.state.upgradePending == true && secondsSince(out.state.upgradeSubmittedAt) > UPGRADE_TIMEOUT_SECONDS;
            if (out.dispatched != true && (isLockError(e) || (onlyWaiting && !waitOver))) {
                // A locked row, or an error while the run only waits and its time limit has not
                // passed: the run stays as it was and is tried again.
                throw e;
            }
            // Any other error the step did not expect ends the run: it is not sent again, and a
            // run left Queued would block the quote and keep the builder waiting.
            System.debug(LoggingLevel.ERROR, 'Set Up Quote step failed' + (out.dispatched == true ? ' after the save was requested: ' : ': ') + e.getMessage() + '\n' + e.getStackTraceString());
            RLM_Setup_Quote_Run__c current = RLM_SetUpQuoteRunStore.loadRun(runId, false);
            if (current != null) {
                out.run = current;
                out.state = readState(current);
                finish(out, RLM_SetUpQuoteRunStore.FAILED, GENERIC_MESSAGE);
            }
        }
        return out;
    }

    /** Moves the run to Waiting, then submits its next MANUAL or CSV batch. */
    private static void submitBatch(Outcome out) {
        RLM_Setup_Quote_Run__c run = RLM_SetUpQuoteRunStore.loadRun(out.run.Id, true);
        out.run = run;
        out.state = readState(run);
        RunState state = out.state;
        if (run.RLM_Status__c != RLM_SetUpQuoteRunStore.QUEUED) {
            return;
        }
        Id quoteId = (Id) run.RLM_Quote_Id__c;
        if (state.upgradePending == true && !upgradeFinished(out, quoteId)) {
            return;
        }
        Integer batchIndex = intOf(run.RLM_Current_Batch__c);
        RunPlan plan = loadPlan(run);
        if (batchIndex >= plan.batches.size()) {
            throw new RunException(BAD_PLAN_MESSAGE);
        }
        BatchPlan batch = plan.batches[batchIndex];
        Integer before = RLM_SetUpQuoteRunStore.readSettlement(quoteId, null, false).lineCount;
        if (batchIndex == 0 && before != plan.startingLineCount) {
            throw new RunException('The quote\'s lines changed before the run started. Start a new run.');
        }
        Integer removal = batch.expectedLineRemoval == null ? 0 : batch.expectedLineRemoval;
        Integer delta = batch.expectedLineDelta == null ? 0 : batch.expectedLineDelta;
        state.expectedAfterBatch = before - removal + delta;
        Integer groups = batch.expectedGroupCount == null ? 0 : batch.expectedGroupCount;
        state.expectedGroupCount = Math.max(state.expectedGroupCount, groups);
        state.submittedAt = Datetime.now();
        run.RLM_Last_Error__c = null;
        // Waiting before the batch is sent: if anything later fails, the run is never left Queued to send it again.
        if (!save(out, RLM_SetUpQuoteRunStore.WAITING, batchIndex)) {
            return;
        }
        Boolean accepted = false;
        String detail;
        out.dispatched = true;
        try {
            Map<String, Object> result = (Map<String, Object>) JSON.deserializeUntyped(batchGateway.submit(batch.inputJson));
            accepted = result.get('success') == true;
            detail = String.valueOf(result.get('errorMessage'));
        } catch (Exception e) {
            detail = e.getMessage();
        }
        if (!accepted) {
            // Not sent again: a refused batch may already have saved some of its groups or lines.
            System.debug(LoggingLevel.ERROR, 'Set Up Quote batch ' + batchIndex + ' was not accepted: ' + detail);
            finish(out, RLM_SetUpQuoteRunStore.FAILED, BATCH_FAILED_MESSAGE);
        }
    }

    /** Reads what the platform did with the submitted batch, and moves the run on when it is settled. */
    private static void settle(Outcome out) {
        RunState state = out.state;
        RLM_Setup_Quote_Run__c run = out.run;
        Id quoteId = (Id) run.RLM_Quote_Id__c;
        Boolean favorite = run.RLM_Mode__c == MODE_FAVORITE;
        RLM_SetUpQuoteRunStore.Settlement settlement = RLM_SetUpQuoteRunStore.readSettlement(quoteId, state.submittedAt, true);
        out.settlement = settlement;
        Integer elapsed = secondsSince(state.submittedAt);
        Integer grace = graceSecondsOverride != null ? graceSecondsOverride : (favorite ? FAVORITE_GRACE_SECONDS : GRACE_SECONDS);
        if (elapsed < grace) {
            return;
        }
        // Recorded before any failure branch: lines the platform saved stay on the quote, and the row says how many.
        run.RLM_Persisted_Line_Count__c = settlement.lineCount;
        if (settlement.pendingCount > 0 || settlement.calculationUnsettled) {
            if (elapsed > WAIT_TIMEOUT_SECONDS) {
                finish(out, RLM_SetUpQuoteRunStore.FAILED, 'The platform did not finish saving the lines within an hour. Check the quote, then start a new run.');
            }
            return;
        }
        if (settlement.failedCount > 0 || settlement.errorCount > 0 || settlement.calculationFailed) {
            finish(out, RLM_SetUpQuoteRunStore.FAILED, SAVE_FAILED_MESSAGE);
            return;
        }
        Integer quiet = quietSecondsOverride != null ? quietSecondsOverride : QUIET_SECONDS;
        Boolean quietNow = settlement.latestActivityAt == null || secondsSince(settlement.latestActivityAt) >= quiet;
        // A CSV can expand to more lines than its estimate; every other plan must match it.
        Boolean countOk = run.RLM_Mode__c == MODE_CSV
            ? settlement.lineCount >= state.expectedAfterBatch
            : settlement.lineCount == state.expectedAfterBatch;
        Boolean groupsOk = settlement.groupCount >= state.expectedGroupCount;
        if (!countOk || !groupsOk) {
            if (quietNow) {
                finish(
                    out,
                    RLM_SetUpQuoteRunStore.FAILED,
                    'The quote has ' + settlement.lineCount + ' lines in ' + settlement.groupCount + ' groups; the run expected '
                        + state.expectedAfterBatch + ' lines in at least ' + state.expectedGroupCount + ' groups.'
                );
            }
            return;
        }
        Integer batchIndex = intOf(run.RLM_Current_Batch__c);
        run.RLM_Persisted_Line_Count__c = settlement.lineCount;
        if (batchIndex + 1 >= state.totalBatches) {
            finish(out, RLM_SetUpQuoteRunStore.COMPLETED, null);
            return;
        }
        if (!quietNow) {
            return;
        }
        run.RLM_Current_Batch__c = batchIndex + 1;
        state.queuedAt = Datetime.now();
        state.submittedAt = null;
        if (save(out, RLM_SetUpQuoteRunStore.QUEUED, batchIndex, RLM_SetUpQuoteRunStore.WAITING)) {
            out.immediate = true;
        }
    }

    /**
     * The Favorite's steps, each in its own job so the run row is committed before the
     * platform save starts: prepare (wait for the Large Deal upgrade if one was requested,
     * then begin the run), then place the lines.
     */
    private static void stepFavorite(Outcome out) {
        RLM_Setup_Quote_Run__c run = RLM_SetUpQuoteRunStore.loadRun(out.run.Id, true);
        out.run = run;
        out.state = readState(run);
        RunState state = out.state;
        if (run.RLM_Status__c != RLM_SetUpQuoteRunStore.QUEUED) {
            return;
        }
        Id quoteId = (Id) run.RLM_Quote_Id__c;
        BatchPlan batch = loadPlan(run).batches[0];
        String favoriteName = RLM_FavoriteService.normalizeFavoriteName(batch.favoriteDeveloperName);
        if (state.favoriteStep == null) {
            if (state.upgradePending == true && !upgradeFinished(out, quoteId)) {
                return;
            }
            // Checked before the Favorite's run begins, so a refusal leaves its run row free.
            if (RLM_SetUpQuoteRunStore.readSettlement(quoteId, null, false).lineCount != state.startingLineCount) {
                throw new RunException('The quote\'s lines changed before the Favorite was added. Start a new run.');
            }
            state.favoriteToken = RLM_FavoriteInvocable.beginValidatedFavorite(quoteId, batch.targetCount, favoriteName);
            state.favoriteStep = 'run';
            if (save(out, RLM_SetUpQuoteRunStore.QUEUED, 0)) {
                out.immediate = true;
            }
            return;
        }
        // Nothing is written before the platform save; the lock on the run row is all this step holds.
        // A second placement is refused by the Favorite's run token. Once the save is asked for, an
        // error ends the run; only a failure Apex cannot catch leaves this step Queued.
        // Timed from before the save, so the settle reads every record the save starts.
        Datetime dispatchedAt = Datetime.now();
        out.dispatched = true;
        RLM_FavoriteInvocable.runValidatedFavoriteWithToken(quoteId, batch.targetCount, favoriteName, state.favoriteToken);
        state.expectedAfterBatch = state.startingLineCount + batch.targetCount;
        state.submittedAt = dispatchedAt;
        save(out, RLM_SetUpQuoteRunStore.WAITING, 0);
    }

    /**
     * The gate before the first batch of a run that marked the quote Large Deal: true once the
     * quote reads as a Large Deal and the platform has no async work running for it. It never
     * waits for async work that may not exist. Throws when the quote changed or the upgrade failed.
     */
    private static Boolean upgradeFinished(Outcome out, Id quoteId) {
        RunState state = out.state;
        RLM_SetUpQuoteRunStore.Settlement gate = RLM_SetUpQuoteRunStore.readSettlement(quoteId, state.upgradeSubmittedAt, true);
        out.settlement = gate;
        if (gate.lineCount != state.startingLineCount) {
            throw new RunException('The quote\'s lines changed while it was being prepared for a Large Deal. Start a new run.');
        }
        if (gate.failedCount > 0 || gate.errorCount > 0) {
            throw new RunException('The quote could not be prepared for a Large Deal. Ask an administrator to check the quote\'s error log.');
        }
        if (gate.largeDeal && gate.pendingCount == 0) {
            state.upgradePending = false;
            return true;
        }
        if (secondsSince(state.upgradeSubmittedAt) > UPGRADE_TIMEOUT_SECONDS) {
            throw new RunException('The quote did not finish becoming a Large Deal within ten minutes. Start a new run.');
        }
        return false;
    }

    // ---- saving ----

    private static Boolean save(Outcome out, String toStatus, Integer fromBatch) {
        return save(out, toStatus, fromBatch, RLM_SetUpQuoteRunStore.QUEUED);
    }

    private static Boolean save(Outcome out, String toStatus, Integer fromBatch, String fromStatus) {
        RLM_Setup_Quote_Run__c run = out.run;
        run.RLM_Status__c = toStatus;
        run.RLM_State_JSON__c = JSON.serialize(out.state);
        Boolean saved = RLM_SetUpQuoteRunStore.saveRun(run, fromStatus, fromBatch);
        out.progressed = out.progressed || saved;
        if (!saved) {
            // Another request moved the run first; report where it stands now.
            out.run = RLM_SetUpQuoteRunStore.loadRun(run.Id, false);
            out.state = readState(out.run);
        }
        return saved;
    }

    /** Ends the run Completed or Failed, then deletes its stored plan. */
    private static void finish(Outcome out, String status, String message) {
        RLM_Setup_Quote_Run__c run = out.run;
        Integer batchIndex = intOf(run.RLM_Current_Batch__c);
        String fromStatus = run.RLM_Status__c;
        run.RLM_Status__c = status;
        run.RLM_Last_Error__c = message;
        run.RLM_Completed_At__c = Datetime.now();
        run.RLM_State_JSON__c = JSON.serialize(out.state);
        String versionId = run.RLM_Payload_Content_Version_Id__c;
        Boolean saved = RLM_SetUpQuoteRunStore.saveRun(run, fromStatus, batchIndex);
        if (!saved) {
            out.run = RLM_SetUpQuoteRunStore.loadRun(run.Id, false);
            out.state = readState(out.run);
            return;
        }
        if (String.isNotBlank(versionId) && deletePayloadFiles(new List<String>{ versionId })) {
            RLM_SetUpQuoteRunStore.clearPayloadPointers(new Set<Id>{ run.Id });
        }
    }

    // ---- background job ----

    /** Advances a run in the background, then queues itself again until the run ends. */
    public class RunJob implements Queueable, Database.AllowsCallouts {
        private final Id runId;
        private final Integer attempt;
        // The run's step when this job was queued, so a step the builder took counts as progress.
        private final String seen;

        public RunJob(Id runId, Integer attempt, String seen) {
            this.runId = runId;
            this.attempt = attempt;
            this.seen = seen;
        }

        public void execute(QueueableContext context) {
            Boolean immediate = false;
            Boolean progressed = false;
            String mark = seen;
            try {
                Outcome out = advance(runId, true);
                if (isTerminal(out.run.RLM_Status__c)) {
                    return;
                }
                immediate = out.immediate;
                mark = stepMark(out.run);
                progressed = out.progressed == true || mark != seen;
            } catch (RunException e) {
                // The run is gone: nothing to advance.
                System.debug(LoggingLevel.WARN, 'Set Up Quote background step stopped: ' + e.getMessage());
                return;
            } catch (RLM_FavoriteService.FavoriteConfigurationException e) {
                // The user lost edit access to the quote: the job ends and writes nothing.
                System.debug(LoggingLevel.WARN, 'Set Up Quote background step stopped: ' + e.getMessage());
                return;
            } catch (Exception e) {
                // A locked row, a failed read while waiting, or an error the run could not record:
                // try again later.
                System.debug(LoggingLevel.WARN, 'Set Up Quote background step did not run: ' + e.getMessage());
            }
            // The attempt count limits a run that stops moving, not a long one: a step taken by this
            // job or by the builder starts it again.
            if (progressed) {
                tryEnqueue(runId, 1, immediate, mark);
            } else if (attempt < MAX_JOB_ATTEMPTS) {
                tryEnqueue(runId, attempt + 1, immediate, mark);
            }
        }
    }

    /** The run's step (status and batch): a change means the run moved. */
    @TestVisible
    private static String stepMark(RLM_Setup_Quote_Run__c run) {
        return run.RLM_Status__c + ':' + run.RLM_Current_Batch__c;
    }

    /** True when the running user has a job of this class queued or running (any of their runs). */
    private static Boolean hasLiveJob() {
        Id userId = UserInfo.getUserId();
        return [
            SELECT COUNT()
            FROM AsyncApexJob
            WHERE ApexClass.Name = 'RLM_SetUpQuoteAsyncService'
            AND JobType = 'Queueable'
            AND Status IN ('Holding', 'Queued', 'Preparing', 'Processing')
            AND CreatedById = :userId
            WITH SYSTEM_MODE
        ] > 0;
    }

    /** Queues the run's job; returns false when the platform refuses (the queue or chain limit). */
    private static Boolean tryEnqueue(Id runId, Integer attempt, Boolean immediate, String seen) {
        try {
            RunJob job = new RunJob(runId, attempt, seen);
            if (immediate) {
                System.enqueueJob(job);
            } else {
                System.enqueueJob(job, 1);
            }
            queuedAttempt = attempt;
            return true;
        } catch (Exception e) {
            System.debug(LoggingLevel.WARN, 'Set Up Quote background job was not queued: ' + e.getMessage());
            return false;
        }
    }

    // ---- stored plan ----

    /** Deletes the plan files as the running user. Returns false when it could not. */
    private static Boolean deletePayloadFiles(List<String> versionIds) {
        try {
            Set<Id> ids = new Set<Id>();
            for (String versionId : versionIds) {
                Id parsed = parseId(versionId);
                if (parsed != null) {
                    ids.add(parsed);
                }
            }
            Set<Id> documentIds = new Set<Id>();
            for (ContentVersion version : [SELECT ContentDocumentId FROM ContentVersion WHERE Id IN :ids WITH USER_MODE]) {
                documentIds.add(version.ContentDocumentId);
            }
            if (!documentIds.isEmpty()) {
                List<ContentDocument> documents = [SELECT Id FROM ContentDocument WHERE Id IN :documentIds WITH USER_MODE];
                delete as user documents;
            }
            return true;
        } catch (Exception e) {
            System.debug(LoggingLevel.WARN, 'Set Up Quote run plan files were not deleted: ' + e.getMessage());
            return false;
        }
    }

    private static void cleanupBestEffort() {
        try {
            cleanupTerminalStorage();
        } catch (Exception e) {
            System.debug(LoggingLevel.WARN, 'Set Up Quote cleanup did not run: ' + e.getMessage());
        }
    }

    // ---- helpers ----

    private static RunState readState(RLM_Setup_Quote_Run__c run) {
        if (String.isBlank(run.RLM_State_JSON__c)) {
            return new RunState();
        }
        return (RunState) JSON.deserialize(run.RLM_State_JSON__c, RunState.class);
    }

    private static Boolean isTerminal(String status) {
        return status == RLM_SetUpQuoteRunStore.COMPLETED || status == RLM_SetUpQuoteRunStore.FAILED;
    }

    private static Integer secondsSince(Datetime value) {
        if (value == null) {
            return 0;
        }
        Long millis = Datetime.now().getTime() - value.getTime();
        return (millis / 1000).intValue();
    }

    @TestVisible
    private static Boolean isLockError(Exception e) {
        String text = e == null || e.getMessage() == null ? '' : e.getMessage().toLowerCase();
        return text.contains('unable_to_lock_row') || text.contains('record currently unavailable') || text.contains('currently being worked on');
    }

    /** A locked run row is not an end of the run: the browser keeps its last status and asks again. */
    @TestVisible
    private static String busyEnvelope(Id runId) {
        return JSON.serialize(new Map<String, Object>{
            'success' => true, 'busy' => true, 'runId' => runId, 'terminal' => false
        });
    }

    private static Integer intOf(Decimal value) {
        return value == null ? 0 : Integer.valueOf(value);
    }

    private static Id parseId(String value) {
        try {
            return String.isBlank(value) ? null : (Id) value;
        } catch (Exception e) {
            return null;
        }
    }

    // ---- envelope ----

    private static String errorEnvelope(Exception e) {
        String message;
        if (e instanceof RunException || e instanceof RLM_FavoriteService.FavoriteConfigurationException) {
            message = e.getMessage();
        } else {
            System.debug(LoggingLevel.ERROR, 'Set Up Quote run failed: ' + e.getMessage() + '\n' + e.getStackTraceString());
            message = GENERIC_MESSAGE;
        }
        return JSON.serialize(new Map<String, Object>{ 'success' => false, 'errorMessage' => message });
    }

    private static String envelope(Outcome out) {
        RLM_Setup_Quote_Run__c run = out.run;
        Boolean terminal = isTerminal(run.RLM_Status__c);
        RLM_SetUpQuoteRunStore.Settlement settlement = out.settlement;
        Map<String, Object> result = new Map<String, Object>{
            'success' => true,
            'busy' => false,
            'runId' => run.Id,
            'quoteId' => run.RLM_Quote_Id__c,
            'mode' => run.RLM_Mode__c,
            'status' => run.RLM_Status__c,
            'terminal' => terminal,
            'expectedLineCount' => intOf(run.RLM_Expected_Line_Count__c),
            'persistedLineCount' => settlement != null && !terminal ? settlement.lineCount : intOf(run.RLM_Persisted_Line_Count__c),
            'currentBatch' => intOf(run.RLM_Current_Batch__c),
            'totalBatches' => out.state == null ? 1 : out.state.totalBatches,
            'errorMessage' => run.RLM_Last_Error__c,
            'startedAt' => run.RLM_Started_At__c,
            'completedAt' => run.RLM_Completed_At__c,
            'largeDealUpgradePending' => out.state != null && out.state.upgradePending == true,
            'favoriteLargeDealUpgradePending' => out.state != null && out.state.upgradePending == true && run.RLM_Mode__c == MODE_FAVORITE
        };
        if (settlement != null) {
            result.put('groupCount', settlement.groupCount);
            result.put('pendingAsyncCount', settlement.pendingCount);
            result.put('failedAsyncCount', settlement.failedCount);
            result.put('revenueErrorCount', settlement.errorCount);
            result.put('calculationStatus', settlement.calculationStatus);
        }
        return JSON.serialize(result);
    }
}
