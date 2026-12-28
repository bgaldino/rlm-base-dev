/** Which status an asset gives its next line. The triggers' own tests cover the lines. */
@IsTest
private class RLM_ConstraintNodeStatusHandlerTest {

    private static final String LISTED = RLM_ConstraintNodeStatusTestData.listing('new');
    private static final String OLDER_LISTED = RLM_ConstraintNodeStatusTestData.listing('old');
    private static final String EMPTY_LIST = '{"cfgStatus":"Changed","attributes":[]}';

    private static Asset insertAsset() {
        Account acct = new Account(Name = 'RLM Handler Account');
        insert acct;
        Product2 product = new Product2(Name = 'RLM Handler Product', IsActive = true);
        insert product;
        return RLM_ConstraintNodeStatusTestData.newAsset(acct.Id, product.Id);
    }

    private static String statusFor(List<String> newestFirst) {
        Id assetId = insertAsset().Id;
        RLM_ConstraintNodeStatusHandler.testHistory =
            RLM_ConstraintNodeStatusTestData.historyOf(assetId, newestFirst);
        Test.startTest();
        Map<Id, String> found = RLM_ConstraintNodeStatusHandler.statusByAsset(new Set<Id>{ assetId });
        Test.stopTest();
        return found.get(assetId);
    }

    @IsTest
    static void theNewestOfSeveralListsIsUsed() {
        Assert.areEqual(LISTED, statusFor(new List<String>{ LISTED, OLDER_LISTED }), 'The newest list wins');
    }

    @IsTest
    static void aBlankNewestRowIsPassedOver() {
        Assert.areEqual(LISTED, statusFor(new List<String>{ null, LISTED, OLDER_LISTED }),
            'An asset amended by an order before the trigger existed still gives its last known status');
    }

    @IsTest
    static void anEmptyListIsPassedOver() {
        Assert.areEqual(LISTED, statusFor(new List<String>{ EMPTY_LIST, LISTED }),
            'The status a rules-off order leaves does not hide the one that lists the answers');
    }

    @IsTest
    static void withNoListAnywhereTheNewestStatusIsUsed() {
        String sold = '{"cfgStatus":"User","attributes":[]}';
        Assert.areEqual(sold, statusFor(new List<String>{ null, sold, EMPTY_LIST }),
            'A product with no attributes keeps its own line status');
    }

    @IsTest
    static void textThatIsNotAStatusDoesNotHideOne() {
        Assert.areEqual(LISTED, statusFor(new List<String>{ 'not json', '[1]', LISTED }),
            'Text that lists no attributes does not hide a status that does');
    }

    @IsTest
    static void textThatIsNotAStatusIsUsedWhenThereIsNoOther() {
        Assert.areEqual('not json', statusFor(new List<String>{ null, 'not json' }),
            'With nothing better, the newest text is passed on as it is');
    }

    @IsTest
    static void onlyBlankRowsGiveNothing() {
        Assert.isNull(statusFor(new List<String>{ null, null }), 'There is no status to give');
    }

    /** The query itself, against saved rows, where the org lets a test insert them. */
    @IsTest
    static void savedHistoryIsReadByActionDateThenCreatedDate() {
        if (!RLM_ConstraintNodeStatusTestData.canInsertHistory()) {
            return;
        }
        Id assetId = insertAsset().Id;
        // The latest action is inserted first, so insert order alone would pick the older one.
        List<AssetAction> actions = new List<AssetAction>();
        for (Integer daysAgo : new List<Integer>{ 1, 30 }) {
            actions.add(new AssetAction(
                AssetId = assetId,
                ActionDate = Datetime.now().addDays(-daysAgo),
                Amount = 0,
                MrrChange = 0,
                QuantityChange = 0,
                CategoryEnum = 'Other',
                Type = 'Change'
            ));
        }
        insert actions;
        List<AssetActionSource> sources = new List<AssetActionSource>{
            new AssetActionSource(AssetActionId = actions[0].Id, RLM_ConstraintEngineNodeStatus__c = LISTED),
            new AssetActionSource(AssetActionId = actions[0].Id,
                RLM_ConstraintEngineNodeStatus__c = RLM_ConstraintNodeStatusTestData.listing('stale')),
            new AssetActionSource(AssetActionId = actions[1].Id, RLM_ConstraintEngineNodeStatus__c = OLDER_LISTED)
        };
        insert sources;
        Test.setCreatedDate(sources[0].Id, Datetime.now().addHours(-1));
        Test.setCreatedDate(sources[1].Id, Datetime.now().addHours(-2));

        Test.startTest();
        Map<Id, String> found = RLM_ConstraintNodeStatusHandler.statusByAsset(new Set<Id>{ assetId });
        Test.stopTest();

        Assert.areEqual(LISTED, found.get(assetId), 'The newest source of the latest action is used');
    }

