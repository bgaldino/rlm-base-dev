@isTest
private class RLM_MFG_SalesAgreementRLMOrderTest {

    // Builds a saProductListEntries request with the given schedule rows. PST itself is not
    // exercised here (it cannot run in an isolated unit-test context); these tests cover
    // the input validation, the early returns and the records that PST gets.
    private static RLM_MFG_SalesAgreementRLMOrder.saProductListEntries makeRequest(
            Id accountId, List<SObject> schedules) {
        RLM_MFG_SalesAgreementRLMOrder.saProductListEntries e =
            new RLM_MFG_SalesAgreementRLMOrder.saProductListEntries();
        e.customerAcctId = accountId;
        e.priceBookId = Test.getStandardPricebookId();
        e.salesAgreementId = null;
        e.orderDate = Date.today();
        e.salesagreementProductSchedules = schedules;
        return e;
    }

    // A schedule with the read-only formula field that names the price book entry of its product.
    private static SalesAgreementProductSchedule schedule(Id entryId, Decimal quantity, Decimal price) {
        return (SalesAgreementProductSchedule) JSON.deserialize(JSON.serialize(new Map<String, Object>{
            // The formula gives the short form of the id.
            'RLM_MFG_PricebookEntryId__c' => String.valueOf(entryId).left(15),
            'PlannedQuantity' => quantity, 'SalesPrice' => price
        }), SalesAgreementProductSchedule.class);
    }

    private static Id entryOn(String type, Integer pricingTerm, String unit) {
        ProductSellingModel model = new ProductSellingModel(Name = 'Order ' + type + unit, SellingModelType = type,
            PricingTerm = pricingTerm, PricingTermUnit = unit, Status = 'Active');
        insert model;
        Product2 product = new Product2(Name = model.Name, IsActive = true);
        insert product;
        insert new ProductSellingModelOption(
            Product2Id = product.Id, ProductSellingModelId = model.Id, IsDefault = true);
        PricebookEntry entry = new PricebookEntry(Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = product.Id, ProductSellingModelId = model.Id, UnitPrice = 100, IsActive = true);
        insert entry;
        return entry.Id;
    }

    private static Map<String, Object> fieldsAt(List<RevSalesTrxn.RecordWithReferenceRequest> records, Integer index) {
        return records[index].record.fieldValues;
    }

    @isTest
    static void orderRecords_giveEachLineThePeriodOfItsSellingModel() {
        Account acct = new Account(Name = 'Test Account', BillingCity = 'San Francisco');
        insert acct;
        List<SObject> schedules = new List<SalesAgreementProductSchedule>{
            schedule(entryOn('OneTime', null, null), 5, 90),
            schedule(entryOn('Evergreen', 1, 'Months'), 1, 10),
            schedule(entryOn('TermDefined', 1, 'Annual'), 2, 2200),
            schedule(entryOn('TermDefined', 1, 'Months'), 1, 200)
        };
        RLM_MFG_SalesAgreementRLMOrder.saProductListEntries req = makeRequest(acct.Id, schedules);
        req.orderDate = Date.newInstance(2027, 1, 31);
        req.numberOfTerms = 3;

        Test.startTest();
        List<RevSalesTrxn.RecordWithReferenceRequest> records = RLM_MFG_SalesAgreementRLMOrder.orderRecords(req);
        Test.stopTest();

        Assert.areEqual(6, records.size(), 'The order, its app usage and four lines');
        Assert.areEqual('2027-01-31', fieldsAt(records, 0).get('EffectiveDate'), 'The order date');
        Assert.areEqual('San Francisco', fieldsAt(records, 0).get('BillingCity'), 'The address of the account');
        for (Integer i = 0; i < 4; i++) {
            SalesAgreementProductSchedule row = (SalesAgreementProductSchedule) schedules[i];
            Assert.areEqual(row.SalesPrice, fieldsAt(records, i + 2).get('UnitPrice'), 'The agreed price of line ' + i);
            Assert.areEqual(row.PlannedQuantity, fieldsAt(records, i + 2).get('Quantity'), 'The quantity of line ' + i);
        }
        for (String name : new List<String>{ 'ServiceDate', 'SubscriptionTerm', 'PeriodBoundary', 'BillingFrequency2' }) {
            Assert.isFalse(fieldsAt(records, 2).containsKey(name), 'A one-time line gets no ' + name);
        }
        for (Integer i : new List<Integer>{ 3, 4, 5 }) {
            Assert.areEqual('2027-01-31', fieldsAt(records, i).get('ServiceDate'), 'Line ' + i + ' starts on the order date');
            Assert.areEqual('Anniversary', fieldsAt(records, i).get('PeriodBoundary'), 'And counts from it');
        }
        Assert.isFalse(fieldsAt(records, 3).containsKey('SubscriptionTerm'), 'An evergreen line has no term');
        Assert.areEqual('Monthly', fieldsAt(records, 3).get('BillingFrequency2'), 'But is billed each month');
        Assert.areEqual(3, fieldsAt(records, 4).get('SubscriptionTerm'), 'Three terms of one year');
        Assert.areEqual('Annual', fieldsAt(records, 4).get('BillingFrequency2'), 'Billed each year');
        Assert.areEqual(3, fieldsAt(records, 5).get('SubscriptionTerm'), 'Three terms of one month');
        Assert.areEqual('Monthly', fieldsAt(records, 5).get('BillingFrequency2'), 'Billed each month');
    }

