@IsTest
private class RLM_SetUpQuoteAsyncServiceTest {
    private static final String OK_REPLY = '{"success":true,"quoteId":null,"errorMessage":null}';
    private static final String LOCK_REPLY = '{"success":false,"errorMessage":"UNABLE_TO_LOCK_ROW: unable to obtain exclusive access"}';
    private static final String SECRET_REPLY = '{"success":false,"errorMessage":"platform secret text 4711"}';

    private class Fixture {
        public Account account;
        public Opportunity opportunity;
        public Quote quote;
        public PricebookEntry pbe;
        public String favorite;
    }

    /** Stands in for the Set Up Quote service; can add lines to the quote as a batch's save would. */
    private class StubBatches implements RLM_SetUpQuoteAsyncService.BatchGateway {
        public List<String> replies = new List<String>();
        public Integer calls = 0;
        public Integer linesPerCall = 0;
        public Fixture target;
        public String runStatusAtSubmit;

        public String submit(String inputJson) {
            calls++;
            List<RLM_Setup_Quote_Run__c> runs = [SELECT RLM_Status__c FROM RLM_Setup_Quote_Run__c WITH SYSTEM_MODE ORDER BY CreatedDate DESC LIMIT 1];
            runStatusAtSubmit = runs.isEmpty() ? null : runs[0].RLM_Status__c;
            if (linesPerCall > 0 && target != null) {
                addLines(target, linesPerCall);
            }
            return replies.isEmpty() ? OK_REPLY : replies.remove(0);
        }
    }

    /** Stands in for the Large Deal patch; by default the quote then reads as a Large Deal. */
    private class StubPatcher implements RLM_SetUpQuoteAsyncService.LargeDealPatcher {
        public Integer calls = 0;
        public Boolean takesEffect = true;

        public void patch(Id quoteId) {
            calls++;
            if (takesEffect) {
                RLM_SetUpQuoteRunStore.largeDealOverride = true;
            }
        }
    }

    /** Stands in for the platform save a Favorite run makes; adds the lines a save would. */
    private class StubPst implements RLM_FavoriteInvocable.PstGateway {
        public Boolean succeed = true;
        public Integer calls = 0;
        public Integer lines = 0;
        public Fixture target;

        public RLM_FavoriteInvocable.PstOutcome place(RLM_PSTAddPayloadRequest request) {
            calls++;
            if (succeed && lines > 0 && target != null) {
                addLines(target, lines);
            }
            return new RLM_FavoriteInvocable.PstOutcome(succeed, succeed ? null : 'rejected by the platform');
        }
    }

    // ---- fixtures ----

    private static Fixture buildFixture(String favorite, Boolean largeDeal) {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 product = new Product2(Name = favorite + ' Product', ProductCode = favorite, IsActive = true);
        insert product;
        PricebookEntry pbe = new PricebookEntry(Pricebook2Id = priceBookId, Product2Id = product.Id, UnitPrice = 1, IsActive = true);
        insert pbe;
        Account account = new Account(Name = favorite + ' Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = favorite + ' Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30),
            Pricebook2Id = priceBookId
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = favorite + ' Quote',
            Pricebook2Id = priceBookId,
            OpportunityId = opportunity.Id,
            Status = 'Draft'
        );
        insert quoteRow;
        if (largeDeal) {
            quoteRow.put('IsLargeDeal', true);
            update quoteRow;
        }
        RLM_FavoriteService.Recipe recipe = new RLM_FavoriteService.Recipe();
        recipe.version = 1;
        recipe.priceBookId = String.valueOf(priceBookId);
        recipe.currencyCode = UserInfo.getDefaultCurrency();
        RLM_FavoriteService.SingleRule single = new RLM_FavoriteService.SingleRule();
        single.pbeId = String.valueOf(pbe.Id);
        single.sellingModel = 'OneTime';
        recipe.singleProducts = new List<RLM_FavoriteService.SingleRule>{ single };
        RLM_FavoriteService.recipeOverrides.put(favorite, recipe);

