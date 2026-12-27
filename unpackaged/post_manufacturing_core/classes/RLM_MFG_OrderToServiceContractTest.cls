@isTest
private class RLM_MFG_OrderToServiceContractTest {

    // Builds an order + quote with `parentCount` covered-asset service-contract parent
    // lines. Child/bundle quote lines are not created here because
    // QuoteLineItem.ParentQuoteLineItemId is not writeable from Apex: tests that need them
    // build them in memory with fakeChild().
    private static Id buildScenario(Integer parentCount) {
        return buildScenario(parentCount, null);
    }

    // With a currency, every record that the platform or an automation of this repository keeps in
    // step (account, opportunity, quote, order) is created in it, and the product also gets an entry
    // in it. The entry in the default currency stays, as the one that must not be taken.
    private static Id buildScenario(Integer parentCount, String currencyCode) {
        Account acct = new Account(
            Name = 'Test Account',
            BillingStreet = '1 Market St', BillingCity = 'San Francisco',
            BillingState = 'CA', BillingPostalCode = '94105', BillingCountry = 'US',
            ShippingStreet = '1 Market St', ShippingCity = 'San Francisco',
            ShippingState = 'CA', ShippingPostalCode = '94105', ShippingCountry = 'US'
        );
        insert inCurrency(acct, currencyCode);

        Contact con = new Contact(LastName = 'Tester', AccountId = acct.Id);
        insert con;

        Id stdPbId = Test.getStandardPricebookId();

        Product2 scProd = new Product2(Name = 'Generator Service Contract', IsActive = true);
        insert scProd;

        PricebookEntry scPbe = new PricebookEntry(
            Pricebook2Id = stdPbId, Product2Id = scProd.Id, UnitPrice = 100, IsActive = true);
        insert scPbe;
        if (currencyCode != null) {
            scPbe = new PricebookEntry(
                Pricebook2Id = stdPbId, Product2Id = scProd.Id, UnitPrice = 90, IsActive = true);
            insert inCurrency(scPbe, currencyCode);
        }

        Opportunity opp = new Opportunity(
            Name = 'Test Opp', StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30), AccountId = acct.Id, Pricebook2Id = stdPbId);
        insert inCurrency(opp, currencyCode);

        Quote qt = new Quote(
            Name = 'Test Quote', OpportunityId = opp.Id, Pricebook2Id = stdPbId, ContactId = con.Id,
            Status = 'Draft');
        insert inCurrency(qt, currencyCode);

        Order ord = new Order(
            AccountId = acct.Id, QuoteId = qt.Id, Pricebook2Id = stdPbId,
            EffectiveDate = Date.today(), Status = 'Draft');
        insert inCurrency(ord, currencyCode);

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

