@IsTest
private class RLM_DemoInvocableActionTest {
    @IsTest
    static void emptyInputDoesNothing() {
        Test.startTest();
        RLM_DemoInvocableAction.addProducts(new List<RLM_DemoInvocableAction.Input>());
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
            RLM_DemoInvocableAction.Input input = new RLM_DemoInvocableAction.Input();
            input.headerId = parts[0] == 'blank' ? '' : parts[0];
            input.targetCount = parts[1] == 'null' ? null : Integer.valueOf(parts[1]);
            try {
                RLM_DemoInvocableAction.addProducts(new List<RLM_DemoInvocableAction.Input>{ input });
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
        recipe.currencyCode = 'USD';
        RLM_FavoriteService.SingleRule single = new RLM_FavoriteService.SingleRule();
        single.pbeId = '01u000000000001AAA';
        single.sellingModel = 'OneTime';
        recipe.singleProducts = new List<RLM_FavoriteService.SingleRule>{ single };
        RLM_FavoriteService.recipeOverrides.put('FlowFailureTest', recipe);

        String missingQuoteId = '0Q0000000000001CAA';
        RLM_DemoInvocableAction.Input input = new RLM_DemoInvocableAction.Input();
        input.headerId = missingQuoteId;
        input.targetCount = 1;
        input.favoriteDeveloperName = 'FlowFailureTest';

        try {
            RLM_DemoInvocableAction.addProducts(new List<RLM_DemoInvocableAction.Input>{ input });
            System.assert(false, 'Expected quote validation to fail.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('Unable to read this quote'), expected.getMessage());
        }
        // The run row is not asserted: a flow that receives this exception rolls back the
        // transaction, so the row the catch writes is not what a flow user is left with.
    }

    @IsTest
    static void unfinishedQueueableRunIsMarkedFailed() {
        String quoteIdText = '0Q0000000000007CAA';
        insert new RLM_Add_Products_Run__c(Quote_Id__c = quoteIdText, Status__c = 'Running');

        RLM_DemoInvocableAction.markUnfinishedRunFailed(Id.valueOf(quoteIdText));
        RLM_DemoInvocableAction.markUnfinishedRunFailed(null);

        RLM_Add_Products_Run__c row = [
            SELECT Status__c, Last_Error__c
            FROM RLM_Add_Products_Run__c
            WHERE Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Failed', row.Status__c);
        System.assert(row.Last_Error__c.startsWith('Add Products failed.'));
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

        RLM_DemoInvocableAction.Input input = new RLM_DemoInvocableAction.Input();
        input.headerId = String.valueOf(quoteRow.Id);
        input.targetCount = 1;
        input.favoriteDeveloperName = 'MissingFavorite';

        Test.startTest();
        System.enqueueJob(new RLM_DemoInvocableAction.AddProductsQueueable(input));
        Test.stopTest();

        RLM_Add_Products_Run__c failedRun = [
            SELECT Status__c, Last_Error__c
            FROM RLM_Add_Products_Run__c
            WHERE Quote_Id__c = :input.headerId
            LIMIT 1
        ];
        System.assertEquals('Failed', failedRun.Status__c);
        System.assert(failedRun.Last_Error__c.contains('seed_large_stx_favorites'));
    }

    @IsTest
    static void beginRunReplacesAnotherUsersFinishedRun() {
        String quoteIdText = '0Q0000000000002CAA';
        User runner = runnerWithRunAccess();
        insert new RLM_Add_Products_Run__c(
            Quote_Id__c = quoteIdText,
            Status__c = 'Failed',
            Last_Error__c = 'old error',
            State_JSON__c = '{"old":true}'
        );

        System.runAs(runner) {
            RLM_DemoInvocableAction.beginRun(Id.valueOf(quoteIdText));
        }

        RLM_Add_Products_Run__c row = [
            SELECT Status__c, Last_Error__c, State_JSON__c
            FROM RLM_Add_Products_Run__c
            WHERE Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Running', row.Status__c);
        System.assertEquals(null, row.Last_Error__c);
        System.assertEquals(null, row.State_JSON__c);
    }

    @IsTest
    static void beginRunCreatesTheFirstRunRow() {
        String quoteIdText = '0Q0000000000006CAA';
        User runner = runnerWithRunAccess();

        System.runAs(runner) {
            RLM_DemoInvocableAction.beginRun(Id.valueOf(quoteIdText));
        }

        RLM_Add_Products_Run__c row = [
            SELECT Status__c, Last_Error__c, State_JSON__c
            FROM RLM_Add_Products_Run__c
            WHERE Quote_Id__c = :quoteIdText
        ];
        System.assertEquals('Running', row.Status__c);
        System.assertEquals(null, row.Last_Error__c);
        System.assertEquals(null, row.State_JSON__c);
    }

    @IsTest
    static void firstRunRowIsInsertedNeverTakenOver() {
        // The case beginRun cannot see: it found no row, and another request committed the
        // first one before this write. The write must fail on the unique quote id, not
        // update that Running row.
        String quoteIdText = '0Q0000000000007CAA';
        insert new RLM_Add_Products_Run__c(Quote_Id__c = quoteIdText, Status__c = 'Running');

        try {
            RLM_DemoInvocableAction.writeRunningRow(quoteIdText, null);
            System.assert(false, 'Expected the committed first row to refuse a second insert.');
        } catch (DmlException expected) {
            System.assertEquals(StatusCode.DUPLICATE_VALUE, expected.getDmlType(0));
        }
    }

    @IsTest
    static void beginRunRefusesWhileAnotherRunIsActive() {
        String quoteIdText = '0Q0000000000003CAA';
        insert new RLM_Add_Products_Run__c(Quote_Id__c = quoteIdText, Status__c = 'Running');

        try {
            RLM_DemoInvocableAction.beginRun(Id.valueOf(quoteIdText));
            System.assert(false, 'Expected the active run to block a second one.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('already running'));
        }
    }

    @IsTest
    static void kickoffRejectsCountOutsideRange() {
        for (Integer badCount : new List<Integer>{ 0, 5001 }) {
            try {
                RLM_DemoInvocableAction.kickoffAddProductsAsync(
                    '0Q0000000000004CAA',
                    badCount,
                    0,
                    false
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
        RLM_DemoInvocableAction.Input input = new RLM_DemoInvocableAction.Input();
        input.headerId = '0Q0000000000005CAA';
        input.targetCount = 1;
        try {
            RLM_DemoInvocableAction.addProducts(new List<RLM_DemoInvocableAction.Input>{ input, input });
            System.assert(false, 'Expected a batch of two to be refused.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('one quote'));
        }
    }

    /**
     * A user holding only a throwaway permission set for the run object, so the test shows a
     * second user can reset a row the first user owns without relying on a license-gated set.
     */
    private static User runnerWithRunAccess() {
        List<Profile> profiles = [
            SELECT Id
            FROM Profile
            WHERE Name IN ('Standard User', 'Minimum Access - Salesforce')
            ORDER BY Name DESC
            LIMIT 1
        ];
        User runner = new User(
            Alias = 'rlmrst',
            Email = 'rlm.reset.runner@example.com',
            EmailEncodingKey = 'UTF-8',
            LastName = 'Reset Runner',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            ProfileId = profiles[0].Id,
            TimeZoneSidKey = 'America/Los_Angeles',
            Username = 'rlm.reset.runner.' + String.valueOf(Crypto.getRandomInteger()) + '@example.com'
        );
        // Setup objects cannot share a transaction with the run row unless the setup DML
        // runs in its own user context.
        System.runAs(new User(Id = UserInfo.getUserId())) {
            insert runner;
            PermissionSet grants = new PermissionSet(Name = 'RLM_Test_Run_Access', Label = 'RLM Test Run Access');
            insert grants;
            insert new ObjectPermissions(
                ParentId = grants.Id,
                SobjectType = 'RLM_Add_Products_Run__c',
                PermissionsRead = true,
                PermissionsCreate = true,
                PermissionsEdit = true
            );
            List<FieldPermissions> fields = new List<FieldPermissions>();
            for (String field : new List<String>{ 'Status__c', 'Last_Error__c', 'State_JSON__c' }) {
                fields.add(new FieldPermissions(
                    ParentId = grants.Id,
                    SobjectType = 'RLM_Add_Products_Run__c',
                    Field = 'RLM_Add_Products_Run__c.' + field,
                    PermissionsRead = true,
                    PermissionsEdit = true
                ));
            }
            insert fields;
            insert new PermissionSetAssignment(AssigneeId = runner.Id, PermissionSetId = grants.Id);
        }
        return runner;
    }
}
