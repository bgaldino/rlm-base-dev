@isTest
private class RLM_MFG_OrderToServiceContractTest {

    // Builds an order + quote with `parentCount` covered-asset service-contract parent
    // lines. Child/bundle quote lines are not created here because
    // QuoteLineItem.ParentQuoteLineItemId is not writeable from Apex — the maintenance
    // expansion logic is covered directly via copiesForChild() instead.
    private static Id buildScenario(Integer parentCount) {
        Account acct = new Account(
            Name = 'Test Account',
            BillingStreet = '1 Market St', BillingCity = 'San Francisco',
            BillingState = 'CA', BillingPostalCode = '94105', BillingCountry = 'US',
            ShippingStreet = '1 Market St', ShippingCity = 'San Francisco',
            ShippingState = 'CA', ShippingPostalCode = '94105', ShippingCountry = 'US'
        );
        insert acct;

        Contact con = new Contact(LastName = 'Tester', AccountId = acct.Id);
        insert con;

        Id stdPbId = Test.getStandardPricebookId();

        Product2 scProd = new Product2(Name = 'Generator Service Contract', IsActive = true);
        insert scProd;

        PricebookEntry scPbe = new PricebookEntry(
            Pricebook2Id = stdPbId, Product2Id = scProd.Id, UnitPrice = 100, IsActive = true);
        insert scPbe;

        Opportunity opp = new Opportunity(
            Name = 'Test Opp', StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30), AccountId = acct.Id, Pricebook2Id = stdPbId);
        insert opp;

        Quote qt = new Quote(
            Name = 'Test Quote', OpportunityId = opp.Id, Pricebook2Id = stdPbId, ContactId = con.Id);
        insert qt;

        Order ord = new Order(
            AccountId = acct.Id, QuoteId = qt.Id, Pricebook2Id = stdPbId,
            EffectiveDate = Date.today(), Status = 'Draft');
        insert ord;

        if (parentCount > 0) {
            List<Asset> assets = new List<Asset>();
            for (Integer i = 0; i < parentCount; i++) {
                assets.add(new Asset(Name = 'Asset ' + i, AccountId = acct.Id, Product2Id = scProd.Id));
            }
            insert assets;

            List<QuoteLineItem> parents = new List<QuoteLineItem>();
            for (Integer i = 0; i < parentCount; i++) {
                parents.add(new QuoteLineItem(
                    QuoteId = qt.Id, Product2Id = scProd.Id, PricebookEntryId = scPbe.Id,
                    Quantity = 1, UnitPrice = 100,
                    StartDate = Date.today(), EndDate = Date.today().addYears(1),
                    RLM_MFG_Covered_Asset__c = assets[i].Id));
            }
            insert parents;
        }

