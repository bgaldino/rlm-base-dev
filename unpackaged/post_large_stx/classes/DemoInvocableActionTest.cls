@IsTest
private class DemoInvocableActionTest {
    @IsTest
    static void emptyInputDoesNothing() {
        Test.startTest();
        DemoInvocableAction.addProducts(new List<DemoInvocableAction.Input>());
        System.assertEquals(0, Limits.getQueueableJobs());
        Test.stopTest();
        System.assertEquals(0, [SELECT COUNT() FROM Add_Products_Run__c]);
    }

    @IsTest
    static void invalidInputDoesNothing() {
        DemoInvocableAction.Input input = new DemoInvocableAction.Input();
        input.headerId = null;
        input.targetCount = 5000;
        Test.startTest();
        DemoInvocableAction.addProducts(new List<DemoInvocableAction.Input>{ input });
        System.assertEquals(0, Limits.getQueueableJobs());
        Test.stopTest();
        System.assertEquals(0, [SELECT COUNT() FROM Add_Products_Run__c]);
    }

    @IsTest
    static void synchronousFailureIsSurfacedToFlow() {
        String missingQuoteId = '0Q0000000000001CAA';
        DemoInvocableAction.Input input = new DemoInvocableAction.Input();
        input.headerId = missingQuoteId;
        input.targetCount = 1;

        try {
            DemoInvocableAction.addProducts(new List<DemoInvocableAction.Input>{ input });
            System.assert(false, 'Expected quote validation to fail.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(String.isNotBlank(expected.getMessage()));
        }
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

        DemoInvocableAction.Input input = new DemoInvocableAction.Input();
        input.headerId = String.valueOf(quoteRow.Id);
        input.targetCount = 1;
        input.favoriteDeveloperName = 'MissingFavorite';

        Test.startTest();
        System.enqueueJob(new DemoInvocableAction.AddProductsQueueable(input));
        Test.stopTest();

        Add_Products_Run__c failedRun = [
            SELECT Status__c, Last_Error__c
            FROM Add_Products_Run__c
            WHERE Quote_Id__c = :input.headerId
            LIMIT 1
        ];
        System.assertEquals('Failed', failedRun.Status__c);
        System.assert(failedRun.Last_Error__c.contains('seed_large_stx_favorites'));
    }

    @IsTest
    static void resetRunStateClearsAnotherUsersRow() {
        String quoteIdText = '0Q0000000000002CAA';
        List<Profile> profiles = [
            SELECT Id
            FROM Profile
            WHERE Name IN ('Standard User', 'Minimum Access - Salesforce')
            LIMIT 1
        ];
        PermissionSet grants = [
            SELECT Id
            FROM PermissionSet
            WHERE Name = 'RLM_LargeSalesTransaction'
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
        // Setup objects (User, PermissionSetAssignment) cannot share a transaction with
        // the run row unless the setup DML runs in its own user context.
        System.runAs(new User(Id = UserInfo.getUserId())) {
            insert runner;
            insert new PermissionSetAssignment(
                AssigneeId = runner.Id,
                PermissionSetId = grants.Id
            );
        }
        insert new Add_Products_Run__c(
            Quote_Id__c = quoteIdText,
            Status__c = 'Failed',
            Last_Error__c = 'old error',
            State_JSON__c = '{"old":true}'
        );

        System.runAs(runner) {
            DemoInvocableAction.resetRunState(Id.valueOf(quoteIdText));
        }

        Add_Products_Run__c row = [
            SELECT Status__c, Last_Error__c, State_JSON__c
            FROM Add_Products_Run__c
            WHERE Quote_Id__c = :quoteIdText
        ];
        System.assertEquals(null, row.Status__c);
        System.assertEquals(null, row.Last_Error__c);
        System.assertEquals(null, row.State_JSON__c);
    }
}
