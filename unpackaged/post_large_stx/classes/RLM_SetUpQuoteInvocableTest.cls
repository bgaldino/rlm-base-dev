@IsTest
private class RLM_SetUpQuoteInvocableTest {

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    /** Insert a minimal Quote with required related records (Account, Opportunity). */
    private static Quote insertTestQuote(String name) {
        Id pbId = Test.getStandardPricebookId();
        Account acct = new Account(Name = name + ' Account');
        insert acct;
        Opportunity opp = new Opportunity(
            Name = name + ' Opportunity',
            AccountId = acct.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opp;
        Quote q = new Quote(
            Name = name,
            Pricebook2Id = pbId,
            OpportunityId = opp.Id,
            Status = 'Draft'
        );
        insert q;
        return q;
    }

    /** Build a minimal create Input with hierarchyJson. */
    private static RLM_SetUpQuoteInvocable.Input makeCreateInput(String name, String hierarchyJson) {
        RLM_SetUpQuoteInvocable.Input i = new RLM_SetUpQuoteInvocable.Input();
        i.isCreate = true;
        i.newQuoteName = name;
        i.hierarchyJson = hierarchyJson;
        return i;
    }

    /** Build a minimal modify Input with hierarchyJson. */
    private static RLM_SetUpQuoteInvocable.Input makeModifyInput(String quoteId, String hierarchyJson) {
        RLM_SetUpQuoteInvocable.Input i = new RLM_SetUpQuoteInvocable.Input();
        i.isCreate = false;
        i.quoteId = quoteId;
        i.hierarchyJson = hierarchyJson;
        return i;
    }

    // -------------------------------------------------------------------------
    // execute() — input validation
    // -------------------------------------------------------------------------

    @IsTest
    static void testExecute_NullInputList_ReturnsFail() {
        Test.startTest();
        List<RLM_SetUpQuoteInvocable.Output> results = RLM_SetUpQuoteInvocable.execute(null);
        Test.stopTest();

        System.assertEquals(1, results.size(), 'Expected one output for null input');
        System.assertEquals(false, results[0].success, 'Expected failure for null input');
        System.assertNotEquals(null, results[0].errorMessage, 'Expected error message for null input');
    }

    @IsTest
    static void testExecute_EmptyInputList_ReturnsFail() {
        Test.startTest();
        List<RLM_SetUpQuoteInvocable.Output> results =
            RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>());
        Test.stopTest();

        System.assertEquals(1, results.size(), 'Expected one output for empty input list');
        System.assertEquals(false, results[0].success, 'Expected failure for empty input list');
    }

    @IsTest
    static void testExecute_ModifyMode_BlankQuoteId_ReturnsFail() {
        // isCreate=false + hierarchyJson with parents but no quoteId → throws before PST
        String hierarchyJson = '{"parents":[{"name":"Group A","path":"0","children":[]}]}';
        RLM_SetUpQuoteInvocable.Input inp = makeModifyInput(null, hierarchyJson);

        Test.startTest();
        List<RLM_SetUpQuoteInvocable.Output> results =
            RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        Test.stopTest();

        System.assertEquals(1, results.size());
        System.assertEquals(false, results[0].success, 'Modify with blank quoteId must fail');
    }

    @IsTest
    static void testExecute_CreateMode_EmptyHierarchy_FailsGracefully() {
        // isCreate=true, name set, empty parents array → attempts PST which fails in test; must not throw
        RLM_SetUpQuoteInvocable.Input inp = makeCreateInput('Test Quote', '{"parents":[]}');

        Test.startTest();
        List<RLM_SetUpQuoteInvocable.Output> results =
            RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        Test.stopTest();

        // PST may succeed or fail in test context; what matters is we get a result, not an exception
        System.assertEquals(1, results.size(), 'Should always return one output');
        // Same provable contract as the with-hierarchy case: execute() always decides
        // success and keeps errorMessage/quoteId consistent, in both reachable branches.
        RLM_SetUpQuoteInvocable.Output out0 = results[0];
        System.assertNotEquals(null, out0, 'Output must not be null');
        System.assertNotEquals(null, out0.success, 'execute() must always decide success (true or false), never leave it null');
        if (out0.success == true) {
            System.assertEquals(null, out0.errorMessage, 'Success output must have a null errorMessage');
        } else {
            System.assertNotEquals(null, out0.errorMessage, 'Failure output must carry an errorMessage');
            System.assert(out0.errorMessage.startsWith('Quote creation failed: '),
                'Create-mode failure must use the catch-path message prefix; got: ' + out0.errorMessage);
            System.assertEquals(null, out0.quoteId, 'Failure output must not carry a quoteId');
        }
    }

    @IsTest
    static void testExecute_CreateMode_WithHierarchy_FailsGracefully() {
        // PST will fail in test without full org config; execute() should catch and return fail output
        String hierarchyJson = '{"parents":[{"name":"Group A","path":"0","children":[]}]}';
        RLM_SetUpQuoteInvocable.Input inp = makeCreateInput('Test Quote', hierarchyJson);
        inp.productCountsJson = '{"0":0}';

        Test.startTest();
        List<RLM_SetUpQuoteInvocable.Output> results =
            RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        Test.stopTest();

        System.assertEquals(1, results.size(), 'Should always return one output');
        // PST is non-deterministic in test context (success depends on full RLM/PST org
        // config), so we assert the contract that holds in BOTH branches of execute():
        // success is always decided (never left null), and errorMessage is consistent with it.
        // On success execute() sets success=true + errorMessage=null; on the only reachable
        // failure path it returns fail(null, 'Quote creation failed: ' + msg).
        RLM_SetUpQuoteInvocable.Output out0 = results[0];
        System.assertNotEquals(null, out0, 'Output must not be null');
        System.assertNotEquals(null, out0.success, 'execute() must always decide success (true or false), never leave it null');
        if (out0.success == true) {
            System.assertEquals(null, out0.errorMessage, 'Success output must have a null errorMessage');
        } else {
            System.assertNotEquals(null, out0.errorMessage, 'Failure output must carry an errorMessage');
            System.assert(out0.errorMessage.startsWith('Quote creation failed: '),
                'Create-mode failure must use the catch-path message prefix; got: ' + out0.errorMessage);
            System.assertEquals(null, out0.quoteId, 'Failure output must not carry a quoteId');
        }
    }

    // -------------------------------------------------------------------------
    // runSetUpQuoteFromLWC()
    // -------------------------------------------------------------------------

    @IsTest
    static void testRunSetUpQuoteFromLWC_BlankInput_ReturnsErrorJson() {
        Test.startTest();
        String result = RLM_SetUpQuoteInvocable.runSetUpQuoteFromLWC(null);
        Test.stopTest();

        Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(result);
        System.assertEquals(false, out.get('success'), 'Blank input must return success=false');
        System.assertNotEquals(null, out.get('errorMessage'), 'Blank input must return errorMessage');
    }

    @IsTest
    static void testRunSetUpQuoteFromLWC_ModifyBlankId_ReturnsErrorJson() {
        String inputJson = JSON.serialize(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => null,
            'hierarchyJson' => '{"parents":[{"name":"A","path":"0","children":[]}]}'
        });

