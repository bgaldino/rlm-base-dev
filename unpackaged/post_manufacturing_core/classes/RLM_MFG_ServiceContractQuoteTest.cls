@isTest
private class RLM_MFG_ServiceContractQuoteTest {

    // PST itself is not exercised here (it cannot run in an isolated unit-test context);
    // these tests cover the invocable's reachable input-validation and early-return branches.
    private static RLM_MFG_ServiceContractQuote.svcContractRequest makeRequest(
            List<SObject> assets, String productId, String priceBookId) {
        RLM_MFG_ServiceContractQuote.svcContractRequest r =
            new RLM_MFG_ServiceContractQuote.svcContractRequest();
        r.assets = assets;
        r.productId = productId;
        r.priceBookId = priceBookId;
        r.priceBookEntryId = null;
        r.productRelationshipTypeId = null;
        return r;
    }

    @isTest
    static void nullInput_returnsEmpty() {
        Test.startTest();
        List<String> r = RLM_MFG_ServiceContractQuote.createUpdateQuote(null);
        Test.stopTest();
        System.assertEquals(0, r.size(), 'Null input returns an empty list');
    }

    @isTest
    static void emptyAssets_returnsEmpty() {
        Test.startTest();
        List<String> r = RLM_MFG_ServiceContractQuote.createUpdateQuote(
            new List<RLM_MFG_ServiceContractQuote.svcContractRequest>{
                makeRequest(new List<Asset>(), null, null)
            });
        Test.stopTest();
        System.assertEquals(0, r.size(), 'Empty asset list returns an empty list before any PST call');
    }

    @isTest
    static void onlyChildAssets_returnsEmpty() {
        Account acct = new Account(Name = 'Test Account');
        insert acct;
        Product2 prod = new Product2(Name = 'Generator', IsActive = true);
        insert prod;
        Asset parent = new Asset(Name = 'Parent', AccountId = acct.Id, Product2Id = prod.Id);
        insert parent;
        Asset child = new Asset(Name = 'Child', AccountId = acct.Id, Product2Id = prod.Id, ParentId = parent.Id);
        insert child;

        Test.startTest();
        // Passing only the child asset: the ParentId = null filter discards it, so no root
        // asset remains and the method returns empty before reaching PST.
        List<String> r = RLM_MFG_ServiceContractQuote.createUpdateQuote(
            new List<RLM_MFG_ServiceContractQuote.svcContractRequest>{
                makeRequest(new List<Asset>{ child }, null, null)
            });
        Test.stopTest();
        System.assertEquals(0, r.size(), 'A request with only child assets returns empty');
    }

    @isTest
    static void moreThanOneRequest_isRefused() {
        // The first request has no assets: on its own it returns an empty list, so
        // without the count check the call would succeed and never read the second request.
        Account acct = new Account(Name = 'Test Account');
        insert acct;
        Product2 prod = new Product2(Name = 'Generator', IsActive = true);
        insert prod;
        Asset root = new Asset(Name = 'Root', AccountId = acct.Id, Product2Id = prod.Id);
        insert root;
        List<RLM_MFG_ServiceContractQuote.svcContractRequest> requests =
            new List<RLM_MFG_ServiceContractQuote.svcContractRequest>{
                makeRequest(new List<Asset>(), prod.Id, Test.getStandardPricebookId()),
                makeRequest(new List<Asset>{ root }, prod.Id, Test.getStandardPricebookId())
            };

        String message;
        Integer queriesUsed;
        Test.startTest();
        try {
            RLM_MFG_ServiceContractQuote.createUpdateQuote(requests);
        } catch (RLM_MFG_ServiceContractQuote.RLM_MFG_ServiceContractQuoteException ex) {
            message = ex.getMessage();
        }
        queriesUsed = Limits.getQueries();
        Test.stopTest();

        Assert.isNotNull(message, 'Two requests must be refused, not answered for the first one only');
        Assert.isTrue(message.contains('only one request at a time'), 'Unexpected message: ' + message);
        Assert.isTrue(message.contains('2 were received'), 'The message states the count: ' + message);
        Assert.areEqual(0, queriesUsed, 'The refusal comes before any query or PST call');
        Assert.areEqual(0, [SELECT COUNT() FROM Quote], 'No quote is created');
    }