        return ord.Id;
    }

    private static RLM_MFG_OrderToServiceContract.Request makeRequest(Id orderId) {
        RLM_MFG_OrderToServiceContract.Request req = new RLM_MFG_OrderToServiceContract.Request();
        req.orderId = orderId;
        return req;
    }

    // Fabricates a QuoteLineItem with the read-only formula field populated.
    private static QuoteLineItem fakeChild(String productName, Decimal qty) {
        Map<String, Object> m = new Map<String, Object>{
            'RLM_MFG_Product_Name_formula__c' => productName,
            'Quantity' => qty
        };
        return (QuoteLineItem) JSON.deserialize(JSON.serialize(m), QuoteLineItem.class);
    }

    // Runs the action for one order and returns the message of the class's own exception,
    // or null when the action did not throw it.
    private static String refusalMessage(Id orderId) {
        try {
            RLM_MFG_OrderToServiceContract.createServiceContracts(
                new List<RLM_MFG_OrderToServiceContract.Request>{ makeRequest(orderId) });
        } catch (RLM_MFG_OrderToServiceContract.RLM_MFG_OrderToServiceContractException e) {
            return e.getMessage();
        }
        return null;
    }

    private static void assertNothingWritten() {
        Assert.areEqual(0, [SELECT COUNT() FROM ServiceContract], 'No service contract is created');
        Assert.areEqual(0, [SELECT COUNT() FROM Entitlement], 'No entitlement is created');
        Assert.areEqual(0, [SELECT COUNT() FROM ContractLineItem], 'No contract line item is created');
    }

    // Apex cannot write QuoteLineItem.NetUnitPrice and nothing prices these quotes, so every
    // line buildScenario() inserts is unpriced. These tests therefore cover only the refusal.
    // No Apex test here covers successful creation: that needs a priced quote on an org, checked
    // by hand. The lines do carry a UnitPrice, so the tests also show that the action does not
    // fall back to it.
    @isTest
    static void unpricedLine_isRefusedAndWritesNothing() {
        Id orderId = buildScenario(1);
        QuoteLineItem line = [SELECT Id, UnitPrice, NetUnitPrice FROM QuoteLineItem];
        Assert.areEqual(100, line.UnitPrice, 'The line has a unit price');
        Assert.isNull(line.NetUnitPrice, 'The line has no net unit price');

        Test.startTest();
        String message = refusalMessage(orderId);
        Test.stopTest();

        Assert.isNotNull(message, 'An unpriced quote line must be refused with the class exception');
        Assert.isTrue(message.contains('without a net unit price'), 'Unexpected message: ' + message);
        Assert.isTrue(message.contains('If this is a new sale, price the quote'),
            'Pricing the quote is advised for a new sale only: ' + message);
        Assert.isTrue(message.contains('do not reprice that quote after its order is activated'),
            'The message warns about lines that change an existing asset: ' + message);
        Assert.isTrue(message.contains(line.Id), 'The message names the quote line: ' + message);
        Assert.isTrue(message.contains('Generator Service Contract'), 'The message names the product: ' + message);
        assertNothingWritten();
    }

    @isTest
    static void severalUnpricedLines_areAllNamed() {
        Id orderId = buildScenario(2);

        Test.startTest();
        String message = refusalMessage(orderId);
        Test.stopTest();

        Assert.isNotNull(message, 'Unpriced quote lines must be refused with the class exception');
        List<QuoteLineItem> lines = [SELECT Id FROM QuoteLineItem];
        Assert.areEqual(2, lines.size(), 'Two quote lines in the scenario');
        for (QuoteLineItem line : lines) {
            Assert.isTrue(message.contains(line.Id), 'The message names every unpriced line: ' + message);
        }
        assertNothingWritten();
    }

    @isTest
    static void noServiceContractLines_throws() {
        Id orderId = buildScenario(0);

        Test.startTest();
        Boolean threw = false;
        try {
            RLM_MFG_OrderToServiceContract.createServiceContracts(
                new List<RLM_MFG_OrderToServiceContract.Request>{ makeRequest(orderId) });
        } catch (RLM_MFG_OrderToServiceContract.RLM_MFG_OrderToServiceContractException e) {
            threw = true;
        }
        Test.stopTest();

        System.assert(threw, 'Expected exception when no service contract quote lines exist');
    }

    @isTest
    static void nullRequest_throws() {
        Test.startTest();
        Boolean threw = false;
        try {
            RLM_MFG_OrderToServiceContract.createServiceContracts(null);
        } catch (RLM_MFG_OrderToServiceContract.RLM_MFG_OrderToServiceContractException e) {
            threw = true;
        }
        Test.stopTest();

        System.assert(threw, 'Expected exception for null request');
    }

    @isTest
    static void moreThanOneRequest_isRefusedAndCreatesNothing() {
        // A real order with a service contract line passes every check on the request itself,
        // so the refusal can only come from the request count.
        Id orderId = buildScenario(1);

        String message;
        Integer queriesUsed;
        Test.startTest();
        try {
            RLM_MFG_OrderToServiceContract.createServiceContracts(
                new List<RLM_MFG_OrderToServiceContract.Request>{
                    makeRequest(orderId), makeRequest(orderId)
                });
        } catch (RLM_MFG_OrderToServiceContract.RLM_MFG_OrderToServiceContractException e) {
            message = e.getMessage();
        }
        queriesUsed = Limits.getQueries();
        Test.stopTest();

        Assert.isNotNull(message, 'Two requests must be refused, not answered for the first one only');
        Assert.isTrue(message.contains('only one request at a time'), 'Unexpected message: ' + message);
        Assert.isTrue(message.contains('2 were received'), 'The message states the count: ' + message);
        Assert.areEqual(0, queriesUsed, 'The refusal comes before any query');
        Assert.areEqual(0, [SELECT COUNT() FROM ServiceContract], 'No service contract is created');
    }

    @isTest
    static void moreThanOneRequest_isRefusedWhenFirstHasNoOrder() {
        // The count is checked before the first request is read.
        String message;
        Test.startTest();
        try {
            RLM_MFG_OrderToServiceContract.createServiceContracts(
                new List<RLM_MFG_OrderToServiceContract.Request>{ makeRequest(null), makeRequest(null) });
        } catch (RLM_MFG_OrderToServiceContract.RLM_MFG_OrderToServiceContractException e) {
            message = e.getMessage();
        }
        Test.stopTest();

        Assert.isNotNull(message, 'Two requests must be refused');
        Assert.isTrue(message.contains('only one request at a time'), 'Unexpected message: ' + message);
    }

    @isTest
    static void invalidOrderId_throwsFriendlyError() {
        RLM_MFG_OrderToServiceContract.Request req = new RLM_MFG_OrderToServiceContract.Request();
        req.orderId = 'not-an-id';

        Test.startTest();
        Boolean threw = false;
        try {
            RLM_MFG_OrderToServiceContract.createServiceContracts(
                new List<RLM_MFG_OrderToServiceContract.Request>{ req });
        } catch (RLM_MFG_OrderToServiceContract.RLM_MFG_OrderToServiceContractException e) {
            threw = true;
            System.assert(e.getMessage().contains('Invalid order id'), 'Expected friendly invalid-id message');
        }
        Test.stopTest();

        System.assert(threw, 'Malformed order id should throw a friendly, catchable error');
    }

    @isTest
    static void maintenanceLine_expandsByQuantity() {
        System.assertEquals(3, RLM_MFG_OrderToServiceContract.copiesForChild(
            fakeChild('Annual Maintenance Visit', 3)), 'Maintenance line expands to qty');
        System.assertEquals(1, RLM_MFG_OrderToServiceContract.copiesForChild(
            fakeChild('Maintenance Visit', null)), 'Null qty maintenance defaults to 1');
        System.assertEquals(1, RLM_MFG_OrderToServiceContract.copiesForChild(
            fakeChild('Inspection Report', 5)), 'Non-maintenance line yields exactly one');
    }
}
