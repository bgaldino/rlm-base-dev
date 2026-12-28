@IsTest
private class RLM_AssetActionSourceTriggerTest {

    private static final String ORDER_STATUS = '{"cfgStatus":"User","attributes":[{"attributeName":"sites","cfgStatus":"User"}]}';
    private static final String PRESET_STATUS = '{"node":"preset"}';

    private class Fixture {
        Account account;
        Order order;
        PricebookEntry pbe;
        AssetAction action;
    }

    private static Fixture buildOrder() {
        Fixture f = new Fixture();
        f.account = new Account(Name = 'RLM Node Status Account');
        insert f.account;
        Product2 product = new Product2(Name = 'RLM Node Status Product', IsActive = true);
        insert product;
        f.pbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(), Product2Id = product.Id, UnitPrice = 100, IsActive = true
        );
        insert f.pbe;
        f.order = new Order(
            AccountId = f.account.Id,
            EffectiveDate = Date.today(),
            Status = 'Draft',
            Pricebook2Id = Test.getStandardPricebookId()
        );
        insert f.order;
        return f;
    }

    /** Only where the org lets a test insert asset history. */
    private static Fixture buildFixture() {
        Fixture f = buildOrder();
        Asset a = new Asset(Name = 'RLM Node Status Asset', AccountId = f.account.Id, Product2Id = f.pbe.Product2Id);
        insert a;
        f.action = new AssetAction(
            AssetId = a.Id,
            ActionDate = Datetime.now(),
            Amount = 0,
            MrrChange = 0,
            QuantityChange = 0,
            CategoryEnum = 'Other',
            Type = 'Change'
        );
        insert f.action;
        return f;
    }

    private static OrderItem orderItem(Fixture f, String status) {
        OrderItem item = new OrderItem(
            OrderId = f.order.Id,
            PricebookEntryId = f.pbe.Id,
            Quantity = 1,
            UnitPrice = 100,
            RLM_ConstraintEngineNodeStatus__c = status
        );
        insert item;
        return item;
    }

    private static AssetActionSource source(Fixture f, Id referenceId, String status) {
        return new AssetActionSource(
            AssetActionId = f.action.Id,
            ReferenceEntityItemId = referenceId,
            RLM_ConstraintEngineNodeStatus__c = status
        );
    }

    /** The trigger itself, on saved rows. */
    @IsTest
    static void blankSourceTakesItsOrderProductsStatus() {
        if (!RLM_ConstraintNodeStatusTestData.canInsertHistory()) {
            return;
        }
        Fixture f = buildFixture();
        OrderItem withStatus = orderItem(f, ORDER_STATUS);
        List<AssetActionSource> sources = new List<AssetActionSource>();
        for (Integer i = 0; i < 200; i++) {
            sources.add(source(f, withStatus.Id, null));
        }

        Test.startTest();
        insert sources;
        Test.stopTest();

        for (AssetActionSource saved : [
            SELECT RLM_ConstraintEngineNodeStatus__c FROM AssetActionSource WHERE Id IN :sources
        ]) {
            Assert.areEqual(ORDER_STATUS, saved.RLM_ConstraintEngineNodeStatus__c,
                'Each blank source carries its order product\'s node status');
        }
    }

    // The rules, on unsaved sources, so they run on every org.

    @IsTest
    static void presetStatusIsKept() {
        OrderItem withStatus = orderItem(buildOrder(), ORDER_STATUS);
        AssetActionSource preset = RLM_ConstraintNodeStatusTestData.sourceFrom(withStatus.Id, PRESET_STATUS);
        AssetActionSource blank = RLM_ConstraintNodeStatusTestData.sourceFrom(withStatus.Id, null);

        RLM_ConstraintNodeStatusHandler.stampSources(new List<AssetActionSource>{ preset, blank });

        Assert.areEqual(PRESET_STATUS, preset.RLM_ConstraintEngineNodeStatus__c, 'A status already on the source is kept');
        Assert.areEqual(ORDER_STATUS, blank.RLM_ConstraintEngineNodeStatus__c, 'The blank source in the same batch is stamped');
    }

    @IsTest
    static void orderProductWithoutStatusLeavesSourceBlank() {
        Fixture f = buildOrder();
        AssetActionSource stamped = RLM_ConstraintNodeStatusTestData.sourceFrom(orderItem(f, ORDER_STATUS).Id, null);
        AssetActionSource blank = RLM_ConstraintNodeStatusTestData.sourceFrom(orderItem(f, null).Id, null);

        RLM_ConstraintNodeStatusHandler.stampSources(new List<AssetActionSource>{ stamped, blank });

        Assert.areEqual(ORDER_STATUS, stamped.RLM_ConstraintEngineNodeStatus__c, 'The sourced row in the same batch is stamped');
        Assert.isNull(blank.RLM_ConstraintEngineNodeStatus__c, 'A source whose order product has no status stays blank');
    }

    @IsTest
    static void sourceWithoutReferenceIsLeftAsIs() {
        AssetActionSource noReference = RLM_ConstraintNodeStatusTestData.sourceFrom(null, null);

        Test.startTest();
        RLM_ConstraintNodeStatusHandler.stampSources(new List<AssetActionSource>{ noReference });
        Integer queries = Limits.getQueries();
        Test.stopTest();

        Assert.isNull(noReference.RLM_ConstraintEngineNodeStatus__c, 'A source with no reference item stays blank');
        Assert.areEqual(0, queries, 'Nothing is read for it');
    }

    @IsTest
    static void twoHundredSourcesCostOneQuery() {
        OrderItem withStatus = orderItem(buildOrder(), ORDER_STATUS);
        List<AssetActionSource> sources = new List<AssetActionSource>();
        for (Integer i = 0; i < 200; i++) {
            sources.add(RLM_ConstraintNodeStatusTestData.sourceFrom(withStatus.Id, null));
        }

        Test.startTest();
        RLM_ConstraintNodeStatusHandler.stampSources(sources);
        Integer queries = Limits.getQueries();
        Test.stopTest();

        Assert.areEqual(1, queries, 'One read of the order products');
        for (AssetActionSource source : sources) {
            Assert.areEqual(ORDER_STATUS, source.RLM_ConstraintEngineNodeStatus__c, 'Each source is stamped');
        }
    }
}