    // The class passes on the currency it gets, so this needs no org with several currencies.
    @isTest
    static void orderRecords_takeTheCurrencyOfTheAgreement() {
        Account acct = new Account(Name = 'Test Account');
        insert acct;
        RLM_MFG_SalesAgreementRLMOrder.saProductListEntries req =
            makeRequest(acct.Id, new List<SalesAgreementProductSchedule>{ schedule(entryOn('OneTime', null, null), 1, 10) });
        Assert.isFalse(fieldsAt(RLM_MFG_SalesAgreementRLMOrder.orderRecords(req), 0).containsKey('CurrencyIsoCode'),
            'An org with one currency does not have the field');
        req.currencyIsoCode = 'EUR';
        Assert.areEqual('EUR', fieldsAt(RLM_MFG_SalesAgreementRLMOrder.orderRecords(req), 0).get('CurrencyIsoCode'),
            'The order is in the currency of the agreement');
    }

    @isTest
    static void termProduct_needsAWholeNumberOfTerms() {
        ProductSellingModel term = new ProductSellingModel(
            SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Annual');
        for (Decimal wrong : new List<Decimal>{ null, 0, -1, 1.5, 1201, 357913942 }) {
            String message;
            try {
                RLM_MFG_SalesAgreementRLMOrder.periodFields(term, '2027-01-31', wrong);
            } catch (RLM_MFG_SalesAgreementRLMOrder.RLM_MFG_SalesAgreementOrderException ex) {
                message = ex.getMessage();
            }
            Assert.isTrue(message != null && message.contains('whole number from 1 to 1'), wrong + ' terms: ' + message);
        }
        term.PricingTerm = 2;
        Assert.areEqual(6, RLM_MFG_SalesAgreementRLMOrder.periodFields(term, '2027-01-31', 3).get('SubscriptionTerm'),
            'Three terms of two years');
        Assert.areEqual(new Map<String, Object>(), RLM_MFG_SalesAgreementRLMOrder.periodFields(null, '2027-01-31', null),
            'A one-time line needs no number of terms');
        ProductSellingModel evergreen = new ProductSellingModel(
            SellingModelType = 'Evergreen', PricingTerm = 1, PricingTermUnit = 'Annual');
        Assert.areEqual('Annual',
            RLM_MFG_SalesAgreementRLMOrder.periodFields(evergreen, '2027-01-31', null).get('BillingFrequency2'),
            'Nor does an evergreen one');
    }

    @isTest
    static void nullInput_returnsEmpty() {
        Test.startTest();
        List<String> r = RLM_MFG_SalesAgreementRLMOrder.createOrder(null);
        Test.stopTest();
        System.assertEquals(0, r.size(), 'Null input returns an empty list');
    }

    @isTest
    static void emptySchedules_returnsEmpty() {
        Account acct = new Account(Name = 'Test Account');
        insert acct;

        Test.startTest();
        List<String> r = RLM_MFG_SalesAgreementRLMOrder.createOrder(
            new List<RLM_MFG_SalesAgreementRLMOrder.saProductListEntries>{
                makeRequest(acct.Id, new List<SalesAgreementProductSchedule>())
            });
        Test.stopTest();

        System.assertEquals(0, r.size(), 'Empty schedule list returns an empty list before any PST call');
    }

    @isTest
    static void moreThanOneRequest_isRefused() {
        // The first request has no schedules: on its own it returns an empty list, so
        // without the count check the call would succeed and never read the second request.
        Account acct = new Account(Name = 'Test Account');
        insert acct;
        List<RLM_MFG_SalesAgreementRLMOrder.saProductListEntries> requests =
            new List<RLM_MFG_SalesAgreementRLMOrder.saProductListEntries>{
                makeRequest(acct.Id, new List<SalesAgreementProductSchedule>()),
                makeRequest(acct.Id, new List<SalesAgreementProductSchedule>{
                    new SalesAgreementProductSchedule()
                })
            };

        String message;
        Integer queriesUsed;
        Test.startTest();
        try {
            RLM_MFG_SalesAgreementRLMOrder.createOrder(requests);
        } catch (RLM_MFG_SalesAgreementRLMOrder.RLM_MFG_SalesAgreementOrderException ex) {
            message = ex.getMessage();
        }
        queriesUsed = Limits.getQueries();
        Test.stopTest();

        Assert.isNotNull(message, 'Two requests must be refused, not answered for the first one only');
        Assert.isTrue(message.contains('only one request at a time'), 'Unexpected message: ' + message);
        Assert.isTrue(message.contains('2 were received'), 'The message states the count: ' + message);
        Assert.areEqual(0, queriesUsed, 'The refusal comes before any query or PST call');
        Assert.areEqual(0, [SELECT COUNT() FROM Order], 'No order is created');
    }

    // One request, so this also shows that a single call passes the request-count check.
    @isTest
    static void invalidAccountId_throwsFriendlyError() {
        // A non-Id customerAcctId must surface as the class's own exception, not a raw
        // StringException, before any query or PST call.
        RLM_MFG_SalesAgreementRLMOrder.saProductListEntries e =
            new RLM_MFG_SalesAgreementRLMOrder.saProductListEntries();
        e.customerAcctId = 'not-an-id';
        e.priceBookId = Test.getStandardPricebookId();
        e.orderDate = Date.today();
        e.salesagreementProductSchedules = new List<SalesAgreementProductSchedule>{
            new SalesAgreementProductSchedule()
        };

        Test.startTest();
        Boolean threw = false;
        try {
            RLM_MFG_SalesAgreementRLMOrder.createOrder(
                new List<RLM_MFG_SalesAgreementRLMOrder.saProductListEntries>{ e });
        } catch (RLM_MFG_SalesAgreementRLMOrder.RLM_MFG_SalesAgreementOrderException ex) {
            threw = true;
            System.assert(ex.getMessage().contains('Invalid customer account id'),
                'Expected friendly invalid-id message');
        }
        Test.stopTest();

        System.assert(threw, 'Malformed account id should throw a friendly, catchable error');
    }
}