    private static ProductSellingModel model(String name, String type, Integer term, String unit) {
        ProductSellingModel model = new ProductSellingModel(
            Name = name, SellingModelType = type, PricingTerm = term, PricingTermUnit = unit, Status = 'Active');
        insert model;
        return model;
    }

    private static Product2 component(String name, Map<ProductSellingModel, Boolean> isDefaultByModel) {
        Product2 product = new Product2(Name = name, IsActive = true);
        insert product;
        List<ProductSellingModelOption> options = new List<ProductSellingModelOption>();
        for (ProductSellingModel model : isDefaultByModel.keySet()) {
            options.add(new ProductSellingModelOption(
                Product2Id = product.Id, ProductSellingModelId = model.Id, IsDefault = isDefaultByModel.get(model)));
        }
        insert options;
        return product;
    }

    private static ProductRelatedComponent bundleRow(Product2 product, ProductSellingModel named) {
        return new ProductRelatedComponent(ChildProductId = product.Id, ChildProduct = product,
            ChildSellingModelId = named?.Id, ChildSellingModel = named);
    }

    private static String entryError(ProductRelatedComponent row, Map<String, String> entries) {
        try {
            RLM_MFG_ServiceContractQuote.componentEntryId(row, RLM_MFG_ServiceContractQuote.defaultSellingModels(
                new List<ProductRelatedComponent>{ row }), entries);
        } catch (RLM_MFG_ServiceContractQuote.RLM_MFG_ServiceContractQuoteException ex) {
            return ex.getMessage();
        }
        return null;
    }

    @isTest
    static void componentEntry_namedModelWins_andAnEmptyOneTakesTheDefault() {
        ProductSellingModel annual = model('SCQ Annual', 'TermDefined', 1, 'Annual');
        ProductSellingModel oneTime = model('SCQ One Time', 'OneTime', null, null);
        Product2 part = component('Part', new Map<ProductSellingModel, Boolean>{ oneTime => false, annual => true });
        Product2 plain = component('Plain', new Map<ProductSellingModel, Boolean>());
        ProductRelatedComponent unnamed = bundleRow(part, null);
        ProductRelatedComponent named = bundleRow(part, oneTime);
        ProductRelatedComponent withoutModel = bundleRow(plain, null);
        Map<String, String> entries = new Map<String, String>{
            RLM_MFG_ServiceContractQuote.pbeKey(part.Id, annual.Id) => 'annual entry',
            RLM_MFG_ServiceContractQuote.pbeKey(part.Id, oneTime.Id) => 'one-time entry',
            RLM_MFG_ServiceContractQuote.pbeKey(plain.Id, null) => 'plain entry'
        };

        Test.startTest();
        Map<Id, ProductSellingModelOption> defaults = RLM_MFG_ServiceContractQuote.defaultSellingModels(
            new List<ProductRelatedComponent>{ unnamed, named, withoutModel });
        Integer queriesUsed = Limits.getQueries();
        Test.stopTest();

        Assert.areEqual(1, queriesUsed, 'One query for all components');
        Assert.areEqual('annual entry', RLM_MFG_ServiceContractQuote.componentEntryId(unnamed, defaults, entries),
            'A row without a selling model takes the default one of the product');
        Assert.areEqual('one-time entry', RLM_MFG_ServiceContractQuote.componentEntryId(named, defaults, entries),
            'A selling model that the row names wins over a different default');
        Assert.areEqual('plain entry', RLM_MFG_ServiceContractQuote.componentEntryId(withoutModel, defaults, entries),
            'A product without selling models takes its plain entry');
    }