    private static SObject inCurrency(SObject record, String currencyCode) {
        if (currencyCode != null) {
            record.put('CurrencyIsoCode', currencyCode);
        }
        return record;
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

    // A child line with the dates an entitlement takes from it. Null dates stay null.
    private static QuoteLineItem fakeChild(String productName, Decimal qty, Date startDate, Date endDate) {
        QuoteLineItem child = fakeChild(productName, qty);
        child.StartDate = startDate;
        child.EndDate = endDate;
        return child;
    }

    // The order's own quote lines, as the class reads them, with the net unit price that only
    // pricing can write. The records stay unpriced; only the copies in memory carry a price.
    private static List<QuoteLineItem> pricedLines(Id quoteId, List<Decimal> netUnitPrices) {
        List<QuoteLineItem> priced = new List<QuoteLineItem>();
        for (QuoteLineItem line : RLM_MFG_OrderToServiceContract.loadParentLines(quoteId)) {
            Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(JSON.serialize(line));
            m.put('NetUnitPrice', netUnitPrices[priced.size()]);
            priced.add((QuoteLineItem) JSON.deserialize(JSON.serialize(m), QuoteLineItem.class));
        }
        return priced;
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

    // Apex cannot write QuoteLineItem.NetUnitPrice, and nothing prices the quotes that
    // buildScenario() inserts. So the tests of a created contract give the class copies of the
    // lines that carry a net unit price in memory (pricedLines), and everything after that is real:
    // the price book entry lookup, the inserts and the result. The tests of a refused line call the
    // action itself. The lines do carry a UnitPrice of 100, so the tests also show that the class
    // does not use it.
    @isTest
    static void pricedLine_createsContractEntitlementsAndLine() {
        Order ord = RLM_MFG_OrderToServiceContract.loadOrder(buildScenario(1));
        List<QuoteLineItem> lines = pricedLines(ord.QuoteId, new List<Decimal>{ 80 });
        lines[0].Quantity = 2;
        Date startDate = Date.today().addDays(5);
        Date endDate = Date.today().addDays(200);
        Date childStart = Date.today().addDays(10);
        Date childEnd = Date.today().addDays(100);
        Map<Id, List<QuoteLineItem>> children = new Map<Id, List<QuoteLineItem>>{
            lines[0].Id => new List<QuoteLineItem>{
                fakeChild('Annual Maintenance Visit', 3, childStart, childEnd),
                fakeChild('Extended Warranty'.repeat(6), 5, null, null)
            }
        };
        RLM_MFG_OrderToServiceContract.Request req = makeRequest(ord.Id);
        req.serviceContractName = 'Named on the screen';
        req.description = 'Described on the screen';
        req.startDateOverride = startDate;
        req.endDateOverride = endDate;

        Test.startTest();
        List<RLM_MFG_OrderToServiceContract.Result> results =
            RLM_MFG_OrderToServiceContract.createFromLines(req, ord, lines, children);
        Test.stopTest();

        ServiceContract contract = [
            SELECT Id, Name, Description, AccountId, ContactId, Pricebook2Id, RLM_MFG_Quote__c,
                   StartDate, EndDate, BillingCity, ShippingPostalCode
            FROM ServiceContract
        ];
        Assert.areEqual(1, results.size(), 'One result for the one request');
        Assert.areEqual(contract.Id, results[0].primaryServiceContractId, 'The result names the contract');
        Assert.areEqual(new List<String>{ contract.Id }, results[0].serviceContractIds, 'And lists it');
        Assert.areEqual('Named on the screen', contract.Name, 'Name from the request');
        Assert.areEqual('Described on the screen', contract.Description, 'Description from the request');
        Assert.areEqual(ord.AccountId, contract.AccountId, 'Account of the order');
        Assert.areEqual(ord.Quote.ContactId, contract.ContactId, 'Contact of the quote');
        Assert.areEqual(ord.Pricebook2Id, contract.Pricebook2Id, 'Price book of the order');
        Assert.areEqual(ord.QuoteId, contract.RLM_MFG_Quote__c, 'Quote of the order');
        Assert.areEqual(startDate, contract.StartDate, 'Start date from the request');
        Assert.areEqual(endDate, contract.EndDate, 'End date from the request');
        Assert.areEqual('San Francisco', contract.BillingCity, 'Billing address of the account');
        Assert.areEqual('94105', contract.ShippingPostalCode, 'Shipping address of the account');

        ContractLineItem contractLine = [
            SELECT ServiceContractId, UnitPrice, Quantity, StartDate, EndDate, AssetId, PricebookEntryId, Product2Id
            FROM ContractLineItem
        ];
        Assert.areEqual(contract.Id, contractLine.ServiceContractId, 'The line is on the contract');
        Assert.areEqual(80, contractLine.UnitPrice, 'Unit price from the net unit price, not from UnitPrice');
        Assert.areEqual(2, contractLine.Quantity, 'Quantity of the quote line');
        Assert.areEqual(startDate, contractLine.StartDate, 'The line starts with its contract');
        Assert.areEqual(endDate, contractLine.EndDate, 'The line ends with its contract');
        Assert.areEqual(lines[0].RLM_MFG_Covered_Asset__c, contractLine.AssetId, 'The covered asset');
        Assert.areEqual([SELECT Id FROM PricebookEntry WHERE Product2Id = :lines[0].Product2Id].Id,
            contractLine.PricebookEntryId, 'The entry of the product in the order price book');
        Assert.areEqual(lines[0].Product2Id, contractLine.Product2Id, 'The product of the quote line');

        List<Entitlement> visits = [
            SELECT AccountId, ServiceContractId, StartDate, EndDate FROM Entitlement
            WHERE Name = 'Annual Maintenance Visit'
        ];
        Assert.areEqual(3, visits.size(), 'One entitlement for each maintenance visit');
        for (Entitlement visit : visits) {
            Assert.areEqual(contract.Id, visit.ServiceContractId, 'The entitlement is on the contract');
            Assert.areEqual(ord.AccountId, visit.AccountId, 'Account of the order');
            Assert.areEqual(childStart, visit.StartDate, 'Start date of the child line');
            Assert.areEqual(childEnd, visit.EndDate, 'End date of the child line');
        }
        Entitlement warranty = [
            SELECT Name, StartDate, EndDate FROM Entitlement WHERE Name LIKE 'Extended Warranty%'
        ];
        Assert.areEqual(80, warranty.Name.length(), 'A long product name is cut to the field length');
        Assert.areEqual(Date.today(), warranty.StartDate, 'Today when the child line has no start date');
        Assert.areEqual(Date.today().addYears(1), warranty.EndDate, 'One year when it has no end date');
    }

    @isTest
    static void severalPricedLines_createOneContractEach() {
        Order ord = RLM_MFG_OrderToServiceContract.loadOrder(buildScenario(3));
        List<QuoteLineItem> lines = pricedLines(ord.QuoteId, new List<Decimal>{ 80, 0, 70 });
        // Only one line has a child, so an entitlement on the wrong contract would show.
        Map<Id, List<QuoteLineItem>> children = new Map<Id, List<QuoteLineItem>>{
            lines[2].Id => new List<QuoteLineItem>{ fakeChild('Inspection Report', 1, null, null) }
        };
        // A name and dates apply to a single line only.
        RLM_MFG_OrderToServiceContract.Request req = makeRequest(ord.Id);
        req.serviceContractName = 'Not used';
        req.startDateOverride = Date.today().addDays(5);
        req.endDateOverride = Date.today().addDays(6);

        Test.startTest();
        List<RLM_MFG_OrderToServiceContract.Result> results =
            RLM_MFG_OrderToServiceContract.createFromLines(req, ord, lines, children);
        Integer dmlUsed = Limits.getDmlStatements();
        Test.stopTest();

        Assert.areEqual(4, dmlUsed, 'A savepoint and one insert for each object, whatever the number of lines');
        Assert.areEqual(3, results[0].serviceContractIds.size(), 'One contract for each line');
        Assert.areEqual(results[0].serviceContractIds[0], results[0].primaryServiceContractId,
            'The first contract is the primary one');
        Map<Id, ContractLineItem> lineByAsset = new Map<Id, ContractLineItem>();
        for (ContractLineItem contractLine : [
            SELECT AssetId, UnitPrice, StartDate, EndDate, ServiceContractId, ServiceContract.Name,
                   ServiceContract.StartDate, ServiceContract.EndDate
            FROM ContractLineItem
        ]) {
            lineByAsset.put(contractLine.AssetId, contractLine);
        }
        Assert.areEqual(3, lineByAsset.size(), 'One contract line for each covered asset');
        for (Integer i = 0; i < lines.size(); i++) {
            ContractLineItem contractLine = lineByAsset.get(lines[i].RLM_MFG_Covered_Asset__c);
            Assert.areEqual(lines[i].NetUnitPrice, contractLine.UnitPrice, 'Each line keeps its own net price');
            Assert.areEqual(results[0].serviceContractIds[i], contractLine.ServiceContractId,
                'The contracts are listed in the order of the lines');
            Assert.areEqual(lines[i].RLM_MFG_Covered_Asset__r.Name + ' Service Contract',
                contractLine.ServiceContract.Name, 'The contract is named after its asset');
            Assert.areEqual(Date.today(), contractLine.ServiceContract.StartDate, 'The contract starts today');
            Assert.areEqual(lines[i].EndDate, contractLine.ServiceContract.EndDate, 'And ends with its quote line');
            Assert.areEqual(contractLine.ServiceContract.StartDate, contractLine.StartDate, 'Same start date');
            Assert.areEqual(contractLine.ServiceContract.EndDate, contractLine.EndDate, 'Same end date');
        }
        Assert.areEqual(results[0].serviceContractIds[2], [SELECT ServiceContractId FROM Entitlement].ServiceContractId,
            'The entitlement is on the contract of its own parent line');
    }

    // Runs createFromLines and returns the error it lets through, or null.
    private static DmlException insertError(Order ord, List<QuoteLineItem> lines,
            Map<Id, List<QuoteLineItem>> children) {
        try {
            RLM_MFG_OrderToServiceContract.createFromLines(makeRequest(ord.Id), ord, lines, children);
        } catch (DmlException e) {
            return e;
        }
        return null;
    }

    @isTest
    static void failedEntitlement_leavesNothingBehind() {
        Order ord = RLM_MFG_OrderToServiceContract.loadOrder(buildScenario(1));
        List<QuoteLineItem> lines = pricedLines(ord.QuoteId, new List<Decimal>{ 80 });
        // An entitlement needs a name, and takes it from the child line.
        Map<Id, List<QuoteLineItem>> children = new Map<Id, List<QuoteLineItem>>{
            lines[0].Id => new List<QuoteLineItem>{ fakeChild(null, 1, null, null) }
        };

        Test.startTest();
        DmlException error = insertError(ord, lines, children);
        Test.stopTest();

        Assert.isNotNull(error, 'The error of the second insert reaches the caller');
        Assert.areEqual(new List<String>{ 'Name' }, error.getDmlFieldNames(0), 'The entitlement was refused');
        assertNothingWritten();
    }

    @isTest
    static void failedContractLine_leavesNothingBehind() {
        Order ord = RLM_MFG_OrderToServiceContract.loadOrder(buildScenario(1));
        List<QuoteLineItem> lines = pricedLines(ord.QuoteId, new List<Decimal>{ 80 });
        Map<Id, List<QuoteLineItem>> children = new Map<Id, List<QuoteLineItem>>{
            lines[0].Id => new List<QuoteLineItem>{ fakeChild('Inspection Report', 1, null, null) }
        };
        // More digits than the quantity of a contract line can have.
        lines[0].Quantity = 100000000000L;

        Test.startTest();
        DmlException error = insertError(ord, lines, children);
        Test.stopTest();

        Assert.isNotNull(error, 'The error of the third insert reaches the caller');
        Assert.areEqual(new List<String>{ 'Quantity' }, error.getDmlFieldNames(0), 'The contract line was refused');
        assertNothingWritten();
    }

    // The contract must be in the currency of the order, and its line on the entry in that currency.
    // Only an org with a second active currency can tell the currency of the order from the default one.
    // Elsewhere this test shows only that the contract and its line are created with the currency that
    // there is.
    @isTest
    static void orderInAnotherCurrency_createsContractInThatCurrency() {
        String other;
        if (UserInfo.isMultiCurrencyOrganization()) {
            for (SObject row : Database.query('SELECT IsoCode FROM CurrencyType WHERE IsActive = TRUE')) {
                if (row.get('IsoCode') != UserInfo.getDefaultCurrency()) {
                    other = (String) row.get('IsoCode');
                }
            }
        }
        Order ord = RLM_MFG_OrderToServiceContract.loadOrder(buildScenario(1, other));
        List<QuoteLineItem> lines = pricedLines(ord.QuoteId, new List<Decimal>{ 80 });

        Test.startTest();
        RLM_MFG_OrderToServiceContract.createFromLines(
            makeRequest(ord.Id), ord, lines, new Map<Id, List<QuoteLineItem>>());
        Test.stopTest();

        if (UserInfo.isMultiCurrencyOrganization()) {
            SObject contract = Database.query('SELECT CurrencyIsoCode FROM ServiceContract');
            Assert.areEqual(other ?? UserInfo.getDefaultCurrency(), contract.get('CurrencyIsoCode'),
                'Currency of the order');
        }
        Assert.areEqual([SELECT PricebookEntryId FROM QuoteLineItem].PricebookEntryId,
            [SELECT PricebookEntryId FROM ContractLineItem].PricebookEntryId,
            'The entry of the quote line, not the one in the default currency');
    }

    @isTest
    static void lineWithoutPriceBookEntry_isRefusedAndWritesNothing() {
        Order ord = RLM_MFG_OrderToServiceContract.loadOrder(buildScenario(2));
        List<QuoteLineItem> lines = pricedLines(ord.QuoteId, new List<Decimal>{ 80, 70 });
        // The order read by the class has no price book: no entry can be found for either line.
        ord.Pricebook2Id = null;

        String message;
        Test.startTest();
        try {
            RLM_MFG_OrderToServiceContract.createFromLines(
                makeRequest(ord.Id), ord, lines, new Map<Id, List<QuoteLineItem>>());
        } catch (RLM_MFG_OrderToServiceContract.RLM_MFG_OrderToServiceContractException e) {
            message = e.getMessage();
        }
        Integer dmlUsed = Limits.getDmlStatements();
        Test.stopTest();

        Assert.isNotNull(message, 'A line without an active price book entry must be refused with the class exception');
        Assert.isTrue(message.contains('without an active price book entry'), 'Unexpected message: ' + message);
        for (QuoteLineItem line : lines) {
            Assert.isTrue(message.contains(line.Id), 'The message names every line: ' + message);
        }
        Assert.areEqual(0, dmlUsed, 'The refusal comes before any insert');
        assertNothingWritten();
    }

    // Without this check the platform refuses the contract line, with an error that names no line.
    @isTest
    static void lineWithInactivePriceBookEntry_isRefusedAndWritesNothing() {
        Order ord = RLM_MFG_OrderToServiceContract.loadOrder(buildScenario(1));
        List<QuoteLineItem> lines = pricedLines(ord.QuoteId, new List<Decimal>{ 80 });
        update new PricebookEntry(
            Id = [SELECT Id FROM PricebookEntry WHERE Product2Id = :lines[0].Product2Id].Id, IsActive = false);

        String message;
        Test.startTest();
        try {
            RLM_MFG_OrderToServiceContract.createFromLines(
                makeRequest(ord.Id), ord, lines, new Map<Id, List<QuoteLineItem>>());
        } catch (RLM_MFG_OrderToServiceContract.RLM_MFG_OrderToServiceContractException e) {
            message = e.getMessage();
        }
        Test.stopTest();

        Assert.isNotNull(message, 'An inactive entry must be refused with the class exception');
        Assert.isTrue(message.contains('without an active price book entry'), 'Unexpected message: ' + message);
        Assert.isTrue(message.contains(lines[0].Id), 'The message names the line: ' + message);
        assertNothingWritten();
    }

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
