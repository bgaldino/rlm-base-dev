@IsTest
private class RLM_ApplyRenewalQuantityTest {

    // A QuoteLineItem with its QuoteAction.SourceAsset populated, built through JSON because
    // the relationship can't be assigned on an in-memory record.
    // In the measured renewal the line came at the asset's CurrentQuantity, so by default it is at it.
    private static QuoteLineItem renewLine(Id lineId, Decimal quantity, Decimal renewalQuantity) {
        return renewLine(lineId, quantity, renewalQuantity, quantity);
    }

    private static QuoteLineItem renewLine(Id lineId, Decimal quantity, Decimal renewalQuantity, Decimal currentQuantity) {
        Map<String, Object> asset = new Map<String, Object>{
            'attributes' => new Map<String, Object>{ 'type' => 'Asset' },
            'CurrentQuantity' => currentQuantity,
            'RLM_Renewal_Quantity__c' => renewalQuantity
        };
        Map<String, Object> action = new Map<String, Object>{
            'attributes' => new Map<String, Object>{ 'type' => 'QuoteAction' },
            'Type' => 'Renew',
            'SourceAsset' => asset
        };
        Map<String, Object> line = new Map<String, Object>{
            'attributes' => new Map<String, Object>{ 'type' => 'QuoteLineItem' },
            'Id' => lineId,
            'Quantity' => quantity,
            'QuoteAction' => action
        };
        return (QuoteLineItem) JSON.deserialize(JSON.serialize(line), QuoteLineItem.class);
    }

    private static Id fakeId(Schema.SObjectType type, Integer n) {
        String prefix = type.getDescribe().getKeyPrefix();
        return Id.valueOf(prefix + '0'.repeat(12 - String.valueOf(n).length()) + n);
    }

    // The running user, holding permission set RLM_AssetLifecycleActions. A field deployed
    // through the Metadata API gives no profile access, so without the set even an admin can't
    // read the new fields at API 68. A new test user would not do: it would lack the Revenue
    // Cloud permission set licenses, and QuoteAction would not resolve for it at all.
    private static User userWithActionSet() {
        User me = new User(Id = UserInfo.getUserId());
        System.runAs(me) {
            Id setId = [SELECT Id FROM PermissionSet WHERE Name = 'RLM_AssetLifecycleActions' LIMIT 1].Id;
            if ([SELECT COUNT() FROM PermissionSetAssignment WHERE AssigneeId = :me.Id AND PermissionSetId = :setId] == 0) {
                insert new PermissionSetAssignment(AssigneeId = me.Id, PermissionSetId = setId);
            }
        }
        return me;
    }

    @IsTest
    static void changedQuantitiesKeepsOnlyPositiveDifferentValues() {
        Id changedLine = fakeId(QuoteLineItem.getSObjectType(), 1);
        List<QuoteLineItem> lines = new List<QuoteLineItem>{
            renewLine(changedLine, 10, 6),
            renewLine(fakeId(QuoteLineItem.getSObjectType(), 2), 10, 10),
            renewLine(fakeId(QuoteLineItem.getSObjectType(), 3), 10, null),
            renewLine(fakeId(QuoteLineItem.getSObjectType(), 4), 10, 0),
            renewLine(fakeId(QuoteLineItem.getSObjectType(), 5), 10, -2),
            // Changed after the renewal (by a rep, or a deep clone of an applied quote): kept.
            renewLine(fakeId(QuoteLineItem.getSObjectType(), 6), 8, 6, 10)
        };

        Map<Id, Decimal> changed = RLM_ApplyRenewalQuantity.changedQuantities(lines);

        System.assertEquals(1, changed.size(), 'Only the line still at the asset\'s quantity whose asset asks for a different positive quantity changes: ' + changed);
        System.assertEquals(6, changed.get(changedLine));
    }

    @IsTest
    static void graphHasTheQuoteAndOneNodePerChangedLine() {
        Id quoteId = fakeId(Quote.getSObjectType(), 1);
        Map<Id, Decimal> changes = new Map<Id, Decimal>{
            fakeId(QuoteLineItem.getSObjectType(), 1) => 6,
            fakeId(QuoteLineItem.getSObjectType(), 2) => 3.5
        };

        // The RevSalesTrxn types can't be serialized or read back in a test, so this checks the
        // node count; the live run checks what Place Sales Transaction does with them. The flag is
        // not in the graph (its quote node changes no field): it is set after a successful call, so
        // a failed line can't set it.
        System.assertEquals(3, RLM_ApplyRenewalQuantity.graphNodes(quoteId, changes).size());
    }