    @isTest
    static void componentEntry_missing_isAClearError() {
        ProductSellingModel annual = model('SCQ Annual', 'TermDefined', 1, 'Annual');
        ProductSellingModel oneTime = model('SCQ One Time', 'OneTime', null, null);
        Product2 noDefault = component('No Default Part',
            new Map<ProductSellingModel, Boolean>{ annual => false, oneTime => false });
        Product2 part = component('Priced Elsewhere Part', new Map<ProductSellingModel, Boolean>{ annual => true });
        Map<String, String> entries = new Map<String, String>{
            RLM_MFG_ServiceContractQuote.pbeKey(noDefault.Id, annual.Id) => 'annual entry',
            RLM_MFG_ServiceContractQuote.pbeKey(part.Id, oneTime.Id) => 'one-time entry'
        };

        String message = entryError(bundleRow(noDefault, null), entries);
        Assert.isTrue(message != null && message.contains('No Default Part') && message.contains('no default selling model'),
            'Without a default no entry is picked: ' + message);
        message = entryError(bundleRow(part, null), entries);
        Assert.isTrue(message != null && message.contains('Priced Elsewhere Part') && message.contains('SCQ Annual'),
            'A price on another model only is an error that names both: ' + message);
        message = entryError(bundleRow(noDefault, oneTime), entries);
        Assert.isTrue(message != null && message.contains('No Default Part') && message.contains('SCQ One Time'),
            'The same for a selling model that the row names: ' + message);
    }

    @isTest
    static void componentPeriod_followsTheDefaultSellingModel() {
        Map<String, Object> asContract = new Map<String, Object>{
            'StartDate' => 's', 'EndDate' => 'e', 'PeriodBoundary' => 'Anniversary', 'BillingFrequency' => 'Annual' };
        Assert.areEqual(asContract, RLM_MFG_ServiceContractQuote.componentPeriod(null, 's', 'e'),
            'A named selling model keeps the terms of the contract line');
        Assert.areEqual(asContract, period('TermDefined', 'Annual'));
        Assert.areEqual(new Map<String, Object>(), period('OneTime', null), 'A one-time line has no terms');
        Assert.areEqual(new Map<String, Object>{
            'StartDate' => 's', 'PeriodBoundary' => 'Anniversary', 'BillingFrequency' => 'Monthly' },
            period('Evergreen', 'Months'), 'An evergreen line has no end date');
    }

    private static Map<String, Object> period(String type, String unit) {
        return RLM_MFG_ServiceContractQuote.componentPeriod(new ProductSellingModelOption(
            ProductSellingModel = new ProductSellingModel(SellingModelType = type, PricingTermUnit = unit)), 's', 'e');
    }

    // One request, so this also shows that a single call passes the request-count check.
    @isTest
    static void invalidProductId_throwsFriendlyError() {
        Account acct = new Account(Name = 'Test Account');
        insert acct;
        Product2 prod = new Product2(Name = 'Generator', IsActive = true);
        insert prod;
        Asset root = new Asset(Name = 'Root', AccountId = acct.Id, Product2Id = prod.Id);
        insert root;

        Test.startTest();
        Boolean threw = false;
        try {
            // A real root asset lets execution reach the productId validation.
            RLM_MFG_ServiceContractQuote.createUpdateQuote(
                new List<RLM_MFG_ServiceContractQuote.svcContractRequest>{
                    makeRequest(new List<Asset>{ root }, 'not-an-id', Test.getStandardPricebookId())
                });
        } catch (RLM_MFG_ServiceContractQuote.RLM_MFG_ServiceContractQuoteException ex) {
            threw = true;
            System.assert(ex.getMessage().contains('Invalid product id'),
                'Expected friendly invalid-id message');
        }
        Test.stopTest();

        System.assert(threw, 'Malformed product id should throw a friendly, catchable error');
    }
}
