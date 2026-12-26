/**
 * Adds a certified Favorite's products to a quote through one Place Sales Transaction call.
 *
 * Known limit: a quote's run row is the lock that keeps two runs from overlapping, and a
 * Running row older than RUN_STALE_MINUTES counts as abandoned, so the next run takes it
 * over. A queued run that waits longer than that in the queue before it starts loses its
 * lock: a second run may start meanwhile, and both then check the line limit against the
 * same line count. A run that lost its lock cannot overwrite its successor: it writes its
 * final state only while the row still carries the run's token.
 *
 * The run row is system-owned: the object is Private and no permission set grants it, and
 * only RunRowStore reads or writes it, for a quote the running user may edit. A Failed or
 * Accepted row is replaced in place by the next run's data; rows are never deleted here.
 */
public with sharing class RLM_FavoriteInvocable {
    private static final Integer RUN_STALE_MINUTES = 30;
    private static final String ADD_PRODUCTS_FAILED_MESSAGE =
        'Add Products failed. Ask an administrator to check the debug log.';
    private static final String ALREADY_RUNNING_MESSAGE =
        'A Favorite is already running on this quote. Wait for it to finish, then run it again.';

    /** The outcome of the platform save, reduced to what a run needs. */
    public class PstOutcome {
        public Boolean succeeded;
        public String error;

        public PstOutcome(Boolean succeeded, String error) {
            this.succeeded = succeeded;
            this.error = error;
        }
    }

    /** The one place a run calls the platform save, so a test can stand in for it. */
    public interface PstGateway {
        PstOutcome place(RLM_PSTAddPayloadRequest request);
    }

    public class PlatformPstGateway implements PstGateway {
        public PstOutcome place(RLM_PSTAddPayloadRequest request) {
            RevSalesTrxn.PlaceSalesTransactionResponse resp =
                RLM_PSTCreatePayloadAndRun.createPayloadAndCallPST(request);
            return new PstOutcome(
                resp != null && resp.isSuccess == true,
                resp == null || resp.errorResponse == null ? 'null' : String.valueOf(resp.errorResponse)
            );
        }
    }

    @TestVisible private static PstGateway pstGateway = new PlatformPstGateway();
    /** Test seam: when set, RunRowStore.markRunning treats a quote as having no run row, as a request that lost the race sees it. */
    @TestVisible private static Boolean ignoreExistingRunRow = false;
    /** Test seam: replaces RUN_STALE_MINUTES (a row's LastModifiedDate cannot be set in a test). */
    @TestVisible private static Integer staleMinutesOverride;
    /** Test seam: replaces the count of the quote's pending platform trackers (a tracker cannot be inserted in a test). */
    @TestVisible private static Integer pendingTrackerCountOverride;
    /** Quotes whose edit access this transaction has confirmed for the running user; filled only by requireEditAccess. */
    @TestVisible private static Set<Id> checkedQuotes = new Set<Id>();

    /** An internal misuse of the run row store, not a message for a user. */
    public class RunStoreException extends Exception {}

    public class Input {
        @InvocableVariable(required=true)
        public String headerId;

        @InvocableVariable(required=true)
        public Integer targetCount;

        @InvocableVariable(required=false)
        public String favoriteDeveloperName;

        /** Set by the run that holds the quote's run row; not part of the flow's input. */
        public String runToken;
    }

    /**
     * Invocable entry: runs the full add in this transaction (one PST call for the whole validated target count).
     */
    @InvocableMethod(label='Add Favorite products to a quote')
    public static void addProducts(List<Input> inputs) {
        if (inputs == null || inputs.isEmpty()) {
            return;
        }
        if (inputs.size() > 1) {
            throw new RLM_FavoriteService.FavoriteConfigurationException(
                'Add Products accepts one quote per call. Run the flow once per quote.'
            );
        }
        Input in0 = inputs[0];
        Id quoteId = parseQuoteId(in0.headerId);
        if (quoteId == null) {
            throw new RLM_FavoriteService.FavoriteConfigurationException('A valid quote Id is required.');
        }
        RLM_FavoriteService.validateRequestedCount(in0.targetCount);
        // The quote is checked before the run row is written: a caller may pass any Id, and
        // an Id that is not a quote it can edit must not leave that quote marked Running or
        // Failed. The run re-validates once it holds the lock, because another run may have
        // changed the line count meanwhile.
        validateBeforeRun(quoteId, in0.targetCount, in0.favoriteDeveloperName);
        in0.runToken = beginRun(quoteId);
        runAddProductsSync(in0, true);
    }

    /**
     * Aura/LWC entry: one queueable keeps browser request short; queueable still runs one full-target PST.
     */
    @AuraEnabled
    public static void kickoffAddProductsAsync(Id quoteId, Integer targetCount) {
        kickoffFavoriteAsync(quoteId, targetCount, RLM_FavoriteService.DEFAULT_FAVORITE);
    }

    public static void kickoffFavoriteAsync(
        Id quoteId,
        Integer targetCount,
        String favoriteDeveloperName
    ) {
        if (quoteId == null) {
            throw handled('A valid quote Id is required.');
        }
        try {
            RLM_FavoriteService.validateRequestedCount(targetCount);
            validateBeforeRun(quoteId, targetCount, favoriteDeveloperName);
            enqueueValidatedFavorite(quoteId, targetCount, favoriteDeveloperName);
        } catch (RLM_FavoriteService.FavoriteConfigurationException e) {
            throw handled(e.getMessage());
        } catch (Exception e) {
            System.debug(LoggingLevel.ERROR, 'Add Products could not start: ' + e.getMessage() + '\n' + e.getStackTraceString());
            throw handled(ADD_PRODUCTS_FAILED_MESSAGE);
        }
    }

    public static Id enqueueValidatedFavorite(
        Id quoteId,
        Integer targetCount,
        String favoriteDeveloperName
    ) {
        Input in0 = new Input();
        in0.headerId = (String) quoteId;
        in0.targetCount = targetCount;
        in0.favoriteDeveloperName = favoriteDeveloperName;
        requireEditAccess(quoteId);
        in0.runToken = beginRun(quoteId);

        return System.enqueueJob(new AddProductsQueueable(in0));
    }

    public class AddProductsQueueable implements Queueable, Database.AllowsCallouts {
        private final Input payload;

        public AddProductsQueueable(Input payload) {
            this.payload = payload;
        }

        public void execute(QueueableContext context) {
            // Statics do not survive into the job's transaction: confirm edit access again.
            requireEditAccess(parseQuoteId(payload == null ? null : payload.headerId));
            System.attachFinalizer(
                new AddProductsFinalizer(
                    payload == null ? null : payload.headerId,
                    payload == null ? null : payload.runToken
                )
            );
            runAddProductsSync(payload, false);
        }
    }

    /**
     * A governor limit (CPU, heap) ends the job without reaching the catch in
     * runAddProductsSync, which would leave the run marked Running until it goes stale.
     * The finalizer runs after the job ends and marks such a run Failed. When the job
     * succeeded but its own final write did not land, the row is still Running with this
     * run's token, and the finalizer settles it Accepted.
     */
    public class AddProductsFinalizer implements Finalizer {
        private final String headerId;
        private final String runToken;

        public AddProductsFinalizer(String headerId, String runToken) {
            this.headerId = headerId;
            this.runToken = runToken;
        }

        public void execute(FinalizerContext context) {
            Id quoteId = parseQuoteId(headerId);
            try {
                requireEditAccess(quoteId);
            } catch (Exception e) {
                System.debug(LoggingLevel.WARN, 'Run state not written: the running user cannot edit the quote.');
                return;
            }
            if (context.getResult() == ParentJobResult.SUCCESS) {
                finishRun(quoteId, runToken, 'Accepted', null, true);
                return;
            }
            System.debug(LoggingLevel.ERROR, 'Add Products job ended before it finished: ' + context.getException());
            markUnfinishedRunFailed(quoteId, runToken);
        }
    }

    @TestVisible
    private static void markUnfinishedRunFailed(Id quoteId, String runToken) {
        finishRun(quoteId, runToken, 'Failed', ADD_PRODUCTS_FAILED_MESSAGE, true);
    }

    /**
     * Writes a run's final state, only while the quote's row still carries the run's
     * token: a run that lost its lock must not overwrite the run that took it over. With
     * onlyIfRunning the row must also still be Running, so a settled row is left as it is.
     * A failed write is logged, not thrown; a null token (a caller that never held the
     * lock) writes nothing. A quote that never passed requireEditAccess is refused loudly.
     */
    @TestVisible
    private static void finishRun(
        Id quoteId,
        String runToken,
        String status,
        String error,
        Boolean onlyIfRunning
    ) {
        if (quoteId == null || String.isBlank(runToken)) {
            return;
        }
        try {
            new RunRowStore().settle(quoteId, runToken, status, error, onlyIfRunning);
        } catch (RunStoreException e) {
            throw e;
        } catch (Exception ignored) {
            System.debug(LoggingLevel.WARN, 'Unable to write the run state ' + status + ': ' + ignored.getMessage());
        }
    }

    /**
     * Runs one validated Favorite inside the caller's transaction.
     * The caller owns orchestration and settlement, so this method does not
     * enqueue a nested job.
     */
    public static void executeValidatedFavoriteNow(
        Id quoteId,
        Integer targetCount,
        String favoriteDeveloperName
    ) {
        RLM_FavoriteService.validateRequestedCount(targetCount);
        validateBeforeRun(quoteId, targetCount, favoriteDeveloperName);
        Input payload = new Input();
        payload.headerId = String.valueOf(quoteId);
        payload.targetCount = targetCount;
        payload.favoriteDeveloperName = favoriteDeveloperName;
        payload.runToken = beginRun(quoteId);
        runAddProductsSync(payload, true);
    }

    /**
     * One PST graph for the full targetCount, already checked for range and capacity.
     */
    private static void runAddProductsSync(Input in0, Boolean rethrowFailure) {
        Id quoteId = parseQuoteId(in0 == null ? null : in0.headerId);
        String runToken = in0 == null ? null : in0.runToken;
        try {
            runAddProductsSyncUnsafe(in0);
            // Accepted: the platform took the save. Its lines may still be saving.
            finishRun(quoteId, runToken, 'Accepted', null, false);
        } catch (Exception e) {
            if (quoteId != null) {
                System.debug(LoggingLevel.ERROR, 'Add Products failed: ' + e.getMessage() + '\n' + e.getStackTraceString());
                finishRun(
                    quoteId,
                    runToken,
                    'Failed',
                    e instanceof RLM_FavoriteService.FavoriteConfigurationException
                        ? e.getMessage()
                        : ADD_PRODUCTS_FAILED_MESSAGE,
                    false
                );
            }
            if (rethrowFailure == true) {
                if (e instanceof RLM_FavoriteService.FavoriteConfigurationException) {
                    throw e;
                }
                throw new RLM_FavoriteService.FavoriteConfigurationException(ADD_PRODUCTS_FAILED_MESSAGE);
            }
        }
    }

    private static void runAddProductsSyncUnsafe(Input in0) {
        Integer target = in0 == null ? null : in0.targetCount;
        RLM_FavoriteService.validateRequestedCount(target);

        Id quoteId = parseQuoteId(in0.headerId);
        if (quoteId == null) {
            throw new RLM_FavoriteService.FavoriteConfigurationException('A valid quote Id is required.');
        }

        RLM_FavoriteService.ValidationContext favoriteContext =
            validateBeforeRun(quoteId, target, in0.favoriteDeveloperName);

        RLM_FavoriteService.Recipe favoriteRecipe = favoriteContext.recipe;
        RLM_FavoriteService.Allocation allocation = RLM_FavoriteService.allocate(target, favoriteRecipe);
        Map<String, Object> bundleMap = allocation.bundleIds;
        Map<String, Object> oneTimeMap = allocation.oneTimeIds;
        Map<String, Object> evergreenMap = allocation.evergreenIds;
        Map<String, Object> termedMap = allocation.termedIds;

        System.debug(
            LoggingLevel.INFO,
            'RLM_FavoriteInvocable.runAddProductsSync|target=' +
                target +
                '|bundleKeys=' +
                bundleMap.size() +
                '|oneTimeKeys=' +
                oneTimeMap.size() +
                '|evergreenKeys=' +
                evergreenMap.size() +
                '|termedKeys=' +
                termedMap.size()
        );

        RLM_PSTAddPayloadRequest requestPayload = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId(in0.headerId)
            .withOneTimeIds(oneTimeMap)
            .withEvergreenIds(evergreenMap)
            .withTermedIds(termedMap)
            .withBundleIds(bundleMap)
            .withRunConfig(true)
            .withRunPricing(true)
            .withCurrencyCode(favoriteRecipe.currencyCode)
            .build();

        PstOutcome outcome = pstGateway.place(requestPayload);
        Boolean succeeded = outcome != null && outcome.succeeded == true;

        System.debug(
            succeeded ? LoggingLevel.INFO : LoggingLevel.ERROR,
            'RLM_FavoriteInvocable.runAddProductsSync:PST_OUTCOME|ok=' +
                succeeded +
                '|err=' +
                (outcome == null || outcome.error == null ? 'null' : outcome.error.abbreviate(1800))
        );
        if (!succeeded) {
            throw new RLM_FavoriteService.FavoriteConfigurationException(
                'The platform did not add the Favorite products to the quote. ' +
                'Ask an administrator to check the debug log for the rejected request.'
            );
        }
    }

    /**
     * Marks this quote's run as Running, or refuses when another run started in the last
     * RUN_STALE_MINUTES minutes. A quote whose platform save is still pending also refuses:
     * that save may still be adding lines; this check runs as the user, before the row is
     * touched. The row logic lives in RunRowStore. Returns the token that identifies this
     * run on the row.
     */
    @TestVisible
    private static String beginRun(Id quoteId) {
        try {
            Integer staleMinutes = staleMinutesOverride == null ? RUN_STALE_MINUTES : staleMinutesOverride;
            if (pendingTrackerCount(quoteId) > 0) {
                throw new RLM_FavoriteService.FavoriteConfigurationException(ALREADY_RUNNING_MESSAGE);
            }
            String runToken = String.valueOf(Crypto.getRandomLong());
            new RunRowStore().markRunning(quoteId, runToken, staleMinutes);
            return runToken;
        } catch (RLM_FavoriteService.FavoriteConfigurationException e) {
            throw e;
        } catch (RunStoreException e) {
            throw e;
        } catch (DmlException e) {
            if (e.getDmlType(0) == StatusCode.DUPLICATE_VALUE) {
                throw new RLM_FavoriteService.FavoriteConfigurationException(ALREADY_RUNNING_MESSAGE);
            }
            System.debug(LoggingLevel.ERROR, 'Unable to record the run state: ' + e.getMessage());
            throw new RLM_FavoriteService.FavoriteConfigurationException(ADD_PRODUCTS_FAILED_MESSAGE);
        } catch (Exception e) {
            System.debug(LoggingLevel.ERROR, 'Unable to record the run state: ' + e.getMessage());
            throw new RLM_FavoriteService.FavoriteConfigurationException(ADD_PRODUCTS_FAILED_MESSAGE);
        }
    }

    /** Platform trackers of this quote that have not finished; PST trackers carry the quote in ReferenceEntityId. */
    private static Integer pendingTrackerCount(Id quoteId) {
        if (pendingTrackerCountOverride != null) {
            return pendingTrackerCountOverride;
        }
        return [
            SELECT COUNT()
            FROM AsyncOperationTracker
            WHERE ReferenceEntityId = :quoteId
            AND Status NOT IN ('Completed', 'Failed', 'Failure', 'Canceled')
            WITH USER_MODE
        ];
    }

    /**
     * Confirms, as the running user, that the quote may be edited, and only then records it
     * as checked. This is the only code that fills checkedQuotes.
     */
    @TestVisible
    private static void requireEditAccess(Id quoteId) {
        if (quoteId != null && checkedQuotes.contains(quoteId)) {
            return;
        }
        RLM_FavoriteService.assertCanEdit(quoteId);
        checkedQuotes.add(quoteId);
    }

    private static void requireChecked(Id quoteId) {
        if (quoteId == null || !checkedQuotes.contains(quoteId)) {
            throw new RunStoreException('The run row was reached for a quote whose edit access was not checked.');
        }
    }

    /**
     * The only code that reads or writes the run row, in system mode. It runs without
     * sharing because the row is bookkeeping for the run lock: the object is Private and
     * ungranted, so no user reads or edits another user's run state, and the store acts
     * only for a quote the caller's own user-mode check has passed in this transaction.
     */
    @TestVisible
    private without sharing class RunRowStore {
        /**
         * Marks the quote's run Running, or refuses when a Running row is newer than the
         * stale cutoff. FOR UPDATE makes a second request wait until the first commits, so
         * it sees Running. On a quote with no row yet the query locks nothing, so the first
         * row is inserted, never upserted: a second request that finds no row fails on the
         * unique RLM_Quote_Id__c, even if the first has committed, rather than taking that
         * row over. An existing row is updated in place. A row with no status means no run.
         */
        @TestVisible
        public void markRunning(Id quoteId, String token, Integer staleMinutes) {
            requireChecked(quoteId);
            String quoteIdText = String.valueOf(quoteId);
            Datetime cutoff = Datetime.now().addMinutes(-staleMinutes);
            Id lockedRowId = null;
            List<RLM_Add_Products_Run__c> existingRows = new List<RLM_Add_Products_Run__c>();
            if (ignoreExistingRunRow != true) {
                existingRows = [
                    SELECT Id, RLM_Status__c, LastModifiedDate
                    FROM RLM_Add_Products_Run__c
                    WHERE RLM_Quote_Id__c = :quoteIdText
                    FOR UPDATE
                ];
            }
            for (RLM_Add_Products_Run__c row : existingRows) {
                if (row.RLM_Status__c == 'Running' && row.LastModifiedDate > cutoff) {
                    throw new RLM_FavoriteService.FavoriteConfigurationException(ALREADY_RUNNING_MESSAGE);
                }
                lockedRowId = row.Id;
            }
            RLM_Add_Products_Run__c running = new RLM_Add_Products_Run__c(
                RLM_Status__c = 'Running',
                RLM_Last_Error__c = null,
                RLM_Run_Token__c = token
            );
            if (lockedRowId == null) {
                running.RLM_Quote_Id__c = quoteIdText;
                insert running;
            } else {
                running.Id = lockedRowId;
                update running;
            }
        }

        /**
         * Writes a run's final state while the quote's row still carries the token; with
         * onlyIfRunning the row must also still be Running.
         */
        @TestVisible
        public void settle(Id quoteId, String token, String status, String error, Boolean onlyIfRunning) {
            requireChecked(quoteId);
            String quoteIdText = String.valueOf(quoteId);
            List<RLM_Add_Products_Run__c> rows = [
                SELECT Id, RLM_Status__c, RLM_Run_Token__c
                FROM RLM_Add_Products_Run__c
                WHERE RLM_Quote_Id__c = :quoteIdText
                LIMIT 1
                FOR UPDATE
            ];
            if (rows.isEmpty() || rows[0].RLM_Run_Token__c != token) {
                System.debug(LoggingLevel.WARN, 'Run state not written: the quote\'s run row belongs to another run.');
                return;
            }
            if (onlyIfRunning == true && rows[0].RLM_Status__c != 'Running') {
                return;
            }
            update new RLM_Add_Products_Run__c(Id = rows[0].Id, RLM_Status__c = status, RLM_Last_Error__c = error);
        }
    }

    /**
     * Quote existence, type, read and edit access, the Favorite's certification and the
     * line ceiling, checked before any run row is written.
     */
    private static RLM_FavoriteService.ValidationContext validateBeforeRun(
        Id quoteId,
        Integer targetCount,
        String favoriteDeveloperName
    ) {
        try {
            RLM_FavoriteService.ValidationContext context =
                RLM_FavoriteService.validateForQuote(quoteId, favoriteDeveloperName);
            RLM_FavoriteService.assertCapacity(context, targetCount);
            requireEditAccess(quoteId);
            return context;
        } catch (RLM_FavoriteService.FavoriteConfigurationException e) {
            throw e;
        } catch (Exception e) {
            System.debug(LoggingLevel.ERROR, 'Unable to validate the Favorite run: ' + e.getMessage() + '\n' + e.getStackTraceString());
            throw new RLM_FavoriteService.FavoriteConfigurationException(ADD_PRODUCTS_FAILED_MESSAGE);
        }
    }

    private static AuraHandledException handled(String message) {
        AuraHandledException e = new AuraHandledException(message);
        e.setMessage(message);
        return e;
    }

    private static Id parseQuoteId(String headerId) {
        try {
            return String.isBlank(headerId) ? null : (Id) headerId;
        } catch (Exception e) {
            return null;
        }
    }
}