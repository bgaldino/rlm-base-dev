public with sharing class DemoInvocableAction {
    private static final Integer RUN_STALE_MINUTES = 30;
    private static final String ADD_PRODUCTS_FAILED_MESSAGE =
        'Add Products failed. Ask an administrator to check the debug log.';

    public class Input {
        @InvocableVariable(required=true)
        public String headerId;

        @InvocableVariable(required=true)
        public Integer targetCount;

        @InvocableVariable(required=false)
        public Integer startLineCount;

        @InvocableVariable(required=false)
        public Boolean showTimerBanner;

        @InvocableVariable(required=false)
        public String favoriteDeveloperName;

        public Integer retryCount;
    }

    /**
     * Invocable entry: runs the full add in this transaction (one PST call for the entire clamped target).
     */
    @InvocableMethod(label='Add products to PST - Precision Fix')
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
        if (String.isBlank(in0.headerId) || in0.targetCount == null || in0.targetCount <= 0) {
            return;
        }
        Id quoteId = parseQuoteId(in0.headerId);
        if (quoteId == null) {
            throw new RLM_FavoriteService.FavoriteConfigurationException('A valid quote Id is required.');
        }
        beginRun(quoteId);
        runAddProductsSync(in0, true);
    }

    /**
     * Aura/LWC entry: one queueable keeps browser request short; queueable still runs one full-target PST.
     */
    @AuraEnabled
    public static void kickoffAddProductsAsync(Id quoteId, Integer targetCount, Integer startLineCount, Boolean showTimerBanner) {
        kickoffAddProductsAsync(quoteId, targetCount, startLineCount, showTimerBanner, RLM_FavoriteService.DEFAULT_FAVORITE);
    }

    public static void kickoffAddProductsAsync(
        Id quoteId,
        Integer targetCount,
        Integer startLineCount,
        Boolean showTimerBanner,
        String favoriteDeveloperName
    ) {
        if (quoteId == null || targetCount == null || targetCount <= 0) {
            throw handled('quoteId and targetCount are required.');
        }
        if (targetCount > RLM_FavoriteService.MAX_COUNT) {
            throw handled('Favorite count must be between 1 and ' + RLM_FavoriteService.MAX_COUNT + '.');
        }
        try {
            RLM_FavoriteService.ValidationContext context =
                RLM_FavoriteService.validateForQuote(quoteId, favoriteDeveloperName);
            RLM_FavoriteService.assertCapacity(context, targetCount);
            enqueueValidatedFavorite(
                quoteId,
                targetCount,
                startLineCount,
                showTimerBanner,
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
        Boolean showTimerBanner,
        String favoriteDeveloperName
    ) {
        beginRun(quoteId);
        Input in0 = new Input();
        in0.headerId = (String) quoteId;
        in0.targetCount = targetCount;
        in0.startLineCount = startLineCount;
        in0.showTimerBanner = showTimerBanner;
        in0.favoriteDeveloperName = favoriteDeveloperName;
        in0.retryCount = 0;

        return System.enqueueJob(new AddProductsQueueable(in0));
    }

    public class AddProductsQueueable implements Queueable {
        private final Input payload;

        public AddProductsQueueable(Input payload) {
            this.payload = payload;
        }

        public void execute(QueueableContext context) {
            runAddProductsSync(payload, false);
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
        Boolean showTimerBanner,
        String favoriteDeveloperName
    ) {
        beginRun(quoteId);
        Input payload = new Input();
        payload.headerId = String.valueOf(quoteId);
        payload.targetCount = targetCount;
        payload.startLineCount = startLineCount;
        payload.showTimerBanner = showTimerBanner;
        payload.favoriteDeveloperName = favoriteDeveloperName;
        payload.retryCount = 0;
        runAddProductsSync(payload, true);
    }

    /**
     * One PST graph for the full targetCount (after clamp and capacity cap).
     */
    private static void runAddProductsSync(Input in0, Boolean rethrowFailure) {
        Id quoteId = parseQuoteId(in0 == null ? null : in0.headerId);
        try {
            runAddProductsSyncUnsafe(in0);
            if (quoteId != null) {
                try {
                    upsert as user new Add_Products_Run__c(
                        Quote_Id__c = String.valueOf(quoteId),
                        Status__c = 'Completed'
                    ) Quote_Id__c;
                } catch (Exception ignored) {
                    System.debug(LoggingLevel.WARN, 'Unable to persist Setup Quote completion: ' + ignored.getMessage());
                }
            }
        } catch (Exception e) {
            if (quoteId != null) {
                try {
                    QuoteSessionTimerSeedService.clearSeed(quoteId);
                } catch (Exception ignored) {
                    System.debug(LoggingLevel.WARN, 'Unable to clear failed Setup Quote timer seed: ' + ignored.getMessage());
                }
                System.debug(LoggingLevel.ERROR, 'Setup Quote Add Products failed: ' + e.getMessage() + '\n' + e.getStackTraceString());
                try {
                    upsert as user new Add_Products_Run__c(
                        Quote_Id__c = String.valueOf(quoteId),
                        Status__c = 'Failed',
                        Last_Error__c = e instanceof RLM_FavoriteService.FavoriteConfigurationException
                            ? e.getMessage()
                            : ADD_PRODUCTS_FAILED_MESSAGE
                    ) Quote_Id__c;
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
        Integer target = in0.targetCount;
        if (target == null || String.isBlank(in0.headerId)) {
            return;
        }

        target = Math.max(1, Math.min(target, RLM_FavoriteService.MAX_COUNT));

        Id quoteId = parseQuoteId(in0.headerId);
        if (quoteId == null) {
            throw new RLM_FavoriteService.FavoriteConfigurationException('A valid quote Id is required.');
        }

        RLM_FavoriteService.ValidationContext favoriteContext;
        if (quoteId != null) {
            favoriteContext = RLM_FavoriteService.validateForQuote(quoteId, in0.favoriteDeveloperName);
            RLM_FavoriteService.assertCapacity(favoriteContext, target);
        }

        if (quoteId != null) {
            if (in0.showTimerBanner == true) {
                QuoteSessionTimerSeedService.seed(
                    quoteId,
                    in0.startLineCount,
                    target,
                    'Set Up Quote'
                );
            } else if (in0.showTimerBanner == false) {
                QuoteSessionTimerSeedService.clearSeed(quoteId);
            }
        }

        RLM_FavoriteService.Recipe favoriteRecipe = favoriteContext != null
            ? favoriteContext.recipe
            : RLM_FavoriteService.resolveRecipe(in0.favoriteDeveloperName);
        RLM_FavoriteService.Allocation allocation = RLM_FavoriteService.allocate(target, favoriteRecipe);
        Map<String, Object> bundleMap = allocation.bundleIds;
        Map<String, Object> oneTimeMap = allocation.oneTimeIds;
        Map<String, Object> evergreenMap = allocation.evergreenIds;
        Map<String, Object> termedMap = allocation.termedIds;

        System.debug(
            LoggingLevel.INFO,
            'DemoInvocableAction.runAddProductsSync|target=' +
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

        PSTAddPayloadRequest requestPayload = PSTAddPayloadRequest.builder()
            .withHeaderType(PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId(in0.headerId)
            .withOneTimeIds(oneTimeMap)
            .withEvergreenIds(evergreenMap)
            .withTermedIds(termedMap)
            .withBundleIds(bundleMap)
            .withRunConfig(true)
            .withRunPricing(true)
            .withCurrencyCode(favoriteRecipe.currencyCode)
            .build();

        RevSalesTrxn.PlaceSalesTransactionResponse resp = PSTCreatePayloadAndRun.createPayloadAndCallPST(requestPayload);
        Boolean succeeded = resp != null && resp.isSuccess == true;

        System.debug(
            succeeded ? LoggingLevel.INFO : LoggingLevel.ERROR,
            'DemoInvocableAction.runAddProductsSync:PST_OUTCOME|ok=' +
                succeeded +
                '|err=' +
                (resp == null ? 'null' : String.valueOf(resp.errorResponse).abbreviate(1800))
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
     * against the same line count. The row is upserted, not deleted: the object is Public
     * Read/Write, so any user who can run a Favorite can edit a row another user's run left
     * behind, but only its owner could delete it. A row with no status means no run.
     */
    @TestVisible
    private static void beginRun(Id quoteId) {
        try {
            String quoteIdText = String.valueOf(quoteId);
            Datetime cutoff = Datetime.now().addMinutes(-RUN_STALE_MINUTES);
            for (Add_Products_Run__c row : [
                SELECT Status__c, LastModifiedDate
                FROM Add_Products_Run__c
                WHERE Quote_Id__c = :quoteIdText
                WITH USER_MODE
            ]) {
                if (row.Status__c == 'Running' && row.LastModifiedDate > cutoff) {
                    throw new RLM_FavoriteService.FavoriteConfigurationException(
                        'A Favorite is already running on this quote. Wait for it to finish, then run it again.'
                    );
                }
            }
            upsert as user new Add_Products_Run__c(
                Quote_Id__c = quoteIdText,
                Status__c = 'Running',
                Last_Error__c = null,
                State_JSON__c = null
            ) Quote_Id__c;
        } catch (RLM_FavoriteService.FavoriteConfigurationException e) {
            throw e;
        } catch (Exception e) {
            System.debug(LoggingLevel.ERROR, 'Unable to record the run state: ' + e.getMessage());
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