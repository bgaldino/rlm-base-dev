@IsTest
private class RLM_OrderItemTriggerTest {

    private static final String PRESET_STATUS = '{"cfgStatus":"User","attributes":[{"attributeName":"preset","cfgStatus":"User"}]}';

    private class Fixture {
        Account account;
        Order order;
        PricebookEntry pbe;
    }

    private static Fixture buildFixture() {
        Fixture f = new Fixture();
        f.account = new Account(Name = 'RLM Order Node Status Account');
        insert f.account;
        Product2 product = new Product2(Name = 'RLM Order Node Status Product', IsActive = true);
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

    private static String listing(String attributeName) {
        return RLM_ConstraintNodeStatusTestData.listing(attributeName);
    }

    /** An asset whose sources have these statuses, newest first. */
    private static Asset assetWith(Fixture f, List<String> newestFirst) {
        Asset a = RLM_ConstraintNodeStatusTestData.newAsset(f.account.Id, f.pbe.Product2Id);
        if (RLM_ConstraintNodeStatusHandler.testHistory == null) {
            RLM_ConstraintNodeStatusHandler.testHistory = new List<AssetActionSource>();
        }
        RLM_ConstraintNodeStatusHandler.testHistory.addAll(
            RLM_ConstraintNodeStatusTestData.historyOf(a.Id, newestFirst)
        );
        return a;
    }

    private static OrderAction orderAction(Fixture f, Id sourceAssetId, String actionType) {
        OrderAction action = new OrderAction(OrderId = f.order.Id, SourceAssetId = sourceAssetId, Type = actionType);
        insert action;
        return action;
    }

    private static OrderItem line(Fixture f, Id orderActionId, String status) {
        return new OrderItem(
            OrderId = f.order.Id,
            PricebookEntryId = f.pbe.Id,
            Quantity = 1,
            UnitPrice = 100,
            OrderActionId = orderActionId,
            RLM_ConstraintEngineNodeStatus__c = status
        );
    }

    /** An amendment line must state the quantity it starts from. */
    private static OrderItem amendLine(Fixture f, Id assetId, String status) {
        OrderItem item = line(f, orderAction(f, assetId, 'Amend').Id, status);
        item.StartQuantity = 1;
        return item;
    }

    /** An amendment line of an asset whose newest source lists `answer`, to insert beside the line under test. */
    private static OrderItem sourcedLine(Fixture f) {
        Asset a = assetWith(f, new List<String>{ listing('answer') });
        return amendLine(f, a.Id, null);
    }

    private static String statusOf(Id lineId) {
        return [SELECT RLM_ConstraintEngineNodeStatus__c FROM OrderItem WHERE Id = :lineId]
            .RLM_ConstraintEngineNodeStatus__c;
    }

    @IsTest
    static void twoHundredLinesEachTakeTheirOwnAssetsStatus() {
        Fixture f = buildFixture();
        Asset assetA = assetWith(f, new List<String>{ listing('a'), listing('old') });
        Asset assetB = assetWith(f, new List<String>{ listing('b'), listing('old') });
        OrderAction amendA = orderAction(f, assetA.Id, 'Amend');
        OrderAction amendB = orderAction(f, assetB.Id, 'Amend');
        List<OrderItem> lines = new List<OrderItem>();
        for (Integer i = 0; i < 200; i++) {
            OrderItem item = line(f, Math.mod(i, 2) == 0 ? amendA.Id : amendB.Id, null);
            item.StartQuantity = 1;
            lines.add(item);
        }

        Test.startTest();
        insert lines;
        Test.stopTest();

        Map<Id, String> expected = new Map<Id, String>{ amendA.Id => listing('a'), amendB.Id => listing('b') };
        List<OrderItem> saved = [
            SELECT OrderActionId, RLM_ConstraintEngineNodeStatus__c FROM OrderItem WHERE Id IN :lines
        ];
        Assert.areEqual(200, saved.size(), 'All 200 lines were saved');
        for (OrderItem item : saved) {
            Assert.isTrue(expected.containsKey(item.OrderActionId), 'PRECONDITION: the line kept its order action');
            Assert.areEqual(expected.get(item.OrderActionId), item.RLM_ConstraintEngineNodeStatus__c,
                'Each line carries the newest status of its own asset');
        }
    }

    @IsTest
    static void twoHundredLinesCostTwoQueries() {
        Fixture f = buildFixture();
        List<OrderItem> lines = new List<OrderItem>();
        for (Integer i = 0; i < 10; i++) {
            Asset a = RLM_ConstraintNodeStatusTestData.newAsset(f.account.Id, f.pbe.Product2Id);
            OrderAction amend = orderAction(f, a.Id, 'Amend');
            for (Integer j = 0; j < 20; j++) {
                lines.add(line(f, amend.Id, null));
            }
        }

        Test.startTest();
        RLM_ConstraintNodeStatusHandler.stampOrderLines(lines);
        Integer queries = Limits.getQueries();
        Test.stopTest();

        Assert.areEqual(200, lines.size(), 'PRECONDITION: a full trigger batch');
        Assert.areEqual(2, queries, 'One query for the actions and one for the sources, whatever the line count');
    }

    @IsTest
    static void newSaleLinesCostNoQuery() {
        Fixture f = buildFixture();
        List<OrderItem> lines = new List<OrderItem>{ line(f, null, null), line(f, null, PRESET_STATUS) };

        Test.startTest();
        RLM_ConstraintNodeStatusHandler.stampOrderLines(lines);
        Integer queries = Limits.getQueries();
        insert lines;
        Test.stopTest();

        Assert.areEqual(0, queries, 'No line has an order action, so nothing is read');
        Assert.isNull(statusOf(lines[0].Id), 'A new-sale line stays blank');
        Assert.areEqual(PRESET_STATUS, statusOf(lines[1].Id), 'A new-sale line with a status keeps it');
    }

    @IsTest
    static void statusAlreadyOnTheLineIsKept() {
        // An order made from an amendment quote arrives with the quote line's status.
        Fixture f = buildFixture();
        Asset a = assetWith(f, new List<String>{ listing('answer') });
        OrderItem preset = amendLine(f, a.Id, PRESET_STATUS);
        OrderItem sourced = sourcedLine(f);

        Test.startTest();
        insert new List<OrderItem>{ sourced, preset };
        Test.stopTest();

        Assert.areEqual(listing('answer'), statusOf(sourced.Id), 'The blank line in the same batch is stamped');
        Assert.areEqual(PRESET_STATUS, statusOf(preset.Id), 'The status the line arrived with is kept');
    }

    @IsTest
    static void newestRowsWithoutAnAttributeListArePassedOver() {
        Fixture f = buildFixture();
        Asset a = assetWith(f, new List<String>{ null, '{"cfgStatus":"Changed","attributes":[]}', listing('answer') });
        OrderItem item = amendLine(f, a.Id, null);

        Test.startTest();
        insert item;
        Test.stopTest();

        Assert.areEqual(listing('answer'), statusOf(item.Id), 'The newest status that lists attributes is used');
    }

    @IsTest
    static void lineWithoutASourceStaysBlank() {
        Fixture f = buildFixture();
        OrderItem noAsset = line(f, orderAction(f, null, 'Add').Id, null);
        OrderItem noStatus = amendLine(f, assetWith(f, new List<String>{ null }).Id, null);
        OrderItem sourced = sourcedLine(f);

        Test.startTest();
        insert new List<OrderItem>{ sourced, noAsset, noStatus };
        Test.stopTest();

        Assert.areEqual(listing('answer'), statusOf(sourced.Id), 'The sourced line in the same batch is stamped');
        Assert.isNull(statusOf(noAsset.Id), 'A line whose order action has no source asset stays blank');
        Assert.isNull(statusOf(noStatus.Id), 'A line whose asset has no status stays blank');
    }
}
