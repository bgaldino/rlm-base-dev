/**
 * Adds a certified Favorite's products to a quote through one Place Sales Transaction call.
 *
 * Known limit: a quote's run row is the lock that keeps two runs from overlapping, and a
 * Running row older than RUN_STALE_MINUTES counts as abandoned, so the next run takes it
 * over. A queued run that waits longer than that in the queue before it starts loses its
 * lock: a second run may start meanwhile, and both then check the line limit against the
 * same line count.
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
    /** Test seam: when set, beginRun treats a quote as having no run row, as a request that lost the race sees it. */
    @TestVisible private static Boolean ignoreExistingRunRow = false;
    /** Test seam: replaces RUN_STALE_MINUTES (a row's LastModifiedDate cannot be set in a test). */
    @TestVisible private static Integer staleMinutesOverride;

    public class Input {
        @InvocableVariable(required=true)
        public String headerId;

        @InvocableVariable(required=true)
        public Integer targetCount;

        @InvocableVariable(required=false)
        public Integer startLineCount;

        @InvocableVariable(required=false)
        public String favoriteDeveloperName;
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
        beginRun(quoteId);
        runAddProductsSync(in0, true);
    }

    /**
     * Aura/LWC entry: one queueable keeps browser request short; queueable still runs one full-target PST.
     */
    @AuraEnabled
    public static void kickoffAddProductsAsync(Id quoteId, Integer targetCount, Integer startLineCount) {
        kickoffFavoriteAsync(quoteId, targetCount, startLineCount, RLM_FavoriteService.DEFAULT_FAVORITE);
    }

    public static void kickoffFavoriteAsync(
        Id quoteId,
        Integer targetCount,
        Integer startLineCount,
        String favoriteDeveloperName
    ) {
        if (quoteId == null) {
            throw handled('A valid quote Id is required.');
        }
        try {
            RLM_FavoriteService.validateRequestedCount(targetCount);
            validateBeforeRun(quoteId, targetCount, favoriteDeveloperName);
            enqueueValidatedFavorite(
                quoteId,
                targetCount,
                startLineCount,
                favoriteDeveloperName
            );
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
        Integer startLineCount,
        String favoriteDeveloperName
    ) {
        beginRun(quoteId);
        Input in0 = new Input();
        in0.headerId = (String) quoteId;
        in0.targetCount = targetCount;
        in0.startLineCount = startLineCount;
        in0.favoriteDeveloperName = favoriteDeveloperName;

        return System.enqueueJob(new AddProductsQueueable(in0));
    }

    public class AddProductsQueueable implements Queueable, Database.AllowsCallouts {
        private final Input payload;

        public AddProductsQueueable(Input payload) {
            this.payload = payload;
        }

        public void execute(QueueableContext context) {
            System.attachFinalizer(new AddProductsFinalizer(payload == null ? null : payload.headerId));
            runAddProductsSync(payload, false);
        }
    }

    /**
     * A governor limit (CPU, heap) ends the job without reaching the catch in
     * runAddProductsSync, which would leave the run marked Running until it goes stale.
     * The finalizer runs after the job ends and marks such a run Failed.
     */
    public class AddProductsFinalizer implements Finalizer {
        private final String headerId;

        public AddProductsFinalizer(String headerId) {
            this.headerId = headerId;
        }

        public void execute(FinalizerContext context) {
            if (context.getResult() == ParentJobResult.SUCCESS) {
                return;
            }
            System.debug(LoggingLevel.ERROR, 'Add Products job ended before it finished: ' + context.getException());
            markUnfinishedRunFailed(parseQuoteId(headerId));
        }
    }

    @TestVisible
    private static void markUnfinishedRunFailed(Id quoteId) {
        if (quoteId == null) {
            return;
        }
        try {
            RLM_Add_Products_Run__c row = new RLM_Add_Products_Run__c(
                RLM_Quote_Id__c = String.valueOf(quoteId),
                RLM_Status__c = 'Failed',
                RLM_Last_Error__c = ADD_PRODUCTS_FAILED_MESSAGE
            );
            upsert as user row RLM_Add_Products_Run__c.RLM_Quote_Id__c;
        } catch (Exception ignored) {
            System.debug(LoggingLevel.WARN, 'Unable to mark an unfinished run Failed: ' + ignored.getMessage());
        }
    }

    /**
     * Runs one validated Favorite inside the shared Setup Quote Queueable.
     * The caller owns orchestration and settlement, so this method does not
     * enqueue a nested job.
     */
    public static void executeValidatedFavoriteNow(
        Id quoteId,
        Integer targetCount,
        Integer startLineCount,
        String favoriteDeveloperName
    ) {
        RLM_FavoriteService.validateRequestedCount(targetCount);
        validateBeforeRun(quoteId, targetCount, favoriteDeveloperName);
        beginRun(quoteId);
        Input payload = new Input();
        payload.headerId = String.valueOf(quoteId);
        payload.targetCount = targetCount;
        payload.startLineCount = startLineCount;
        payload.favoriteDeveloperName = favoriteDeveloperName;
        runAddProductsSync(payload, true);
    }

    /**
     * One PST graph for the full targetCount, already checked for range and capacity.
     */
    private static void runAddProductsSync(Input in0, Boolean rethrowFailure) {
        Id quoteId = parseQuoteId(in0 == null ? null : in0.headerId);
        try {
            runAddProductsSyncUnsafe(in0);
            if (quoteId != null) {
                try {
                    RLM_Add_Products_Run__c row = new RLM_Add_Products_Run__c(
                        RLM_Quote_Id__c = String.valueOf(quoteId),
                        RLM_Status__c = 'Completed'
                    );
                    upsert as user row RLM_Add_Products_Run__c.RLM_Quote_Id__c;
                } catch (Exception ignored) {
                    System.debug(LoggingLevel.WARN, 'Unable to persist Setup Quote completion: ' + ignored.getMessage());
                }
            }
        } catch (Exception e) {
            if (quoteId != null) {
                System.debug(LoggingLevel.ERROR, 'Setup Quote Add Products failed: ' + e.getMessage() + '\n' + e.getStackTraceString());
                try {
                    RLM_Add_Products_Run__c row = new RLM_Add_Products_Run__c(
                        RLM_Quote_Id__c = String.valueOf(quoteId),
                        RLM_Status__c = 'Failed',
                        RLM_Last_Error__c = e instanceof RLM_FavoriteService.FavoriteConfigurationException
                            ? e.getMessage()
                            : ADD_PRODUCTS_FAILED_MESSAGE
                    );
                    upsert as user row RLM_Add_Products_Run__c.RLM_Quote_Id__c;
                } catch (Exception ignored) {
                    System.debug(LoggingLevel.WARN, 'Unable to persist Setup Quote failure: ' + ignored.getMessage());
                }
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
     * RUN_STALE_MINUTES minutes: two requests at once would each pass the line-limit check
     * against the same line count. FOR UPDATE makes a second request wait until the first
     * commits, so it sees Running. On a quote with no row yet the query locks nothing, so
     * the first row is inserted, never upserted: a second request that finds no row either
     * fails on the unique RLM_Quote_Id__c or, if the first has committed, still fails there
     * rather than taking that row over; both are reported the same way. An existing row is
     * updated, not deleted: the object is Public Read/Write, so any user who can run a
     * Favorite can edit a row another user's run left behind, but only its owner could
     * delete it. A row with no status means no run.
     */
    @TestVisible
    private static void beginRun(Id quoteId) {
        try {
            String quoteIdText = String.valueOf(quoteId);
            Integer staleMinutes = staleMinutesOverride == null ? RUN_STALE_MINUTES : staleMinutesOverride;
            Datetime cutoff = Datetime.now().addMinutes(-staleMinutes);
            Id lockedRowId = null;
            List<RLM_Add_Products_Run__c> existingRows = new List<RLM_Add_Products_Run__c>();
            if (ignoreExistingRunRow != true) {
                existingRows = [
                    SELECT Id, RLM_Status__c, LastModifiedDate
                    FROM RLM_Add_Products_Run__c
                    WHERE RLM_Quote_Id__c = :quoteIdText
                    WITH USER_MODE
                    FOR UPDATE
                ];
            }
            for (RLM_Add_Products_Run__c row : existingRows) {
                if (row.RLM_Status__c == 'Running' && row.LastModifiedDate > cutoff) {
                    throw new RLM_FavoriteService.FavoriteConfigurationException(ALREADY_RUNNING_MESSAGE);
                }
                lockedRowId = row.Id;
            }
            writeRunningRow(quoteIdText, lockedRowId);
        } catch (RLM_FavoriteService.FavoriteConfigurationException e) {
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

    /**
     * Marks the quote's run Running: updates the row beginRun locked, or inserts the first
     * row when it locked none, so a row another request committed in between fails with
     * DUPLICATE_VALUE instead of being taken over.
     */
    @TestVisible
    private static void writeRunningRow(String quoteIdText, Id lockedRowId) {
        RLM_Add_Products_Run__c row = new RLM_Add_Products_Run__c(
            RLM_Status__c = 'Running',
            RLM_Last_Error__c = null,
            RLM_State_JSON__c = null
        );
        if (lockedRowId == null) {
            row.RLM_Quote_Id__c = quoteIdText;
            insert as user row;
        } else {
            row.Id = lockedRowId;
            update as user row;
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