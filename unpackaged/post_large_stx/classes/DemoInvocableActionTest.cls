@IsTest
private class DemoInvocableActionTest {
    @IsTest
    static void emptyInputDoesNothing() {
        Test.startTest();
        DemoInvocableAction.addProducts(new List<DemoInvocableAction.Input>());
        Test.stopTest();
    }

    @IsTest
    static void invalidInputDoesNothing() {
        DemoInvocableAction.Input input = new DemoInvocableAction.Input();
        input.headerId = null;
        input.targetCount = 5000;
        Test.startTest();
        DemoInvocableAction.addProducts(new List<DemoInvocableAction.Input>{ input });
        Test.stopTest();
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
}
