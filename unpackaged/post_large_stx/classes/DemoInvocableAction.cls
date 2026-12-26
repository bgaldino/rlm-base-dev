public with sharing class DemoInvocableAction {
    @TestVisible private static Boolean bypassQueueableExecutionForTests = false;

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
        Input in0 = inputs[0];
        if (String.isBlank(in0.headerId) || in0.targetCount == null || in0.targetCount <= 0) {
            return;
        }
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
            throw new AuraHandledException('quoteId and targetCount are required.');
        }
        try {
            RLM_FavoriteService.validateForQuote(quoteId, favoriteDeveloperName);
        } catch (RLM_FavoriteService.FavoriteConfigurationException e) {
            throw new AuraHandledException(e.getMessage());
        }
        enqueueValidatedFavorite(
            quoteId,
            targetCount,
            startLineCount,
            showTimerBanner,
            favoriteDeveloperName
        );
    }

    public static Id enqueueValidatedFavorite(
        Id quoteId,
        Integer targetCount,
        Integer startLineCount,
        Boolean showTimerBanner,
        String favoriteDeveloperName
    ) {
        String quoteIdText = String.valueOf(quoteId);
        delete as user [
            SELECT Id
            FROM Add_Products_Run__c
            WHERE Quote_Id__c = :quoteIdText
            WITH USER_MODE
        ];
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
            if (bypassQueueableExecutionForTests) return;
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
        String quoteIdText = String.valueOf(quoteId);
        delete as user [
            SELECT Id
            FROM Add_Products_Run__c
            WHERE Quote_Id__c = :quoteIdText
            WITH USER_MODE
        ];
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
        } catch (Exception e) {
            if (quoteId != null) {
                try {
                    QuoteSessionTimerSeedService.clearSeed(quoteId);
                } catch (Exception ignored) {
                    System.debug(LoggingLevel.WARN, 'Unable to clear failed Setup Quote timer seed: ' + ignored.getMessage());
                }
                try {
                    upsert as user new Add_Products_Run__c(
                        Quote_Id__c = String.valueOf(quoteId),
                        Status__c = 'Failed',
                        Last_Error__c = e.getMessage()
                    ) Quote_Id__c;
                } catch (Exception ignored) {
                    System.debug(LoggingLevel.WARN, 'Unable to persist Setup Quote failure: ' + ignored.getMessage());
                }
            }
            if (rethrowFailure == true) {
                throw e;
            }
        }
    }

    private static void runAddProductsSyncUnsafe(Input in0) {
        Integer target = in0.targetCount;
        if (target == null || String.isBlank(in0.headerId)) {
            return;
        }

        target = Math.max(1, Math.min(target, 5000));

        Id quoteId = parseQuoteId(in0.headerId);

        RLM_FavoriteService.ValidationContext favoriteContext;
        if (quoteId != null) {
            favoriteContext = RLM_FavoriteService.validateForQuote(quoteId, in0.favoriteDeveloperName);
            Integer existingLineCount = favoriteContext.existingLineCount;
            Boolean isLargeDeal = favoriteContext.isLargeDeal;
            if (
                existingLineCount + target > RLM_FavoriteService.LARGE_DEAL_COUNT_THRESHOLD &&
                isLargeDeal != true
            ) {
                throw new RLM_FavoriteService.FavoriteConfigurationException(
                    'Favorite would exceed the 2,000-line standard quote limit. ' +
                    'Mark the quote as Large Deal in the Set Up Quote builder, then run this Favorite again. ' +
                    'Current lines: ' + existingLineCount +
                    ', requested: ' + target + '.'
                );
            }
            if (
                isLargeDeal == true &&
                existingLineCount + target > RLM_FavoriteService.LARGE_DEAL_QUOTE_LINE_LIMIT
            ) {
                throw new RLM_FavoriteService.FavoriteConfigurationException(
                    'Favorite would exceed the certified ' +
                    RLM_FavoriteService.LARGE_DEAL_QUOTE_LINE_LIMIT +
                    '-line Large Deal quote capacity. Current lines: ' +
                    existingLineCount +
                    ', requested: ' +
                    target +
                    '. Request fewer lines or use a different quote.'
                );
            }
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

        System.debug(
            LoggingLevel.INFO,
            'DemoInvocableAction.runAddProductsSync:PST_OUTCOME|ok=' +
                (resp != null && resp.isSuccess) +
                '|err=' +
                (resp == null ? 'null' : String.valueOf(resp.errorResponse).abbreviate(1800))
        );
    }

    private static Id parseQuoteId(String headerId) {
        try {
            return String.isBlank(headerId) ? null : (Id) headerId;
        } catch (Exception e) {
            return null;
        }
    }
}