    @IsTest
    static void errorTextJoinsErrorsAndNeverReturnsBlank() {
        System.assertEquals('Place Sales Transaction failed without an error message.', RLM_ApplyRenewalQuantity.errorText(null));
        System.assertEquals('Place Sales Transaction failed without an error message.', RLM_ApplyRenewalQuantity.errorText(new List<Object>()));
        System.assertEquals('(first, second)', RLM_ApplyRenewalQuantity.errorText(new List<Object>{ 'first', 'second' }));
    }

    @IsTest
    static void emptyOrMissingRequestsReturnClearResults() {
        System.assertEquals(0, RLM_ApplyRenewalQuantity.apply(null).size());
        System.assertEquals(0, RLM_ApplyRenewalQuantity.apply(new List<RLM_ApplyRenewalQuantity.Request>()).size());

        List<RLM_ApplyRenewalQuantity.Result> results = RLM_ApplyRenewalQuantity.apply(
            new List<RLM_ApplyRenewalQuantity.Request>{ new RLM_ApplyRenewalQuantity.Request() }
        );
        System.assertEquals(1, results.size(), 'One result per request, in order.');
        System.assertEquals(false, results[0].isSuccess);
        System.assertEquals('No quote Id was given.', results[0].errorMessage);
    }

    @IsTest
    static void quoteWithoutRenewLinesIsLeftAlone() {
        System.runAs(userWithActionSet()) {
            Account account = new Account(Name = 'RLM Apply Renewal Quantity Test');
            insert account;
            Opportunity opportunity = new Opportunity(
                Name = 'RLM Apply Renewal Quantity Test',
                AccountId = account.Id,
                StageName = 'Prospecting',
                CloseDate = Date.today().addDays(30)
            );
            insert opportunity;
            Quote quote = new Quote(Name = 'RLM Apply Renewal Quantity Test', OpportunityId = opportunity.Id, Pricebook2Id = Test.getStandardPricebookId(), Status = 'Draft');
            insert quote;

            RLM_ApplyRenewalQuantity.Request request = new RLM_ApplyRenewalQuantity.Request();
            request.quoteId = quote.Id;
            List<RLM_ApplyRenewalQuantity.Result> results = RLM_ApplyRenewalQuantity.apply(
                new List<RLM_ApplyRenewalQuantity.Request>{ request }
            );

            System.assertEquals(true, results[0].isSuccess, 'Expected success, got: ' + results[0].errorMessage);
            System.assertEquals(0, results[0].linesChanged);
            Quote after = [SELECT RLM_Renewal_Quantity_Applied__c FROM Quote WHERE Id = :quote.Id];
            System.assertEquals(false, after.RLM_Renewal_Quantity_Applied__c, 'A quote with no Renew lines is not marked.');
        }
    }

    private class FakePlacer extends RLM_ApplyRenewalQuantity.TransactionPlacer {
        String error;
        Map<Id, Decimal> sent;
        FakePlacer(String error) { this.error = error; }
        public override String place(Id quoteId, Map<Id, Decimal> newQuantityByLine) {
            sent = newQuantityByLine;
            return error;
        }
    }

    private class ThrowingPlacer extends RLM_ApplyRenewalQuantity.TransactionPlacer {
        public override String place(Id quoteId, Map<Id, Decimal> newQuantityByLine) {
            throw new CalloutException('graph rejected');
        }
    }

    @IsTest
    static void aThrowingPlaceSalesTransactionFailsOnlyThatQuote() {
        RLM_ApplyRenewalQuantity.placer = new ThrowingPlacer();
        RLM_ApplyRenewalQuantity.Result result = new RLM_ApplyRenewalQuantity.Result();
        result.quoteId = fakeId(Quote.getSObjectType(), 1);

        RLM_ApplyRenewalQuantity.placeChanges(result, new Map<Id, Decimal>{ fakeId(QuoteLineItem.getSObjectType(), 1) => 6 });

        System.assertEquals(false, result.isSuccess);
        System.assertEquals(0, result.linesChanged);
        System.assertEquals('Place Sales Transaction failed: graph rejected', result.errorMessage);
    }