        Fixture result = new Fixture();
        result.account = account;
        result.opportunity = opportunity;
        result.quote = quoteRow;
        result.pbe = pbe;
        result.favorite = favorite;
        return result;
    }

    private static void addLines(Fixture f, Integer count) {
        List<QuoteLineItem> lines = new List<QuoteLineItem>();
        for (Integer i = 0; i < count; i++) {
            lines.add(new QuoteLineItem(
                QuoteId = f.quote.Id,
                PricebookEntryId = f.pbe.Id,
                Product2Id = f.pbe.Product2Id,
                Quantity = 1,
                UnitPrice = 1
            ));
        }
        insert lines;
    }

    /** No waiting in a test: a batch settles as soon as the platform's records say so. */
    private static void fastSettle() {
        RLM_SetUpQuoteAsyncService.graceSecondsOverride = 0;
        RLM_SetUpQuoteAsyncService.quietSecondsOverride = 0;
        // A fresh quote's default calculation status must not decide whether a batch has settled.
        RLM_SetUpQuoteRunStore.calculationStatusOverride = 'CompletedWithPricing';
    }

    private static RLM_SetUpQuoteAsyncService.RunPlan plan(String mode, Id quoteId, Integer startingLines, List<Integer> deltas) {
        RLM_SetUpQuoteAsyncService.RunPlan result = new RLM_SetUpQuoteAsyncService.RunPlan();
        result.version = 1;
        result.mode = mode;
        result.quoteId = String.valueOf(quoteId);
        result.startingLineCount = startingLines;
        result.preserveStandardQuote = false;
        result.batches = new List<RLM_SetUpQuoteAsyncService.BatchPlan>();
        Integer total = startingLines;
        for (Integer delta : deltas) {
            RLM_SetUpQuoteAsyncService.BatchPlan batch = new RLM_SetUpQuoteAsyncService.BatchPlan();
            batch.kind = 'SETUP';
            batch.inputJson = inputFor(quoteId, '"batch":' + result.batches.size());
            batch.expectedLineDelta = delta;
            batch.expectedLineRemoval = 0;
            batch.expectedGroupCount = 0;
            result.batches.add(batch);
            total += delta;
        }
        result.expectedLineCount = total;
        return result;
    }

    private static String inputFor(Id quoteId, String extraMembers) {
        return '{"quoteId":"' + quoteId + '"' + (String.isBlank(extraMembers) ? '' : ',' + extraMembers) + '}';
    }

    private static RLM_SetUpQuoteAsyncService.RunPlan favoritePlan(Fixture f, Integer target) {
        RLM_SetUpQuoteAsyncService.RunPlan result = plan('FAVORITE', f.quote.Id, 0, new List<Integer>{ target });
        result.batches[0].kind = 'FAVORITE';
        result.batches[0].inputJson = null;
        result.batches[0].favoriteDeveloperName = f.favorite;
        result.batches[0].targetCount = target;
        return result;
    }

    private static Map<String, Object> env(String body) {
        return (Map<String, Object>) JSON.deserializeUntyped(body);
    }

    private static Map<String, Object> start(RLM_SetUpQuoteAsyncService.RunPlan p) {
        return env(RLM_SetUpQuoteAsyncService.startRun(JSON.serialize(p)));
    }

    private static RLM_Setup_Quote_Run__c runRow(Id runId) {
        return [
            SELECT Id, RLM_Quote_Id__c, RLM_Mode__c, RLM_Status__c, RLM_Current_Batch__c,
                RLM_Last_Error__c, RLM_State_JSON__c, RLM_Payload_Content_Version_Id__c,
                RLM_Persisted_Line_Count__c
            FROM RLM_Setup_Quote_Run__c
            WHERE Id = :runId
            WITH SYSTEM_MODE
        ];
    }

    private static String statusOf(Id runId) {
        return String.valueOf(env(RLM_SetUpQuoteAsyncService.continueRun(runId)).get('status'));
    }

    private static void assertRefused(RLM_SetUpQuoteAsyncService.RunPlan p, String fragment) {
        try {
            RLM_SetUpQuoteAsyncService.validatePlan(p);
            System.assert(false, 'Expected the plan to be refused: ' + fragment);
        } catch (RLM_SetUpQuoteAsyncService.RunException expected) {
            System.assert(expected.getMessage().contains(fragment), expected.getMessage());
        }
    }

    private static User userWithoutQuoteAccess() {
        List<Profile> profiles = [SELECT Id FROM Profile WHERE Name = 'Minimum Access - Salesforce' LIMIT 1];
        System.assert(!profiles.isEmpty(), 'This test needs the Minimum Access - Salesforce profile (a profile without Quote access).');
        User reader = new User(
            Alias = 'rlmsqna',
            Email = 'rlm.sq.no.access@example.com',
            EmailEncodingKey = 'UTF-8',
            LastName = 'Sq No Access',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            ProfileId = profiles[0].Id,
            TimeZoneSidKey = 'America/Los_Angeles',
            Username = 'rlm.sq.no.access.' + String.valueOf(Crypto.getRandomInteger()) + '@example.com'
        );
        System.runAs(new User(Id = UserInfo.getUserId())) {
            insert reader;
        }
        return reader;
    }

    /** A user whose only run access is the shipped RLM_LargeSalesTransaction set. */
    private static User sellerWithTheSet() {
        List<Profile> profiles = [SELECT Id, Name FROM Profile WHERE Name IN ('Standard User', 'Minimum Access - Salesforce')];
        List<PermissionSet> shipped = [SELECT Id FROM PermissionSet WHERE Name = 'RLM_LargeSalesTransaction' LIMIT 1];
        System.assertEquals(1, shipped.size(), 'The RLM_LargeSalesTransaction permission set must be deployed with these classes.');
        System.assert(!profiles.isEmpty(), 'This test needs a Standard User or Minimum Access - Salesforce profile.');
        Profile chosen = profiles[0];
        for (Profile candidate : profiles) {
            if (candidate.Name == 'Minimum Access - Salesforce') {
                chosen = candidate;
            }
        }
        User seller = new User(
            Alias = 'rlmsqsl',
            Email = 'rlm.sq.seller@example.com',
            EmailEncodingKey = 'UTF-8',
            LastName = 'Sq Seller',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            ProfileId = chosen.Id,
            TimeZoneSidKey = 'America/Los_Angeles',
            Username = 'rlm.sq.seller.' + String.valueOf(Crypto.getRandomInteger()) + '@example.com'
        );
        System.runAs(new User(Id = UserInfo.getUserId())) {
            insert seller;
            insert new PermissionSetAssignment(AssigneeId = seller.Id, PermissionSetId = shipped[0].Id);
        }
        return seller;
    }

    // ---- plan limits ----

    @IsTest
    static void aPlanBeyondTheBatchCeilingsIsRefused() {
        Fixture f = buildFixture('SqLimits', false);
        assertRefused(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 2001 }), '2000');
        assertRefused(plan('CSV', f.quote.Id, 0, new List<Integer>{ 4001 }), '4000');
        // 16,000 lines in CSV batches of 4,000 pass each batch ceiling but not the quote's.
        assertRefused(plan('CSV', f.quote.Id, 0, new List<Integer>{ 4000, 4000, 4000, 4000 }), '15000');
        assertRefused(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 2000, 2000, 1001 }), '5000');
        // The same plan is accepted at the ceilings.
        RLM_SetUpQuoteAsyncService.validatePlan(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 2000, 2000, 1000 }));
        RLM_SetUpQuoteAsyncService.validatePlan(plan('CSV', f.quote.Id, 0, new List<Integer>{ 4000, 4000, 4000, 3000 }));
    }

    @IsTest
    static void aManualPlanWithUngroupedProductsStopsOneLineEarlier() {
        Fixture f = buildFixture('SqUngrouped', false);
        RLM_SetUpQuoteAsyncService.RunPlan p = plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 2000, 2000, 1000 });
        p.batches[0].inputJson = inputFor(f.quote.Id, '"ungroupedProductCount":3');
        assertRefused(p, '4999');
        p.batches[2].expectedLineDelta = 999;
        p.expectedLineCount = 4999;
        RLM_SetUpQuoteAsyncService.validatePlan(p);
    }

    @IsTest
    static void aStandardQuoteCsvHoldsFewerThanFiveHundredLines() {
        Fixture f = buildFixture('SqStandardCsv', false);
        RLM_SetUpQuoteAsyncService.RunPlan p = plan('CSV', f.quote.Id, 0, new List<Integer>{ 500 });
        p.preserveStandardQuote = true;
        assertRefused(p, '500');
        p.batches[0].expectedLineDelta = 499;
        p.expectedLineCount = 499;
        RLM_SetUpQuoteAsyncService.validatePlan(p);
        // Keeping the quote standard is a CSV option only.
        RLM_SetUpQuoteAsyncService.RunPlan manual = plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 5 });
        manual.preserveStandardQuote = true;
        assertRefused(manual, 'not valid');
    }

    @IsTest
    static void aMalformedOrUnsupportedPlanIsRefused() {
        Fixture f = buildFixture('SqMalformed', false);
        assertRefused(plan('REPEAT_BUY', f.quote.Id, 0, new List<Integer>{ 1 }), 'Repeat Buy');
        assertRefused(plan('SOMETHING', f.quote.Id, 0, new List<Integer>{ 1 }), 'not valid');
        RLM_SetUpQuoteAsyncService.RunPlan noQuote = plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 1 });
        noQuote.quoteId = null;
        assertRefused(noQuote, 'valid quote Id');
        RLM_SetUpQuoteAsyncService.RunPlan notAQuote = plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 1 });
        notAQuote.quoteId = String.valueOf(f.account.Id);
        assertRefused(notAQuote, 'valid quote Id');
        RLM_SetUpQuoteAsyncService.RunPlan wrongTotal = plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 1 });
        wrongTotal.expectedLineCount = 7;
        assertRefused(wrongTotal, 'not valid');
        RLM_SetUpQuoteAsyncService.RunPlan twoFavorites = favoritePlan(f, 2);
        twoFavorites.batches.add(twoFavorites.batches[0]);
        assertRefused(twoFavorites, 'not valid');
        // A batch must name the run's quote and carry no create, Repeat Buy or delete request.
        for (String extra : new List<String>{
            '"isCreate":true', '"repeatBuyAssignmentsJson":"[{}]"', '"groupsToDeleteJson":"[\\"x\\"]"'
        }) {
            RLM_SetUpQuoteAsyncService.RunPlan carrying = plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 1 });
            carrying.batches[0].inputJson = inputFor(f.quote.Id, extra);
            assertRefused(carrying, 'not valid');
        }
        RLM_SetUpQuoteAsyncService.RunPlan otherQuote = plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 1 });
        otherQuote.batches[0].inputJson = inputFor(f.account.Id, null);
        assertRefused(otherQuote, 'not valid');
        RLM_SetUpQuoteAsyncService.RunPlan unnamed = plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 1 });
        unnamed.batches[0].inputJson = '{"batch":0}';
        assertRefused(unnamed, 'not valid');
        RLM_SetUpQuoteAsyncService.RunPlan notJson = plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 1 });
        notJson.batches[0].inputJson = 'not json';
        assertRefused(notJson, 'not valid');
        RLM_SetUpQuoteAsyncService.RunPlan noInput = plan('CSV', f.quote.Id, 0, new List<Integer>{ 1 });
        noInput.batches[0].inputJson = null;
        assertRefused(noInput, 'not valid');
        System.assertEquals(false, env(RLM_SetUpQuoteAsyncService.startRun('not json')).get('success'));
        System.assertEquals(false, env(RLM_SetUpQuoteAsyncService.startRun(null)).get('success'));
    }

    @IsTest
    static void aRunWhoseQuoteLinesChangedIsRefusedAndLeavesNothing() {
        Fixture f = buildFixture('SqStartCount', false);
        RLM_SetUpQuoteAsyncService.batchGateway = new StubBatches();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();

        Map<String, Object> started = start(plan('MANUAL', f.quote.Id, 5, new List<Integer>{ 1 }));

        System.assertEquals(false, started.get('success'));
        System.assert(String.valueOf(started.get('errorMessage')).contains('lines changed'));
        System.assertEquals(0, [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WITH SYSTEM_MODE]);
    }

    // ---- the batch lifecycle ----

    @IsTest
    static void aManualRunSubmitsAndSettlesEachBatchAndDeletesItsPlan() {
        Fixture f = buildFixture('SqManual', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        StubPatcher patcher = new StubPatcher();
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = patcher;

        Map<String, Object> started = start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0, 0 }));

        System.assertEquals(true, started.get('success'), String.valueOf(started));
        System.assertEquals('Queued', started.get('status'));
        System.assertEquals(2, started.get('totalBatches'));
        System.assertEquals(1, patcher.calls, 'The quote is marked Large Deal before the first batch.');
        System.assertEquals(true, started.get('largeDealUpgradePending'));
        System.assertEquals(false, started.get('favoriteLargeDealUpgradePending'), 'The Favorite flag is for Favorite runs.');
        Id runId = (Id) started.get('runId');
        System.assert(String.isNotBlank(runRow(runId).RLM_Payload_Content_Version_Id__c));

        System.assertEquals('Waiting', statusOf(runId));
        System.assertEquals(1, batches.calls);
        System.assertEquals('Queued', statusOf(runId), 'The first batch settled; the second is due.');
        System.assertEquals(1, runRow(runId).RLM_Current_Batch__c.intValue());
        System.assertEquals('Waiting', statusOf(runId));
        Map<String, Object> done = env(RLM_SetUpQuoteAsyncService.continueRun(runId));

        System.assertEquals('Completed', done.get('status'));
        System.assertEquals(true, done.get('terminal'));
        System.assertEquals(2, batches.calls);
        RLM_Setup_Quote_Run__c row = runRow(runId);
        System.assertEquals(null, row.RLM_Payload_Content_Version_Id__c);
        System.assertEquals(0, [SELECT COUNT() FROM ContentDocument WHERE Title LIKE 'Set Up Quote run plan%']);
        // A finished run is not advanced again.
        System.assertEquals('Completed', statusOf(runId));
        System.assertEquals(2, batches.calls);
    }

    @IsTest
    static void aBatchThatSavedItsLinesCompletesTheRun() {
        Fixture f = buildFixture('SqLines', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        batches.target = f;
        batches.linesPerCall = 2;
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 2 })).get('runId');

        System.assertEquals('Waiting', statusOf(runId));
        Map<String, Object> done = env(RLM_SetUpQuoteAsyncService.continueRun(runId));

        System.assertEquals('Completed', done.get('status'), String.valueOf(done));
        System.assertEquals(2, done.get('persistedLineCount'));
    }

    @IsTest
    static void aCsvMayExpandAboveItsEstimateButAManualRunMayNot() {
        Fixture csv = buildFixture('SqCsvMore', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        batches.target = csv;
        batches.linesPerCall = 3;
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id csvRun = (Id) start(plan('CSV', csv.quote.Id, 0, new List<Integer>{ 2 })).get('runId');
        System.assertEquals('Waiting', statusOf(csvRun));
        System.assertEquals('Completed', statusOf(csvRun));

        Fixture manual = buildFixture('SqManualMore', false);
        batches.target = manual;
        Id manualRun = (Id) start(plan('MANUAL', manual.quote.Id, 0, new List<Integer>{ 2 })).get('runId');
        System.assertEquals('Waiting', statusOf(manualRun));
        Map<String, Object> failed = env(RLM_SetUpQuoteAsyncService.continueRun(manualRun));
        System.assertEquals('Failed', failed.get('status'));
        System.assert(String.valueOf(failed.get('errorMessage')).contains('3 lines'), String.valueOf(failed));
    }

    @IsTest
    static void aCsvIntoTheQuotesOwnGroupCompletesWithoutAddingAGroup() {
        Fixture f = buildFixture('SqCsvSameGroup', false);
        insert new QuoteLineGroup(QuoteId = f.quote.Id, Name = 'Group A', SortOrder = 1);
        fastSettle();
        StubBatches batches = new StubBatches();
        batches.target = f;
        batches.linesPerCall = 2;
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        // The file's rows go into the group the quote already has, so the group count stays at one.
        RLM_SetUpQuoteAsyncService.RunPlan same = plan('CSV', f.quote.Id, 0, new List<Integer>{ 2 });
        same.batches[0].expectedGroupCount = 1;
        Id runId = (Id) start(same).get('runId');
        System.assertEquals('Waiting', statusOf(runId));
        Map<String, Object> done = env(RLM_SetUpQuoteAsyncService.continueRun(runId));
        System.assertEquals('Completed', done.get('status'), String.valueOf(done));

        // Control: a run told to expect one group more than the quote holds fails once it is quiet.
        Fixture other = buildFixture('SqCsvOneGroupMore', false);
        insert new QuoteLineGroup(QuoteId = other.quote.Id, Name = 'Group A', SortOrder = 1);
        batches.target = other;
        RLM_SetUpQuoteAsyncService.RunPlan more = plan('CSV', other.quote.Id, 0, new List<Integer>{ 2 });
        more.batches[0].expectedGroupCount = 2;
        Id moreRun = (Id) start(more).get('runId');
        System.assertEquals('Waiting', statusOf(moreRun));
        Map<String, Object> failed = env(RLM_SetUpQuoteAsyncService.continueRun(moreRun));
        System.assertEquals('Failed', failed.get('status'), String.valueOf(failed));
        System.assert(String.valueOf(failed.get('errorMessage')).contains('at least 2 groups'), String.valueOf(failed));
    }

    @IsTest
    static void aPartlySavedCsvFailsEvenAboveItsEstimate() {
        Fixture f = buildFixture('SqCsvPartial', false);
        fastSettle();
        RLM_SetUpQuoteRunStore.calculationStatusOverride = 'PartialSaveSuccess';
        StubBatches batches = new StubBatches();
        batches.target = f;
        batches.linesPerCall = 3;
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(plan('CSV', f.quote.Id, 0, new List<Integer>{ 2 })).get('runId');

        System.assertEquals('Waiting', statusOf(runId));
        Map<String, Object> failed = env(RLM_SetUpQuoteAsyncService.continueRun(runId));

        System.assertEquals('Failed', failed.get('status'), 'A partial save must not complete the run.');
        System.assert(String.valueOf(failed.get('errorMessage')).contains('error log'), String.valueOf(failed));
        System.assert(String.valueOf(failed.get('errorMessage')).contains('stay on the quote'), String.valueOf(failed));
        System.assertEquals(null, runRow(runId).RLM_Payload_Content_Version_Id__c);
        System.assertEquals(3, runRow(runId).RLM_Persisted_Line_Count__c, 'A failed run records the lines the platform saved.');
        System.assertEquals(3, failed.get('persistedLineCount'));
    }

    @IsTest
    static void aQuoteWithNoPriceBookGetsTheStandardOneWhenARunStarts() {
        Fixture f = buildFixture('SqNoBook', false);
        fastSettle();
        f.quote.Pricebook2Id = null;
        update f.quote;
        RLM_SetUpQuoteAsyncService.batchGateway = new StubBatches();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();

        Map<String, Object> started = start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 1 }));

        System.assertEquals(true, started.get('success'), String.valueOf(started));
        System.assertEquals(
            Test.getStandardPricebookId(),
            [SELECT Pricebook2Id FROM Quote WHERE Id = :f.quote.Id].Pricebook2Id,
            'A quote with no price book is given the standard one.'
        );
    }

    @IsTest
    static void calculationStatusesAreBucketed() {
        // Every Quote.CalculationStatus value in the 264 picklist, by bucket.
        List<String> failed = new List<String>{
            'TaxCalculationFailed', 'PriceCalculationFailed', 'SaveFailedOrIncomplete', 'QuoteRequestPartiallySaved',
            'QuoteRequestFailed', 'ConfigurationFailed', 'ReconciliationFailed', 'GroupRampConfigurationFailed',
            'ImportQLIFailed', 'PstBaseStepFailed', 'PartialSaveSuccess', 'ARCStepFailed', 'CloneFailed'
        };
        List<String> unsettled = new List<String>{
            'TaxCalculationWaiting', 'TaxCalculationInProcess', 'PriceCalculationQueued', 'PriceCalculationInProgress',
            'Saving', 'ConfigurationInProgress', 'ReconciliationInProgress', 'QueuedForConfiguration',
            'QueuedForPricingAndSaving', 'QueuedForPricing', 'QueuedForSaving', 'ImportQLIInProgress',
            'ContextHydrationInProgress', 'QueuedForARC', 'ARCInProgress', 'QueuedForClone', 'CloneInProgress'
        };
        List<String> settled = new List<String>{
            null, 'NotStarted', 'TaxCalculationSuccess', 'CompletedWithoutPricing', 'CompletedWithPricing',
            'CompletedWithTax', 'ImportQLISuccess'
        };
        for (String status : failed) {
            System.assert(RLM_SetUpQuoteRunStore.isCalculationFailed(status), status + ' is a failure.');
            System.assert(!RLM_SetUpQuoteRunStore.isCalculationUnsettled(status), status + ' has settled.');
        }
        for (String status : unsettled) {
            System.assert(RLM_SetUpQuoteRunStore.isCalculationUnsettled(status), status + ' is still running.');
            System.assert(!RLM_SetUpQuoteRunStore.isCalculationFailed(status), status + ' is not a failure.');
        }
        for (String status : settled) {
            System.assert(!RLM_SetUpQuoteRunStore.isCalculationFailed(status), status + ' is not a failure.');
            System.assert(!RLM_SetUpQuoteRunStore.isCalculationUnsettled(status), status + ' has settled.');
        }
        // A value the org's picklist holds but no bucket names (a later release adds one) fails here.
        Set<String> named = new Set<String>(failed);
        named.addAll(unsettled);
        named.addAll(settled);
        for (Schema.PicklistEntry entry : Schema.SObjectType.Quote.fields.CalculationStatus.getPicklistValues()) {
            System.assert(named.contains(entry.getValue()), entry.getValue() + ' needs a bucket in this test and in the run store.');
        }
    }

    @IsTest
    static void aShortfallFailsTheRunAndDeletesItsPlan() {
        Fixture f = buildFixture('SqShort', false);
        fastSettle();
        RLM_SetUpQuoteAsyncService.batchGateway = new StubBatches();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 2 })).get('runId');

        System.assertEquals('Waiting', statusOf(runId));
        Map<String, Object> failed = env(RLM_SetUpQuoteAsyncService.continueRun(runId));

        System.assertEquals('Failed', failed.get('status'));
        System.assert(String.valueOf(failed.get('errorMessage')).contains('expected 2 lines'), String.valueOf(failed));
        System.assertEquals(null, runRow(runId).RLM_Payload_Content_Version_Id__c);
        System.assertEquals('Failed', statusOf(runId), 'A failed run stays failed.');
    }

    @IsTest
    static void aRejectedBatchFailsTheRunWithoutEchoingThePlatformText() {
        Fixture f = buildFixture('SqRejected', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        batches.replies.add(SECRET_REPLY);
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');

        Map<String, Object> failed = env(RLM_SetUpQuoteAsyncService.continueRun(runId));

        System.assertEquals('Failed', failed.get('status'));
        String message = String.valueOf(failed.get('errorMessage'));
        System.assert(message.contains('Set Up Quote builder'), message);
        System.assert(!message.contains('4711'), 'The platform text must not reach the user.');
        System.assert(!String.valueOf(runRow(runId).RLM_Last_Error__c).contains('4711'));
    }

    @IsTest
    static void aRejectedBatchIsNeverSentAgain() {
        Fixture f = buildFixture('SqNoResend', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        batches.replies.add(LOCK_REPLY);
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');

        // Even a lock: a refused batch may already have saved part of its groups or lines.
        System.assertEquals('Failed', statusOf(runId));
        System.assertEquals('Failed', statusOf(runId));
        System.assertEquals(1, batches.calls);
    }

    @IsTest
    static void aBatchIsSentOnlyOnceTheRunIsWaiting() {
        Fixture f = buildFixture('SqClaim', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');

        RLM_SetUpQuoteAsyncService.Outcome sent = RLM_SetUpQuoteAsyncService.advance(runId, false);

        // A failure after the send leaves the run Waiting, never Queued to send the batch again.
        System.assertEquals('Waiting', batches.runStatusAtSubmit);
        System.assertEquals(true, sent.progressed);
        System.assertEquals('Waiting', runRow(runId).RLM_Status__c);
    }

    @IsTest
    static void aStandardQuoteCsvRunDoesNotMarkTheQuoteLargeDeal() {
        Fixture f = buildFixture('SqPreserve', false);
        fastSettle();
        StubPatcher patcher = new StubPatcher();
        RLM_SetUpQuoteAsyncService.batchGateway = new StubBatches();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = patcher;
        RLM_SetUpQuoteAsyncService.RunPlan p = plan('CSV', f.quote.Id, 0, new List<Integer>{ 0 });
        p.preserveStandardQuote = true;

        Map<String, Object> started = start(p);

        System.assertEquals(true, started.get('success'), String.valueOf(started));
        System.assertEquals(0, patcher.calls);
        System.assertEquals(false, started.get('largeDealUpgradePending'));
    }

    @IsTest
    static void aManualRunWaitsForTheLargeDealUpgradeBeforeItsFirstBatch() {
        Fixture f = buildFixture('SqManualGate', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        StubPatcher patcher = new StubPatcher();
        patcher.takesEffect = false;
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = patcher;
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');

        // The quote does not read as a Large Deal yet: nothing is submitted.
        System.assertEquals('Queued', statusOf(runId));
        System.assertEquals(0, batches.calls);

        // No async work was ever recorded; the gate opens as soon as the quote reads as a Large Deal.
        RLM_SetUpQuoteRunStore.largeDealOverride = true;
        System.assertEquals('Waiting', statusOf(runId));
        System.assertEquals(1, batches.calls);
    }

    @IsTest
    static void aLockedRunRowAnswersBusyRatherThanFailed() {
        System.assertEquals(true, RLM_SetUpQuoteAsyncService.isLockError(new QueryException('UNABLE_TO_LOCK_ROW: unable to obtain exclusive access')));
        System.assertEquals(false, RLM_SetUpQuoteAsyncService.isLockError(new QueryException('Something else broke')));
        Map<String, Object> busy = env(RLM_SetUpQuoteAsyncService.busyEnvelope(UserInfo.getUserId()));
        System.assertEquals(true, busy.get('success'));
        System.assertEquals(true, busy.get('busy'));
        System.assertEquals(false, busy.get('terminal'));
        System.assert(!busy.containsKey('status'), 'The browser keeps the status it already had.');
    }

    @IsTest
    static void aSecondRunOnAQuoteIsRefusedWhileOneIsActive() {
        Fixture f = buildFixture('SqConcurrent', false);
        RLM_SetUpQuoteAsyncService.batchGateway = new StubBatches();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Map<String, Object> first = start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 }));
        System.assertEquals(true, first.get('success'));

        Map<String, Object> second = start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 }));

        System.assertEquals(false, second.get('success'));
        System.assert(String.valueOf(second.get('errorMessage')).contains('still in progress'));
        System.assertEquals(1, [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WITH SYSTEM_MODE]);
        // A finished run does not hold the quote.
        Id firstId = (Id) first.get('runId');
        update as system new RLM_Setup_Quote_Run__c(Id = firstId, RLM_Status__c = 'Completed');
        System.assertEquals(true, start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('success'));
    }

    @IsTest
    static void getRunStatusReportsWithoutAdvancing() {
        Fixture f = buildFixture('SqStatus', false);
        StubBatches batches = new StubBatches();
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');

        Map<String, Object> status = env(RLM_SetUpQuoteAsyncService.getRunStatus(runId));

        System.assertEquals(true, status.get('success'));
        System.assertEquals('Queued', status.get('status'));
        System.assertEquals(String.valueOf(f.quote.Id), status.get('quoteId'));
        System.assertEquals('MANUAL', status.get('mode'));
        System.assertEquals(false, status.get('terminal'));
        System.assertEquals(0, batches.calls);
        for (String key : new List<String>{
            'busy', 'largeDealUpgradePending', 'runId', 'expectedLineCount', 'persistedLineCount', 'currentBatch', 'totalBatches',
            'errorMessage', 'startedAt', 'completedAt', 'favoriteLargeDealUpgradePending'
        }) {
            System.assert(status.containsKey(key), 'The envelope lacks ' + key);
        }
    }

    // ---- Favorite ----

    @IsTest
    static void aFavoriteRunIsPlacedByTheBackgroundStepsAndSettled() {
        System.assert(Schema.SObjectType.Quote.fields.getMap().containsKey('islargedeal'), 'This test needs the Quote.IsLargeDeal field.');
        Fixture f = buildFixture('SqFavorite', true);
        fastSettle();
        StubPst pst = new StubPst();
        pst.target = f;
        pst.lines = 3;
        RLM_FavoriteInvocable.pstGateway = pst;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();

        Map<String, Object> started = start(favoritePlan(f, 3));
        System.assertEquals(true, started.get('success'), String.valueOf(started));
        System.assertEquals(false, started.get('favoriteLargeDealUpgradePending'));
        Id runId = (Id) started.get('runId');

        // The browser alone never places a Favorite.
        System.assertEquals('Queued', statusOf(runId));
        System.assertEquals(0, pst.calls);

        // Step one: begin the run, which commits its row before the save.
        RLM_SetUpQuoteAsyncService.Outcome begun = RLM_SetUpQuoteAsyncService.advance(runId, true);
        System.assertEquals('Queued', begun.run.RLM_Status__c);
        System.assertEquals(true, begun.immediate);
        System.assertEquals(0, pst.calls);
        List<RLM_Add_Products_Run__c> favoriteRows = [SELECT RLM_Status__c, RLM_Run_Token__c FROM RLM_Add_Products_Run__c WITH SYSTEM_MODE];
        System.assertEquals(1, favoriteRows.size());
        System.assertEquals('Running', favoriteRows[0].RLM_Status__c);
        System.assert(runRow(runId).RLM_State_JSON__c.contains(favoriteRows[0].RLM_Run_Token__c), 'The run keeps the token it began with.');

        // Step two: place the lines.
        RLM_SetUpQuoteAsyncService.Outcome placed = RLM_SetUpQuoteAsyncService.advance(runId, true);
        System.assertEquals('Waiting', placed.run.RLM_Status__c);
        System.assertEquals(1, pst.calls);
        System.assertEquals('Accepted', [SELECT RLM_Status__c FROM RLM_Add_Products_Run__c WITH SYSTEM_MODE][0].RLM_Status__c);

        // Settle: the quote holds the lines.
        Map<String, Object> done = env(RLM_SetUpQuoteAsyncService.continueRun(runId));
        System.assertEquals('Completed', done.get('status'), String.valueOf(done));
        System.assertEquals(3, done.get('persistedLineCount'));
    }

    @IsTest
    static void aFavoriteRunWaitsForTheLargeDealUpgradeBeforeItBegins() {
        Fixture f = buildFixture('SqUpgrade', false);
        fastSettle();
        StubPst pst = new StubPst();
        StubPatcher patcher = new StubPatcher();
        patcher.takesEffect = false;
        RLM_FavoriteInvocable.pstGateway = pst;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = patcher;

        Map<String, Object> started = start(favoritePlan(f, 3));

        System.assertEquals(true, started.get('success'), String.valueOf(started));
        System.assertEquals(true, started.get('favoriteLargeDealUpgradePending'));
        System.assertEquals(1, patcher.calls);
        Id runId = (Id) started.get('runId');
        // The quote does not read as a Large Deal yet, so the gate is not open and nothing begins.
        RLM_SetUpQuoteAsyncService.Outcome waited = RLM_SetUpQuoteAsyncService.advance(runId, true);
        System.assertEquals('Queued', waited.run.RLM_Status__c);
        System.assertEquals(false, waited.immediate);
        System.assertEquals(0, pst.calls);
        System.assertEquals(0, [SELECT COUNT() FROM RLM_Add_Products_Run__c WITH SYSTEM_MODE]);
    }

    @IsTest
    static void aFavoriteRunBeginsOnceTheQuoteIsLargeDealEvenWithNoAsyncWorkRecorded() {
        Fixture f = buildFixture('SqUpgradeOpen', false);
        fastSettle();
        StubPst pst = new StubPst();
        RLM_FavoriteInvocable.pstGateway = pst;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(favoritePlan(f, 3)).get('runId');

        RLM_SetUpQuoteAsyncService.Outcome begun = RLM_SetUpQuoteAsyncService.advance(runId, true);

        System.assertEquals(true, begun.immediate, 'The gate passes with no tracker row.');
        System.assertEquals(0, pst.calls);
        System.assertEquals('Running', [SELECT RLM_Status__c FROM RLM_Add_Products_Run__c WITH SYSTEM_MODE][0].RLM_Status__c);
    }

    @IsTest
    static void aFavoriteWhoseRunRowWasTakenOverFailsWithoutPlacing() {
        System.assert(Schema.SObjectType.Quote.fields.getMap().containsKey('islargedeal'), 'This test needs the Quote.IsLargeDeal field.');
        Fixture f = buildFixture('SqFavTaken', true);
        fastSettle();
        StubPst pst = new StubPst();
        RLM_FavoriteInvocable.pstGateway = pst;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(favoritePlan(f, 3)).get('runId');
        RLM_SetUpQuoteAsyncService.advance(runId, true);
        RLM_Add_Products_Run__c favoriteRow = [SELECT Id FROM RLM_Add_Products_Run__c WITH SYSTEM_MODE][0];
        update as system new RLM_Add_Products_Run__c(Id = favoriteRow.Id, RLM_Run_Token__c = 'another-run');

        RLM_SetUpQuoteAsyncService.Outcome failed = RLM_SetUpQuoteAsyncService.advance(runId, true);

        System.assertEquals('Failed', failed.run.RLM_Status__c);
        System.assertEquals(0, pst.calls, 'A run that no longer holds the row places nothing.');
    }

    @IsTest
    static void aFavoriteThePlatformRejectsFailsTheRun() {
        System.assert(Schema.SObjectType.Quote.fields.getMap().containsKey('islargedeal'), 'This test needs the Quote.IsLargeDeal field.');
        Fixture f = buildFixture('SqFavReject', true);
        fastSettle();
        StubPst pst = new StubPst();
        pst.succeed = false;
        RLM_FavoriteInvocable.pstGateway = pst;
        Id runId = (Id) start(favoritePlan(f, 3)).get('runId');

        RLM_SetUpQuoteAsyncService.advance(runId, true);
        RLM_SetUpQuoteAsyncService.Outcome failed = RLM_SetUpQuoteAsyncService.advance(runId, true);

        System.assertEquals('Failed', failed.run.RLM_Status__c);
        System.assert(failed.run.RLM_Last_Error__c.contains('did not add'), failed.run.RLM_Last_Error__c);
        System.assertEquals('Failed', [SELECT RLM_Status__c FROM RLM_Add_Products_Run__c WITH SYSTEM_MODE][0].RLM_Status__c);
        System.assertEquals(null, runRow(runId).RLM_Payload_Content_Version_Id__c);
    }

    @IsTest
    static void aFavoriteThatIsNotCertifiedIsRefusedBeforeARunIsCreated() {
        Fixture f = buildFixture('SqFavUnknown', false);
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        RLM_SetUpQuoteAsyncService.RunPlan p = favoritePlan(f, 3);
        p.batches[0].favoriteDeveloperName = 'SqNotCertified';

        Map<String, Object> started = start(p);

        System.assertEquals(false, started.get('success'));
        System.assertEquals(0, [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WITH SYSTEM_MODE]);
        System.assertEquals(0, [SELECT COUNT() FROM ContentDocument WHERE Title LIKE 'Set Up Quote run plan%']);
    }

    // ---- the background job ----

    @IsTest
    static void theBackgroundJobAdvancesARun() {
        Fixture f = buildFixture('SqJob', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();

        Test.startTest();
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');
        Test.stopTest();

        System.assertEquals(1, batches.calls, 'The job submitted the batch.');
        System.assertEquals('Waiting', runRow(runId).RLM_Status__c);
    }

    @IsTest
    static void theBackgroundJobStopsQuietlyForARunItCannotFind() {
        Fixture f = buildFixture('SqJobGone', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        // Inserted directly: startRun would queue the run's own job, which Test.stopTest also runs.
        RLM_Setup_Quote_Run__c real = new RLM_Setup_Quote_Run__c(
            RLM_Quote_Id__c = f.quote.Id, RLM_Mode__c = 'MANUAL', RLM_Status__c = 'Queued');
        insert as system real;
        Id realRun = real.Id;

        Test.startTest();
        System.enqueueJob(new RLM_SetUpQuoteAsyncService.RunJob(f.account.Id, 0, null));
        Test.stopTest();

        // A job for an Id that is no run submits nothing and touches no run.
        System.assertEquals(0, batches.calls);
        System.assertEquals('Queued', runRow(realRun).RLM_Status__c);
        System.assertEquals(1, [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WITH SYSTEM_MODE]);
    }

    @IsTest
    static void theBuilderStartsANewJobForAFavoriteRunWhoseJobStopped() {
        Fixture f = buildFixture('SqRevive', false);
        fastSettle();
        RLM_FavoriteInvocable.pstGateway = new StubPst();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(favoritePlan(f, 3)).get('runId');
        System.assertEquals(1, liveJobs(), 'Starting the run queues its job.');
        for (AsyncApexJob job : [SELECT Id FROM AsyncApexJob WHERE ApexClass.Name = 'RLM_SetUpQuoteAsyncService' AND Status = 'Queued']) {
            System.abortJob(job.Id);
        }
        System.assertEquals(0, liveJobs());

        RLM_SetUpQuoteAsyncService.continueRun(runId);
        System.assertEquals(1, liveJobs(), 'The builder queued a new job.');
        RLM_SetUpQuoteAsyncService.continueRun(runId);
        System.assertEquals(1, liveJobs(), 'Not a second one while the first is queued.');
    }

    @IsTest
    static void theJobQueuesItselfAgainByWhetherTheRunMoved() {
        Fixture f = buildFixture('SqChain', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        StubPatcher patcher = new StubPatcher();
        patcher.takesEffect = false;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = patcher;
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');

        // Run in this transaction (not queued), so each job's own enqueue is observable.
        String queued = RLM_SetUpQuoteAsyncService.stepMark(runRow(runId));
        RLM_SetUpQuoteAsyncService.queuedAttempt = null;
        new RLM_SetUpQuoteAsyncService.RunJob(runId, 5, queued).execute(null);
        System.assertEquals(0, batches.calls, 'The quote is not a Large Deal yet.');
        System.assertEquals(6, RLM_SetUpQuoteAsyncService.queuedAttempt, 'A run that did not move uses up an attempt.');

        RLM_SetUpQuoteAsyncService.queuedAttempt = null;
        new RLM_SetUpQuoteAsyncService.RunJob(runId, RLM_SetUpQuoteAsyncService.MAX_JOB_ATTEMPTS, queued).execute(null);
        System.assertEquals(null, RLM_SetUpQuoteAsyncService.queuedAttempt, 'The last attempt queues no job.');

        RLM_SetUpQuoteAsyncService.queuedAttempt = null;
        new RLM_SetUpQuoteAsyncService.RunJob(runId, 5, 'Waiting:' + runRow(runId).RLM_Current_Batch__c).execute(null);
        System.assertEquals(1, RLM_SetUpQuoteAsyncService.queuedAttempt, 'A step the builder took starts the attempts again.');

        RLM_SetUpQuoteAsyncService.queuedAttempt = null;
        RLM_SetUpQuoteRunStore.largeDealOverride = true;
        new RLM_SetUpQuoteAsyncService.RunJob(runId, RLM_SetUpQuoteAsyncService.MAX_JOB_ATTEMPTS, queued).execute(null);
        System.assertEquals(1, batches.calls, 'The batch was sent.');
        System.assertEquals(1, RLM_SetUpQuoteAsyncService.queuedAttempt, 'A run that moved starts its attempts again.');
    }

    @IsTest
    static void anUnexpectedErrorEndsTheRunAndALockedRowDoesNot() {
        Fixture f = buildFixture('SqUnexpected', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        // Already a Large Deal: the run is not waiting for the upgrade.
        RLM_SetUpQuoteRunStore.largeDealOverride = true;
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');

        RLM_SetUpQuoteAsyncService.stepFailure = new StepException('UNABLE_TO_LOCK_ROW: the row is locked');
        Map<String, Object> busy = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteAsyncService.continueRun(runId));
        System.assertEquals(true, busy.get('busy'));
        System.assertEquals('Queued', runRow(runId).RLM_Status__c, 'A locked row leaves the run as it was.');

        RLM_SetUpQuoteAsyncService.stepFailure = new StepException('something the step did not expect');
        Map<String, Object> ended = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteAsyncService.continueRun(runId));
        RLM_Setup_Quote_Run__c failed = runRow(runId);
        System.assertEquals('Failed', failed.RLM_Status__c);
        System.assertEquals(0, batches.calls, 'Nothing was sent.');
        System.assertEquals(RLM_SetUpQuoteAsyncService.GENERIC_MESSAGE, ended.get('errorMessage'), 'The error text is not shown.');
        System.assertEquals(null, failed.RLM_Payload_Content_Version_Id__c, 'The stored plan is cleared.');
    }

    @IsTest
    static void anErrorWhileTheRunWaitsLeavesItWaiting() {
        Fixture f = buildFixture('SqWaitError', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        // Already a Large Deal: the run is not waiting for the upgrade.
        RLM_SetUpQuoteRunStore.largeDealOverride = true;
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');
        update as system new RLM_Setup_Quote_Run__c(Id = runId, RLM_Status__c = 'Waiting');

        RLM_SetUpQuoteAsyncService.stepFailure = new StepException('a read that failed');
        Map<String, Object> answer = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteAsyncService.continueRun(runId));

        System.assertEquals(false, answer.get('success'));
        System.assertEquals(RLM_SetUpQuoteAsyncService.GENERIC_MESSAGE, answer.get('errorMessage'));
        System.assertEquals('Waiting', runRow(runId).RLM_Status__c, 'The run waits on and is tried again.');
        System.assertEquals(0, batches.calls);

        // Past the wait's time limit the same error ends the run.
        Map<String, Object> state = (Map<String, Object>) JSON.deserializeUntyped(runRow(runId).RLM_State_JSON__c);
        state.put('submittedAt', Datetime.now().addHours(-2));
        update as system new RLM_Setup_Quote_Run__c(Id = runId, RLM_State_JSON__c = JSON.serialize(state));
        RLM_SetUpQuoteAsyncService.stepFailure = new StepException('a read that failed');
        RLM_SetUpQuoteAsyncService.continueRun(runId);
        System.assertEquals('Failed', runRow(runId).RLM_Status__c);
    }

    @IsTest
    static void anErrorWhileTheUpgradeIsPendingLeavesTheRunQueued() {
        Fixture f = buildFixture('SqUpgradeError', false);
        fastSettle();
        StubBatches batches = new StubBatches();
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        StubPatcher patcher = new StubPatcher();
        patcher.takesEffect = false;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = patcher;
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');

        RLM_SetUpQuoteAsyncService.stepFailure = new StepException('a read that failed');
        RLM_SetUpQuoteAsyncService.continueRun(runId);

        System.assertEquals('Queued', runRow(runId).RLM_Status__c, 'The run still waits for the upgrade.');
        System.assertEquals(0, batches.calls);

        // Past the upgrade's time limit the same error ends the run.
        Map<String, Object> state = (Map<String, Object>) JSON.deserializeUntyped(runRow(runId).RLM_State_JSON__c);
        state.put('upgradeSubmittedAt', Datetime.now().addMinutes(-11));
        update as system new RLM_Setup_Quote_Run__c(Id = runId, RLM_State_JSON__c = JSON.serialize(state));
        RLM_SetUpQuoteAsyncService.stepFailure = new StepException('a read that failed');
        RLM_SetUpQuoteAsyncService.continueRun(runId);
        System.assertEquals('Failed', runRow(runId).RLM_Status__c);
    }

    private class StepException extends Exception {}

    private static Integer liveJobs() {
        return [
            SELECT COUNT() FROM AsyncApexJob
            WHERE ApexClass.Name = 'RLM_SetUpQuoteAsyncService' AND Status IN ('Holding', 'Queued', 'Preparing', 'Processing')
        ];
    }

    @IsTest
    static void aFavoriteDoesNotBeginWhenTheQuoteLinesChangedAfterTheStart() {
        System.assert(Schema.SObjectType.Quote.fields.getMap().containsKey('islargedeal'), 'This test needs the Quote.IsLargeDeal field.');
        Fixture f = buildFixture('SqFavChanged', true);
        fastSettle();
        StubPst pst = new StubPst();
        RLM_FavoriteInvocable.pstGateway = pst;
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(favoritePlan(f, 3)).get('runId');
        addLines(f, 1);

        RLM_SetUpQuoteAsyncService.Outcome failed = RLM_SetUpQuoteAsyncService.advance(runId, true);

        System.assertEquals('Failed', failed.run.RLM_Status__c);
        System.assert(failed.run.RLM_Last_Error__c.contains('lines changed'), failed.run.RLM_Last_Error__c);
        System.assertEquals(0, [SELECT COUNT() FROM RLM_Add_Products_Run__c WITH SYSTEM_MODE], 'The Favorite run was never begun.');
        System.assertEquals(0, pst.calls);
    }

    // ---- stored plans ----

    @IsTest
    static void cleanupTerminalStorageDeletesTheLeftoverPlansOfFinishedRuns() {
        Fixture f = buildFixture('SqCleanup', false);
        RLM_SetUpQuoteAsyncService.batchGateway = new StubBatches();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');
        System.assertEquals(0, RLM_SetUpQuoteAsyncService.cleanupTerminalStorage(), 'An active run keeps its plan.');
        update as system new RLM_Setup_Quote_Run__c(Id = runId, RLM_Status__c = 'Failed');

        System.assertEquals(1, RLM_SetUpQuoteAsyncService.cleanupTerminalStorage());

        System.assertEquals(null, runRow(runId).RLM_Payload_Content_Version_Id__c);
        System.assertEquals(0, [SELECT COUNT() FROM ContentDocument WHERE Title LIKE 'Set Up Quote run plan%']);
        System.assertEquals(0, RLM_SetUpQuoteAsyncService.cleanupTerminalStorage());
    }

    // ---- access ----

    @IsTest
    static void aUserWhoCannotEditTheQuoteCannotStartARunOrReachAnothersRun() {
        Fixture f = buildFixture('SqNoAccess', false);
        RLM_SetUpQuoteAsyncService.batchGateway = new StubBatches();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        Id runId = (Id) start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 })).get('runId');
        User reader = userWithoutQuoteAccess();
        // The start above checked this quote as the admin; nothing may carry over to the reader.
        RLM_SetUpQuoteRunStore.checkedQuotes.clear();

        System.runAs(reader) {
            Map<String, Object> refused = start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 }));
            System.assertEquals(false, refused.get('success'));
            Map<String, Object> read = env(RLM_SetUpQuoteAsyncService.getRunStatus(runId));
            System.assertEquals(false, read.get('success'));
            System.assertEquals(false, env(RLM_SetUpQuoteAsyncService.continueRun(runId)).get('success'));
        }

        System.assertEquals('Queued', runRow(runId).RLM_Status__c);
        System.assertEquals(1, [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WITH SYSTEM_MODE]);
    }

    @IsTest
    static void aSellerWithOnlyTheSetStartsAndReadsTheirOwnRunButNoOneElsesCan() {
        Fixture f = buildFixture('SqSeller', false);
        RLM_SetUpQuoteAsyncService.batchGateway = new StubBatches();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        User seller = sellerWithTheSet();
        // The seller must be able to edit the quote: it is shared through its parent, and the
        // Opportunity is Private, so the seller owns the Opportunity and Account.
        System.runAs(new User(Id = UserInfo.getUserId())) {
            f.opportunity.OwnerId = seller.Id;
            update f.opportunity;
            f.account.OwnerId = seller.Id;
            update f.account;
        }

        Id runId;
        System.runAs(seller) {
            Map<String, Object> started = start(plan('MANUAL', f.quote.Id, 0, new List<Integer>{ 0 }));
            System.assertEquals(true, started.get('success'), String.valueOf(started));
            runId = (Id) started.get('runId');
            // Starting read the quote's Large Deal flag and marked it, with no field grant for the flag.
            System.assertEquals(true, started.get('largeDealUpgradePending'));
            System.assertEquals('Queued', env(RLM_SetUpQuoteAsyncService.getRunStatus(runId)).get('status'));
            // The set grants read on the row's status and reason, not its payload pointer or state.
            List<RLM_Setup_Quote_Run__c> own = [SELECT RLM_Status__c, RLM_Last_Error__c FROM RLM_Setup_Quote_Run__c WHERE Id = :runId WITH USER_MODE];
            System.assertEquals(1, own.size());
            System.assertEquals('Waiting', statusOf(runId));
        }

        // Another user, even one who can edit the quote, neither reads nor advances the run.
        System.assertEquals(false, env(RLM_SetUpQuoteAsyncService.getRunStatus(runId)).get('success'));
        System.assertEquals(false, env(RLM_SetUpQuoteAsyncService.continueRun(runId)).get('success'));
        System.assertEquals('Waiting', runRow(runId).RLM_Status__c);
    }

    // ---- the store ----

    @IsTest
    static void theStoreRefusesAQuoteThatWasNotChecked() {
        Fixture f = buildFixture('SqStoreUnchecked', false);
        Boolean createRefused = false;
        try {
            RLM_SetUpQuoteRunStore.createRun(f.quote.Id, 'MANUAL', 0, '{}', null);
        } catch (RLM_SetUpQuoteRunStore.StoreException expected) {
            createRefused = true;
        }
        System.assert(createRefused, 'createRun must refuse a quote that was not checked.');
        Boolean settlementRefused = false;
        try {
            RLM_SetUpQuoteRunStore.readSettlement(f.quote.Id, null, false);
        } catch (RLM_SetUpQuoteRunStore.StoreException expected) {
            settlementRefused = true;
        }
        System.assert(settlementRefused, 'readSettlement must refuse a quote that was not checked.');
        Boolean flagRefused = false;
        try {
            RLM_SetUpQuoteRunStore.isLargeDeal(f.quote.Id);
        } catch (RLM_SetUpQuoteRunStore.StoreException expected) {
            flagRefused = true;
        }
        System.assert(flagRefused, 'isLargeDeal must refuse a quote that was not checked.');
        System.assertEquals(0, [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WITH SYSTEM_MODE]);
    }

    @IsTest
    static void aFinishedRunIsNeverRewrittenAndAStaleWriterWritesNothing() {
        Fixture f = buildFixture('SqStoreFinal', false);
        RLM_SetUpQuoteRunStore.requireEditAccess(f.quote.Id);
        RLM_Setup_Quote_Run__c created = RLM_SetUpQuoteRunStore.createRun(f.quote.Id, 'MANUAL', 4, '{}', null);
        RLM_Setup_Quote_Run__c run = RLM_SetUpQuoteRunStore.loadRun(created.Id, true);

        // A writer that expects another status writes nothing.
        run.RLM_Status__c = 'Waiting';
        System.assertEquals(false, RLM_SetUpQuoteRunStore.saveRun(run, 'Waiting', 0));
        System.assertEquals('Queued', runRow(created.Id).RLM_Status__c);
        // A writer that expects another batch writes nothing.
        System.assertEquals(false, RLM_SetUpQuoteRunStore.saveRun(run, 'Queued', 3));

        run.RLM_Status__c = 'Completed';
        System.assertEquals(true, RLM_SetUpQuoteRunStore.saveRun(run, 'Queued', 0));
        run.RLM_Status__c = 'Queued';
        System.assertEquals(false, RLM_SetUpQuoteRunStore.saveRun(run, 'Completed', 0));
        System.assertEquals('Completed', runRow(created.Id).RLM_Status__c);
    }

    @IsTest
    static void theSettlementReadsCountsOnly() {
        Fixture f = buildFixture('SqStoreSettle', false);
        addLines(f, 2);
        RLM_SetUpQuoteRunStore.requireEditAccess(f.quote.Id);

        RLM_SetUpQuoteRunStore.Settlement s = RLM_SetUpQuoteRunStore.readSettlement(f.quote.Id, Datetime.now().addMinutes(-5), true);

        System.assertEquals(2, s.lineCount);
        System.assertEquals(0, s.pendingCount);
        System.assertEquals(0, s.failedCount);
        System.assertEquals(0, s.errorCount);
    }

    @IsTest
    static void aCsvRowWithNoEntryInALaterBatchRefusesTheStartAndWritesNothing() {
        Fixture f = buildFixture('SqCsvLaterRow', false);
        StubBatches batches = new StubBatches();
        RLM_SetUpQuoteAsyncService.batchGateway = batches;
        StubPatcher patcher = new StubPatcher();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = patcher;
        RLM_SetUpQuoteAsyncService.RunPlan p = plan('CSV', f.quote.Id, 0, new List<Integer>{ 1, 1 });
        p.batches[0].inputJson = inputFor(f.quote.Id, '"csvImportLineItemsJson":'
            + JSON.serialize('[{"path":null,"productIdentifier":"SqCsvLaterRow","quantity":1}]'));
        p.batches[1].inputJson = inputFor(f.quote.Id, '"csvImportLineItemsJson":'
            + JSON.serialize('[{"path":null,"productIdentifier":"SQ-NO-SUCH-ROW","quantity":1}]'));
        Integer versionsBefore = [SELECT COUNT() FROM ContentVersion];

        Map<String, Object> refused = start(p);

        System.assertEquals(false, refused.get('success'), String.valueOf(refused));
        System.assert(String.valueOf(refused.get('errorMessage')).contains('SQ-NO-SUCH-ROW'), String.valueOf(refused));
        System.assertEquals(0, [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WITH SYSTEM_MODE], 'no run is created');
        System.assertEquals(versionsBefore, [SELECT COUNT() FROM ContentVersion], 'no plan file is saved');
        System.assertEquals(0, patcher.calls, 'the quote is not marked Large Deal');
        System.assertEquals(0, batches.calls, 'no batch is sent');

        // Control: when every batch's rows have an entry, the run starts.
        p.batches[1].inputJson = p.batches[0].inputJson;
        Map<String, Object> started = start(p);
        System.assertEquals(true, started.get('success'), String.valueOf(started));
    }

    private static String strictRows(List<String> codes, String modelType) {
        List<Object> rows = new List<Object>();
        for (String code : codes) {
            rows.add(new Map<String, Object>{ 'portableVersion' => 2, 'productIdentifier' => code, 'sellingModelType' => modelType, 'quantity' => '1' });
        }
        return JSON.serialize(JSON.serialize(rows));
    }

    @IsTest
    static void theStartCheckCountsRepeatedRowsAndNumbersThemAcrossBatches() {
        Fixture f = buildFixture('SqCsvRepeat', false);
        RLM_SetUpQuoteAsyncService.batchGateway = new StubBatches();
        RLM_SetUpQuoteAsyncService.largeDealPatcher = new StubPatcher();
        RLM_SetUpQuoteAsyncService.RunPlan p = plan('CSV', f.quote.Id, 0, new List<Integer>{ 1, 2 });
        p.batches[0].inputJson = inputFor(f.quote.Id, '"csvImportLineItemsJson":' + strictRows(new List<String>{ 'SQ-NOPE-A' }, 'OneTime'));
        p.batches[1].inputJson = inputFor(f.quote.Id, '"csvImportLineItemsJson":' + strictRows(new List<String>{ 'SQ-NOPE-B', 'SQ-NOPE-B' }, 'OneTime'));

        String message = String.valueOf(start(p).get('errorMessage'));
        System.assert(message.contains('No active product matches the identifier (3 rows, first at row 1: \'SQ-NOPE-A\')'), message);

        // A row of the second batch is numbered after the rows of the first.
        p.batches[1].inputJson = inputFor(f.quote.Id, '"csvImportLineItemsJson":' + strictRows(new List<String>{ 'SQ-NOPE-A', 'SQ-NOPE-A' }, 'Monthly'));
        message = String.valueOf(start(p).get('errorMessage'));
        System.assert(message.contains('Selling model type must be OneTime, Evergreen or TermDefined (2 rows, first at row 2: \'SQ-NOPE-A\')'), message);
        System.assertEquals(0, [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WITH SYSTEM_MODE], 'no run is created');
    }
}
