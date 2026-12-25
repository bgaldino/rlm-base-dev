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

    @isTest
    static void componentWithoutSellingModel_usesTheProductDefault() {
        ProductSellingModel annual = new ProductSellingModel(
            Name = 'SCQ Annual', SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Annual', Status = 'Active');
        ProductSellingModel oneTime = new ProductSellingModel(
            Name = 'SCQ One Time', SellingModelType = 'OneTime', Status = 'Active');
        insert new List<ProductSellingModel>{ annual, oneTime };
        Product2 part = new Product2(Name = 'Component', IsActive = true);
        Product2 noModel = new Product2(Name = 'Component without a model', IsActive = true);
        insert new List<Product2>{ part, noModel };
        insert new List<ProductSellingModelOption>{
            new ProductSellingModelOption(Product2Id = part.Id, ProductSellingModelId = oneTime.Id, IsDefault = false),
            new ProductSellingModelOption(Product2Id = part.Id, ProductSellingModelId = annual.Id, IsDefault = true)
        };
        ProductRelatedComponent unnamed = new ProductRelatedComponent(ChildProductId = part.Id);
        ProductRelatedComponent named = new ProductRelatedComponent(
            ChildProductId = part.Id, ChildSellingModelId = oneTime.Id);
        ProductRelatedComponent plain = new ProductRelatedComponent(ChildProductId = noModel.Id);

        Test.startTest();
        Map<Id, Id> defaults = RLM_MFG_ServiceContractQuote.defaultSellingModels(
            new List<ProductRelatedComponent>{ unnamed, named, plain });
        Test.stopTest();

        Assert.areEqual(new Map<Id, Id>{ part.Id => annual.Id }, defaults, 'Only the default option counts');
        Map<String, String> entries = new Map<String, String>{
            RLM_MFG_ServiceContractQuote.pbeKey(part.Id, annual.Id) => 'annual entry',
            RLM_MFG_ServiceContractQuote.pbeKey(noModel.Id, null) => 'plain entry'
        };
        Assert.areEqual('annual entry', RLM_MFG_ServiceContractQuote.componentEntryId(unnamed, defaults, entries),
            'A row without a selling model takes the entry of the default one');
        Assert.areEqual('plain entry', RLM_MFG_ServiceContractQuote.componentEntryId(plain, defaults, entries),
            'A product without selling models takes its plain entry');
        Assert.isNull(RLM_MFG_ServiceContractQuote.componentEntryId(named, defaults, entries),
            'A selling model that the row names is never replaced by the default one');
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