    /**
     * System mode on the queries: the user below can read none of the objects. Two things are not covered:
     * the sharing keyword, because a test can't make these objects private, and the OrderItemDetail
     * query, because a test can't insert those rows.
     */
    @IsTest
    static void theUserNeedsNoAccessToTheAssetOrItsHistory() {
        Asset a = insertAsset();
        Order o = new Order(
            AccountId = a.AccountId, EffectiveDate = Date.today(), Status = 'Draft',
            Pricebook2Id = Test.getStandardPricebookId()
        );
        insert o;
        OrderAction orderAmend = new OrderAction(OrderId = o.Id, SourceAssetId = a.Id, Type = 'Amend');
        insert orderAmend;
        Opportunity opp = new Opportunity(
            Name = 'RLM Handler Opportunity', AccountId = a.AccountId, StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opp;
        Quote q = new Quote(
            Name = 'RLM Handler Quote', OpportunityId = opp.Id, Status = 'Draft',
            Pricebook2Id = Test.getStandardPricebookId()
        );
        insert q;
        QuoteAction quoteAmend = new QuoteAction(QuoteId = q.Id, SourceAssetId = a.Id, Type = 'Amend');
        insert quoteAmend;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(), Product2Id = a.Product2Id, UnitPrice = 100, IsActive = true
        );
        insert pbe;
        OrderItem sold = new OrderItem(
            OrderId = o.Id, PricebookEntryId = pbe.Id, Quantity = 1, UnitPrice = 100,
            RLM_ConstraintEngineNodeStatus__c = LISTED
        );
        insert sold;
        List<AssetActionSource> sources = new List<AssetActionSource>{
            RLM_ConstraintNodeStatusTestData.sourceFrom(sold.Id, null)
        };
        List<OrderItem> orderLines = new List<OrderItem>{ new OrderItem(OrderActionId = orderAmend.Id) };
        List<QuoteLineItem> quoteLines = new List<QuoteLineItem>{ new QuoteLineItem(QuoteActionId = quoteAmend.Id) };
        User lowAccess = new User(
            LastName = 'RLM Low Access',
            Alias = 'rlmlow',
            Email = 'rlm.low.access@example.com',
            Username = 'rlm.low.access.' + UserInfo.getOrganizationId() + '@example.com',
            ProfileId = [SELECT Id FROM Profile WHERE Name = 'Minimum Access - Salesforce'].Id,
            TimeZoneSidKey = 'America/Los_Angeles',
            LocaleSidKey = 'en_US',
            EmailEncodingKey = 'UTF-8',
            LanguageLocaleKey = 'en_US'
        );
        insert lowAccess;

        System.runAs(lowAccess) {
            for (String objectName : new List<String>{ 'QuoteAction', 'OrderAction', 'OrderItem', 'AssetActionSource' }) {
                Assert.isTrue(refusedInUserMode(objectName), 'PRECONDITION: the user cannot read ' + objectName);
            }
            // The history query itself: in user mode it would throw here.
            RLM_ConstraintNodeStatusHandler.statusByAsset(new Set<Id>{ a.Id });
            RLM_ConstraintNodeStatusHandler.testHistory =
                RLM_ConstraintNodeStatusTestData.historyOf(a.Id, new List<String>{ LISTED });
            RLM_ConstraintNodeStatusHandler.stampOrderLines(orderLines);
            RLM_ConstraintNodeStatusHandler.stampQuoteLines(quoteLines);
            RLM_ConstraintNodeStatusHandler.stampSources(sources);
        }

        Assert.areEqual(LISTED, orderLines[0].RLM_ConstraintEngineNodeStatus__c, 'The order line is stamped');
        Assert.areEqual(LISTED, quoteLines[0].RLM_ConstraintEngineNodeStatus__c, 'The quote line is stamped');
        Assert.areEqual(LISTED, sources[0].RLM_ConstraintEngineNodeStatus__c, 'The asset action source is stamped');
    }

    private static Boolean refusedInUserMode(String objectName) {
        try {
            Database.query('SELECT Id FROM ' + objectName + ' LIMIT 1', AccessLevel.USER_MODE);
            return false;
        } catch (QueryException e) {
            return true;
        }
    }
}
