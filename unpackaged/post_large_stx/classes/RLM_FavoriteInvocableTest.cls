@IsTest
private class RLM_FavoriteInvocableTest {
    /** Stands in for the platform save, which a test cannot run. */
    private class StubGateway implements RLM_FavoriteInvocable.PstGateway {
        public Boolean succeed = true;
        public Boolean throwError = false;
        public Integer calls = 0;
        public RLM_PSTAddPayloadRequest last;
        /** When set, a later run takes this quote's row over while the save is in progress. */
        public Id supersedeQuoteId;

        public RLM_FavoriteInvocable.PstOutcome place(RLM_PSTAddPayloadRequest request) {
            calls++;
            last = request;
            if (supersedeQuoteId != null) {
                String supersededText = String.valueOf(supersedeQuoteId);
                RLM_Add_Products_Run__c taken = [
                    SELECT Id
                    FROM RLM_Add_Products_Run__c
                    WHERE RLM_Quote_Id__c = :supersededText
                ];
                taken.RLM_Status__c = 'Running';
                taken.RLM_Run_Token__c = SUCCESSOR_TOKEN;
                update taken;
            }
            if (throwError) {
                throw new CalloutException('simulated platform failure');
            }
            return new RLM_FavoriteInvocable.PstOutcome(succeed, succeed ? null : 'rejected by the platform');
        }
    }

    /** A FinalizerContext the test controls; a finalizer's context cannot be built any other way. */
    private class StubFinalizerContext implements System.FinalizerContext {
        private final ParentJobResult result;

        public StubFinalizerContext(ParentJobResult result) {
            this.result = result;
        }
        public Id getAsyncApexJobId() { return null; }
        public Exception getException() { return null; }
        public String getRequestId() { return null; }
        public ParentJobResult getResult() { return result; }
    }

    private static final String SUCCESSOR_TOKEN = 'successor-token';

    private class Fixture {
        public Account account;
        public Opportunity opportunity;
        public Quote quote;
        public PricebookEntry pbe;
        public String favorite;
    }

    /**
     * A quote on the Standard Price Book, one price book entry, and a Favorite recipe that
     * names them in the running user's currency.
     */
    private static Fixture buildFixture(String favorite, Boolean largeDeal) {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 product = new Product2(Name = favorite + ' Product', ProductCode = favorite, IsActive = true);
        insert product;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true
        );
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

    private static RLM_FavoriteInvocable.Input inputFor(Id quoteId, Integer count, String favorite) {
        RLM_FavoriteInvocable.Input input = new RLM_FavoriteInvocable.Input();
        input.headerId = String.valueOf(quoteId);
        input.targetCount = count;
        input.favoriteDeveloperName = favorite;
        return input;
    }

    /** Stands in for requireEditAccess on a quote Id that is not a real record. */
    private static void markChecked(String quoteIdText) {
        RLM_FavoriteInvocable.checkedQuotes.add(Id.valueOf(quoteIdText));
    }

    private static Integer runRows(Id quoteId) {
        String quoteIdText = String.valueOf(quoteId);
        return [SELECT COUNT() FROM RLM_Add_Products_Run__c WHERE RLM_Quote_Id__c = :quoteIdText];
    }

    private static RLM_Add_Products_Run__c runRow(Id quoteId) {
        String quoteIdText = String.valueOf(quoteId);
        return [
            SELECT RLM_Status__c, RLM_Last_Error__c, RLM_Run_Token__c
            FROM RLM_Add_Products_Run__c
            WHERE RLM_Quote_Id__c = :quoteIdText
        ];
    }