        Test.startTest();
        String result = RLM_SetUpQuoteInvocable.runSetUpQuoteFromLWC(inputJson);
        Test.stopTest();

        Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(result);
        System.assertEquals(false, out.get('success'), 'Modify with blank quoteId must fail');
    }

    // -------------------------------------------------------------------------
    // getQuotesForModify()
    // -------------------------------------------------------------------------

    @IsTest
    static void testGetQuotesForModify_ReturnsListWithoutError() {
        Test.startTest();
        List<Map<String, String>> options = RLM_SetUpQuoteInvocable.getQuotesForModify();
        Test.stopTest();

        System.assertNotEquals(null, options, 'getQuotesForModify should return a non-null list');
    }

    @IsTest
    static void testGetQuotesForModify_IncludesInsertedQuote() {
        Quote q = insertTestQuote('My Test Quote');

        Test.startTest();
        List<Map<String, String>> options = RLM_SetUpQuoteInvocable.getQuotesForModify();
        Test.stopTest();

        Boolean found = false;
        for (Map<String, String> opt : options) {
            if (opt.get('value') == q.Id) { found = true; break; }
        }
        System.assert(found, 'getQuotesForModify should include the inserted quote');
    }

    // -------------------------------------------------------------------------
    // getQuoteHierarchy()
    // -------------------------------------------------------------------------

    @IsTest
    static void testGetQuoteHierarchy_BlankId_ReturnsEmptyParents() {
        Test.startTest();
        String result = RLM_SetUpQuoteInvocable.getQuoteHierarchy(null);
        Test.stopTest();

        Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(result);
        List<Object> parents = (List<Object>) out.get('parents');
        System.assertNotEquals(null, parents, 'parents must be present');
        System.assertEquals(0, parents.size(), 'parents must be empty for blank quoteId');
    }

    @IsTest
    static void testGetQuoteHierarchy_QuoteWithGroups_ReturnsHierarchy() {
        Quote q = insertTestQuote('Hierarchy Test Quote');
        QuoteLineGroup parent = new QuoteLineGroup(QuoteId = q.Id, Name = 'Parent Group', SortOrder = 1);
        insert parent;
        QuoteLineGroup child = new QuoteLineGroup(
            QuoteId = q.Id, Name = 'Child Group', ParentQuoteLineGroupId = parent.Id, SortOrder = 1);
        insert child;

        Test.startTest();
        String result = RLM_SetUpQuoteInvocable.getQuoteHierarchy(q.Id);
        Test.stopTest();

        Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(result);
        List<Object> parents = (List<Object>) out.get('parents');
        System.assertEquals(1, parents.size(), 'Should have one root group');
        Map<String, Object> parentNode = (Map<String, Object>) parents[0];
        List<Object> children = (List<Object>) parentNode.get('children');
        System.assertEquals(1, children.size(), 'Root should have one child');
    }

    // -------------------------------------------------------------------------
    // sumProductCountsJsonValues()
    // -------------------------------------------------------------------------

    @IsTest
    static void testSumProductCountsJsonValues_Blank_ReturnsZero() {
        System.assertEquals(0, RLM_SetUpQuoteInvocable.sumProductCountsJsonValues(null));
        System.assertEquals(0, RLM_SetUpQuoteInvocable.sumProductCountsJsonValues(''));
    }

    @IsTest
    static void testSumProductCountsJsonValues_ValidJson_ReturnsSum() {
        String json = '{"0":3,"0-0":2,"0-1":5}';
        System.assertEquals(10, RLM_SetUpQuoteInvocable.sumProductCountsJsonValues(json));
    }

    @IsTest
    static void testSumProductCountsJsonValues_InvalidJson_ReturnsZero() {
        System.assertEquals(0, RLM_SetUpQuoteInvocable.sumProductCountsJsonValues('not-json'));
    }

    @IsTest
    static void testSumProductCountsJsonValues_ZeroValues_ReturnsZero() {
        String json = '{"0":0,"1":0}';
        System.assertEquals(0, RLM_SetUpQuoteInvocable.sumProductCountsJsonValues(json));
    }

    // -------------------------------------------------------------------------
    // New public surface: UI config, product-set detection, status, repeat-buy,
    // CSV preview helpers
    // -------------------------------------------------------------------------

    @IsTest
    static void testGetSetUpQuoteUiConfig_ReturnsJsonWithFlag() {
        Test.startTest();
        String cfgJson = RLM_SetUpQuoteInvocable.getSetUpQuoteUiConfig();
        Test.stopTest();

        Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(cfgJson);
        System.assert(out.containsKey('showProductSetSelector'), 'UI config must expose showProductSetSelector');
    }

    @IsTest
    static void testDetectQuoteProductSetMode_BlankAndNoLines_DefaultsQuantumBit() {
        System.assertEquals(
            RLM_SetUpQuoteProductSets.PRODUCT_SET_QUANTUMBIT,
            RLM_SetUpQuoteInvocable.detectQuoteProductSetMode(null),
            'Blank quoteId defaults to QuantumBit'
        );

        Quote q = insertTestQuote('Detect Mode Quote');
        Test.startTest();
        String mode = RLM_SetUpQuoteInvocable.detectQuoteProductSetMode(q.Id);
        Test.stopTest();
        System.assertEquals(
            RLM_SetUpQuoteProductSets.PRODUCT_SET_QUANTUMBIT,
            mode,
            'Quote with no sample-catalog lines defaults to QuantumBit'
        );
    }

    @IsTest
    static void testGetSetUpQuoteStatus_BlankReturnsFailure() {
        Map<String, Object> blank = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.getSetUpQuoteStatus(null));
        System.assertEquals(false, blank.get('success'), 'Blank quoteId returns success=false');
    }

    @IsTest
    static void testGetSetUpQuoteStatus_ValidQuoteReturnsCounts() {
        Quote q = insertTestQuote('Status Quote');

        Test.startTest();
        Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.getSetUpQuoteStatus(q.Id));
        Test.stopTest();

        System.assertEquals(true, out.get('success'), 'Valid quoteId returns success=true');
        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('qliCount'))), 'Fresh quote has 0 QLIs');
        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('groupCount'))), 'Fresh quote has 0 groups');
    }

    @IsTest
    static void testRepeatBuyHelpers_ReturnWithoutError() {
        Account acct = new Account(Name = 'Repeat Buy Account');
        insert acct;

        Test.startTest();
        List<Map<String, String>> accts = RLM_SetUpQuoteInvocable.getAccountsForRepeatBuy();
        List<Map<String, String>> recent = RLM_SetUpQuoteInvocable.getRecentQuotesForRepeatBuy(acct.Id);
        String lines = RLM_SetUpQuoteInvocable.getRepeatBuyLines('[]');
        Test.stopTest();

        System.assertNotEquals(null, accts, 'getAccountsForRepeatBuy returns a list');
        System.assertNotEquals(null, recent, 'getRecentQuotesForRepeatBuy returns a list');
        System.assertEquals('[]', lines, 'Empty quote-id array returns empty JSON array');
    }

    @IsTest
    static void testCsvImportPreviewHelpers_UnknownProductResolvesToZero() {
        String hierarchyJson = '{"parents":[{"name":"G","path":"0","children":[]}]}';
        Set<String> paths = new Set<String>();
        RLM_SetUpQuoteInvocable.collectHierarchyPathsIntoSet(hierarchyJson, paths);
        System.assert(paths.contains('0'), 'Should collect hierarchy path "0"');

        String csvJson = '[{"path":"0","productIdentifier":"DOES-NOT-EXIST","quantity":2}]';
        Test.startTest();
        Integer count = RLM_SetUpQuoteInvocable.countCsvImportLinesForPreview(hierarchyJson, csvJson);
        Test.stopTest();
        System.assertEquals(0, count, 'Unknown product resolves to 0 preview lines');
    }

    // -------------------------------------------------------------------------
    // buildCreateQuoteHeaderFields() — billing header parity with RLM_QuickQuote
    // -------------------------------------------------------------------------

    @IsTest
    static void testBuildCreateQuoteHeaderFields_CopiesBillingInfoFromAccount() {
        Account acct = new Account(
            Name = 'Header Billing Account',
            BillingStreet = '415 Mission Street',
            BillingCity = 'San Francisco',
            BillingState = 'CA',
            BillingPostalCode = '94105',
            BillingCountry = 'US',
            ShippingStreet = '1 Market St',
            ShippingCity = 'San Francisco',
            ShippingState = 'CA',
            ShippingPostalCode = '94105',
            ShippingCountry = 'US'
        );
        insert acct;
        Contact con = new Contact(
            LastName = 'Buyer', AccountId = acct.Id, Email = 'buyer@example.com', Phone = '415-555-0100');
        insert con;

        RLM_SetUpQuoteInvocable.Input inp = makeCreateInput('Builder Quote', '{"parents":[]}');
        inp.quoteAccountId = acct.Id;

        Test.startTest();
        Map<String, Object> hdr =
            RLM_SetUpQuoteInvocable.buildCreateQuoteHeaderFields(inp, Test.getStandardPricebookId(), null);
        Test.stopTest();

        // Account linkage + billing/shipping address copied from the Account.
        System.assertEquals(acct.Id, hdr.get('QuoteAccountId'), 'QuoteAccountId set');
        System.assertEquals('415 Mission Street', hdr.get('BillingStreet'), 'Billing street copied');
        System.assertEquals('San Francisco', hdr.get('BillingCity'), 'Billing city copied');
        System.assertEquals('94105', hdr.get('BillingPostalCode'), 'Billing postal copied');
        System.assertEquals('US', hdr.get('BillingCountry'), 'Billing country copied');
        System.assertEquals('1 Market St', hdr.get('ShippingStreet'), 'Shipping street copied');
        // Bill-to + primary contact and contact channels copied.
        System.assertEquals(con.Id, hdr.get('BillToContactId'), 'BillToContactId set to account contact');
        System.assertEquals(con.Id, hdr.get('ContactId'), 'ContactId set to account contact');
        System.assertEquals('buyer@example.com', hdr.get('Email'), 'Email copied from contact');
        System.assertEquals('415-555-0100', hdr.get('Phone'), 'Phone copied from contact');
        // Service dates + term always stamped on create.
        System.assertNotEquals(null, hdr.get('StartDate'), 'StartDate stamped');
        System.assertNotEquals(null, hdr.get('ExpirationDate'), 'ExpirationDate stamped');
        System.assertEquals(12, hdr.get('RLM_TermMonths__c'), 'Default term months stamped');
    }

    @IsTest
    static void testBuildCreateQuoteHeaderFields_NoAccount_StampsDatesOnly() {
        RLM_SetUpQuoteInvocable.Input inp = makeCreateInput('No Account Quote', '{"parents":[]}');

        Test.startTest();
        Map<String, Object> hdr =
            RLM_SetUpQuoteInvocable.buildCreateQuoteHeaderFields(inp, Test.getStandardPricebookId(), null);
        Test.stopTest();

        System.assertEquals('No Account Quote', hdr.get('Name'), 'Name set');
        System.assertEquals(false, hdr.containsKey('QuoteAccountId'), 'No account → no QuoteAccountId');
        System.assertEquals(false, hdr.containsKey('BillingStreet'), 'No account → no billing address');
        System.assertNotEquals(null, hdr.get('StartDate'), 'StartDate still stamped without account');
        System.assertEquals(12, hdr.get('RLM_TermMonths__c'), 'Term still stamped without account');
    }

    // -------------------------------------------------------------------------
    // TransactionProcessingType -> PST preference mapping
    // -------------------------------------------------------------------------

    @IsTest
    static void testToPricingEnum_MapsValues() {
        System.assertEquals(RevSalesTrxn.PricingPreferenceEnum.SKIP,
            RLM_SetUpQuoteInvocable.toPricingEnum('Skip'), 'Skip -> SKIP');
        System.assertEquals(RevSalesTrxn.PricingPreferenceEnum.SYSTEM,
            RLM_SetUpQuoteInvocable.toPricingEnum('System'), 'System -> SYSTEM');
        System.assertEquals(RevSalesTrxn.PricingPreferenceEnum.FORCE,
            RLM_SetUpQuoteInvocable.toPricingEnum('Force'), 'Force -> FORCE');
        System.assertEquals(RevSalesTrxn.PricingPreferenceEnum.FORCE,
            RLM_SetUpQuoteInvocable.toPricingEnum(null), 'null -> FORCE (default)');
        System.assertEquals(RevSalesTrxn.PricingPreferenceEnum.FORCE,
            RLM_SetUpQuoteInvocable.toPricingEnum('Bogus'), 'unknown -> FORCE (default)');
    }

    @IsTest
    static void testToTaxEnum_OnlySkipSkips() {
        System.assertEquals(RevSalesTrxn.TaxPreferenceEnum.SKIP,
            RLM_SetUpQuoteInvocable.toTaxEnum('Skip'), 'Skip -> SKIP');
        System.assertEquals(null, RLM_SetUpQuoteInvocable.toTaxEnum(null), 'null -> run tax');
        System.assertEquals(null, RLM_SetUpQuoteInvocable.toTaxEnum('Run'), 'other -> run tax');
    }

    @IsTest
    static void testToCatalogRatesEnum_OnlyFetchFetches() {
        System.assertEquals(RevSalesTrxn.CatalogRatesPreferenceEnum.FETCH,
            RLM_SetUpQuoteInvocable.toCatalogRatesEnum('Fetch'), 'Fetch -> FETCH');
        System.assertEquals(null, RLM_SetUpQuoteInvocable.toCatalogRatesEnum(null), 'null -> no fetch');
        System.assertEquals(null, RLM_SetUpQuoteInvocable.toCatalogRatesEnum('Skip'), 'Skip -> no fetch');
    }

    @IsTest
    static void testResolvePstPrefs_BlankType_DefaultsForceRunTax() {
        RLM_SetUpQuoteInvocable.Input inp = makeCreateInput('Default Prefs', '{"parents":[]}');
        // transactionType left null
        RLM_SetUpQuoteInvocable.PstPrefs prefs = RLM_SetUpQuoteInvocable.resolvePstPrefs(inp);
        System.assertEquals(RevSalesTrxn.PricingPreferenceEnum.FORCE, prefs.pricingPref, 'Default pricing FORCE');
        System.assertEquals(null, prefs.taxPref, 'Default runs tax (null)');
        System.assertEquals(null, prefs.catalogRatesPref, 'Default does not fetch rates');
        System.assertEquals(null, prefs.typeDeveloperName, 'No type stamped when blank');
    }

    @IsTest
    static void testResolvePstPrefs_UnknownType_FallsBackToDefaults() {
        RLM_SetUpQuoteInvocable.Input inp = makeCreateInput('Unknown Prefs', '{"parents":[]}');
        inp.transactionType = 'RLM_SUQ_DoesNotExist';
        RLM_SetUpQuoteInvocable.PstPrefs prefs = RLM_SetUpQuoteInvocable.resolvePstPrefs(inp);
        System.assertEquals(RevSalesTrxn.PricingPreferenceEnum.FORCE, prefs.pricingPref, 'Unknown -> FORCE');
        System.assertEquals(null, prefs.taxPref, 'Unknown -> run tax');
        System.assertEquals(null, prefs.typeDeveloperName, 'Unknown -> nothing stamped');
    }

    @IsTest
    static void testBuildCreateQuoteHeaderFields_BlankType_NoTransactionTypeStamped() {
        RLM_SetUpQuoteInvocable.Input inp = makeCreateInput('No TPT', '{"parents":[]}');
        Map<String, Object> hdr =
            RLM_SetUpQuoteInvocable.buildCreateQuoteHeaderFields(inp, Test.getStandardPricebookId(), null);
        System.assertEquals(false, hdr.containsKey('TransactionType'),
            'No TransactionType stamped when none selected');
    }

    /**
     * When the deployed RLM_SUQ_* TransactionProcessingType records exist (scratch/dev org),
     * a selected type maps to the expected prefs and is stamped on the header. Tolerant of
     * orgs that do not have the records so the test stays deterministic everywhere.
     */
    @IsTest
    @SuppressWarnings('PMD.ApexUnitTestClassShouldHaveAsserts')
    static void testResolvePstPrefs_KnownSkipType_WhenRecordPresent() {
        Boolean present = ![SELECT Id FROM TransactionProcessingType WHERE DeveloperName = 'RLM_SUQ_SkipPriceAndTax'].isEmpty();
        if (!present) {
            return; // records not deployed in this org — covered by mapper unit tests above
        }
        RLM_SetUpQuoteInvocable.Input inp = makeCreateInput('Skip Both', '{"parents":[]}');
        inp.transactionType = 'RLM_SUQ_SkipPriceAndTax';
        RLM_SetUpQuoteInvocable.PstPrefs prefs = RLM_SetUpQuoteInvocable.resolvePstPrefs(inp);
        System.assertEquals(RevSalesTrxn.PricingPreferenceEnum.SKIP, prefs.pricingPref, 'Maps to SKIP pricing');
        System.assertEquals(RevSalesTrxn.TaxPreferenceEnum.SKIP, prefs.taxPref, 'Maps to SKIP tax');
        System.assertEquals('RLM_SUQ_SkipPriceAndTax', prefs.typeDeveloperName, 'Validated name retained');

        Map<String, Object> hdr =
            RLM_SetUpQuoteInvocable.buildCreateQuoteHeaderFields(inp, Test.getStandardPricebookId(), null);
        System.assertEquals('RLM_SUQ_SkipPriceAndTax', hdr.get('TransactionType'),
            'Validated TransactionType stamped on header');
    }

    // -------------------------------------------------------------------------
    // Expanded (portable) CSV import
    // -------------------------------------------------------------------------

    /** One active product with a OneTime entry and an Evergreen 1-Months entry in the standard price book. */
    private static Product2 insertPortableProduct(String code) {
        Product2 prod = new Product2(Name = 'Portable ' + code, ProductCode = code, IsActive = true);
        insert prod;
        // A selling model type and term can exist once, so later products reuse the first pair.
        List<ProductSellingModel> models = [
            SELECT Id FROM ProductSellingModel WHERE Name LIKE 'Portable %' ORDER BY SellingModelType DESC LIMIT 2
        ];
        if (models.isEmpty()) {
            models = new List<ProductSellingModel>{
                new ProductSellingModel(Name = 'Portable OneTime', SellingModelType = 'OneTime', Status = 'Active'),
                new ProductSellingModel(Name = 'Portable Evergreen', SellingModelType = 'Evergreen', PricingTerm = 1, PricingTermUnit = 'Months', Status = 'Active')
            };
            insert models;
        }
        List<ProductSellingModelOption> options = new List<ProductSellingModelOption>();
        List<PricebookEntry> entries = new List<PricebookEntry>();
        for (ProductSellingModel model : models) {
            options.add(new ProductSellingModelOption(Product2Id = prod.Id, ProductSellingModelId = model.Id, IsDefault = options.isEmpty()));
            entries.add(new PricebookEntry(
                Pricebook2Id = Test.getStandardPricebookId(), Product2Id = prod.Id,
                ProductSellingModelId = model.Id, UnitPrice = 10, IsActive = true
            ));
        }
        insert options;
        insert entries;
        return prod;
    }

    private static String portableRow(String code, String modelType, String term, String unit, String quantity) {
        return JSON.serialize(new Map<String, Object>{
            'portableVersion' => 2, 'productIdentifier' => code, 'sellingModelType' => modelType,
            'pricingTerm' => term, 'pricingTermUnit' => unit, 'quantity' => quantity
        });
    }

    private static String resolveError(String rowsJson) {
        try {
            RLM_SetUpQuoteInvocable.resolveCsvImportRows(rowsJson, Test.getStandardPricebookId(), null);
        } catch (RLM_SetUpQuoteInvocable.RLM_SetUpQuoteException e) {
            return e.getMessage();
        }
        return null;
    }

    @IsTest
    static void testHasStrictPortableRows_DetectsMarker() {
        System.assertEquals(true, RLM_SetUpQuoteInvocable.hasStrictPortableRows('[{"portableVersion":2}]'), 'marker');
        System.assertEquals(true, RLM_SetUpQuoteInvocable.hasStrictPortableRows('  [ {"portableVersion" : "2"} ]  '), 'whitespace and string');
        System.assertEquals(true, RLM_SetUpQuoteInvocable.hasStrictPortableRows('[{"portableVersion":2.0}]'), 'decimal form');
        System.assertEquals(false, RLM_SetUpQuoteInvocable.hasStrictPortableRows('[{"portableVersion":1}]'), 'other version');
        System.assertEquals(false, RLM_SetUpQuoteInvocable.hasStrictPortableRows('[{"productIdentifier":"A"}]'), 'legacy');
        System.assertEquals(false, RLM_SetUpQuoteInvocable.hasStrictPortableRows('not json'), 'invalid');
        System.assertEquals(false, RLM_SetUpQuoteInvocable.hasStrictPortableRows(null), 'blank');
    }

    @IsTest
    static void testResolveCsvImportRows_StrictMatchesExactSellingModelAndKeepsDecimal() {
        insertPortableProduct('PORT-1');
        String rows = '[' + portableRow('PORT-1', 'OneTime', null, null, '1.5') + ','
            + portableRow('Portable PORT-1', 'Evergreen', '1', 'Months', '2') + ']';
        RLM_SetUpQuoteInvocable.CsvImportResolution res =
            RLM_SetUpQuoteInvocable.resolveCsvImportRows(rows, Test.getStandardPricebookId(), null);
        System.assertEquals(true, res.strictPortable, 'strict file');
        System.assertEquals(2, res.pbeByRowIndex.size(), 'both rows resolved');
        System.assertEquals('OneTime', String.valueOf(res.pbeByRowIndex.get(0).ProductSellingModel.SellingModelType), 'row 0 model');
        System.assertEquals('Evergreen', String.valueOf(res.pbeByRowIndex.get(1).ProductSellingModel.SellingModelType), 'row 1 model');
        System.assertEquals(1.5, RLM_SetUpQuoteInvocable.parseCsvQuantity('1.5'), 'the decimal quantity is kept');
    }

    @IsTest
    static void testResolveCsvImportRows_StrictGroupsIssues() {
        insertPortableProduct('PORT-2');
        String rows = '[' + portableRow('NOPE-1', 'OneTime', null, null, '1') + ',' + portableRow('NOPE-2', 'OneTime', null, null, '1') + ']';
        String message = resolveError(rows);
        System.assert(message != null && message.contains('No active product matches the identifier (2 rows, first at row 1: \'NOPE-1\')'), message);
        System.assert(resolveError('[' + portableRow('PORT-2', 'TermDefined', '12', 'Months', '1') + ']').contains('No active price book entry'), 'no entry for model');
        System.assert(resolveError('[' + portableRow('PORT-2', 'Evergreen', '1.5', 'Months', '1') + ']').contains('positive whole number'), 'fractional term');
        System.assert(resolveError('[' + portableRow('PORT-2', 'Evergreen', '1', null, '1') + ']').contains('together'), 'unpaired term');
        System.assert(resolveError('[' + portableRow('PORT-2', 'Weekly', null, null, '1') + ']').contains('OneTime, Evergreen or TermDefined'), 'model type');
        System.assertEquals(null, resolveError('[' + portableRow('PORT-2', 'onetime', null, null, '1') + ']'), 'model type ignores case');
        System.assertEquals(null, resolveError('[' + portableRow('PORT-2', 'EVERGREEN', '1', 'months', '1') + ']'), 'term unit ignores case');
        System.assert(resolveError('[' + portableRow('PORT-2', 'OneTime', null, null, '0') + ']').contains('greater than zero'), 'quantity');
        System.assert(resolveError('[{"productIdentifier":"PORT-2","portableVersion":2,"sellingModelType":"OneTime"},{"productIdentifier":"PORT-2"}]').contains('expanded format'), 'mixed rows');
    }

    @IsTest
    static void testResolveCsvImportRows_StrictRefusesAmbiguousProduct() {
        insertPortableProduct('PORT-3');
        insert new Product2(Name = 'Portable PORT-3 twin', ProductCode = 'PORT-3', IsActive = true);
        System.assert(resolveError('[' + portableRow('PORT-3', 'OneTime', null, null, '1') + ']').contains('More than one active product'), 'ambiguous code');
        insertPortableProduct('PORT-3B');
        System.assertEquals(null, resolveError('[' + portableRow('portable port-3b', 'OneTime', null, null, '1') + ']'), 'a name matches without regard to case');
    }

    @IsTest
    static void testResolveCsvImportRows_LegacyKeepsProductOnlyResolution() {
        insertPortableProduct('PORT-4');
        String rows = '[{"productIdentifier":"PORT-4","quantity":3},{"productIdentifier":"PORT-4, extra"},{"productIdentifier":"missing"}]';
        RLM_SetUpQuoteInvocable.CsvImportResolution res =
            RLM_SetUpQuoteInvocable.resolveCsvImportRows(rows, Test.getStandardPricebookId(), null);
        System.assertEquals(false, res.strictPortable, 'legacy file');
        System.assertEquals(true, res.pbeByRowIndex.containsKey(0), 'code resolves');
        System.assertEquals(true, res.pbeByRowIndex.containsKey(1), 'comma prefix resolves');
        System.assertEquals(false, res.pbeByRowIndex.containsKey(2), 'unknown stays unresolved');
        System.assertEquals(0, RLM_SetUpQuoteInvocable.resolveCsvImportRows(null, null, null).items.size(), 'blank file');
        System.assertEquals(0, RLM_SetUpQuoteInvocable.resolveCsvImportRows('oops', null, null).items.size(), 'invalid file');
    }

    @IsTest
    static void testValidatePortableCsvImport_ReportsCountAndErrors() {
        insertPortableProduct('PORT-5');
        Quote q = insertTestQuote('Portable Validate Quote');
        String ok = '[' + portableRow('PORT-5', 'OneTime', null, null, '2.5') + ']';
        Map<String, Object> good = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(ok, q.Id, null, null));
        System.assertEquals(true, good.get('success'), 'valid file on a quote');
        System.assertEquals(1, good.get('lineItemCount'), 'one line');
        Map<String, Object> noQuoteYet = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(ok, null, null, null));
        System.assertEquals(true, noQuoteYet.get('success'), 'valid file with no quote yet');
        Map<String, Object> bad = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport('[{"productIdentifier":"PORT-5"}]', q.Id, null, null));
        System.assertEquals(false, bad.get('success'), 'legacy file is refused');
        Map<String, Object> badQuote = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(ok, 'bad-id', null, null));
        System.assertEquals(false, badQuote.get('success'), 'malformed quote id is refused');
        System.assert(String.valueOf(badQuote.get('errorMessage')).contains('Quote Id'), 'the refusal names the quote Id: ' + badQuote.get('errorMessage'));
        Map<String, Object> missingFavorite = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(ok, null, null, 'No_Such_Favorite'));
        System.assertEquals(false, missingFavorite.get('success'), 'an unknown Favorite is refused with its message');
    }

    @IsTest
    static void testGetRequestedPricebookId_StandardUnlessExpandedCsvOnExistingQuote() {
        Quote q = insertTestQuote('Pricebook Quote');
        RLM_SetUpQuoteInvocable.Input create = makeCreateInput('New', '{"parents":[]}');
        System.assertEquals(Test.getStandardPricebookId(), RLM_SetUpQuoteInvocable.getRequestedPricebookId(create), 'create');
        RLM_SetUpQuoteInvocable.Input modify = makeModifyInput(q.Id, '{"parents":[]}');
        modify.csvImportLineItemsJson = '[{"portableVersion":2}]';
        System.assertEquals(Test.getStandardPricebookId(), RLM_SetUpQuoteInvocable.getRequestedPricebookId(modify), 'quote on standard');
        Pricebook2 own = new Pricebook2(Name = 'Own book', IsActive = true);
        insert own;
        update new Quote(Id = q.Id, Pricebook2Id = own.Id);
        System.assertEquals(own.Id, RLM_SetUpQuoteInvocable.getRequestedPricebookId(modify), 'quote keeps its own book');
        modify.favoriteDeveloperName = 'Not_Resolved_On_Modify';
        System.assertEquals(own.Id, RLM_SetUpQuoteInvocable.getRequestedPricebookId(modify), 'a Favorite does not override an existing quote');
        modify.favoriteDeveloperName = null;
        modify.csvImportLineItemsJson = '[{"productIdentifier":"A"}]';
        System.assertEquals(Test.getStandardPricebookId(), RLM_SetUpQuoteInvocable.getRequestedPricebookId(modify), 'legacy file uses standard');
        modify.csvImportLineItemsJson = '[{"portableVersion":2}]';
        modify.quoteId = '001000000000000AAA';
        try {
            RLM_SetUpQuoteInvocable.getRequestedPricebookId(modify);
            System.assert(false, 'an unreadable quote is refused');
        } catch (RLM_SetUpQuoteInvocable.RLM_SetUpQuoteException e) {
            System.assert(e.getMessage().contains('unavailable'), e.getMessage());
        }
    }

    @IsTest
    static void testRequestedCurrency_ByOrgType() {
        Quote q = insertTestQuote('Currency Quote');
        RLM_SetUpQuoteInvocable.Input modify = makeModifyInput(q.Id, '{"parents":[]}');
        RLM_SetUpQuoteInvocable.Input create = makeCreateInput('New', '{"parents":[]}');
        if (!UserInfo.isMultiCurrencyOrganization()) {
            System.assertEquals(null, RLM_SetUpQuoteInvocable.requestedCurrency(modify), 'single-currency org has no filter');
            System.assertEquals(null, RLM_SetUpQuoteInvocable.requestedCurrency(create), 'single-currency create');
            return;
        }
        System.assertEquals(
            String.valueOf(Database.query('SELECT CurrencyIsoCode FROM Quote WHERE Id = \'' + q.Id + '\'')[0].get('CurrencyIsoCode')), RLM_SetUpQuoteInvocable.requestedCurrency(modify), 'quote currency');
        System.assertEquals(UserInfo.getDefaultCurrency(), RLM_SetUpQuoteInvocable.requestedCurrency(create), 'user currency without an account');
        create.quoteAccountId = q.OpportunityId == null ? null : [SELECT AccountId FROM Opportunity WHERE Id = :q.OpportunityId].AccountId;
        if (create.quoteAccountId != null) {
            System.assertEquals(
                String.valueOf(Database.query('SELECT CurrencyIsoCode FROM Account WHERE Id = \'' + create.quoteAccountId + '\'')[0].get('CurrencyIsoCode')),
                RLM_SetUpQuoteInvocable.requestedCurrency(create), 'account currency');
        }
        create.quoteAccountId = 'bad-id';
        System.assertEquals(UserInfo.getDefaultCurrency(), RLM_SetUpQuoteInvocable.requestedCurrency(create), 'malformed account falls back');
    }

    @IsTest
    static void testBuildCreateQuoteHeaderFields_ExpandedCsvStampsCurrencyInMultiCurrencyOrg() {
        RLM_SetUpQuoteInvocable.Input inp = makeCreateInput('Header Currency', '{"parents":[]}');
        inp.csvImportLineItemsJson = '[{"portableVersion":2}]';
        Map<String, Object> hdr =
            RLM_SetUpQuoteInvocable.buildCreateQuoteHeaderFields(inp, Test.getStandardPricebookId(), RLM_SetUpQuoteInvocable.requestedCurrency(inp));
        System.assertEquals(UserInfo.isMultiCurrencyOrganization(), hdr.containsKey('CurrencyIsoCode'),
            'currency is stamped only where the org has more than one');
        inp.csvImportLineItemsJson = null;
        System.assertEquals(false, RLM_SetUpQuoteInvocable.buildCreateQuoteHeaderFields(inp, Test.getStandardPricebookId(), null).containsKey('CurrencyIsoCode'),
            'no currency for a plain create');
    }

    @IsTest
    static void testInputFromMap_ReadsFavoriteDeveloperName() {
        RLM_SetUpQuoteInvocable.Input inp = RLM_SetUpQuoteInvocable.inputFromMap(
            new Map<String, Object>{ 'favoriteDeveloperName' => 'Gold' });
        System.assertEquals('Gold', inp.favoriteDeveloperName, 'favorite carried');
    }

    @IsTest
    static void testExecute_ExpandedCsvThatDoesNotResolveLeavesGroupsAlone() {
        insertPortableProduct('PORT-6');
        Quote q = insertTestQuote('Preflight Quote');
        QuoteLineGroup grp = new QuoteLineGroup(Name = 'Keep me', QuoteId = q.Id, SortOrder = 1);
        insert grp;
        RLM_SetUpQuoteInvocable.Input inp = makeModifyInput(q.Id, '{"parents":[]}');
        inp.groupsToDeleteJson = JSON.serialize(new List<Id>{ grp.Id });
        inp.csvImportLineItemsJson = '[' + portableRow('NOPE', 'OneTime', null, null, '1') + ']';
        Test.startTest();
        Integer dmlBefore = Limits.getDmlStatements();
        List<RLM_SetUpQuoteInvocable.Output> out = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        Integer dmlAfter = Limits.getDmlStatements();
        Test.stopTest();
        System.assertEquals(false, out[0].success, 'unresolved rows fail the run');
        System.assert(out[0].errorMessage.contains('No active product matches'), out[0].errorMessage);
        // The refusal comes before the delete runs: a delete (or a savepoint and rollback) would count as DML.
        System.assertEquals(dmlBefore, dmlAfter, 'the refusal happens before any group edit writes');
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineGroup WHERE Id = :grp.Id], 'the group to delete is still there');
    }

    @IsTest
    static void testExecute_ExpandedCsvNamingGroupsOnEmptyHierarchyRollsBackGroupEdits() {
        insertPortableProduct('PORT-7');
        Quote q = insertTestQuote('Group Quote');
        QuoteLineGroup grp = new QuoteLineGroup(Name = 'Keep me', QuoteId = q.Id, SortOrder = 1);
        insert grp;
        RLM_SetUpQuoteInvocable.Input inp = makeModifyInput(q.Id, '{"parents":[]}');
        inp.groupsToDeleteJson = JSON.serialize(new List<Id>{ grp.Id });
        inp.csvImportLineItemsJson = '[' + JSON.serialize(new Map<String, Object>{
            'portableVersion' => 2, 'path' => '0', 'productIdentifier' => 'PORT-7', 'sellingModelType' => 'OneTime', 'quantity' => '1'
        }) + ']';
        Test.startTest();
        List<RLM_SetUpQuoteInvocable.Output> out = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        Test.stopTest();
        System.assertEquals(false, out[0].success, 'the run is refused');
        System.assert(out[0].errorMessage.contains('name groups'), out[0].errorMessage);
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineGroup WHERE Id = :grp.Id], 'the rollback restored the group');
    }

    // -------------------------------------------------------------------------
    // Rollback of group edits, Favorite handling and strict refusals
    // -------------------------------------------------------------------------

    private static String groupedRow(String path, String code) {
        return JSON.serialize(new Map<String, Object>{
            'portableVersion' => 2, 'path' => path, 'productIdentifier' => code, 'sellingModelType' => 'OneTime', 'quantity' => '1'
        });
    }

    @IsTest
    static void testExecute_ExpandedCsvRowOutsideHierarchyRollsBackGroupEdits() {
        insertPortableProduct('PORT-8');
        Quote q = insertTestQuote('Grouped Rollback Quote');
        QuoteLineGroup keep = new QuoteLineGroup(Name = 'Alpha', QuoteId = q.Id, SortOrder = 1);
        QuoteLineGroup toDelete = new QuoteLineGroup(Name = 'Delete me', QuoteId = q.Id, SortOrder = 2);
        QuoteLineGroup toRename = new QuoteLineGroup(Name = 'Old name', QuoteId = q.Id, SortOrder = 3);
        insert new List<QuoteLineGroup>{ keep, toDelete, toRename };
        RLM_SetUpQuoteInvocable.Input inp = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0","children":[]}]}');
        inp.groupsToDeleteJson = JSON.serialize(new List<Id>{ toDelete.Id });
        inp.groupRenamesJson = JSON.serialize(new Map<String, String>{ String.valueOf(toRename.Id) => 'New name' });
        inp.newSubgroupsJson = JSON.serialize(new List<Object>{
            new Map<String, Object>{ 'tempId' => 'tmp-1', 'name' => 'Brand new', 'parentGroupId' => String.valueOf(keep.Id) }
        });
        inp.csvImportLineItemsJson = '[' + groupedRow('0', 'PORT-8') + ',' + groupedRow('7', 'PORT-8') + ']';
        Test.startTest();
        List<RLM_SetUpQuoteInvocable.Output> out = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        Test.stopTest();
        System.assertEquals(false, out[0].success, 'a row outside the hierarchy refuses the run');
        System.assert(out[0].errorMessage.contains('not in the hierarchy'), out[0].errorMessage);
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineGroup WHERE Id = :toDelete.Id], 'the delete was rolled back');
        System.assertEquals('Old name', [SELECT Name FROM QuoteLineGroup WHERE Id = :toRename.Id].Name, 'the rename was rolled back');
        System.assertEquals(3, [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :q.Id], 'no new subgroup was kept');
    }

    @IsTest
    static void testExecute_FailureAfterGroupEditsRollsThemBack() {
        insertPortableProduct('PORT-9');
        Quote q = insertTestQuote('Later Failure Quote');
        QuoteLineGroup alpha = new QuoteLineGroup(Name = 'Alpha', QuoteId = q.Id, SortOrder = 1);
        QuoteLineGroup beta = new QuoteLineGroup(Name = 'Beta', QuoteId = q.Id, SortOrder = 2);
        QuoteLineGroup toDelete = new QuoteLineGroup(Name = 'Delete me', QuoteId = q.Id, SortOrder = 3);
        insert new List<QuoteLineGroup>{ alpha, beta, toDelete };
        // Renaming Beta to alpha leaves two groups whose paths match, which the merge refuses after the edits ran.
        RLM_SetUpQuoteInvocable.Input inp = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0","children":[]}]}');
        inp.groupsToDeleteJson = JSON.serialize(new List<Id>{ toDelete.Id });
        inp.groupRenamesJson = JSON.serialize(new Map<String, String>{ String.valueOf(beta.Id) => 'alpha' });
        inp.csvImportLineItemsJson = '[' + groupedRow('0', 'PORT-9') + ']';
        Test.startTest();
        List<RLM_SetUpQuoteInvocable.Output> out = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        Test.stopTest();
        System.assertEquals(false, out[0].success, 'duplicate group paths fail the run');
        System.assert(out[0].errorMessage.contains('duplicate group paths'), out[0].errorMessage);
        System.assertEquals('Beta', [SELECT Name FROM QuoteLineGroup WHERE Id = :beta.Id].Name, 'the rename was rolled back');
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineGroup WHERE Id = :toDelete.Id], 'the delete was rolled back');
    }

    private static RLM_FavoriteService.Recipe favoriteRecipe(Id priceBookId, String currencyCode) {
        RLM_FavoriteService.Recipe recipe = new RLM_FavoriteService.Recipe();
        recipe.version = 1;
        recipe.priceBookId = String.valueOf(priceBookId);
        recipe.currencyCode = currencyCode;
        RLM_FavoriteService.SingleRule single = new RLM_FavoriteService.SingleRule();
        single.pbeId = '01u000000000001AAA';
        single.sellingModel = 'OneTime';
        recipe.singleProducts = new List<RLM_FavoriteService.SingleRule>{ single };
        return recipe;
    }

    /** A currency other than the user's, when the org has one; else the user's. */
    private static String otherCurrency() {
        if (!UserInfo.isMultiCurrencyOrganization()) return UserInfo.getDefaultCurrency();
        List<SObject> others = Database.query(
            'SELECT IsoCode FROM CurrencyType WHERE IsActive = true AND IsoCode != \'' + UserInfo.getDefaultCurrency() + '\' LIMIT 1'
        );
        return others.isEmpty() ? UserInfo.getDefaultCurrency() : String.valueOf(others[0].get('IsoCode'));
    }

    @IsTest
    static void testFavoriteOnExpandedCreate_AppliesPriceBookAndCurrency() {
        Pricebook2 book = new Pricebook2(Name = 'Favorite book', IsActive = true);
        insert book;
        String currencyCode = otherCurrency();
        RLM_FavoriteService.recipeOverrides.put('Strict_Gold', favoriteRecipe(book.Id, currencyCode));
        RLM_SetUpQuoteInvocable.Input inp = makeCreateInput('Favorite Create', '{"parents":[]}');
        inp.favoriteDeveloperName = 'Strict_Gold';
        inp.csvImportLineItemsJson = '[{"portableVersion":2}]';
        Id requested = RLM_SetUpQuoteInvocable.getRequestedPricebookId(inp);
        System.assertEquals(book.Id, requested, 'the Favorite price book is used');
        Map<String, Object> hdr = RLM_SetUpQuoteInvocable.buildCreateQuoteHeaderFields(inp, requested, RLM_SetUpQuoteInvocable.requestedCurrency(inp));
        System.assertEquals(book.Id, hdr.get('Pricebook2Id'), 'the header takes the Favorite price book');
        if (UserInfo.isMultiCurrencyOrganization()) {
            System.assertEquals(currencyCode, RLM_SetUpQuoteInvocable.requestedCurrency(inp), 'the Favorite currency is requested');
            System.assertEquals(currencyCode, hdr.get('CurrencyIsoCode'), 'the header takes the Favorite currency');
        } else {
            System.assertEquals(null, RLM_SetUpQuoteInvocable.requestedCurrency(inp), 'a single-currency org has no filter');
        }
        // An existing quote keeps its own price book whatever the Favorite says.
        Quote q = insertTestQuote('Favorite Modify');
        RLM_SetUpQuoteInvocable.Input modify = makeModifyInput(q.Id, '{"parents":[]}');
        modify.favoriteDeveloperName = 'Strict_Gold';
        modify.csvImportLineItemsJson = '[{"portableVersion":2}]';
        System.assertEquals(Test.getStandardPricebookId(), RLM_SetUpQuoteInvocable.getRequestedPricebookId(modify), 'modify ignores the Favorite');
    }

    @IsTest
    static void testFavoriteOnLegacyOrCountCreate_IsRefused() {
        RLM_FavoriteService.recipeOverrides.put('Legacy_Gold', favoriteRecipe(Test.getStandardPricebookId(), UserInfo.getDefaultCurrency()));
        Integer quotesBefore = [SELECT COUNT() FROM Quote];
        RLM_SetUpQuoteInvocable.Input legacy = makeCreateInput('Favorite Legacy', '{"parents":[{"name":"G","path":"0","children":[]}]}');
        legacy.favoriteDeveloperName = 'Legacy_Gold';
        legacy.csvImportLineItemsJson = '[{"path":"0","productIdentifier":"PORT-X","quantity":1}]';
        RLM_SetUpQuoteInvocable.Input counts = makeCreateInput('Favorite Counts', '{"parents":[{"name":"G","path":"0","children":[]}]}');
        counts.favoriteDeveloperName = 'Legacy_Gold';
        counts.productCountsJson = '{"0":2}';
        Test.startTest();
        // execute() handles only its first input, so each shape gets its own call.
        for (RLM_SetUpQuoteInvocable.Input input : new List<RLM_SetUpQuoteInvocable.Input>{ legacy, counts }) {
            List<RLM_SetUpQuoteInvocable.Output> out = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ input });
            System.assertEquals(1, out.size(), 'one result per call');
            System.assertEquals(false, out[0].success, 'a Favorite without an expanded file is refused');
            System.assert(out[0].errorMessage.contains('Favorite applies only to an expanded CSV import'), out[0].errorMessage);
        }
        Test.stopTest();
        System.assertEquals(quotesBefore, [SELECT COUNT() FROM Quote], 'no quote was created');
        Map<String, Object> checked = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport('[{"productIdentifier":"A"}]', null, null, 'Legacy_Gold'));
        System.assertEquals(false, checked.get('success'), 'the check refuses a legacy file too');
    }

    @IsTest
    static void testResolveCsvImportRows_StrictRefusesEvergreenWithoutTermAndUnit() {
        insertPortableProduct('PORT-11');
        String message = resolveError('[' + portableRow('PORT-11', 'Evergreen', null, null, '1') + ']');
        System.assert(message != null && message.contains('No active price book entry matches the selling model Evergreen'), message);
        System.assert(message.contains('first at row 1'), message);
    }

    @IsTest
    static void testExecute_GroupEditThatWritesNothingHoldsNoSavepoint() {
        insertPortableProduct('PORT-12');
        Quote q = insertTestQuote('No Write Quote');
        Quote other = insertTestQuote('Other Quote');
        QuoteLineGroup alpha = new QuoteLineGroup(Name = 'Alpha', QuoteId = q.Id, SortOrder = 1);
        QuoteLineGroup foreign = new QuoteLineGroup(Name = 'Foreign', QuoteId = other.Id, SortOrder = 1);
        insert new List<QuoteLineGroup>{ alpha, foreign };
        String csv = '[' + groupedRow('0', 'PORT-12') + ',' + groupedRow('7', 'PORT-12') + ']';
        // Edits that name groups not on the quote write nothing, and a later refusal ends the run
        // without any DML at all: a savepoint, its rollback or a delete would each count.
        RLM_SetUpQuoteInvocable.Input deletes = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0","children":[]}]}');
        deletes.groupsToDeleteJson = JSON.serialize(new List<Id>{ foreign.Id });
        deletes.csvImportLineItemsJson = csv;
        RLM_SetUpQuoteInvocable.Input renames = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0","children":[]}]}');
        renames.groupRenamesJson = JSON.serialize(new Map<String, String>{ String.valueOf(foreign.Id) => 'Hijacked' });
        renames.csvImportLineItemsJson = csv;
        RLM_SetUpQuoteInvocable.Input counts = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0","children":[]}]}');
        counts.existingGroupCountsJson = JSON.serialize(new Map<String, Integer>{ String.valueOf(alpha.Id) => 1 });
        counts.csvImportLineItemsJson = csv;
        for (RLM_SetUpQuoteInvocable.Input inp : new List<RLM_SetUpQuoteInvocable.Input>{ deletes, renames, counts }) {
            Integer dmlBefore = Limits.getDmlStatements();
            List<RLM_SetUpQuoteInvocable.Output> out = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
            System.assertEquals(false, out[0].success, 'a row outside the hierarchy refuses the run');
            System.assert(String.isNotBlank(out[0].errorMessage), 'the refusal names its reason');
            // A test org has no demo products, so the counts edit returns before it inserts lines:
            // the rollback of that insert is read back live, not here.
            if (inp != counts) System.assert(out[0].errorMessage.contains('not in the hierarchy'), out[0].errorMessage);
            System.assertEquals(dmlBefore, Limits.getDmlStatements(), 'an edit that writes nothing takes no savepoint');
        }
        System.assertEquals('Foreign', [SELECT Name FROM QuoteLineGroup WHERE Id = :foreign.Id].Name, 'the other quote\'s group is untouched');
    }

    @IsTest
    static void testExecute_FavoriteOnCreateIsRefusedWhereTheCsvIsNotUsed() {
        RLM_FavoriteService.recipeOverrides.put('Tree_Gold', favoriteRecipe(Test.getStandardPricebookId(), UserInfo.getDefaultCurrency()));
        Integer quotesBefore = [SELECT COUNT() FROM Quote];
        RLM_SetUpQuoteInvocable.Input tree = new RLM_SetUpQuoteInvocable.Input();
        tree.isCreate = true;
        tree.newQuoteName = 'Favorite Tree';
        tree.parentGroupNames = new List<String>{ 'A' };
        RLM_SetUpQuoteInvocable.Input flat = new RLM_SetUpQuoteInvocable.Input();
        flat.isCreate = true;
        flat.newQuoteName = 'Favorite Flat';
        flat.numTopLevel = 1;
        for (RLM_SetUpQuoteInvocable.Input inp : new List<RLM_SetUpQuoteInvocable.Input>{ tree, flat }) {
            inp.favoriteDeveloperName = 'Tree_Gold';
            inp.csvImportLineItemsJson = '[{"portableVersion":2}]'; // present, but these paths ignore it
        }
        List<RLM_SetUpQuoteInvocable.Output> out = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ tree });
        out.addAll(RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ flat }));
        for (RLM_SetUpQuoteInvocable.Output o : out) {
            System.assertEquals(false, o.success, 'a Favorite is refused where the CSV is not used');
            System.assert(o.errorMessage.contains('Favorite applies only to an expanded CSV import'), o.errorMessage);
        }
        System.assertEquals(quotesBefore, [SELECT COUNT() FROM Quote], 'no quote was created');
    }

    @IsTest
    static void testPortableRows_NonObjectElementIsAGroupedIssueInEitherOrder() {
        insertPortableProduct('PORT-13');
        String row = portableRow('PORT-13', 'OneTime', null, null, '1');
        String first = '[5,' + row + ']';
        String last = '[' + row + ',"text"]';
        System.assertEquals(true, RLM_SetUpQuoteInvocable.hasStrictPortableRows(first), 'a leading non-object does not hide the marker');
        System.assertEquals(true, RLM_SetUpQuoteInvocable.hasStrictPortableRows(last), 'a trailing non-object does not hide the marker');
        for (String rows : new List<String>{ first, last }) {
            String message = resolveError(rows);
            System.assert(message != null && message.contains('Row is not in the expanded format (portableVersion 2) (first at row'), rows + ': ' + message);
        }
        System.assert(resolveError(first).contains('first at row 1'), 'the leading element is row 1');
        System.assert(resolveError(last).contains('first at row 2'), 'the trailing element is row 2');
    }

    @IsTest
    static void testResolveCsvImportRows_CodeMatchWinsOverAnotherProductsName() {
        Product2 byCode = insertPortableProduct('PREC-X');
        Product2 byName = insertPortableProduct('PREC-B');
        update new Product2(Id = byName.Id, Name = 'PREC-X');
        RLM_SetUpQuoteInvocable.CsvImportResolution res = RLM_SetUpQuoteInvocable.resolveCsvImportRows(
            '[' + portableRow('PREC-X', 'OneTime', null, null, '1') + ']', Test.getStandardPricebookId(), null);
        System.assertEquals(byCode.Id, res.pbeByRowIndex.get(0).Product2Id, 'the identifier resolves to the product whose code it is');
    }

    @IsTest
    static void testValidatePortableCsvImport_FavoritePriceBookDecidesTheEntry() {
        Product2 prod = insertPortableProduct('FAV-1');
        ProductSellingModel oneTime = [SELECT Id FROM ProductSellingModel WHERE Name LIKE 'Portable %' AND SellingModelType = 'OneTime' LIMIT 1];
        Pricebook2 book = new Pricebook2(Name = 'Favorite entry book', IsActive = true);
        insert book;
        insert new PricebookEntry(Pricebook2Id = book.Id, Product2Id = prod.Id, ProductSellingModelId = oneTime.Id, UnitPrice = 5, IsActive = true);
        // The product keeps no active entry in the standard book, so only the Favorite's book can resolve it.
        List<PricebookEntry> standard = [SELECT Id FROM PricebookEntry WHERE Product2Id = :prod.Id AND Pricebook2Id = :Test.getStandardPricebookId()];
        for (PricebookEntry pbe : standard) pbe.IsActive = false;
        update standard;
        RLM_FavoriteService.recipeOverrides.put('Book_Gold', favoriteRecipe(book.Id, UserInfo.getDefaultCurrency()));
        String rows = '[' + portableRow('FAV-1', 'OneTime', null, null, '1') + ']';
        Map<String, Object> withoutFavorite = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(rows, null, null, null));
        System.assertEquals(false, withoutFavorite.get('success'), 'the standard book has no active entry');
        Map<String, Object> withFavorite = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(rows, null, null, 'Book_Gold'));
        System.assertEquals(true, withFavorite.get('success'), '' + withFavorite.get('errorMessage'));
        System.assertEquals(1, withFavorite.get('lineItemCount'), 'the entry in the Favorite\'s book resolves');
    }

    @IsTest
    static void testResolveCsvImportRows_CurrencyFilterIgnoresOtherCurrencies() {
        Product2 prod = insertPortableProduct('CUR-1');
        String rows = '[' + portableRow('CUR-1', 'OneTime', null, null, '1') + ']';
        String other = otherCurrency();
        if (!UserInfo.isMultiCurrencyOrganization() || other == UserInfo.getDefaultCurrency()) {
            // Not shown here: a test cannot create a CurrencyType, so an org with a single currency
            // cannot hold an entry in a second one. Only the "no filter" shape is checked.
            System.assertEquals(1, RLM_SetUpQuoteInvocable.resolveCsvImportRows(rows, Test.getStandardPricebookId(), null).pbeByRowIndex.size(), 'one currency, one entry');
            return;
        }
        ProductSellingModel oneTime = [SELECT Id FROM ProductSellingModel WHERE Name LIKE 'Portable %' AND SellingModelType = 'OneTime' LIMIT 1];
        PricebookEntry second = new PricebookEntry(Pricebook2Id = Test.getStandardPricebookId(), Product2Id = prod.Id, ProductSellingModelId = oneTime.Id, UnitPrice = 11, IsActive = true);
        second.put('CurrencyIsoCode', other);
        insert second;
        String unfiltered = resolveError(rows);
        System.assert(unfiltered != null && unfiltered.contains('More than one active price book entry'), 'without a filter the second currency makes the row ambiguous: ' + unfiltered);
        RLM_SetUpQuoteInvocable.CsvImportResolution res = RLM_SetUpQuoteInvocable.resolveCsvImportRows(rows, Test.getStandardPricebookId(), UserInfo.getDefaultCurrency());
        System.assertEquals(1, res.pbeByRowIndex.size(), 'the filter drops the other currency');
        System.assertNotEquals(second.Id, res.pbeByRowIndex.get(0).Id, 'the entry kept is not the other currency\'s');
    }

    @IsTest
    static void testStrictRowQuantityStaysDecimalOnTheGraph() {
        insertPortableProduct('QTY-1');
        RLM_SetUpQuoteInvocable.CsvImportResolution res = RLM_SetUpQuoteInvocable.resolveCsvImportRows(
            '[' + portableRow('QTY-1', 'OneTime', null, null, '1.5') + ']', Test.getStandardPricebookId(), null);
        List<RevSalesTrxn.RecordWithReferenceRequest> graph = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        Integer added = RLM_SetUpQuoteInvocable.addLineItemsFromCsvImport(res, new Map<String, String>(), graph, new List<Integer>{ 0 }, '@{refHeader.id}');
        System.assertEquals(1, added, 'one line');
        System.assertEquals(1, graph.size(), 'one record on the graph');
        System.assertEquals(1.5, (Decimal) graph[0].record.fieldValues.get('Quantity'), 'the quantity is kept as given');
    }

    @IsTest
    static void testResolveCsvImportRows_ProblemListIsCappedAtTwenty() {
        insertPortableProduct('CAP-1');
        List<String> rows = new List<String>();
        for (Integer term = 1; term <= 25; term++) {
            rows.add(portableRow('CAP-1', 'TermDefined', String.valueOf(term), 'Months', '1'));
        }
        String message = resolveError('[' + String.join(rows, ',') + ']');
        System.assert(message != null, 'the file is refused');
        System.assertEquals(20, message.split('No active price book entry matches').size() - 1, 'twenty problems are listed: ' + message);
        System.assert(message.contains('; and 5 more problem(s).'), 'the tail counts the rest: ' + message);
    }

    private static String isoDay(Date d) {
        return DateTime.newInstanceGmt(d, Time.newInstance(0, 0, 0, 0)).formatGmt('yyyy-MM-dd') + 'T00:00:00.000Z';
    }

    @IsTest
    static void testTermEndDateIso_EndsTheDayBeforeTheTermsAnniversary() {
        Date today = Date.today();
        System.assertEquals(isoDay(today.addMonths(12).addDays(-1)), RLM_SetUpQuoteInvocable.termEndDateIso(1, 'Annual'), 'one annual term');
        System.assertEquals(isoDay(today.addMonths(24).addDays(-1)), RLM_SetUpQuoteInvocable.termEndDateIso(2, 'Annual'), 'two annual terms');
        System.assertEquals(isoDay(today.addMonths(6).addDays(-1)), RLM_SetUpQuoteInvocable.termEndDateIso(6, 'Months'), 'six months');
        System.assertEquals(isoDay(today.addMonths(3).addDays(-1)), RLM_SetUpQuoteInvocable.termEndDateIso(1, 'Quarterly'), 'one quarter');
        System.assertEquals(isoDay(today.addMonths(12).addDays(-1)), RLM_SetUpQuoteInvocable.termEndDateIso(2, 'Semi-Annual'), 'two half years');
        System.assertEquals(isoDay(today.addDays(29)), RLM_SetUpQuoteInvocable.termEndDateIso(30, 'Days'), 'thirty days');
    }

    @IsTest
    static void testTermEndDateIso_NoUsableTermKeepsTheOneYearSpan() {
        String oneYear = isoDay(Date.today().addYears(1));
        System.assertEquals(oneYear, RLM_SetUpQuoteInvocable.termEndDateIso(null, null), 'no term');
        System.assertEquals(oneYear, RLM_SetUpQuoteInvocable.termEndDateIso(6, null), 'no unit');
        System.assertEquals(oneYear, RLM_SetUpQuoteInvocable.termEndDateIso(0, 'Months'), 'zero term');
        System.assertEquals(oneYear, RLM_SetUpQuoteInvocable.termEndDateIso(1.5, 'Months'), 'fractional term');
        System.assertEquals(oneYear, RLM_SetUpQuoteInvocable.termEndDateIso(6, 'Fortnights'), 'unknown unit');
    }

    @IsTest
    static void testImportedTermLinesSpanTheirRowsOwnTerm() {
        Product2 prod = new Product2(Name = 'Term fixture', ProductCode = 'TERM-1', IsActive = true);
        insert prod;
        ProductSellingModel annual = new ProductSellingModel(Name = 'Term fixture annual', SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Annual', Status = 'Active');
        ProductSellingModel sixMonths = new ProductSellingModel(Name = 'Term fixture six months', SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Semi-Annual', Status = 'Active');
        insert new List<ProductSellingModel>{ annual, sixMonths };
        List<ProductSellingModelOption> options = new List<ProductSellingModelOption>();
        List<PricebookEntry> entries = new List<PricebookEntry>();
        for (ProductSellingModel model : new List<ProductSellingModel>{ annual, sixMonths }) {
            options.add(new ProductSellingModelOption(Product2Id = prod.Id, ProductSellingModelId = model.Id, IsDefault = options.isEmpty()));
            entries.add(new PricebookEntry(Pricebook2Id = Test.getStandardPricebookId(), Product2Id = prod.Id, ProductSellingModelId = model.Id, UnitPrice = 100, IsActive = true));
        }
        insert options;
        insert entries;
        String rows = '[' + portableRow('TERM-1', 'TermDefined', '1', 'Annual', '1') + ',' + portableRow('TERM-1', 'TermDefined', '1', 'Semi-Annual', '1') + ']';
        RLM_SetUpQuoteInvocable.CsvImportResolution res = RLM_SetUpQuoteInvocable.resolveCsvImportRows(rows, Test.getStandardPricebookId(), null);
        List<RevSalesTrxn.RecordWithReferenceRequest> graph = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        System.assertEquals(2, RLM_SetUpQuoteInvocable.addLineItemsFromCsvImport(res, new Map<String, String>(), graph, new List<Integer>{ 0 }, '@{refHeader.id}'), 'two lines');
        Date today = Date.today();
        System.assertEquals(isoDay(today), (String) graph[0].record.fieldValues.get('StartDate'), 'the annual line starts today');
        System.assertEquals(isoDay(today.addMonths(12).addDays(-1)), (String) graph[0].record.fieldValues.get('EndDate'), 'the annual line ends the day before its anniversary');
        System.assertEquals(isoDay(today), (String) graph[1].record.fieldValues.get('StartDate'), 'the six-month line starts today');
        System.assertEquals(isoDay(today.addMonths(6).addDays(-1)), (String) graph[1].record.fieldValues.get('EndDate'), 'the six-month line ends after six months, not twelve');
    }

    @IsTest
    static void testImportedLinesAreNumberedInFileOrderWithinEachGroup() {
        insertPortableProduct('ORD-1');
        String rowA = '{"portableVersion":2,"path":"0","productIdentifier":"ORD-1","sellingModelType":"OneTime","quantity":"1"}';
        String rowB = '{"portableVersion":2,"path":"1","productIdentifier":"ORD-1","sellingModelType":"OneTime","quantity":"1"}';
        RLM_SetUpQuoteInvocable.CsvImportResolution res = RLM_SetUpQuoteInvocable.resolveCsvImportRows(
            '[' + String.join(new List<String>{ rowA, rowB, rowA, rowA, rowB }, ',') + ']', Test.getStandardPricebookId(), null);
        List<RevSalesTrxn.RecordWithReferenceRequest> graph = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        Map<String, String> groups = new Map<String, String>{ '0' => 'refG0', '1' => 'refG1' };
        System.assertEquals(5, RLM_SetUpQuoteInvocable.addLineItemsFromCsvImport(res, groups, graph, new List<Integer>{ 0 }, '@{refHeader.id}'), 'five lines');
        List<Object> orders = new List<Object>();
        for (RevSalesTrxn.RecordWithReferenceRequest r : graph) orders.add(r.record.fieldValues.get('SortOrder'));
        System.assertEquals(new List<Object>{ 1, 1, 2, 3, 2 }, orders, 'numbered 1, 2, 3 in file order inside each group');
    }

    @IsTest
    static void testImportedLineKeepsTheBuildersOwnSortOrder() {
        insertPortableProduct('ORD-2');
        String row = '{"portableVersion":2,"productIdentifier":"ORD-2","sellingModelType":"OneTime","quantity":"1","sortOrder":4001}';
        RLM_SetUpQuoteInvocable.CsvImportResolution res = RLM_SetUpQuoteInvocable.resolveCsvImportRows('[' + row + ']', Test.getStandardPricebookId(), null);
        List<RevSalesTrxn.RecordWithReferenceRequest> graph = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        RLM_SetUpQuoteInvocable.addLineItemsFromCsvImport(res, new Map<String, String>(), graph, new List<Integer>{ 0 }, '@{refHeader.id}');
        System.assertEquals(4001, graph[0].record.fieldValues.get('SortOrder'), 'a later batch continues the file\'s numbering');
    }

}