    @IsTest
    static void changedLinesGoToPlaceSalesTransactionAndAreCounted() {
        FakePlacer fake = new FakePlacer(null);
        RLM_ApplyRenewalQuantity.placer = fake;
        RLM_ApplyRenewalQuantity.Result result = new RLM_ApplyRenewalQuantity.Result();
        result.quoteId = fakeId(Quote.getSObjectType(), 1);
        Map<Id, Decimal> changes = new Map<Id, Decimal>{ fakeId(QuoteLineItem.getSObjectType(), 1) => 6 };

        RLM_ApplyRenewalQuantity.placeChanges(result, changes);

        System.assertEquals(true, result.isSuccess);
        System.assertEquals(1, result.linesChanged);
        System.assertEquals(changes, fake.sent);
    }

    @IsTest
    static void aFailedPlaceSalesTransactionIsReported() {
        RLM_ApplyRenewalQuantity.placer = new FakePlacer('"pricing failed"');
        RLM_ApplyRenewalQuantity.Result result = new RLM_ApplyRenewalQuantity.Result();
        result.quoteId = fakeId(Quote.getSObjectType(), 1);

        RLM_ApplyRenewalQuantity.placeChanges(result, new Map<Id, Decimal>{ fakeId(QuoteLineItem.getSObjectType(), 1) => 6 });

        System.assertEquals(false, result.isSuccess);
        System.assertEquals(0, result.linesChanged);
        System.assertEquals('"pricing failed"', result.errorMessage);
    }

    @IsTest
    static void renewLinesWithNothingToChangeStillMarkTheQuote() {
        System.runAs(userWithActionSet()) {
            Account account = new Account(Name = 'RLM Apply Renewal Quantity Test');
            insert account;
            Opportunity opportunity = new Opportunity(
                Name = 'RLM Apply Renewal Quantity Test',
                AccountId = account.Id,
                StageName = 'Prospecting',
                CloseDate = Date.today().addDays(30)
            );
            insert opportunity;
            Quote quote = new Quote(Name = 'RLM Apply Renewal Quantity Test', OpportunityId = opportunity.Id, Pricebook2Id = Test.getStandardPricebookId(), Status = 'Draft');
            insert quote;
            RLM_ApplyRenewalQuantity.placer = new FakePlacer('should not be called');
            RLM_ApplyRenewalQuantity.Result result = new RLM_ApplyRenewalQuantity.Result();
            result.quoteId = quote.Id;

            RLM_ApplyRenewalQuantity.markApplied(new List<RLM_ApplyRenewalQuantity.Result>{ result });

            System.assertEquals(true, result.isSuccess, 'Expected success, got: ' + result.errorMessage);
            Quote after = [SELECT RLM_Renewal_Quantity_Applied__c FROM Quote WHERE Id = :quote.Id];
            System.assertEquals(true, after.RLM_Renewal_Quantity_Applied__c, 'The flag is set so the flow runs once.');
        }
    }

    @IsTest
    static void aFailedFlagUpdateIsReportedPerQuote() {
        RLM_ApplyRenewalQuantity.Result missing = new RLM_ApplyRenewalQuantity.Result();
        missing.quoteId = fakeId(Quote.getSObjectType(), 1);

        RLM_ApplyRenewalQuantity.markApplied(new List<RLM_ApplyRenewalQuantity.Result>{ missing });

        System.assertEquals(false, missing.isSuccess, 'A quote that does not exist cannot be marked.');
        System.assertNotEquals(null, missing.errorMessage);
        RLM_ApplyRenewalQuantity.markApplied(new List<RLM_ApplyRenewalQuantity.Result>());
    }

    @IsTest
    static void userWithoutThePermissionSetGetsAClearError() {
        Account account = new Account(Name = 'RLM Apply Renewal Quantity Test');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = 'RLM Apply Renewal Quantity Test',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opportunity;
        Quote quote = new Quote(Name = 'RLM Apply Renewal Quantity Test', OpportunityId = opportunity.Id, Pricebook2Id = Test.getStandardPricebookId(), Status = 'Draft');
        insert quote;
        Boolean hasSet = ![SELECT Id FROM PermissionSetAssignment WHERE AssigneeId = :UserInfo.getUserId() AND PermissionSet.Name = 'RLM_AssetLifecycleActions' LIMIT 1].isEmpty();
        if (hasSet) {
            return;
        }

        RLM_ApplyRenewalQuantity.Request request = new RLM_ApplyRenewalQuantity.Request();
        request.quoteId = quote.Id;
        RLM_ApplyRenewalQuantity.Result result = RLM_ApplyRenewalQuantity.apply(
            new List<RLM_ApplyRenewalQuantity.Request>{ request }
        )[0];

        System.assertEquals(false, result.isSuccess, 'Without the field access the read fails and says so.');
        System.assert(result.errorMessage.contains('RLM_AssetLifecycleActions'), result.errorMessage);
    }
}