    @IsTest
    static void emptyInputDoesNothing() {
        Test.startTest();
        RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>());
        System.assertEquals(0, Limits.getQueueableJobs());
        Test.stopTest();
        System.assertEquals(0, [SELECT COUNT() FROM RLM_Add_Products_Run__c]);
    }

    @IsTest
    static void invalidInputIsRefusedBeforeAnyRun() {
        Map<String, String> expectedByCase = new Map<String, String>{
            'blank|5000' => 'valid quote Id',
            '0Q0000000000006CAA|0' => 'between 1 and 5000',
            '0Q0000000000006CAA|5001' => 'between 1 and 5000',
            '0Q0000000000006CAA|null' => 'between 1 and 5000'
        };
        Test.startTest();
        for (String key : expectedByCase.keySet()) {
            List<String> parts = key.split('\\|');
            RLM_FavoriteInvocable.Input input = new RLM_FavoriteInvocable.Input();
            input.headerId = parts[0] == 'blank' ? '' : parts[0];
            input.targetCount = parts[1] == 'null' ? null : Integer.valueOf(parts[1]);
            try {
                RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{ input });
                System.assert(false, 'Expected ' + key + ' to be refused.');
            } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
                System.assert(
                    expected.getMessage().contains(expectedByCase.get(key)),
                    key + ': ' + expected.getMessage()
                );
            }
        }
        System.assertEquals(0, Limits.getQueueableJobs());
        Test.stopTest();
        System.assertEquals(0, [SELECT COUNT() FROM RLM_Add_Products_Run__c]);
    }

    @IsTest
    static void synchronousFailureIsSurfacedToFlow() {
        // A recipe that resolves, so the failure comes from the missing quote and not from
        // a missing Favorite.
        RLM_FavoriteService.Recipe recipe = new RLM_FavoriteService.Recipe();
        recipe.priceBookId = '01s000000000001AAA';
        recipe.currencyCode = UserInfo.getDefaultCurrency();
        RLM_FavoriteService.SingleRule single = new RLM_FavoriteService.SingleRule();
        single.pbeId = '01u000000000001AAA';
        single.sellingModel = 'OneTime';
        recipe.singleProducts = new List<RLM_FavoriteService.SingleRule>{ single };
        RLM_FavoriteService.recipeOverrides.put('FlowFailureTest', recipe);

        String missingQuoteId = '0Q0000000000001CAA';
        RLM_FavoriteInvocable.Input input = new RLM_FavoriteInvocable.Input();
        input.headerId = missingQuoteId;
        input.targetCount = 1;
        input.favoriteDeveloperName = 'FlowFailureTest';

        try {
            RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{ input });
            System.assert(false, 'Expected quote validation to fail.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('do not have access to this quote'), expected.getMessage());
        }
        // The quote is checked before the run row is written, so a refused quote leaves none.
        System.assertEquals(0, runRows(Id.valueOf(missingQuoteId)));
    }

    @IsTest
    static void unfinishedQueueableRunIsMarkedFailed() {
        String quoteIdText = '0Q0000000000007CAA';
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Running',
            RLM_Run_Token__c = 'run-token'
        );

        // A null quote, a null token and another run's token write nothing.
        RLM_FavoriteInvocable.markUnfinishedRunFailed(null, 'run-token');
        RLM_FavoriteInvocable.markUnfinishedRunFailed(Id.valueOf(quoteIdText), null);
        RLM_FavoriteInvocable.markUnfinishedRunFailed(Id.valueOf(quoteIdText), 'other-token');
        System.assertEquals(
            'Running',
            [SELECT RLM_Status__c FROM RLM_Add_Products_Run__c WHERE RLM_Quote_Id__c = :quoteIdText].RLM_Status__c
        );

        RLM_FavoriteInvocable.markUnfinishedRunFailed(Id.valueOf(quoteIdText), 'run-token');

        RLM_Add_Products_Run__c row = [
            SELECT RLM_Status__c, RLM_Last_Error__c
            FROM RLM_Add_Products_Run__c
            WHERE RLM_Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Failed', row.RLM_Status__c);
        System.assert(row.RLM_Last_Error__c.startsWith('Add Products failed.'));
        System.assertEquals(1, [SELECT COUNT() FROM RLM_Add_Products_Run__c]);
    }

    @IsTest
    static void queueableFailureCommitsForStatusPolling() {
        Account account = new Account(Name = 'Queue Failure Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = 'Queue Failure Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = 'Queue Failure Quote',
            Pricebook2Id = Test.getStandardPricebookId(),
            OpportunityId = opportunity.Id,
            Status = 'Draft'
        );
        insert quoteRow;

        RLM_FavoriteInvocable.Input input = new RLM_FavoriteInvocable.Input();
        input.headerId = String.valueOf(quoteRow.Id);
        input.targetCount = 1;
        input.favoriteDeveloperName = 'MissingFavorite';
        RLM_FavoriteInvocable.requireEditAccess(quoteRow.Id);
        input.runToken = RLM_FavoriteInvocable.beginRun(quoteRow.Id).token;

        Test.startTest();
        System.enqueueJob(new RLM_FavoriteInvocable.AddProductsQueueable(input));
        Test.stopTest();

        RLM_Add_Products_Run__c failedRun = [
            SELECT RLM_Status__c, RLM_Last_Error__c
            FROM RLM_Add_Products_Run__c
            WHERE RLM_Quote_Id__c = :input.headerId
            LIMIT 1
        ];
        System.assertEquals('Failed', failedRun.RLM_Status__c);
        System.assert(failedRun.RLM_Last_Error__c.contains('seed_large_stx_favorites'));
    }

    // ---- a refused quote leaves no run row ----

    @IsTest
    static void aNonQuoteIdLeavesNoRunRow() {
        Account account = new Account(Name = 'Favorite Not A Quote');
        insert account;
        RLM_FavoriteInvocable.Input input = inputFor(account.Id, 1, 'Gold');

        try {
            RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{ input });
            System.assert(false, 'Expected an Account Id to be refused.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('valid quote Id'), expected.getMessage());
        }
        try {
            RLM_FavoriteInvocable.executeValidatedFavoriteNow(account.Id, 1, 'Gold');
            System.assert(false, 'Expected an Account Id to be refused.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('valid quote Id'), expected.getMessage());
        }
        try {
            RLM_FavoriteInvocable.kickoffFavoriteAsync(account.Id, 1, 'Gold');
            System.assert(false, 'Expected an Account Id to be refused.');
        } catch (AuraHandledException expected) {
            System.assert(expected.getMessage().contains('valid quote Id'), expected.getMessage());
        }
        System.assertEquals(0, [SELECT COUNT() FROM RLM_Add_Products_Run__c]);
    }

    /** A user on a profile without Quote access. */
    private static User userWithoutQuoteAccess() {
        List<Profile> profiles = [SELECT Id FROM Profile WHERE Name = 'Minimum Access - Salesforce' LIMIT 1];
        System.assert(!profiles.isEmpty(), 'This test needs the Minimum Access - Salesforce profile (a profile without Quote access).');
        User reader = new User(
            Alias = 'rlmnoac',
            Email = 'rlm.inv.no.access@example.com',
            EmailEncodingKey = 'UTF-8',
            LastName = 'Inv No Access',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            ProfileId = profiles[0].Id,
            TimeZoneSidKey = 'America/Los_Angeles',
            Username = 'rlm.inv.no.access.' + String.valueOf(Crypto.getRandomInteger()) + '@example.com'
        );
        System.runAs(new User(Id = UserInfo.getUserId())) {
            insert reader;
        }
        return reader;
    }

    @IsTest
    static void aQuoteTheUserCannotReadLeavesNoRunRow() {
        Fixture f = buildFixture('InvNoAccess', false);
        User reader = userWithoutQuoteAccess();

        System.runAs(reader) {
            try {
                RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
                    inputFor(f.quote.Id, 1, f.favorite)
                });
                System.assert(false, 'Expected a quote the user cannot read to be refused.');
            } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
                System.assertEquals('You do not have access to this quote.', expected.getMessage());
            }
        }
        System.assertEquals(0, runRows(f.quote.Id));
    }

    @IsTest
    static void aRefusedQuoteLeavesAnExistingRunRowUntouched() {
        Fixture f = buildFixture('InvNoAccessRow', false);
        String quoteIdText = String.valueOf(f.quote.Id);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Running',
            RLM_Run_Token__c = 'held-token'
        );
        User reader = userWithoutQuoteAccess();

        System.runAs(reader) {
            try {
                RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
                    inputFor(f.quote.Id, 1, f.favorite)
                });
                System.assert(false, 'Expected a quote the user cannot read to be refused.');
            } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
                System.assertEquals('You do not have access to this quote.', expected.getMessage());
            }
            // A finalizer for this quote writes nothing for a user who cannot edit it.
            new RLM_FavoriteInvocable.AddProductsFinalizer(quoteIdText, 'held-token', Datetime.now())
                .execute(new StubFinalizerContext(ParentJobResult.UNHANDLED_EXCEPTION));
        }

        System.assertEquals(1, runRows(f.quote.Id));
        RLM_Add_Products_Run__c row = runRow(f.quote.Id);
        System.assertEquals('Running', row.RLM_Status__c);
        System.assertEquals('held-token', row.RLM_Run_Token__c);
        System.assertEquals(null, row.RLM_Last_Error__c);
    }

    @IsTest
    static void theRunRowStoreRefusesAQuoteThatWasNotChecked() {
        String quoteIdText = '0Q0000000000020CAA';
        Id quoteId = Id.valueOf(quoteIdText);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Running',
            RLM_Run_Token__c = 'run-token'
        );
        RLM_FavoriteInvocable.RunRowStore store = new RLM_FavoriteInvocable.RunRowStore();

        Boolean markRefused = false;
        try {
            store.markRunning(quoteId, 'other-token', -1);
        } catch (RLM_FavoriteInvocable.RunStoreException expected) {
            markRefused = true;
        }
        System.assert(markRefused, 'markRunning must refuse a quote that was not checked.');

        Boolean settleRefused = false;
        try {
            store.settle(quoteId, 'run-token', 'Failed', 'x', null);
        } catch (RLM_FavoriteInvocable.RunStoreException expected) {
            settleRefused = true;
        }
        System.assert(settleRefused, 'settle must refuse a quote that was not checked.');

        Boolean outerRefused = false;
        try {
            RLM_FavoriteInvocable.markUnfinishedRunFailed(quoteId, 'run-token');
        } catch (RLM_FavoriteInvocable.RunStoreException expected) {
            outerRefused = true;
        }
        System.assert(outerRefused, 'finishRun must not swallow a store refusal.');

        RLM_Add_Products_Run__c row = runRow(quoteId);
        System.assertEquals('Running', row.RLM_Status__c);
        System.assertEquals('run-token', row.RLM_Run_Token__c);
    }

    @IsTest
    static void aFavoriteThatCannotBeResolvedLeavesNoRunRow() {
        Fixture f = buildFixture('InvUnknown', false);
        try {
            RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
                inputFor(f.quote.Id, 1, 'NoSuchFavorite')
            });
            System.assert(false, 'Expected an unknown Favorite to be refused.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('seed_large_stx_favorites'), expected.getMessage());
        }
        System.assertEquals(0, runRows(f.quote.Id));
    }

    @IsTest
    static void aCountOverTheStandardCeilingLeavesNoRunRow() {
        Fixture f = buildFixture('InvCeiling', false);
        try {
            RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
                inputFor(f.quote.Id, RLM_FavoriteService.STANDARD_QUOTE_LINE_LIMIT + 1, f.favorite)
            });
            System.assert(false, 'Expected 1,001 lines on a standard quote to be refused.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('1,000-line standard quote limit'), expected.getMessage());
        }
        System.assertEquals(0, runRows(f.quote.Id));
    }

    // ---- a run, end to end, with the platform save stubbed ----

    @IsTest
    static void aRunPlacesTheRecipeLinesAndIsAccepted() {
        Fixture f = buildFixture('InvRunOk', false);
        StubGateway gateway = new StubGateway();
        RLM_FavoriteInvocable.pstGateway = gateway;

        RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
            inputFor(f.quote.Id, 3, f.favorite)
        });

        System.assertEquals(1, gateway.calls);
        System.assertEquals(String.valueOf(f.quote.Id), gateway.last.headerId);
        System.assertEquals(UserInfo.getDefaultCurrency(), gateway.last.currencyCode);
        System.assertEquals(3, gateway.last.oneTimeIds.get(String.valueOf(f.pbe.Id)));
        RLM_Add_Products_Run__c row = runRow(f.quote.Id);
        // Accepted until the outcome check settles it; the check is captured, not run.
        System.assertEquals('Accepted', row.RLM_Status__c);
        System.assertEquals(null, row.RLM_Last_Error__c);
        System.assertEquals(1, RLM_FavoriteInvocable.scheduledChecks.size());
        System.assertEquals(0, RLM_FavoriteInvocable.scheduledChecks[0].attempt);
        System.assertEquals(row.RLM_Run_Token__c, RLM_FavoriteInvocable.scheduledChecks[0].token);
    }

    @IsTest
    static void aLargeDealQuoteIsNotHeldToTheStandardCeiling() {
        System.assert(
            Schema.SObjectType.Quote.fields.getMap().containsKey('islargedeal'),
            'This test needs the Quote.IsLargeDeal field.'
        );
        Fixture f = buildFixture('InvLarge', true);
        StubGateway gateway = new StubGateway();
        RLM_FavoriteInvocable.pstGateway = gateway;

        RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
            inputFor(f.quote.Id, RLM_FavoriteService.STANDARD_QUOTE_LINE_LIMIT + 1, f.favorite)
        });

        System.assertEquals(1, gateway.calls);
        System.assertEquals('Accepted', runRow(f.quote.Id).RLM_Status__c);
    }

    @IsTest
    static void aQueuedRunIsAccepted() {
        Fixture f = buildFixture('InvQueued', false);
        StubGateway gateway = new StubGateway();
        RLM_FavoriteInvocable.pstGateway = gateway;

        Test.startTest();
        RLM_FavoriteInvocable.enqueueValidatedFavorite(f.quote.Id, 2, f.favorite);
        Test.stopTest();

        System.assertEquals(1, gateway.calls);
        System.assertEquals('Accepted', runRow(f.quote.Id).RLM_Status__c);
    }

    @IsTest
    static void aPlatformSaveThatReportsFailureMarksTheRunFailed() {
        Fixture f = buildFixture('InvRejected', false);
        StubGateway gateway = new StubGateway();
        gateway.succeed = false;
        RLM_FavoriteInvocable.pstGateway = gateway;

        try {
            RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
                inputFor(f.quote.Id, 1, f.favorite)
            });
            System.assert(false, 'Expected the rejected save to be reported.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('platform did not add'), expected.getMessage());
        }

        // The exception is caught here, so the Failed row survives. Uncaught on the
        // synchronous invocable path, it rolls the Failed write back with the transaction.
        RLM_Add_Products_Run__c row = runRow(f.quote.Id);
        System.assertEquals('Failed', row.RLM_Status__c);
        System.assert(row.RLM_Last_Error__c.contains('platform did not add'), row.RLM_Last_Error__c);
    }

    @IsTest
    static void aQueuedRunThatFailsInTheJobIsLeftFailedWithItsError() {
        Fixture f = buildFixture('InvQueuedFail', false);
        StubGateway gateway = new StubGateway();
        gateway.throwError = true;
        RLM_FavoriteInvocable.pstGateway = gateway;

        Test.startTest();
        RLM_FavoriteInvocable.enqueueValidatedFavorite(f.quote.Id, 1, f.favorite);
        Test.stopTest();

        RLM_Add_Products_Run__c row = runRow(f.quote.Id);
        System.assertEquals('Failed', row.RLM_Status__c);
        // An unexpected exception is reported generically; its text stays in the debug log.
        System.assert(row.RLM_Last_Error__c.startsWith('Add Products failed.'), row.RLM_Last_Error__c);
    }

    // ---- a run that lost its lock ----

    @IsTest
    static void aRunThatLostItsLockDoesNotOverwriteItsSuccessorOnSuccess() {
        Fixture f = buildFixture('InvSupersededOk', false);
        StubGateway gateway = new StubGateway();
        gateway.supersedeQuoteId = f.quote.Id;
        RLM_FavoriteInvocable.pstGateway = gateway;

        RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
            inputFor(f.quote.Id, 1, f.favorite)
        });

        RLM_Add_Products_Run__c row = runRow(f.quote.Id);
        System.assertEquals('Running', row.RLM_Status__c);
        System.assertEquals(SUCCESSOR_TOKEN, row.RLM_Run_Token__c);
        System.assertEquals(0, RLM_FavoriteInvocable.scheduledChecks.size());
    }

    @IsTest
    static void aRunThatLostItsLockDoesNotOverwriteItsSuccessorOnFailure() {
        Fixture f = buildFixture('InvSupersededFail', false);
        StubGateway gateway = new StubGateway();
        gateway.succeed = false;
        gateway.supersedeQuoteId = f.quote.Id;
        RLM_FavoriteInvocable.pstGateway = gateway;

        try {
            RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
                inputFor(f.quote.Id, 1, f.favorite)
            });
            System.assert(false, 'Expected the rejected save to be reported.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('platform did not add'), expected.getMessage());
        }

        RLM_Add_Products_Run__c row = runRow(f.quote.Id);
        System.assertEquals('Running', row.RLM_Status__c);
        System.assertEquals(SUCCESSOR_TOKEN, row.RLM_Run_Token__c);
        System.assertEquals(null, row.RLM_Last_Error__c);
    }

    // ---- the finalizer ----

    @IsTest
    static void theFinalizerMarksAJobThatEndedEarlyFailed() {
        String quoteIdText = '0Q0000000000009CAA';
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Running',
            RLM_Run_Token__c = 'run-token'
        );

        new RLM_FavoriteInvocable.AddProductsFinalizer(quoteIdText, 'run-token', Datetime.now())
            .execute(new StubFinalizerContext(ParentJobResult.UNHANDLED_EXCEPTION));

        RLM_Add_Products_Run__c row = [
            SELECT RLM_Status__c, RLM_Last_Error__c
            FROM RLM_Add_Products_Run__c
            WHERE RLM_Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Failed', row.RLM_Status__c);
        System.assert(row.RLM_Last_Error__c.startsWith('Add Products failed.'));
    }

    @IsTest
    static void theFinalizerLeavesAnotherRunsRowAlone() {
        String quoteIdText = '0Q0000000000012CAA';
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Running',
            RLM_Run_Token__c = SUCCESSOR_TOKEN
        );

        new RLM_FavoriteInvocable.AddProductsFinalizer(quoteIdText, 'run-token', Datetime.now())
            .execute(new StubFinalizerContext(ParentJobResult.UNHANDLED_EXCEPTION));
        new RLM_FavoriteInvocable.AddProductsFinalizer(quoteIdText, 'run-token', Datetime.now())
            .execute(new StubFinalizerContext(ParentJobResult.SUCCESS));

        RLM_Add_Products_Run__c row = [
            SELECT RLM_Status__c, RLM_Last_Error__c, RLM_Run_Token__c
            FROM RLM_Add_Products_Run__c
            WHERE RLM_Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Running', row.RLM_Status__c);
        System.assertEquals(SUCCESSOR_TOKEN, row.RLM_Run_Token__c);
        System.assertEquals(null, row.RLM_Last_Error__c);
    }

    @IsTest
    static void theFinalizerSettlesASucceededJobWhoseFinalWriteDidNotLand() {
        String quoteIdText = '0Q0000000000013CAA';
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Running',
            RLM_Run_Token__c = 'run-token'
        );

        new RLM_FavoriteInvocable.AddProductsFinalizer(quoteIdText, 'run-token', Datetime.now())
            .execute(new StubFinalizerContext(ParentJobResult.SUCCESS));

        RLM_Add_Products_Run__c row = [
            SELECT RLM_Status__c, RLM_Last_Error__c
            FROM RLM_Add_Products_Run__c
            WHERE RLM_Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Accepted', row.RLM_Status__c);
        System.assertEquals(null, row.RLM_Last_Error__c);
        System.assertEquals(1, RLM_FavoriteInvocable.scheduledChecks.size());
    }

    @IsTest
    static void theFinalizerLeavesAJobThatSucceededAlone() {
        String quoteIdText = '0Q0000000000009CAA';
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Failed',
            RLM_Last_Error__c = 'kept',
            RLM_Run_Token__c = 'run-token'
        );

        new RLM_FavoriteInvocable.AddProductsFinalizer(quoteIdText, 'run-token', Datetime.now())
            .execute(new StubFinalizerContext(ParentJobResult.SUCCESS));

        RLM_Add_Products_Run__c row = [
            SELECT RLM_Status__c, RLM_Last_Error__c
            FROM RLM_Add_Products_Run__c
            WHERE RLM_Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Failed', row.RLM_Status__c);
        System.assertEquals('kept', row.RLM_Last_Error__c);
    }

    // ---- the lock ----

    @IsTest
    static void aRunningRowThatWentStaleIsTakenOver() {
        String quoteIdText = '0Q0000000000010CAA';
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Running',
            RLM_Last_Error__c = 'old error',
            RLM_Run_Token__c = 'old-token'
        );
        // A row's LastModifiedDate cannot be set in a test, so the stale window is set to
        // a negative length: every Running row is already older than its cutoff.
        RLM_FavoriteInvocable.staleMinutesOverride = -1;

        String token = RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText)).token;

        RLM_Add_Products_Run__c row = [
            SELECT RLM_Status__c, RLM_Last_Error__c, RLM_Run_Token__c
            FROM RLM_Add_Products_Run__c
            WHERE RLM_Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Running', row.RLM_Status__c);
        System.assertEquals(null, row.RLM_Last_Error__c);
        System.assert(String.isNotBlank(token));
        System.assertNotEquals('old-token', token);
        System.assertEquals(token, row.RLM_Run_Token__c);
        System.assertEquals(1, [SELECT COUNT() FROM RLM_Add_Products_Run__c WHERE RLM_Quote_Id__c = :quoteIdText]);
    }

    @IsTest
    static void aFirstRowThatAnotherRequestCommittedFirstIsReportedAsAlreadyRunning() {
        // beginRun found no row, and another request committed the first one before this
        // write: the insert fails on the unique quote id and is reported as a run in progress.
        String quoteIdText = '0Q0000000000011CAA';
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(RLM_Quote_Id__c = quoteIdText, RLM_Status__c = 'Accepted');
        RLM_FavoriteInvocable.ignoreExistingRunRow = true;

        try {
            RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText));
            System.assert(false, 'Expected the committed row to refuse a second insert.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('already running'), expected.getMessage());
        }
        // The committed row was not taken over.
        System.assertEquals(
            'Accepted',
            [SELECT RLM_Status__c FROM RLM_Add_Products_Run__c WHERE RLM_Quote_Id__c = :quoteIdText].RLM_Status__c
        );
    }

    @IsTest
    static void aQuoteWithAPendingPlatformSaveRefusesTheRunAndLeavesNoRow() {
        String quoteIdText = '0Q0000000000014CAA';
        markChecked(quoteIdText);
        RLM_FavoriteInvocable.pendingTrackerCountOverride = 1;

        try {
            RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText));
            System.assert(false, 'Expected a pending platform save to refuse the run.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('already running'), expected.getMessage());
        }
        System.assertEquals(0, runRows(Id.valueOf(quoteIdText)));
    }

    @IsTest
    static void aPendingPlatformSaveLeavesAFinishedRowAsItWas() {
        String quoteIdText = '0Q0000000000015CAA';
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Accepted',
            RLM_Run_Token__c = 'old-token'
        );
        RLM_FavoriteInvocable.pendingTrackerCountOverride = 2;

        try {
            RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText));
            System.assert(false, 'Expected a pending platform save to refuse the run.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('already running'), expected.getMessage());
        }
        RLM_Add_Products_Run__c row = runRow(Id.valueOf(quoteIdText));
        System.assertEquals('Accepted', row.RLM_Status__c);
        System.assertEquals('old-token', row.RLM_Run_Token__c);
    }

    @IsTest
    static void aQuoteWithNoPendingPlatformSaveLetsTheRunStart() {
        String quoteIdText = '0Q0000000000016CAA';
        markChecked(quoteIdText);
        RLM_FavoriteInvocable.pendingTrackerCountOverride = 0;

        RLM_FavoriteInvocable.RunLease lease = RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText));

        RLM_Add_Products_Run__c row = runRow(Id.valueOf(quoteIdText));
        String token = lease.token;
        System.assertNotEquals(null, lease.startedAt);
        System.assertEquals('Running', row.RLM_Status__c);
        System.assertEquals(token, row.RLM_Run_Token__c);
    }

    @IsTest
    static void anAcceptedRunStillBeingCheckedRefusesASecondRun() {
        String quoteIdText = '0Q0000000000030CAA';
        insertAcceptedRun(quoteIdText, 'old-token');
        RLM_FavoriteInvocable.pendingTrackerCountOverride = 0;

        try {
            RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText));
            System.assert(false, 'Expected an Accepted run whose save may still be adding lines to refuse the run.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('already running'), expected.getMessage());
        }
        RLM_Add_Products_Run__c row = runRow(Id.valueOf(quoteIdText));
        System.assertEquals('Accepted', row.RLM_Status__c);
        System.assertEquals('old-token', row.RLM_Run_Token__c);
    }

    @IsTest
    static void aSettledOrGivenUpRunLetsTheNextRunStart() {
        RLM_FavoriteInvocable.pendingTrackerCountOverride = 0;
        Map<String, List<String>> rowsByQuote = new Map<String, List<String>>{
            '0Q0000000000031CAA' => new List<String>{ 'Completed', null },
            '0Q0000000000032CAA' => new List<String>{ 'Failed', 'failed' },
            '0Q0000000000033CAA' => new List<String>{ 'Accepted', 'The platform had not finished saving at the last check.' }
        };
        for (String quoteIdText : rowsByQuote.keySet()) {
            markChecked(quoteIdText);
            insert new RLM_Add_Products_Run__c(
                RLM_Quote_Id__c = quoteIdText,
                RLM_Status__c = rowsByQuote.get(quoteIdText)[0],
                RLM_Last_Error__c = rowsByQuote.get(quoteIdText)[1],
                RLM_Run_Token__c = 'old-token'
            );
        }
        for (String quoteIdText : rowsByQuote.keySet()) {
            RLM_FavoriteInvocable.RunLease lease = RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText));
            RLM_Add_Products_Run__c row = runRow(Id.valueOf(quoteIdText));
            System.assertEquals('Running', row.RLM_Status__c, quoteIdText);
            System.assertEquals(lease.token, row.RLM_Run_Token__c, quoteIdText);
        }
    }

    @IsTest
    static void aStaleAcceptedRunLetsTheNextRunStart() {
        String quoteIdText = '0Q0000000000034CAA';
        insertAcceptedRun(quoteIdText, 'old-token');
        RLM_FavoriteInvocable.pendingTrackerCountOverride = 0;
        RLM_FavoriteInvocable.staleMinutesOverride = -1;

        RLM_FavoriteInvocable.RunLease lease = RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText));

        System.assertEquals(lease.token, runRow(Id.valueOf(quoteIdText)).RLM_Run_Token__c);
    }

    // ---- the outcome of the platform save ----

    @IsTest
    static void classifySaveOutcomeReadsTrackersAndCalculationStatus() {
        System.assertEquals('completed', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>(), null));
        System.assertEquals('completed', RLM_FavoriteInvocable.classifySaveOutcome(null, null));
        System.assertEquals('completed', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>{ 'Completed', 'Completed' }, 'Completed'));
        System.assertEquals('pending', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>{ 'Completed', 'InProgress' }, null));
        System.assertEquals('pending', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>{ null }, null));
        System.assertEquals('pending', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>(), 'QueuedForPricing'));
        System.assertEquals('pending', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>{ 'Completed' }, 'Saving'));
        for (String status : new List<String>{ 'CompletedWithFailures', 'Failed', 'Failure', 'Canceled', 'Cancelled' }) {
            System.assertEquals('failed', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>{ status }, null), status);
        }
        for (String status : new List<String>{ 'PriceCalculationFailed', 'SaveFailedOrIncomplete', 'PartialSaveSuccess', 'OrderRequestPartiallySaved' }) {
            System.assertEquals('failed', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>(), status), status);
        }
        // A failure is definitive even while other work is still pending.
        System.assertEquals('failed', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>{ 'CompletedWithFailures', 'InProgress' }, 'PriceCalculationInProgress'));
        // A Large Deal save that has recorded no tracker yet is pending, whatever an earlier save left on the quote.
        System.assertEquals('pending', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>(), 'PriceCalculationFailed', true));
        System.assertEquals('pending', RLM_FavoriteInvocable.classifySaveOutcome(null, 'Completed', true));
        System.assertEquals('failed', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>{ 'CompletedWithFailures' }, null, true));
        System.assertEquals('completed', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>{ 'Completed' }, 'Completed', true));
        System.assertEquals('failed', RLM_FavoriteInvocable.classifySaveOutcome(new List<String>(), 'PriceCalculationFailed', false));
    }

    @IsTest
    static void aFailureReasonNamesTheCalculationStatusAndTheErrorLog() {
        String withLog = RLM_FavoriteInvocable.failureReason(
            'PriceCalculationFailed',
            new List<String>{ 'SF-Pricing-00010: incompatible elements', 'Other: second' },
            true
        );
        System.assertEquals(
            'The platform did not save this Favorite\'s lines (calculation status PriceCalculationFailed). ' +
            'SF-Pricing-00010: incompatible elements Other: second',
            withLog
        );
        String unreadable = RLM_FavoriteInvocable.failureReason('PriceCalculationFailed', new List<String>(), false);
        System.assert(unreadable.endsWith('The quote\'s error log has the reason.'), unreadable);
        String huge = RLM_FavoriteInvocable.failureReason('x', new List<String>{ 'a'.repeat(40000) }, true);
        System.assertEquals(32000, huge.length());
    }

    private static void insertAcceptedRun(String quoteIdText, String token) {
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Accepted',
            RLM_Run_Token__c = token
        );
    }

    private static void runCheck(String quoteIdText, String token, Integer attempt) {
        new RLM_FavoriteInvocable.SaveOutcomeCheck(Id.valueOf(quoteIdText), token, Datetime.now(), attempt)
            .execute(null);
    }

    @IsTest
    static void anOutcomeCheckCompletesARunWhoseSaveFinished() {
        String quoteIdText = '0Q0000000000030CAA';
        insertAcceptedRun(quoteIdText, 'run-token');
        RLM_FavoriteInvocable.saveOutcomeOverride = new RLM_FavoriteInvocable.SaveOutcome('completed', null);

        runCheck(quoteIdText, 'run-token', 0);

        RLM_Add_Products_Run__c row = runRow(Id.valueOf(quoteIdText));
        System.assertEquals('Completed', row.RLM_Status__c);
        System.assertEquals(null, row.RLM_Last_Error__c);
        System.assertEquals(0, RLM_FavoriteInvocable.scheduledChecks.size());
    }

    @IsTest
    static void anOutcomeCheckFailsARunWhoseSaveFailedAndKeepsTheReason() {
        String quoteIdText = '0Q0000000000031CAA';
        insertAcceptedRun(quoteIdText, 'run-token');
        RLM_FavoriteInvocable.saveOutcomeOverride = new RLM_FavoriteInvocable.SaveOutcome('failed', 'the reason');

        runCheck(quoteIdText, 'run-token', 2);

        RLM_Add_Products_Run__c row = runRow(Id.valueOf(quoteIdText));
        System.assertEquals('Failed', row.RLM_Status__c);
        System.assertEquals('the reason', row.RLM_Last_Error__c);
    }

    @IsTest
    static void anOutcomeCheckThatFindsTheSavePendingChecksAgainLater() {
        String quoteIdText = '0Q0000000000032CAA';
        insertAcceptedRun(quoteIdText, 'run-token');
        RLM_FavoriteInvocable.saveOutcomeOverride = new RLM_FavoriteInvocable.SaveOutcome('pending', null);

        runCheck(quoteIdText, 'run-token', 1);

        System.assertEquals('Accepted', runRow(Id.valueOf(quoteIdText)).RLM_Status__c);
        System.assertEquals(1, RLM_FavoriteInvocable.scheduledChecks.size());
        System.assertEquals(2, RLM_FavoriteInvocable.scheduledChecks[0].attempt);
        System.assertEquals('run-token', RLM_FavoriteInvocable.scheduledChecks[0].token);
    }

    @IsTest
    static void theLastOutcomeCheckLeavesAPendingRunAcceptedWithANote() {
        String quoteIdText = '0Q0000000000033CAA';
        insertAcceptedRun(quoteIdText, 'run-token');
        RLM_FavoriteInvocable.saveOutcomeOverride = new RLM_FavoriteInvocable.SaveOutcome('pending', null);

        runCheck(quoteIdText, 'run-token', 4);

        RLM_Add_Products_Run__c row = runRow(Id.valueOf(quoteIdText));
        System.assertEquals('Accepted', row.RLM_Status__c);
        System.assert(row.RLM_Last_Error__c.contains('had not finished saving'), row.RLM_Last_Error__c);
        System.assertEquals(0, RLM_FavoriteInvocable.scheduledChecks.size());
    }

    @IsTest
    static void anOutcomeCheckSettlesOnlyAnAcceptedRowOfItsOwnRun() {
        String runningText = '0Q0000000000034CAA';
        markChecked(runningText);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = runningText,
            RLM_Status__c = 'Running',
            RLM_Run_Token__c = 'run-token'
        );
        String otherText = '0Q0000000000035CAA';
        insertAcceptedRun(otherText, SUCCESSOR_TOKEN);
        RLM_FavoriteInvocable.saveOutcomeOverride = new RLM_FavoriteInvocable.SaveOutcome('failed', 'the reason');

        runCheck(runningText, 'run-token', 0);
        runCheck(otherText, 'run-token', 0);

        System.assertEquals('Running', runRow(Id.valueOf(runningText)).RLM_Status__c);
        RLM_Add_Products_Run__c other = runRow(Id.valueOf(otherText));
        System.assertEquals('Accepted', other.RLM_Status__c);
        System.assertEquals(null, other.RLM_Last_Error__c);
    }

    @IsTest
    static void anOutcomeCheckWritesNothingForAUserWhoCannotEditTheQuote() {
        Fixture f = buildFixture('InvCheckNoAccess', false);
        String quoteIdText = String.valueOf(f.quote.Id);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Accepted',
            RLM_Run_Token__c = 'run-token'
        );
        RLM_FavoriteInvocable.saveOutcomeOverride = new RLM_FavoriteInvocable.SaveOutcome('completed', null);
        User reader = userWithoutQuoteAccess();

        System.runAs(reader) {
            runCheck(quoteIdText, 'run-token', 0);
        }

        System.assertEquals('Accepted', runRow(f.quote.Id).RLM_Status__c);
    }

    @IsTest
    static void aScheduledOutcomeCheckRunsAndSettlesTheRun() {
        Fixture f = buildFixture('InvCheckQueued', false);
        String quoteIdText = String.valueOf(f.quote.Id);
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Accepted',
            RLM_Run_Token__c = 'run-token'
        );
        RLM_FavoriteInvocable.captureOutcomeChecks = false;
        RLM_FavoriteInvocable.saveOutcomeOverride = new RLM_FavoriteInvocable.SaveOutcome('completed', null);

        Test.startTest();
        RLM_FavoriteInvocable.scheduleOutcomeCheck(f.quote.Id, 'run-token', Datetime.now(), 0);
        Test.stopTest();

        System.assertEquals('Completed', runRow(f.quote.Id).RLM_Status__c);
    }

    // ---- a failure whose row write did not land ----

    @IsTest
    static void anAsynchronousFailureThatCouldNotBeRecordedEndsTheJobUnhandled() {
        Fixture f = buildFixture('InvUnrecorded', false);
        StubGateway gateway = new StubGateway();
        gateway.succeed = false;
        gateway.supersedeQuoteId = f.quote.Id;
        RLM_FavoriteInvocable.pstGateway = gateway;
        RLM_FavoriteInvocable.requireEditAccess(f.quote.Id);
        RLM_FavoriteInvocable.Input input = inputFor(f.quote.Id, 1, f.favorite);
        RLM_FavoriteInvocable.RunLease lease = RLM_FavoriteInvocable.beginRun(f.quote.Id);
        input.runToken = lease.token;
        input.runStartedAt = lease.startedAt;

        Boolean propagated = false;
        try {
            RLM_FavoriteInvocable.runAddProductsSync(input, false);
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            propagated = true;
        }

        System.assert(propagated, 'A failure that could not be recorded must end the job unhandled.');
        System.assertEquals(SUCCESSOR_TOKEN, runRow(f.quote.Id).RLM_Run_Token__c);
    }

    @IsTest
    static void anAsynchronousFailureThatWasRecordedEndsTheJobNormally() {
        Fixture f = buildFixture('InvRecorded', false);
        StubGateway gateway = new StubGateway();
        gateway.succeed = false;
        RLM_FavoriteInvocable.pstGateway = gateway;
        RLM_FavoriteInvocable.requireEditAccess(f.quote.Id);
        RLM_FavoriteInvocable.Input input = inputFor(f.quote.Id, 1, f.favorite);
        RLM_FavoriteInvocable.RunLease lease = RLM_FavoriteInvocable.beginRun(f.quote.Id);
        input.runToken = lease.token;
        input.runStartedAt = lease.startedAt;

        RLM_FavoriteInvocable.runAddProductsSync(input, false);

        System.assertEquals('Failed', runRow(f.quote.Id).RLM_Status__c);
        System.assertEquals(0, RLM_FavoriteInvocable.scheduledChecks.size());
    }

    // ---- the invocable fills the price book like a UI run ----

    @IsTest
    static void aQuoteThatIsNotAQuoteIsRefusedByTheEditCheck() {
        Account account = new Account(Name = 'Edit Check Not A Quote');
        insert account;
        try {
            RLM_FavoriteInvocable.requireEditAccess(account.Id);
            System.assert(false, 'Expected an Account Id to be refused.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assertEquals('A valid quote Id is required.', expected.getMessage());
        }
        System.assert(!RLM_FavoriteInvocable.checkedQuotes.contains(account.Id));
    }

    @IsTest
    static void theInvocableFillsTheCertifiedPriceBookOnAnEmptyQuoteAndRuns() {
        Fixture f = buildFixture('InvFillsBook', false);
        Opportunity bare = new Opportunity(
            Name = 'Fills Book Opportunity',
            AccountId = f.account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert bare;
        Quote empty = new Quote(Name = 'Fills Book Quote', OpportunityId = bare.Id, Status = 'Draft');
        insert empty;
        System.assertEquals(null, [SELECT Pricebook2Id FROM Quote WHERE Id = :empty.Id].Pricebook2Id);
        StubGateway gateway = new StubGateway();
        RLM_FavoriteInvocable.pstGateway = gateway;

        RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
            inputFor(empty.Id, 2, f.favorite)
        });

        System.assertEquals(
            Test.getStandardPricebookId(),
            [SELECT Pricebook2Id FROM Quote WHERE Id = :empty.Id].Pricebook2Id
        );
        System.assertEquals(1, gateway.calls);
        System.assertEquals('Accepted', runRow(empty.Id).RLM_Status__c);
    }

    // ---- as a user holding the real permission set ----

    @IsTest
    static void aUserWithOnlyTheLargeSalesTransactionSetCanRunAFavorite() {
        Fixture f = buildFixture('InvRealSet', false);
        StubGateway gateway = new StubGateway();
        RLM_FavoriteInvocable.pstGateway = gateway;
        User runner = runnerWithRunAccess();
        // The runner must be able to edit the quote. A quote is shared through its parent
        // and the Opportunity is Private, so the runner owns the Opportunity and Account.
        System.runAs(new User(Id = UserInfo.getUserId())) {
            f.opportunity.OwnerId = runner.Id;
            update f.opportunity;
            f.account.OwnerId = runner.Id;
            update f.account;
        }

        System.runAs(runner) {
            RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{
                inputFor(f.quote.Id, 2, f.favorite)
            });
        }

        System.assertEquals(1, gateway.calls);
        System.assertEquals('Accepted', runRow(f.quote.Id).RLM_Status__c);
    }

    @IsTest
    static void aUserWithOnlyTheSetCannotReachTheRunRowDirectly() {
        String quoteIdText = '0Q0000000000021CAA';
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Running',
            RLM_Run_Token__c = 'run-token'
        );
        Id existingRowId = runRow(Id.valueOf(quoteIdText)).Id;
        User runner = runnerWithRunAccess();

        Boolean insertRefused = false;
        Boolean queryRefused = false;
        Integer visibleRows = -1;
        Boolean updateRefused = false;
        System.runAs(runner) {
            try {
                insert as user new RLM_Add_Products_Run__c(RLM_Quote_Id__c = '0Q0000000000022CAA', RLM_Status__c = 'Running');
            } catch (Exception expected) {
                insertRefused = true;
            }
            try {
                visibleRows = [SELECT Id FROM RLM_Add_Products_Run__c WITH USER_MODE].size();
            } catch (QueryException expected) {
                queryRefused = true;
            }
            try {
                update as user new RLM_Add_Products_Run__c(Id = existingRowId, RLM_Status__c = 'Failed');
            } catch (Exception expected) {
                updateRefused = true;
            }
        }

        System.assert(insertRefused, 'The set must not allow creating a run row.');
        System.assert(queryRefused || visibleRows == 0, 'The set must not allow reading run rows: ' + visibleRows);
        System.assert(updateRefused, 'The set must not allow editing a run row.');
        System.assertEquals(1, [SELECT COUNT() FROM RLM_Add_Products_Run__c]);
        System.assertEquals('Running', runRow(Id.valueOf(quoteIdText)).RLM_Status__c);
    }

    @IsTest
    static void beginRunReplacesAnotherUsersFinishedRun() {
        String quoteIdText = '0Q0000000000002CAA';
        markChecked(quoteIdText);
        User runner = runnerWithRunAccess();
        insert new RLM_Add_Products_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Status__c = 'Failed',
            RLM_Last_Error__c = 'old error',
            RLM_Run_Token__c = 'old-token'
        );

        String token;
        System.runAs(runner) {
            token = RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText)).token;
        }

        RLM_Add_Products_Run__c row = [
            SELECT RLM_Status__c, RLM_Last_Error__c, RLM_Run_Token__c
            FROM RLM_Add_Products_Run__c
            WHERE RLM_Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Running', row.RLM_Status__c);
        System.assertEquals(null, row.RLM_Last_Error__c);
        System.assertEquals(token, row.RLM_Run_Token__c);
        System.assertNotEquals('old-token', token);
    }

    @IsTest
    static void beginRunCreatesTheFirstRunRow() {
        String quoteIdText = '0Q0000000000006CAA';
        markChecked(quoteIdText);
        User runner = runnerWithRunAccess();

        String token;
        System.runAs(runner) {
            token = RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText)).token;
        }

        RLM_Add_Products_Run__c row = [
            SELECT RLM_Status__c, RLM_Last_Error__c, RLM_Run_Token__c
            FROM RLM_Add_Products_Run__c
            WHERE RLM_Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Running', row.RLM_Status__c);
        System.assertEquals(null, row.RLM_Last_Error__c);
        System.assert(String.isNotBlank(token));
        System.assertEquals(token, row.RLM_Run_Token__c);
    }

    @IsTest
    static void firstRunRowIsInsertedNeverTakenOver() {
        // The case the lock query cannot see: it found no row, and another request committed
        // the first one before this write. The write must fail on the unique quote id, not
        // update that Running row.
        String quoteIdText = '0Q0000000000007CAA';
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(RLM_Quote_Id__c = quoteIdText, RLM_Status__c = 'Running');

        try {
            RLM_FavoriteInvocable.ignoreExistingRunRow = true;
            new RLM_FavoriteInvocable.RunRowStore().markRunning(Id.valueOf(quoteIdText), 'run-token', 30);
            System.assert(false, 'Expected the committed first row to refuse a second insert.');
        } catch (DmlException expected) {
            System.assertEquals(StatusCode.DUPLICATE_VALUE, expected.getDmlType(0));
        }
    }

    @IsTest
    static void beginRunRefusesWhileAnotherRunIsActive() {
        String quoteIdText = '0Q0000000000003CAA';
        markChecked(quoteIdText);
        insert new RLM_Add_Products_Run__c(RLM_Quote_Id__c = quoteIdText, RLM_Status__c = 'Running');

        try {
            RLM_FavoriteInvocable.beginRun(Id.valueOf(quoteIdText));
            System.assert(false, 'Expected the active run to block a second one.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('already running'));
        }
    }

    @IsTest
    static void kickoffRejectsCountOutsideRange() {
        for (Integer badCount : new List<Integer>{ 0, 5001 }) {
            try {
                RLM_FavoriteInvocable.kickoffAddProductsAsync(
                    '0Q0000000000004CAA',
                    badCount
                );
                System.assert(false, 'Expected a count of ' + badCount + ' to be refused.');
            } catch (AuraHandledException expected) {
                System.assert(String.isNotBlank(expected.getMessage()));
                System.assertNotEquals('Script-thrown exception', expected.getMessage());
            }
        }
    }

    @IsTest
    static void invocableRejectsMoreThanOneInput() {
        RLM_FavoriteInvocable.Input input = new RLM_FavoriteInvocable.Input();
        input.headerId = '0Q0000000000005CAA';
        input.targetCount = 1;
        try {
            RLM_FavoriteInvocable.addProducts(new List<RLM_FavoriteInvocable.Input>{ input, input });
            System.assert(false, 'Expected a batch of two to be refused.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('one quote'));
        }
    }

    /**
     * A user on a minimal profile holding only the shipped RLM_LargeSalesTransaction
     * permission set, so the tests run as the access this bundle actually grants.
     */
    private static User runnerWithRunAccess() {
        List<Profile> profiles = [
            SELECT Id, Name
            FROM Profile
            WHERE Name IN ('Standard User', 'Minimum Access - Salesforce')
        ];
        List<PermissionSet> shipped = [
            SELECT Id
            FROM PermissionSet
            WHERE Name = 'RLM_LargeSalesTransaction'
            LIMIT 1
        ];
        System.assertEquals(1, shipped.size(), 'The RLM_LargeSalesTransaction permission set must be deployed with these classes.');
        System.assert(!profiles.isEmpty(), 'runnerWithRunAccess needs a Standard User or Minimum Access - Salesforce profile.');
        Profile chosen = profiles[0];
        for (Profile candidate : profiles) {
            if (candidate.Name == 'Minimum Access - Salesforce') {
                chosen = candidate;
            }
        }
        User runner = new User(
            Alias = 'rlmrst',
            Email = 'rlm.reset.runner@example.com',
            EmailEncodingKey = 'UTF-8',
            LastName = 'Reset Runner',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            ProfileId = chosen.Id,
            TimeZoneSidKey = 'America/Los_Angeles',
            Username = 'rlm.reset.runner.' + String.valueOf(Crypto.getRandomInteger()) + '@example.com'
        );
        // Setup objects cannot share a transaction with the run row unless the setup DML
        // runs in its own user context.
        System.runAs(new User(Id = UserInfo.getUserId())) {
            insert runner;
            insert new PermissionSetAssignment(AssigneeId = runner.Id, PermissionSetId = shipped[0].Id);
        }
        return runner;
    }
}
