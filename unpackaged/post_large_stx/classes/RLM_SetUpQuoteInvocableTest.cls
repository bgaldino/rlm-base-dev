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
            RLM_SetUpQuoteInvocable.getSetUpQuoteStatus(null, null));
        System.assertEquals(false, blank.get('success'), 'Blank quoteId returns success=false');
    }

    @IsTest
    static void testGetSetUpQuoteStatus_ValidQuoteReturnsCounts() {
        Quote q = insertTestQuote('Status Quote');

        Test.startTest();
        Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.getSetUpQuoteStatus(q.Id, null));
        Test.stopTest();

        System.assertEquals(true, out.get('success'), 'Valid quoteId returns success=true');
        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('qliCount'))), 'Fresh quote has 0 QLIs');
        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('groupCount'))), 'Fresh quote has 0 groups');
    }

    @IsTest
    static void testGetSetUpQuoteStatus_ReportsAnActiveRunOnTheQuote() {
        Quote q = insertTestQuote('Status Active Run');
        Map<String, Object> idle = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.getSetUpQuoteStatus(q.Id, null));
        System.assertEquals(false, idle.get('activeRun'), 'no run, so none is active');

        RLM_SetUpQuoteRunStore.requireEditAccess(q.Id);
        RLM_SetUpQuoteRunStore.createRun(q.Id, 'MANUAL', 0, '{}', null);
        Map<String, Object> busy = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.getSetUpQuoteStatus(q.Id, null));
        System.assertEquals(true, busy.get('activeRun'), 'a Queued run on the quote is reported, for the builder to refuse before it removes any group');
        System.assertEquals(
            'Another run on this quote is still in progress. Wait for it to finish, then start again.',
            RLM_SetUpQuoteRunStore.ACTIVE_RUN_MESSAGE,
            'the builder repeats this message word for word');
    }

    @IsTest
    static void testGetSetUpQuoteStatus_FailureWindowStartAndNoCountsWithoutRows() {
        // Error logs and async trackers cannot be created in a test, so the window is checked
        // at its source: no window counts nothing, a window starts where the caller says.
        Long nowMs = Datetime.now().getTime();
        System.assertEquals(null, RLM_SetUpQuoteInvocable.failureWindowStart(null, nowMs), 'a read outside a run has no window');
        System.assertEquals(nowMs - 10000, RLM_SetUpQuoteInvocable.failureWindowStart(-1, nowMs).getTime(), 'a run\'s first read opens its window just before now, so it still counts');
        System.assertEquals(nowMs - 5000, RLM_SetUpQuoteInvocable.failureWindowStart(nowMs - 5000, nowMs).getTime(), 'the window opens where the run began');

        Quote q = insertTestQuote('Status Failure');
        Map<String, Object> none = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.getSetUpQuoteStatus(q.Id, null));
        System.assertEquals(true, none.get('success'));
        System.assertEquals(0, Integer.valueOf(String.valueOf(none.get('revenueErrorCount'))), 'no window, no failure counted');
        System.assertEquals(0, Integer.valueOf(String.valueOf(none.get('failedAsyncCount'))));
        System.assertNotEquals(null, none.get('serverNowMs'), 'the server clock comes back for the caller');
        Map<String, Object> inRun = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.getSetUpQuoteStatus(q.Id, nowMs));
        System.assertEquals(true, inRun.get('success'), 'a run window reads cleanly');
        System.assertEquals(0, Integer.valueOf(String.valueOf(inRun.get('revenueErrorCount'))));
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
        System.assertEquals(true, bad.get('success'), 'a legacy file whose products all have entries is accepted');
        System.assertEquals(1, bad.get('lineItemCount'), 'and its row is counted');
        Map<String, Object> unpriced = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport('[{"productIdentifier":"PORT-5"},{"productIdentifier":"GONE-1"}]', q.Id, null, null));
        System.assertEquals(false, unpriced.get('success'), 'a legacy file with an unpriceable row is refused');
        System.assert(String.valueOf(unpriced.get('errorMessage')).contains('GONE-1 has no active'), 'the refusal names the product: ' + unpriced.get('errorMessage'));
        System.assert(String.valueOf(unpriced.get('errorMessage')).contains('Remove its row'), 'one row reads in the singular: ' + unpriced.get('errorMessage'));
        Map<String, Object> unpricedTwo = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport('[{"productIdentifier":"GONE-1"},{"productIdentifier":"GONE-2"},{"productIdentifier":"GONE-1"}]', q.Id, null, null));
        System.assertEquals(false, unpricedTwo.get('success'), 'a legacy file with two unpriceable products is refused');
        System.assert(String.valueOf(unpricedTwo.get('errorMessage')).contains('GONE-1, GONE-2 have no active'), 'each product is named once: ' + unpricedTwo.get('errorMessage'));
        System.assert(String.valueOf(unpricedTwo.get('errorMessage')).contains('Remove their rows'), 'several read in the plural: ' + unpricedTwo.get('errorMessage'));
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
        inp.groupRenamesJson = JSON.serialize(new Map<String, String>{ String.valueOf(grp.Id) => 'Renamed' });
        inp.csvImportLineItemsJson = '[' + portableRow('NOPE', 'OneTime', null, null, '1') + ']';
        Test.startTest();
        Integer dmlBefore = Limits.getDmlStatements();
        List<RLM_SetUpQuoteInvocable.Output> out = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        Integer dmlAfter = Limits.getDmlStatements();
        Test.stopTest();
        System.assertEquals(false, out[0].success, 'unresolved rows fail the run');
        System.assert(out[0].errorMessage.contains('No active product matches'), out[0].errorMessage);
        // The refusal comes before the rename runs: a rename (or a savepoint and rollback) would count as DML.
        System.assertEquals(dmlBefore, dmlAfter, 'the refusal happens before any group edit writes');
        System.assertEquals('Keep me', [SELECT Name FROM QuoteLineGroup WHERE Id = :grp.Id].Name, 'the group keeps its name');
    }

    @IsTest
    static void testExecute_ExpandedCsvNamingGroupsOnEmptyHierarchyRollsBackGroupEdits() {
        insertPortableProduct('PORT-7');
        Quote q = insertTestQuote('Group Quote');
        QuoteLineGroup grp = new QuoteLineGroup(Name = 'Keep me', QuoteId = q.Id, SortOrder = 1);
        insert grp;
        RLM_SetUpQuoteInvocable.Input inp = makeModifyInput(q.Id, '{"parents":[]}');
        inp.groupRenamesJson = JSON.serialize(new Map<String, String>{ String.valueOf(grp.Id) => 'Renamed' });
        inp.csvImportLineItemsJson = '[' + JSON.serialize(new Map<String, Object>{
            'portableVersion' => 2, 'path' => '0', 'productIdentifier' => 'PORT-7', 'sellingModelType' => 'OneTime', 'quantity' => '1'
        }) + ']';
        Test.startTest();
        List<RLM_SetUpQuoteInvocable.Output> out = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        Test.stopTest();
        System.assertEquals(false, out[0].success, 'the run is refused');
        System.assert(out[0].errorMessage.contains('name groups'), out[0].errorMessage);
        System.assertEquals('Keep me', [SELECT Name FROM QuoteLineGroup WHERE Id = :grp.Id].Name, 'the rollback restored the name');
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
        QuoteLineGroup toRename = new QuoteLineGroup(Name = 'Old name', QuoteId = q.Id, SortOrder = 2);
        insert new List<QuoteLineGroup>{ keep, toRename };
        RLM_SetUpQuoteInvocable.Input inp = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0","children":[]}]}');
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
        System.assertEquals('Old name', [SELECT Name FROM QuoteLineGroup WHERE Id = :toRename.Id].Name, 'the rename was rolled back');
        System.assertEquals(2, [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :q.Id], 'no new subgroup was kept');
    }

    @IsTest
    static void testExecute_FailureAfterGroupEditsRollsThemBack() {
        insertPortableProduct('PORT-9');
        Quote q = insertTestQuote('Later Failure Quote');
        QuoteLineGroup alpha = new QuoteLineGroup(Name = 'Alpha', QuoteId = q.Id, SortOrder = 1);
        QuoteLineGroup beta = new QuoteLineGroup(Name = 'Beta', QuoteId = q.Id, SortOrder = 2);
        insert new List<QuoteLineGroup>{ alpha, beta };
        // Renaming Beta to alpha leaves two groups whose paths match, which the merge refuses after the edits ran.
        RLM_SetUpQuoteInvocable.Input inp = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0","children":[]}]}');
        inp.groupRenamesJson = JSON.serialize(new Map<String, String>{ String.valueOf(beta.Id) => 'alpha' });
        inp.csvImportLineItemsJson = '[' + groupedRow('0', 'PORT-9') + ']';
        Test.startTest();
        List<RLM_SetUpQuoteInvocable.Output> out = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        Test.stopTest();
        System.assertEquals(false, out[0].success, 'duplicate group paths fail the run');
        System.assert(out[0].errorMessage.contains('duplicate group paths'), out[0].errorMessage);
        System.assertEquals('Beta', [SELECT Name FROM QuoteLineGroup WHERE Id = :beta.Id].Name, 'the rename was rolled back');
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

    /** The exact create-shell input the wizard sends for a Favorite or a Product Set. */
    private static String wizardShellInput(String recipe, String name) {
        return JSON.serialize(new Map<String, Object>{
            'isCreate' => true,
            'quoteId' => null,
            'newQuoteName' => name,
            'largeDeal' => false,
            'hierarchyJson' => '{"parents":[]}',
            'productCountsJson' => '{}',
            'ungroupedProductCount' => 0,
            'productSetMode' => 'QUANTUMBIT',
            'favoriteDeveloperName' => recipe,
            'transactionType' => 'RLM_SUQ_SkipPriceAndTax',
            'quoteAccountId' => null,
            'csvImportLineItemsJson' => null
        });
    }

    @IsTest
    static void testWizardShellForFavoriteAndProductSet_IsNotRefused() {
        Pricebook2 book = new Pricebook2(Name = 'Shell book', IsActive = true);
        insert book;
        RLM_FavoriteService.recipeOverrides.put('Shell_Favorite', favoriteRecipe(book.Id, UserInfo.getDefaultCurrency()));
        RLM_FavoriteService.Recipe setRecipe = favoriteRecipe(book.Id, UserInfo.getDefaultCurrency());
        setRecipe.productSetCode = 'SHELL_SET_CODE';
        setRecipe.singleProducts[0].productCode = 'SHELL-MEMBER';
        setRecipe.singleProducts[0].sequence = 1;
        setRecipe.singleProducts[0].quantity = RLM_PSTCreatePayloadAndRun.ONE_TIME_LINE_QUANTITY;
        RLM_FavoriteService.recipeOverrides.put('Shell_Set', setRecipe);
        for (String recipe : new List<String>{ 'Shell_Favorite', 'Shell_Set' }) {
            // The real entry point the wizard calls, with the input it sends. The platform's
            // sales transaction service may refuse in a test; the Favorite refusal must not.
            Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(
                RLM_SetUpQuoteInvocable.runSetUpQuoteFromLWC(wizardShellInput(recipe, 'Shell ' + recipe)));
            String msg = out.get('errorMessage') == null ? '' : String.valueOf(out.get('errorMessage'));
            System.assert(!msg.contains('Favorite applies only to an expanded CSV import'), recipe + ': ' + msg);
        }
    }

    @IsTest
    static void testFavoriteShellWithCountsOrAssignments_IsRefused() {
        Pricebook2 book = new Pricebook2(Name = 'Shell refusal book', IsActive = true);
        insert book;
        RLM_FavoriteService.recipeOverrides.put('Shell_Favorite', favoriteRecipe(book.Id, UserInfo.getDefaultCurrency()));
        Integer quotesBefore = [SELECT COUNT() FROM Quote];
        Map<String, String> extras = new Map<String, String>{
            'productCountsJson' => '{"0":3}',
            'repeatBuyAssignmentsJson' => '[{"path":"0","productIdentifier":"NO-SUCH-CODE"}]'
        };
        for (String field : extras.keySet()) {
            Map<String, Object> input = (Map<String, Object>) JSON.deserializeUntyped(wizardShellInput('Shell_Favorite', 'Shell ' + field));
            input.put(field, extras.get(field));
            Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(
                RLM_SetUpQuoteInvocable.runSetUpQuoteFromLWC(JSON.serialize(input)));
            System.assertEquals(false, out.get('success'), field + ': refused');
            System.assert(String.valueOf(out.get('errorMessage')).endsWith(RLM_SetUpQuoteInvocable.FAVORITE_SHELL_INPUT_MESSAGE), field + ': ' + out.get('errorMessage'));
        }
        System.assertEquals(quotesBefore, [SELECT COUNT() FROM Quote], 'no quote is created');
        // The empty forms the wizard sends are not caller input.
        System.assertEquals(false, RLM_SetUpQuoteInvocable.isRealEdit(null), 'no value');
        System.assertEquals(false, RLM_SetUpQuoteInvocable.isRealEdit(' [ ] '), 'empty list');
        System.assertEquals(false, RLM_SetUpQuoteInvocable.isRealEdit('{ }'), 'empty map');
        System.assertEquals(true, RLM_SetUpQuoteInvocable.isRealEdit('[{"path":"0"}]'), 'a list with an item');
        System.assertEquals(true, RLM_SetUpQuoteInvocable.isRealEdit('{"0":3}'), 'a map with a count');
    }

    @IsTest
    static void testWizardShellHeaderTakesTheRecipesPriceBookAndCurrency() {
        Pricebook2 book = new Pricebook2(Name = 'Shell header book', IsActive = true);
        insert book;
        String code = otherCurrency();
        RLM_FavoriteService.recipeOverrides.put('Shell_Favorite', favoriteRecipe(book.Id, code));
        RLM_FavoriteService.Recipe setRecipe = favoriteRecipe(book.Id, code);
        setRecipe.productSetCode = 'SHELL_SET_CODE';
        setRecipe.singleProducts[0].productCode = 'SHELL-MEMBER';
        setRecipe.singleProducts[0].sequence = 1;
        setRecipe.singleProducts[0].quantity = RLM_PSTCreatePayloadAndRun.ONE_TIME_LINE_QUANTITY;
        RLM_FavoriteService.recipeOverrides.put('Shell_Set', setRecipe);
        for (String recipe : new List<String>{ 'Shell_Favorite', 'Shell_Set' }) {
            RLM_SetUpQuoteInvocable.Input in0 = (RLM_SetUpQuoteInvocable.Input) JSON.deserialize(
                wizardShellInput(recipe, 'Shell ' + recipe), RLM_SetUpQuoteInvocable.Input.class);
            Map<String, Object> header = RLM_SetUpQuoteInvocable.createQuoteHeaderFields(in0);
            System.assertEquals(book.Id, (Id) header.get('Pricebook2Id'), recipe + ': the shell takes the recipe price book');
            if (UserInfo.isMultiCurrencyOrganization()) {
                System.assertEquals(code, header.get('CurrencyIsoCode'), recipe + ': the shell takes the recipe currency');
            }
        }
        // No recipe: the standard price book, as before.
        RLM_SetUpQuoteInvocable.Input plain = (RLM_SetUpQuoteInvocable.Input) JSON.deserialize(
            wizardShellInput(null, 'Plain shell'), RLM_SetUpQuoteInvocable.Input.class);
        System.assertEquals(Test.getStandardPricebookId(), (Id) RLM_SetUpQuoteInvocable.createQuoteHeaderFields(plain).get('Pricebook2Id'), 'no recipe, standard price book');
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
        // without any DML at all: a savepoint or its rollback would each count.
        RLM_SetUpQuoteInvocable.Input renames = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0","children":[]}]}');
        renames.groupRenamesJson = JSON.serialize(new Map<String, String>{ String.valueOf(foreign.Id) => 'Hijacked' });
        renames.csvImportLineItemsJson = csv;
        RLM_SetUpQuoteInvocable.Input counts = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0","children":[]}]}');
        counts.existingGroupCountsJson = JSON.serialize(new Map<String, Integer>{ String.valueOf(alpha.Id) => 1 });
        counts.csvImportLineItemsJson = csv;
        for (RLM_SetUpQuoteInvocable.Input inp : new List<RLM_SetUpQuoteInvocable.Input>{ renames, counts }) {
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
            System.assert(message != null && message.contains('Row is not in the expanded format (portableVersion 2 or 3) (first at row'), rows + ': ' + message);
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
    static void testTermEndDateIso_NoUsableTermRunsOneYear() {
        String oneYear = isoDay(Date.today().addYears(1).addDays(-1));
        System.assertEquals(oneYear, RLM_SetUpQuoteInvocable.termEndDateIso(null, null), 'no term');
        System.assertEquals(oneYear, RLM_SetUpQuoteInvocable.termEndDateIso(6, null), 'no unit');
        System.assertEquals(oneYear, RLM_SetUpQuoteInvocable.termEndDateIso(0, 'Months'), 'zero term');
        System.assertEquals(oneYear, RLM_SetUpQuoteInvocable.termEndDateIso(6, 'Fortnights'), 'unknown unit');
    }

    @IsTest
    static void testTermEndDate_PinnedDates() {
        System.assertEquals(Date.newInstance(2027, 2, 27), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2027, 1, 31), 1, 'Months'), 'a month from 31 January ends the day before the clamped 28 February');
        System.assertEquals(Date.newInstance(2028, 2, 28), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2028, 1, 31), 1, 'Months'), 'in a leap year the clamped anniversary is 29 February');
        System.assertEquals(Date.newInstance(2027, 2, 27), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2027, 1, 28), 1, 'Months'), 'a month from 28 January');
        System.assertEquals(Date.newInstance(2027, 4, 29), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2027, 3, 31), 1, 'Months'), 'a month from 31 March');
        System.assertEquals(Date.newInstance(2029, 2, 27), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2028, 2, 29), 1, 'Annual'), 'a year from 29 February');
        System.assertEquals(Date.newInstance(2027, 12, 27), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2026, 12, 28), 1, 'Annual'), 'one annual term');
        System.assertEquals(Date.newInstance(2027, 2, 27), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2026, 11, 30), 1, 'Quarterly'), 'a quarter from 30 November');
        System.assertEquals(Date.newInstance(2027, 6, 29), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2026, 12, 30), 1, 'Semi-Annual'), 'a half year from 30 December');
        System.assertEquals(Date.newInstance(2027, 1, 30), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2027, 1, 1), 30, 'Days'), 'thirty days');
        System.assertEquals(Date.newInstance(2027, 12, 27), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2026, 12, 28), null, null), 'no usable term runs one year');
        System.assertEquals(Date.newInstance(2027, 1, 3), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2026, 12, 28), 1, 'Weekly'), 'one weekly term is seven days, as the platform gives by hand');
        System.assertEquals(Date.newInstance(2027, 1, 16), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2027, 1, 3), 2, 'Weekly'), 'two weekly terms are fourteen days');
        System.assertEquals(Date.newInstance(2027, 12, 27), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2026, 12, 28), 1, 'Fortnightly'), 'a unit with no mapping runs one year');
    }

    @IsTest
    static void testTermEndDate_AFractionalCountRunsTheFractionOfTheNextTerm() {
        Date start = Date.newInstance(2026, 12, 28);
        System.assertEquals(Date.newInstance(2028, 6, 27), RLM_SetUpQuoteInvocable.termEndDate(start, 1.5, 'Annual'), 'one and a half annual terms, as measured');
        System.assertEquals(Date.newInstance(2027, 3, 10), RLM_SetUpQuoteInvocable.termEndDate(start, 2.392857142857143, 'Months'), 'a count a month-unit export gives');
        System.assertEquals(Date.newInstance(2027, 12, 27), RLM_SetUpQuoteInvocable.termEndDate(start, 1.0, 'Annual'), 'a whole count is unchanged');
        System.assertEquals(Date.newInstance(2027, 9, 27), RLM_SetUpQuoteInvocable.termEndDate(start, 1.5, 'Semi-Annual'), 'a half year and half of the next 183 days, rounded up');
        System.assertEquals(Date.newInstance(2027, 5, 12), RLM_SetUpQuoteInvocable.termEndDate(start, 1.5, 'Quarterly'), 'one quarter and half the next');
        System.assertEquals(Date.newInstance(2027, 1, 7), RLM_SetUpQuoteInvocable.termEndDate(start, 1.5, 'Weekly'), 'seven days and half of seven, rounded up');
        System.assertEquals(Date.newInstance(2027, 1, 11), RLM_SetUpQuoteInvocable.termEndDate(start, 15, 'Days'), 'fifteen days');
        System.assertEquals(Date.newInstance(2027, 1, 12), RLM_SetUpQuoteInvocable.termEndDate(start, 0.5, 'Months'), 'half a month is half of the next 31 days, rounded');
    }

    @IsTest
    static void testTermEndDate_AFractionFromAMonthEndStartKeepsTheStartsDay() {
        // 1.5 Months from 31 January: the whole month ends at the clamped 28 February, and the next
        // month runs to 31 March (31 days, not 28), so half of it is 16 days and the line ends 15 March.
        Date start = Date.newInstance(2027, 1, 31);
        Assert.areEqual(Date.newInstance(2027, 3, 15), RLM_SetUpQuoteInvocable.termEndDate(start, 1.5, 'Months'), '1.5 Months from a month end');
        // The same in a leap year: 29 February, then 31 March, so half is again 16 days.
        Assert.areEqual(Date.newInstance(2028, 3, 15), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2028, 1, 31), 1.5, 'Months'), '1.5 Months from 31 January 2028');
        // 3.25 Annual from 29 February 2028: three years end at the clamped 28 February 2031, and the
        // next year runs to 29 February 2032 (366 days), so a quarter of it is 92 days.
        Assert.areEqual(Date.newInstance(2031, 5, 30), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2028, 2, 29), 3.25, 'Annual'), '3.25 Annual from a leap day');
    }

    @IsTest
    static void testPricingTermCountIssue_NamesWhyACountCannotBeUsed() {
        Map<String, Object> blank = new Map<String, Object>{ 'productIdentifier' => 'X' };
        System.assertEquals(null, RLM_SetUpQuoteInvocable.pricingTermCountIssue(blank, 'OneTime', null), 'no count is always fine');
        System.assertEquals(null, RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => '' }, 'Evergreen', null), 'a blank cell');
        System.assertEquals(null, RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => '1.5' }, 'TermDefined', 'Annual'), 'a usable count');
        System.assertEquals(null, RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => '2.392857142857143' }, 'TermDefined', 'Months'), 'a stored count');
        for (String bad : new List<String>{ 'abc', '0', '-1', '-0.5' }) {
            System.assertEquals(
                'Pricing term count must be a number greater than zero',
                RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => bad }, 'TermDefined', 'Annual'),
                bad
            );
        }
        Map<String, Object> count = new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => '2' };
        System.assertEquals('A pricing term count needs portableVersion 3', RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 2, 'pricingTermCount' => '2' }, 'TermDefined', 'Annual'), 'a version 2 row has no length');
        System.assertEquals(null, RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => '2' }, 'TermDefined', 'annual'), 'a unit in any case');
        System.assertEquals(null, RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => '3.0', 'pricingTermCount' => '2' }, 'TermDefined', 'SEMI-ANNUAL'), 'a version written 3.0');
        System.assertEquals('A pricing term count applies only to a term-defined row', RLM_SetUpQuoteInvocable.pricingTermCountIssue(count, 'OneTime', null), 'one-time');
        System.assertEquals('A pricing term count applies only to a term-defined row', RLM_SetUpQuoteInvocable.pricingTermCountIssue(count, 'Evergreen', 'Months'), 'evergreen');
        System.assertEquals('A pricing term count needs a pricing term unit that sets an end date', RLM_SetUpQuoteInvocable.pricingTermCountIssue(count, 'TermDefined', null), 'no unit');
        System.assertEquals('A pricing term count needs a pricing term unit that sets an end date', RLM_SetUpQuoteInvocable.pricingTermCountIssue(count, 'TermDefined', 'Fortnights'), 'unknown unit');
        System.assertEquals('A pricing term count needs a pricing term unit that sets an end date', RLM_SetUpQuoteInvocable.pricingTermCountIssue(count, 'TermDefined', 'Days'), 'a unit no line is dated with');
        System.assertEquals(
            'Pricing term count is too long to place an end date',
            RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => '2000' }, 'TermDefined', 'Annual'),
            'ends after the last day a date holds'
        );
        System.assertEquals(
            'Pricing term count is too long to place an end date',
            RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => '10001' }, 'TermDefined', 'Weekly'),
            'above the ceiling'
        );
        System.assertEquals(
            'Pricing term count is shorter than one day',
            RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => '0.01' }, 'TermDefined', 'Weekly'),
            'rounds to no days'
        );
    }

    @IsTest
    static void testCreateWithCsvPlan_ACountTooShortRefusesBeforeTheQuoteExists() {
        insertPortableProduct('PLAN-1');
        // Two rows that differ only in their count: the check reads each, so the short one is refused.
        Map<String, Object> usable = new Map<String, Object>{
            'portableVersion' => 3, 'path' => '0', 'productIdentifier' => 'PLAN-1', 'sellingModelType' => 'TermDefined',
            'pricingTerm' => '1', 'pricingTermUnit' => 'Weekly', 'quantity' => '1', 'pricingTermCount' => '2'
        };
        Map<String, Object> tooShort = usable.clone();
        tooShort.put('pricingTermCount', '0.0001');
        RLM_SetUpQuoteInvocable.Input in0 = makeCreateInput('Plan Count Shell', '{"parents":[]}');
        in0.planCsvImportLineItemsJson = JSON.serialize(new List<Object>{ usable, tooShort });
        Integer quotesBefore = countQuotes();
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(false, o.success, 'the short count is refused');
        System.assert(o.errorMessage.contains('shorter than one day'), o.errorMessage);
        System.assertEquals(quotesBefore, countQuotes(), 'no quote was created');
    }

    @IsTest
    static void testPricingTermCount_TheDigitsOfAFractionDecideTheEndDay() {
        Date start = Date.newInstance(2026, 12, 28);
        Map<String, Object> nearHalf = new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => '1.4999999999999999' };
        // 0.4999999999999999 of seven days is 3.4999999999999993: three days, not four.
        System.assertEquals(Date.newInstance(2027, 1, 6), RLM_SetUpQuoteInvocable.termEndDate(start, RLM_SetUpQuoteInvocable.lineTermCount(nearHalf), 'Weekly'), 'the digits decide the day');
        System.assertEquals(Date.newInstance(2027, 1, 7), RLM_SetUpQuoteInvocable.termEndDate(start, 1.5, 'Weekly'), 'while 1.5 is a day later');
        System.assertEquals(
            'Pricing term count is too long to place an end date',
            RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => '10000.0000000000001' }, 'TermDefined', 'Weekly'),
            'a count over the ceiling by a fraction'
        );
        for (String notDecimal : new List<String>{ '0x10', '0b11', '0o10' }) {
            System.assertEquals(
                'Pricing term count must be a number greater than zero',
                RLM_SetUpQuoteInvocable.pricingTermCountIssue(new Map<String, Object>{ 'portableVersion' => 3, 'pricingTermCount' => notDecimal }, 'TermDefined', 'Weekly'),
                notDecimal
            );
        }
    }

    @IsTest
    static void testTermEndDate_FractionalCountsFallOnTheseDates() {
        // Worked by hand, not by the formula the code uses.
        System.assertEquals(Date.newInstance(2028, 6, 27), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2026, 12, 28), 1.5, 'Annual'), '1.5 annual terms');
        System.assertEquals(Date.newInstance(2027, 3, 15), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2027, 1, 31), 1.5, 'Months'), '1.5 months from a month end');
        System.assertEquals(Date.newInstance(2031, 5, 30), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2028, 2, 29), 3.25, 'Annual'), '3.25 annual terms from a leap day');
        System.assertEquals(Date.newInstance(2027, 1, 7), RLM_SetUpQuoteInvocable.termEndDate(Date.newInstance(2026, 12, 28), 1.5, 'Weekly'), '1.5 weeks');
    }

    @IsTest
    static void testLineTermCount_AnUnversionedRowKeepsTheEarlierWholeTermOrOneYear() {
        Date start = Date.newInstance(2026, 12, 28);
        Map<String, Object> fractional = new Map<String, Object>{ 'productIdentifier' => 'A', 'pricingTerm' => 0.01, 'pricingTermUnit' => 'Weekly' };
        System.assertEquals(null, RLM_SetUpQuoteInvocable.lineTermCount(fractional), 'a fractional term on an unversioned row is not a length');
        System.assertEquals(Date.newInstance(2027, 12, 27), RLM_SetUpQuoteInvocable.termEndDate(start, RLM_SetUpQuoteInvocable.lineTermCount(fractional), 'Weekly'), 'it runs one year, as before');
        Map<String, Object> whole = new Map<String, Object>{ 'productIdentifier' => 'A', 'pricingTerm' => 2, 'pricingTermUnit' => 'Weekly' };
        System.assertEquals(2, RLM_SetUpQuoteInvocable.lineTermCount(whole), 'a whole term is kept');
        Map<String, Object> v2 = new Map<String, Object>{ 'portableVersion' => 2, 'pricingTerm' => '3', 'pricingTermUnit' => 'Annual' };
        System.assertEquals(3, RLM_SetUpQuoteInvocable.lineTermCount(v2), 'a version 2 row keeps its term');
    }

    @IsTest
    static void testStrictFile_ACountIsRefusedByNameAndABlankOneIsNot() {
        Product2 prod = new Product2(Name = 'Count fixture', ProductCode = 'COUNT-1', IsActive = true);
        insert prod;
        String oneTime = JSON.serialize(new Map<String, Object>{
            'portableVersion' => 3, 'productIdentifier' => 'COUNT-1', 'sellingModelType' => 'OneTime',
            'quantity' => '1', 'pricingTermCount' => '2'
        });
        String message = resolveError('[' + oneTime + ']');
        System.assert(message != null && message.contains('A pricing term count applies only to a term-defined row'), 'refused by name: ' + message);
        String zero = JSON.serialize(new Map<String, Object>{
            'portableVersion' => 3, 'productIdentifier' => 'COUNT-1', 'sellingModelType' => 'TermDefined',
            'pricingTerm' => '1', 'pricingTermUnit' => 'Annual', 'quantity' => '1', 'pricingTermCount' => '0'
        });
        message = resolveError('[' + zero + ']');
        System.assert(message != null && message.contains('Pricing term count must be a number greater than zero'), 'zero: ' + message);
        String blankCount = JSON.serialize(new Map<String, Object>{
            'portableVersion' => 3, 'productIdentifier' => 'COUNT-1', 'sellingModelType' => 'OneTime',
            'quantity' => '1', 'pricingTermCount' => ''
        });
        message = resolveError('[' + blankCount + ']');
        System.assert(message == null || !message.toLowerCase().contains('pricing term count'), 'a blank count is not a count issue: ' + message);
    }

    @IsTest
    static void testImportedTermLinesSpanTheirRowsOwnTerm() {
        Product2 prod = new Product2(Name = 'Term fixture', ProductCode = 'TERM-1', IsActive = true);
        insert prod;
        ProductSellingModel annual = new ProductSellingModel(Name = 'Term fixture annual', SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Annual', Status = 'Active');
        ProductSellingModel sixMonths = new ProductSellingModel(Name = 'Term fixture six months', SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Semi-Annual', Status = 'Active');
        ProductSellingModel weekly = new ProductSellingModel(Name = 'Term fixture weekly', SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Weekly', Status = 'Active');
        insert new List<ProductSellingModel>{ annual, sixMonths, weekly };
        List<ProductSellingModelOption> options = new List<ProductSellingModelOption>();
        List<PricebookEntry> entries = new List<PricebookEntry>();
        for (ProductSellingModel model : new List<ProductSellingModel>{ annual, sixMonths, weekly }) {
            options.add(new ProductSellingModelOption(Product2Id = prod.Id, ProductSellingModelId = model.Id, IsDefault = options.isEmpty()));
            entries.add(new PricebookEntry(Pricebook2Id = Test.getStandardPricebookId(), Product2Id = prod.Id, ProductSellingModelId = model.Id, UnitPrice = 100, IsActive = true));
        }
        insert options;
        insert entries;
        String rows = '[' + portableRow('TERM-1', 'TermDefined', '1', 'Annual', '1') + ',' + portableRow('TERM-1', 'TermDefined', '1', 'Semi-Annual', '1') + ',' + portableRow('TERM-1', 'TermDefined', '1', 'Weekly', '1') + ']';
        RLM_SetUpQuoteInvocable.CsvImportResolution res = RLM_SetUpQuoteInvocable.resolveCsvImportRows(rows, Test.getStandardPricebookId(), null);
        List<RevSalesTrxn.RecordWithReferenceRequest> graph = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        System.assertEquals(3, RLM_SetUpQuoteInvocable.addLineItemsFromCsvImport(res, new Map<String, String>(), graph, new List<Integer>{ 0 }, '@{refHeader.id}'), 'three lines');
        Date today = Date.today();
        System.assertEquals(isoDay(today), (String) graph[0].record.fieldValues.get('StartDate'), 'the annual line starts today');
        System.assertEquals(isoDay(today.addMonths(12).addDays(-1)), (String) graph[0].record.fieldValues.get('EndDate'), 'the annual line ends the day before its anniversary');
        System.assertEquals(isoDay(today), (String) graph[1].record.fieldValues.get('StartDate'), 'the six-month line starts today');
        System.assertEquals(isoDay(today.addMonths(6).addDays(-1)), (String) graph[1].record.fieldValues.get('EndDate'), 'the six-month line ends after six months, not twelve');
        System.assertEquals(isoDay(today.addDays(7 - 1)), (String) graph[2].record.fieldValues.get('EndDate'), 'a weekly line ends after seven days');
        System.assertEquals('Weekly', (String) graph[2].record.fieldValues.get('BillingFrequency'), 'a weekly line bills weekly');
        System.assertEquals(1, graph[2].record.fieldValues.get('SubscriptionTerm'), 'the term count is the one the end date used');
        System.assertEquals(1, graph[0].record.fieldValues.get('SubscriptionTerm'), 'the annual line carries its own count');
    }

    private static String lengthRow(String code, String unit, String count, Integer version) {
        return JSON.serialize(new Map<String, Object>{
            'portableVersion' => version, 'productIdentifier' => code, 'sellingModelType' => 'TermDefined',
            'pricingTerm' => '1', 'pricingTermUnit' => unit, 'quantity' => '1', 'pricingTermCount' => count
        });
    }

    @IsTest
    static void testImportedTermLinesSpanTheCountTheRowGives() {
        Product2 prod = new Product2(Name = 'Length fixture', ProductCode = 'LEN-1', IsActive = true);
        insert prod;
        ProductSellingModel annual = new ProductSellingModel(Name = 'Length fixture annual', SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Annual', Status = 'Active');
        insert annual;
        insert new ProductSellingModelOption(Product2Id = prod.Id, ProductSellingModelId = annual.Id, IsDefault = true);
        insert new PricebookEntry(Pricebook2Id = Test.getStandardPricebookId(), Product2Id = prod.Id, ProductSellingModelId = annual.Id, UnitPrice = 100, IsActive = true);
        String rows = '[' + lengthRow('LEN-1', 'Annual', '3', 3) + ',' + lengthRow('LEN-1', 'Annual', '1.5', 3) + ',' + lengthRow('LEN-1', 'annual', '2', 3) + ']';
        RLM_SetUpQuoteInvocable.CsvImportResolution res = RLM_SetUpQuoteInvocable.resolveCsvImportRows(rows, Test.getStandardPricebookId(), null);
        List<RevSalesTrxn.RecordWithReferenceRequest> graph = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        System.assertEquals(3, RLM_SetUpQuoteInvocable.addLineItemsFromCsvImport(res, new Map<String, String>(), graph, new List<Integer>{ 0 }, '@{refHeader.id}'), 'three lines');
        Date today = Date.today();
        System.assertEquals(isoDay(today.addMonths(36).addDays(-1)), (String) graph[0].record.fieldValues.get('EndDate'), 'three annual terms');
        System.assertEquals(3, graph[0].record.fieldValues.get('SubscriptionTerm'), 'a whole count is the term count');
        Date oneYear = today.addMonths(12);
        Integer halfNextYear = (Decimal.valueOf(oneYear.daysBetween(today.addMonths(24))) / 2).setScale(0, RoundingMode.HALF_UP).intValue();
        System.assertEquals(isoDay(oneYear.addDays(halfNextYear).addDays(-1)), (String) graph[1].record.fieldValues.get('EndDate'), 'one and a half annual terms: a year, then half of the next year in days');
        System.assertEquals(false, graph[1].record.fieldValues.containsKey('SubscriptionTerm'), 'a fractional count sets no term count');
        System.assertEquals(isoDay(today.addMonths(24).addDays(-1)), (String) graph[2].record.fieldValues.get('EndDate'), 'a unit written in lower case');
        // The same count on a version 2 row is refused by name, before any line is built.
        String refused = resolveError('[' + lengthRow('LEN-1', 'Annual', '3', 2) + ']');
        System.assert(refused != null && refused.contains('A pricing term count needs portableVersion 3'), 'version 2: ' + refused);
    }

    @IsTest
    static void testWeeklyEntryOnAPathWithNoRowTerm_RunsOneYearLikeMonthly() {
        Product2 prod = new Product2(Name = 'Unit fixture', ProductCode = 'UNIT-1', IsActive = true);
        insert prod;
        ProductSellingModel weekly = new ProductSellingModel(Name = 'Unit fixture weekly', SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Weekly', Status = 'Active');
        ProductSellingModel monthly = new ProductSellingModel(Name = 'Unit fixture monthly', SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Months', Status = 'Active');
        insert new List<ProductSellingModel>{ weekly, monthly };
        List<ProductSellingModelOption> options = new List<ProductSellingModelOption>();
        List<PricebookEntry> entries = new List<PricebookEntry>();
        for (ProductSellingModel model : new List<ProductSellingModel>{ weekly, monthly }) {
            options.add(new ProductSellingModelOption(Product2Id = prod.Id, ProductSellingModelId = model.Id, IsDefault = options.isEmpty()));
            entries.add(new PricebookEntry(Pricebook2Id = Test.getStandardPricebookId(), Product2Id = prod.Id, ProductSellingModelId = model.Id, UnitPrice = 10, IsActive = true));
        }
        insert options;
        insert entries;
        Map<String, Object> byUnit = new Map<String, Object>();
        for (PricebookEntry pbe : [SELECT Id, Product2Id, UnitPrice, ProductSellingModel.SellingModelType, ProductSellingModel.PricingTermUnit FROM PricebookEntry WHERE Product2Id = :prod.Id]) {
            byUnit.put(String.valueOf(pbe.ProductSellingModel.PricingTermUnit), RLM_SetUpQuoteInvocable.buildQuoteLineItemFields(pbe, '@{refHeader.id}', null));
        }
        // Counts, Product Set, tree and earlier-layout paths carry no row term: every unit runs one year.
        for (String unit : new List<String>{ 'Weekly', 'Months' }) {
            Map<String, Object> f = (Map<String, Object>) byUnit.get(unit);
            System.assertEquals(isoDay(Date.today().addMonths(12).addDays(-1)), (String) f.get('EndDate'), unit + ': the one-year span');
            System.assertEquals(false, f.containsKey('SubscriptionTerm'), unit + ': no term count without a row term');
        }
        System.assertEquals('Weekly', (String) ((Map<String, Object>) byUnit.get('Weekly')).get('BillingFrequency'), 'a weekly entry bills weekly');
        System.assertEquals('Monthly', (String) ((Map<String, Object>) byUnit.get('Months')).get('BillingFrequency'), 'a monthly entry bills monthly');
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

    // -------------------------------------------------------------------------
    // Demo-catalog fixtures and wizard paths (tree, flat, hierarchy, group edits, repeat buy)
    // -------------------------------------------------------------------------

    // A selling model type and term can exist once, so reuse a match before inserting one.
    // Do not mix these helpers with insertPortableProduct in one test method.
    private static ProductSellingModel demoModel(String type, Integer term, String unit) {
        for (ProductSellingModel m : [SELECT Id, PricingTerm, PricingTermUnit FROM ProductSellingModel WHERE SellingModelType = :type]) {
            String mUnit = m.PricingTermUnit == null ? null : String.valueOf(m.PricingTermUnit);
            if (m.PricingTerm == term && mUnit == unit) {
                return m;
            }
        }
        ProductSellingModel created = new ProductSellingModel(
            Name = 'Demo ' + type, SellingModelType = type, PricingTerm = term, PricingTermUnit = unit, Status = 'Active'
        );
        insert created;
        return created;
    }

    private static PricebookEntry insertDemoEntry(String code, ProductSellingModel model) {
        Product2 prod = new Product2(Name = 'Demo ' + code, ProductCode = code, IsActive = true);
        insert prod;
        insert new ProductSellingModelOption(Product2Id = prod.Id, ProductSellingModelId = model.Id, IsDefault = true);
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(), Product2Id = prod.Id,
            ProductSellingModelId = model.Id, UnitPrice = 10, IsActive = true
        );
        insert pbe;
        return pbe;
    }

    /** Every code the QuantumBit product set resolves, each with an active standard-pricebook entry. */
    private static Map<String, PricebookEntry> insertDemoCatalog() {
        ProductSellingModel oneTime = demoModel('OneTime', null, null);
        ProductSellingModel evergreen = demoModel('Evergreen', 1, 'Months');
        ProductSellingModel termed = demoModel('TermDefined', 1, 'Annual');
        Map<String, PricebookEntry> out = new Map<String, PricebookEntry>();
        for (String code : RLM_SetUpQuoteProductSets.identifiersForResolution('QUANTUMBIT')) {
            ProductSellingModel model = oneTime;
            if (code == RLM_DemoProductCodes.EVERGREEN_PRODUCT_IDENTIFIER) {
                model = evergreen;
            } else if (code == RLM_DemoProductCodes.TERMED_PRODUCT_IDENTIFIER) {
                model = termed;
            }
            out.put(code, insertDemoEntry(code, model));
        }
        return out;
    }

    private static QuoteLineGroup insertGroup(Id quoteId, String name, Id parentId, Integer sortOrder) {
        QuoteLineGroup g = new QuoteLineGroup(Name = name, QuoteId = quoteId, SortOrder = sortOrder);
        if (parentId != null) {
            g.ParentQuoteLineGroupId = parentId;
        }
        insert g;
        return g;
    }

    private static QuoteLineItem insertLine(Id quoteId, Id groupId, PricebookEntry pbe, Decimal qty) {
        QuoteLineItem li = new QuoteLineItem(
            QuoteId = quoteId, QuoteLineGroupId = groupId, Product2Id = pbe.Product2Id,
            PricebookEntryId = pbe.Id, Quantity = qty, UnitPrice = pbe.UnitPrice
        );
        insert li;
        return li;
    }

    private static RLM_SetUpQuoteInvocable.Output runOne(RLM_SetUpQuoteInvocable.Input inp) {
        List<RLM_SetUpQuoteInvocable.Output> outs = RLM_SetUpQuoteInvocable.execute(new List<RLM_SetUpQuoteInvocable.Input>{ inp });
        System.assertEquals(1, outs.size(), 'one output per call');
        return outs[0];
    }

    /** What the wizard must answer whether or not the transaction API accepts the graph in a test. */
    private static void assertOutcomeContract(RLM_SetUpQuoteInvocable.Output o, String label) {
        System.assertNotEquals(null, o.success, label + ': the outcome is decided');
        if (o.success) {
            System.assertEquals(null, o.errorMessage, label + ': a success carries no error');
            System.assertNotEquals(null, o.quoteId, label + ': a success names the quote');
        } else {
            System.assert(o.errorMessage != null && o.errorMessage.startsWith('Quote creation failed: '),
                label + ': a failure is reported as a creation failure, got ' + o.errorMessage);
            System.assertEquals(null, o.quoteId, label + ': a failure names no quote');
        }
    }

    private static void assertRefusal(RLM_SetUpQuoteInvocable.Output o, String detail, String label) {
        System.assertEquals(false, o.success, label);
        System.assertEquals('Quote creation failed: ' + detail, o.errorMessage, label);
        System.assertEquals(null, o.quoteId, label);
    }

    private static Integer countQuotes() {
        return [SELECT COUNT() FROM Quote];
    }

    // ---- tree input (runTree) ----

    @IsTest
    static void testTreeInput_RefusesBlankNameOnCreateAndMissingQuoteOnModify() {
        RLM_SetUpQuoteInvocable.Input create = new RLM_SetUpQuoteInvocable.Input();
        create.isCreate = true;
        create.newQuoteName = '   ';
        create.parentGroupNames = new List<String>{ 'North' };
        assertRefusal(runOne(create), 'New quote name required when creating.', 'create without a name');

        RLM_SetUpQuoteInvocable.Input modify = new RLM_SetUpQuoteInvocable.Input();
        modify.isCreate = false;
        modify.parentGroupNames = new List<String>{ 'North' };
        assertRefusal(runOne(modify), 'Quote Id required when modifying.', 'modify without a quote');
        System.assertEquals(0, countQuotes(), 'a refusal writes nothing');
    }

    @IsTest
    static void testTreeInput_WithoutDemoCatalogRefusesBeforeAnyWrite() {
        Quote q = insertTestQuote('Tree No Catalog');
        Integer quotesBefore = countQuotes();

        RLM_SetUpQuoteInvocable.Input create = new RLM_SetUpQuoteInvocable.Input();
        create.isCreate = true;
        create.newQuoteName = 'Tree Without Catalog';
        create.parentGroupNames = new List<String>{ 'North', ' ', 'South' };
        create.subgroupNamesPerParent = new List<String>{ 'East, ,West', '' };
        create.productCountsPerParent = new List<String>{ '2,1,x', '3' };
        assertRefusal(runOne(create), 'No valid price book entries found.', 'create tree');

        RLM_SetUpQuoteInvocable.Input modify = new RLM_SetUpQuoteInvocable.Input();
        modify.isCreate = false;
        modify.quoteId = q.Id;
        modify.largeDeal = true;
        modify.parentGroupNames = new List<String>{ 'North' };
        modify.productCountsPerParent = new List<String>{ '1' };
        assertRefusal(runOne(modify), 'No valid price book entries found.', 'modify tree');

        System.assertEquals(quotesBefore, countQuotes(), 'no quote was created');
        System.assertEquals(0, [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :q.Id], 'no group was added to the existing quote');
    }

    @IsTest
    static void testTreeInput_WithDemoCatalogEndsInTheCreationContract() {
        insertDemoCatalog();
        RLM_SetUpQuoteInvocable.Input create = new RLM_SetUpQuoteInvocable.Input();
        create.isCreate = true;
        create.newQuoteName = 'Tree With Catalog';
        create.parentGroupNames = new List<String>{ 'North', 'South' };
        create.subgroupNamesPerParent = new List<String>{ 'East, West' };
        create.productCountsPerParent = new List<String>{ '1,2,1', '3' };
        RLM_SetUpQuoteInvocable.Output o = runOne(create);
        assertOutcomeContract(o, 'tree create');
        if (o.success) {
            System.assertEquals(1, [SELECT COUNT() FROM Quote WHERE Id = :o.quoteId AND Name = 'Tree With Catalog'], 'the quote carries the requested name');
        }

        Quote q = insertTestQuote('Tree Modify');
        RLM_SetUpQuoteInvocable.Input modify = new RLM_SetUpQuoteInvocable.Input();
        modify.isCreate = false;
        modify.quoteId = q.Id;
        modify.parentGroupNames = new List<String>{ 'Added' };
        modify.productCountsPerParent = new List<String>{ '2' };
        RLM_SetUpQuoteInvocable.Output m = runOne(modify);
        assertOutcomeContract(m, 'tree modify');
        if (m.success) {
            System.assertEquals(q.Id, m.quoteId, 'a modify answers with the quote it changed');
        }
    }

    // ---- flat input (run) ----

    @IsTest
    static void testFlatInput_RefusalsWithoutDemoCatalog() {
        RLM_SetUpQuoteInvocable.Input noName = new RLM_SetUpQuoteInvocable.Input();
        noName.isCreate = true;
        noName.numTopLevel = 1;
        assertRefusal(runOne(noName), 'New quote name required when creating.', 'flat create without a name');

        RLM_SetUpQuoteInvocable.Input noQuote = new RLM_SetUpQuoteInvocable.Input();
        noQuote.isCreate = false;
        noQuote.numTopLevel = 1;
        assertRefusal(runOne(noQuote), 'Quote Id required when modifying.', 'flat modify without a quote');

        RLM_SetUpQuoteInvocable.Input noGroups = new RLM_SetUpQuoteInvocable.Input();
        noGroups.isCreate = true;
        noGroups.newQuoteName = 'Flat Without Groups';
        assertRefusal(runOne(noGroups), 'Add at least one parent group or provide number of top-level groups.', 'flat create without group counts');

        RLM_SetUpQuoteInvocable.Input noCatalog = new RLM_SetUpQuoteInvocable.Input();
        noCatalog.isCreate = true;
        noCatalog.newQuoteName = 'Flat Without Catalog';
        noCatalog.numTopLevel = 2;
        noCatalog.numNestedPerTop = 1;
        noCatalog.productCountsCSV = '1,1,2,x';
        assertRefusal(runOne(noCatalog), 'No valid price book entries found.', 'flat create without the demo products');

        Quote q = insertTestQuote('Flat No Catalog');
        RLM_SetUpQuoteInvocable.Input modify = new RLM_SetUpQuoteInvocable.Input();
        modify.isCreate = false;
        modify.quoteId = q.Id;
        modify.largeDeal = true;
        modify.numTopLevel = 1;
        assertRefusal(runOne(modify), 'No valid price book entries found.', 'flat modify without the demo products');
        System.assertEquals(0, [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :q.Id], 'nothing was added to the quote');
    }

    @IsTest
    static void testFlatInput_WithDemoCatalogEndsInTheCreationContract() {
        insertDemoCatalog();
        RLM_SetUpQuoteInvocable.Input create = new RLM_SetUpQuoteInvocable.Input();
        create.isCreate = true;
        create.newQuoteName = 'Flat With Catalog';
        create.largeDeal = true;
        create.numTopLevel = 2;
        create.numNestedPerTop = 1;
        create.productCountsCSV = '1,1,1,1';
        RLM_SetUpQuoteInvocable.Output o = runOne(create);
        assertOutcomeContract(o, 'flat create');
        if (o.success) {
            System.assertEquals(1, [SELECT COUNT() FROM Quote WHERE Id = :o.quoteId AND Name = 'Flat With Catalog'], 'the quote carries the requested name');
        }

        Quote q = insertTestQuote('Flat Modify');
        RLM_SetUpQuoteInvocable.Input modify = new RLM_SetUpQuoteInvocable.Input();
        modify.isCreate = false;
        modify.quoteId = q.Id;
        modify.numTopLevel = 1;
        modify.productCountsCSV = '2';
        assertOutcomeContract(runOne(modify), 'flat modify');
    }

    // ---- hierarchy input: product counts ----

    @IsTest
    static void testHierarchyCounts_NameTheProductsMissingFromThePricebook() {
        String hierarchy = '{"parents":[{"name":"G","path":"0"}]}';
        RLM_SetUpQuoteInvocable.Input create = makeCreateInput('Counts Without Catalog', hierarchy);
        create.productCountsJson = '{"0":3}';
        RLM_SetUpQuoteInvocable.Output o = runOne(create);
        System.assertEquals(false, o.success, 'counts against products the pricebook lacks are refused');
        System.assert(o.errorMessage.startsWith('Quote creation failed: Missing active price book entries for product set QUANTUMBIT: '), o.errorMessage);
        System.assert(o.errorMessage.contains('QB-BDL-SRVC') && o.errorMessage.contains('TEST-SUB') && o.errorMessage.contains('QB-TRN-ESSNTLS'),
            'the message lists the missing codes: ' + o.errorMessage);

        RLM_SetUpQuoteInvocable.Input ungrouped = makeCreateInput('Ungrouped Without Catalog', '{"parents":[]}');
        ungrouped.ungroupedProductCount = 2;
        System.assert(runOne(ungrouped).errorMessage.contains('Missing active price book entries for product set QUANTUMBIT'),
            'an ungrouped count also needs the demo products');

        RLM_SetUpQuoteInvocable.Input sample = makeCreateInput('Sample Without Catalog', hierarchy);
        sample.productSetMode = 'SAMPLE';
        sample.productCountsJson = '{"0":1}';
        System.assert(runOne(sample).errorMessage.contains('Missing active price book entries for product set SAMPLE'),
            'sample mode names its own product set');
        System.assertEquals(0, countQuotes(), 'no quote was created by any refusal');
    }

    @IsTest
    static void testHierarchyCounts_RefuseMalformedJson() {
        RLM_SetUpQuoteInvocable.Input in0 = makeCreateInput('Bad Counts', '{"parents":[{"name":"G"}]}');
        in0.productCountsJson = 'not json';
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(false, o.success, 'unreadable counts are refused');
        System.assert(o.errorMessage.startsWith('Quote creation failed: Invalid product counts JSON:'), o.errorMessage);
    }

    @IsTest
    static void testHierarchyCounts_IgnoreUnreadableValuesAndStillShapeTheTree() {
        insertDemoCatalog();
        RLM_SetUpQuoteInvocable.Input in0 = makeCreateInput('Unreadable Counts',
            '{"parents":[{"name":"A","path":"0","children":[{"name":"B","path":"0-0","children":[{"name":"C"}]},{"name":" "}]},{"name":"D"}]}');
        in0.productCountsJson = '{"0":"x","1":null}';
        assertOutcomeContract(runOne(in0), 'no readable count builds the groups alone');

        RLM_SetUpQuoteInvocable.Input counted = makeCreateInput('Counted Tree',
            '{"parents":[{"name":"A","path":"0","children":[{"name":"B","path":"0-0","children":[{"name":"C"}]},{"name":" "}]},{"name":"D"}]}');
        counted.productCountsJson = '{"0":2,"0-0":1,"1":2.9}';
        counted.ungroupedProductCount = 1;
        assertOutcomeContract(runOne(counted), 'counted tree with an ungrouped line');

        RLM_SetUpQuoteInvocable.Input bigCount = makeCreateInput('Bulk Tree', '{"parents":[{"name":"Big","path":"0"}]}');
        bigCount.productCountsJson = '{"0":60}';
        assertOutcomeContract(runOne(bigCount), 'a count past the bulk threshold');
    }

    // ---- existing group counts ----

    @IsTest
    static void testExistingGroupCounts_AppendsDemoLinesInRotationOrder() {
        Map<String, PricebookEntry> catalog = insertDemoCatalog();
        Quote q = insertTestQuote('Append Counts');
        QuoteLineGroup g1 = insertGroup(q.Id, 'Alpha', null, 1);
        QuoteLineGroup g2 = insertGroup(q.Id, 'Beta', null, 2);
        Quote other = insertTestQuote('Other Quote');
        QuoteLineGroup foreign = insertGroup(other.Id, 'Foreign', null, 1);

        RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput(q.Id, '{"parents":[]}');
        in0.existingGroupCountsJson = JSON.serialize(new Map<String, Object>{
            String.valueOf(g1.Id) => 11, String.valueOf(g2.Id) => 0, String.valueOf(foreign.Id) => 5, 'not-an-id' => 2
        });
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(true, o.success, 'adding to existing groups needs no transaction call: ' + o.errorMessage);
        System.assertEquals(q.Id, o.quoteId, 'the modified quote is returned');

        List<QuoteLineItem> lines = [
            SELECT Product2.ProductCode, QuoteLineGroupId, BillingFrequency, StartDate, EndDate, PeriodBoundary
            FROM QuoteLineItem WHERE QuoteId = :q.Id
        ];
        System.assertEquals(11, lines.size(), 'eleven lines were added to the first group');
        List<String> rotation = RLM_DemoProductCodes.orderedDemoProductIdentifiers();
        Map<String, Integer> perCode = new Map<String, Integer>();
        for (QuoteLineItem li : lines) {
            System.assertEquals(g1.Id, li.QuoteLineGroupId, 'every line sits in the counted group');
            perCode.put(li.Product2.ProductCode, (perCode.containsKey(li.Product2.ProductCode) ? perCode.get(li.Product2.ProductCode) : 0) + 1);
            if (li.Product2.ProductCode == RLM_DemoProductCodes.EVERGREEN_PRODUCT_IDENTIFIER) {
                System.assertEquals('Monthly', li.BillingFrequency, 'the evergreen line bills monthly');
                System.assertEquals(Date.today(), li.StartDate, 'the evergreen line starts today');
                System.assertEquals('Anniversary', String.valueOf(li.PeriodBoundary), 'the evergreen line uses an anniversary boundary');
                System.assertEquals(null, li.EndDate, 'an evergreen line has no end');
            }
            if (li.Product2.ProductCode == RLM_DemoProductCodes.TERMED_PRODUCT_IDENTIFIER) {
                System.assertEquals('Annual', li.BillingFrequency, 'the term line bills annually');
                System.assertEquals(Date.today(), li.StartDate, 'the term line starts today');
                System.assertEquals(Date.today().addYears(1), li.EndDate, 'the term line ends after its one-year term');
            }
        }
        System.assertEquals(rotation.size(), perCode.size(), 'every rotation product is used');
        for (Integer i = 0; i < rotation.size(); i++) {
            Integer expected = 11 / rotation.size() + (i < Math.mod(11, rotation.size()) ? 1 : 0);
            System.assertEquals(expected, perCode.get(rotation[i]), 'the rotation wraps after the last product: ' + JSON.serialize(perCode));
        }
        System.assertEquals(0, [SELECT COUNT() FROM QuoteLineItem WHERE QuoteLineGroupId = :g2.Id], 'a zero count adds nothing');
        System.assertEquals(0, [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :other.Id], 'a group of another quote is left alone');
        System.assertEquals(catalog.size(), rotation.size() + 1, 'the fixture holds the rotation plus the bulk bundle');
    }

    @IsTest
    static void testExistingGroupCounts_WithoutDemoCatalogAddsNothing() {
        Quote q = insertTestQuote('Append No Catalog');
        QuoteLineGroup g = insertGroup(q.Id, 'Alpha', null, 1);
        RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput(q.Id, '{"parents":[]}');
        in0.existingGroupCountsJson = '{"' + g.Id + '":4}';
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(true, o.success, 'nothing to add is not an error: ' + o.errorMessage);
        System.assertEquals(0, [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :q.Id], 'no demo product, no line');
    }

    @IsTest
    static void testExistingGroupCounts_SampleModeRefusalsAndFiltering() {
        Quote q = insertTestQuote('Sample Counts');
        QuoteLineGroup g = insertGroup(q.Id, 'Alpha', null, 1);
        Quote other = insertTestQuote('Sample Other');
        QuoteLineGroup foreign = insertGroup(other.Id, 'Foreign', null, 1);

        RLM_SetUpQuoteInvocable.Input bad = makeModifyInput(q.Id, '{"parents":[]}');
        bad.productSetMode = 'SAMPLE';
        bad.existingGroupCountsJson = '{oops';
        RLM_SetUpQuoteInvocable.Output badOut = runOne(bad);
        System.assertEquals(false, badOut.success, 'unreadable counts are refused');
        System.assert(badOut.errorMessage.startsWith('Quote creation failed: Invalid existing group counts JSON:'), badOut.errorMessage);

        RLM_SetUpQuoteInvocable.Input nul = makeModifyInput(q.Id, '{"parents":[]}');
        nul.productSetMode = 'SAMPLE';
        nul.existingGroupCountsJson = 'null';
        RLM_SetUpQuoteInvocable.Output nulOut = runOne(nul);
        System.assertEquals(false, nulOut.success, 'a null payload is refused');
        System.assert(nulOut.errorMessage.contains('was null'), nulOut.errorMessage);

        RLM_SetUpQuoteInvocable.Input filtered = makeModifyInput(q.Id, '{"parents":[]}');
        filtered.productSetMode = 'SAMPLE';
        filtered.existingGroupCountsJson = '{"' + foreign.Id + '":3,"not-an-id":2,"' + g.Id + '":0}';
        RLM_SetUpQuoteInvocable.Output filteredOut = runOne(filtered);
        System.assertEquals(true, filteredOut.success, 'counts for other quotes and zero counts leave nothing to add: ' + filteredOut.errorMessage);
        System.assertEquals(q.Id, filteredOut.quoteId, 'the quote is returned');

        RLM_SetUpQuoteInvocable.Input own = makeModifyInput(q.Id, '{"parents":[]}');
        own.productSetMode = 'SAMPLE';
        own.existingGroupCountsJson = '{"' + g.Id + '":2}';
        RLM_SetUpQuoteInvocable.Output ownOut = runOne(own);
        System.assertEquals(false, ownOut.success, 'sample products missing from the pricebook are refused');
        System.assert(ownOut.errorMessage.contains('Missing active price book entries for product set SAMPLE'), ownOut.errorMessage);
    }

    // ---- group edits on a modify ----

    @IsTest
    static void testGroupEdits_NewSubgroupsNestAndNumberAfterExistingChildren() {
        Quote q = insertTestQuote('Subgroup Edits');
        QuoteLineGroup parent = insertGroup(q.Id, 'Parent', null, 1);
        insertGroup(q.Id, 'Existing Child', parent.Id, 5);
        Quote other = insertTestQuote('Subgroup Foreign');
        QuoteLineGroup foreign = insertGroup(other.Id, 'Foreign', null, 1);

        RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput(q.Id, '{"parents":[]}');
        in0.newSubgroupsJson = JSON.serialize(new List<Object>{
            new Map<String, Object>{ 'tempId' => 't-deep', 'name' => 'Deep', 'parentGroupId' => 't-fresh' },
            new Map<String, Object>{ 'tempId' => 't-fresh', 'name' => ' Fresh ', 'parentGroupId' => String.valueOf(parent.Id) },
            new Map<String, Object>{ 'tempId' => 't-sib', 'name' => 'Sibling', 'parentGroupId' => String.valueOf(parent.Id) },
            new Map<String, Object>{ 'name' => 'Lost', 'parentGroupId' => 'nope' },
            new Map<String, Object>{ 'name' => 'Stranger', 'parentGroupId' => String.valueOf(foreign.Id) },
            new Map<String, Object>{ 'name' => ' ', 'parentGroupId' => String.valueOf(parent.Id) }
        });
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(true, o.success, 'group edits alone need no transaction call: ' + o.errorMessage);

        Map<String, QuoteLineGroup> byName = new Map<String, QuoteLineGroup>();
        for (QuoteLineGroup g : [SELECT Id, Name, ParentQuoteLineGroupId, SortOrder FROM QuoteLineGroup WHERE QuoteId = :q.Id]) {
            byName.put(g.Name, g);
        }
        System.assertEquals(5, byName.size(), 'parent, existing child, and the three creatable subgroups: ' + byName.keySet());
        System.assertEquals(parent.Id, byName.get('Fresh').ParentQuoteLineGroupId, 'the name is trimmed and nested under the parent');
        System.assertEquals(6, Integer.valueOf(String.valueOf(byName.get('Fresh').SortOrder)), 'numbered after the existing child');
        System.assertEquals(7, Integer.valueOf(String.valueOf(byName.get('Sibling').SortOrder)), 'the next sibling follows');
        System.assertEquals(byName.get('Fresh').Id, byName.get('Deep').ParentQuoteLineGroupId, 'a subgroup of a new subgroup nests under it');
        System.assertEquals(1, Integer.valueOf(String.valueOf(byName.get('Deep').SortOrder)), 'the first child of a new group starts at one');
        System.assert(!byName.containsKey('Lost') && !byName.containsKey('Stranger'), 'unresolvable parents are skipped');
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :other.Id], 'the other quote is untouched');
    }

    @IsTest
    static void testGroupEdits_RenamesTrimAndSkipWhatIsNotAGroupOfTheQuote() {
        Quote q = insertTestQuote('Rename Edits');
        QuoteLineGroup a = insertGroup(q.Id, 'Alpha', null, 1);
        QuoteLineGroup b = insertGroup(q.Id, 'Beta', null, 2);
        Quote other = insertTestQuote('Rename Foreign');
        QuoteLineGroup foreign = insertGroup(other.Id, 'Foreign', null, 1);

        RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput(q.Id, '{"parents":[]}');
        in0.groupRenamesJson = JSON.serialize(new Map<String, Object>{
            String.valueOf(a.Id) => '  Renamed  ', String.valueOf(b.Id) => '   ',
            String.valueOf(foreign.Id) => 'Hijacked', 'not-an-id' => 'Nope'
        });
        System.assertEquals(true, runOne(in0).success, 'renames alone need no transaction call');
        System.assertEquals('Renamed', [SELECT Name FROM QuoteLineGroup WHERE Id = :a.Id].Name, 'the new name is trimmed');
        System.assertEquals('Beta', [SELECT Name FROM QuoteLineGroup WHERE Id = :b.Id].Name, 'a blank name keeps the old one');
        System.assertEquals('Foreign', [SELECT Name FROM QuoteLineGroup WHERE Id = :foreign.Id].Name, 'another quote\'s group is not renamed');
    }

    @IsTest
    static void testGroupEdits_DeleteGroupsWithTheirDescendantsAndLines() {
        Map<String, PricebookEntry> catalog = insertDemoCatalog();
        Quote q = insertTestQuote('Delete Edits');
        QuoteLineGroup parent = insertGroup(q.Id, 'Doomed', null, 1);
        QuoteLineGroup child = insertGroup(q.Id, 'Doomed Child', parent.Id, 1);
        QuoteLineGroup keeper = insertGroup(q.Id, 'Keeper', null, 2);
        insertLine(q.Id, parent.Id, catalog.get('QB-SRV-IMP'), 1);
        insertLine(q.Id, child.Id, catalog.get('QB-SRV-IMP'), 2);
        insertLine(q.Id, keeper.Id, catalog.get('QB-SRV-IMP'), 3);
        Quote other = insertTestQuote('Delete Foreign');
        QuoteLineGroup foreign = insertGroup(other.Id, 'Foreign', null, 1);

        RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput(q.Id, '{"parents":[]}');
        in0.groupsToDeleteJson = JSON.serialize(new List<Object>{ String.valueOf(parent.Id), null, 'not-an-id', String.valueOf(foreign.Id) });
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(true, o.success, 'deleting groups alone needs no transaction call: ' + o.errorMessage);
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :q.Id], 'only the keeper remains');
        System.assertEquals(keeper.Id, [SELECT Id FROM QuoteLineGroup WHERE QuoteId = :q.Id].Id, 'the untouched group is the one left');
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :q.Id], 'the lines of deleted groups go with them');
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineGroup WHERE Id = :foreign.Id], 'a group of another quote is not deleted');

        RLM_SetUpQuoteInvocable.Input malformed = makeModifyInput(q.Id, '{"parents":[]}');
        malformed.groupsToDeleteJson = 'not json';
        System.assertEquals(true, runOne(malformed).success, 'an unreadable delete list is ignored');
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :q.Id], 'and deletes nothing');
    }

    // ---- CSV on a modify / create ----

    @IsTest
    static void testCsvImport_EmptyHierarchyModifyRefusals() {
        Quote q = insertTestQuote('Csv Refusals');
        String csv = '[{"productIdentifier":"NO-SUCH-PRODUCT","quantity":"1"}]';

        RLM_SetUpQuoteInvocable.Input noQuote = makeModifyInput(null, '{"parents":[]}');
        noQuote.csvImportLineItemsJson = csv;
        assertRefusal(runOne(noQuote), 'Quote Id required when modifying.', 'csv modify without a quote');

        RLM_SetUpQuoteInvocable.Input unknown = makeModifyInput(q.Id, '{"parents":[]}');
        unknown.csvImportLineItemsJson = csv;
        RLM_SetUpQuoteInvocable.Output o = runOne(unknown);
        System.assertEquals(false, o.success, 'a file naming a product with no price book entry is refused');
        System.assert(o.errorMessage.contains('NO-SUCH-PRODUCT') && o.errorMessage.contains('no active product or price book entry'), o.errorMessage);
        System.assertEquals(0, [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :q.Id], 'no line was written');
    }

    @IsTest
    static void testCsvImport_MergesIntoExistingAndNewGroupsOrFailsCleanly() {
        insertDemoCatalog();
        Quote q = insertTestQuote('Csv Merge');
        QuoteLineGroup alpha = insertGroup(q.Id, 'Alpha', null, 1);
        insertGroup(q.Id, 'Child', alpha.Id, 1);
        Integer groupsBefore = [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :q.Id];

        List<Object> rows = new List<Object>();
        for (String path : new List<String>{ '0', '0-0', '0-1-0', '1', '2', '9' }) {
            rows.add(new Map<String, Object>{ 'path' => path, 'productIdentifier' => 'QB-SRV-IMP', 'quantity' => '2' });
        }
        RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput(q.Id,
            '{"parents":[{"name":"alpha ","path":"0","children":[{"name":"Child","path":"0-0"},{"name":"Brand New","path":"0-1","children":[{"name":"Deep","path":"0-1-0"}]}]},{"name":"Top New","path":"1"},{"name":" ","path":"2"}]}');
        in0.csvImportLineItemsJson = JSON.serialize(rows);
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        if (o.success) {
            System.assertEquals(q.Id, o.quoteId, 'a modify answers with its quote');
        } else {
            System.assert(o.errorMessage.startsWith('Quote creation failed: '), o.errorMessage);
            System.assertEquals(groupsBefore, [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :q.Id], 'a failed merge leaves the groups as they were');
            System.assertEquals(0, [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :q.Id], 'and writes no line');
        }
    }

    @IsTest
    static void testCsvImport_CreateWithResolvedAndUnresolvedRows() {
        insertDemoCatalog();
        RLM_SetUpQuoteInvocable.Input resolved = makeCreateInput('Csv Create', '{"parents":[{"name":"G","path":"0"}]}');
        resolved.csvImportLineItemsJson = '[{"path":"0","productIdentifier":"QB-SRV-IMP","quantity":"3"}]';
        assertOutcomeContract(runOne(resolved), 'create with a resolvable file');

        RLM_SetUpQuoteInvocable.Input none = makeCreateInput('Csv Create Unresolved', '{"parents":[{"name":"G","path":"0"}]}');
        none.csvImportLineItemsJson = '[{"path":"0","productIdentifier":"NO-SUCH-PRODUCT","quantity":"3"}]';
        Integer quotesBefore = countQuotes();
        RLM_SetUpQuoteInvocable.Output o = runOne(none);
        System.assertEquals(false, o.success, 'a file naming an unpriceable product is refused');
        System.assert(o.errorMessage.contains('NO-SUCH-PRODUCT'), o.errorMessage);
        System.assertEquals(quotesBefore, countQuotes(), 'no quote was created');
    }

    // ---- repeat buy ----

    @IsTest
    static void testRepeatBuyAssignments_AreSkippedOrAppliedWithoutBreakingTheOutcome() {
        insertDemoCatalog();
        Quote q = insertTestQuote('Repeat Buy Assign');
        QuoteLineGroup alpha = insertGroup(q.Id, 'Alpha', null, 1);
        RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0"},{"name":"Beta","path":"1"}]}');
        in0.repeatBuyAssignmentsJson = JSON.serialize(new List<Object>{
            new Map<String, Object>{ 'removed' => true, 'productIdentifier' => 'QB-SRV-IMP', 'targetPath' => '0', 'quantity' => 1 },
            new Map<String, Object>{ 'productIdentifier' => ' ', 'targetPath' => '0', 'quantity' => 1 },
            new Map<String, Object>{ 'productIdentifier' => 'QB-SRV-IMP', 'targetPath' => ' ', 'quantity' => 1 },
            new Map<String, Object>{ 'productIdentifier' => 'QB-SRV-IMP', 'sourcePath' => '0', 'quantity' => 'many' },
            new Map<String, Object>{ 'productIdentifier' => 'QB-SRV-IMP', 'targetPath' => '0', 'quantity' => -2 },
            new Map<String, Object>{ 'productIdentifier' => 'QB-SRV-IMP, extra', 'targetPath' => '0', 'quantity' => 2 },
            new Map<String, Object>{ 'productIdentifier' => 'TEST-SUB', 'sourcePath' => '1', 'targetPath' => '0', 'quantity' => 1, 'duplicateToTarget' => true },
            new Map<String, Object>{ 'productIdentifier' => 'TEST-SUB', 'targetPath' => '9', 'quantity' => 1 }
        });
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        if (o.success) {
            System.assertEquals(q.Id, o.quoteId, 'a modify answers with its quote');
        } else {
            System.assert(o.errorMessage.startsWith('Quote creation failed: '), o.errorMessage);
            System.assertEquals(1, [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :q.Id AND Id = :alpha.Id], 'the existing group is intact');
        }
    }

    @IsTest
    static void testRepeatBuyAssignments_AProductWithNoEntryRefusesTheRunBeforeAnyEdit() {
        insertDemoCatalog();
        Quote q = insertTestQuote('Repeat Buy Unpriced');
        QuoteLineGroup alpha = insertGroup(q.Id, 'Alpha', null, 1);
        RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput(q.Id, '{"parents":[{"name":"Alpha","path":"0"}]}');
        in0.repeatBuyAssignmentsJson = JSON.serialize(new List<Object>{
            new Map<String, Object>{ 'productIdentifier' => 'QB-SRV-IMP', 'targetPath' => '0', 'quantity' => 1 },
            new Map<String, Object>{ 'productIdentifier' => 'NO-SUCH-PRODUCT', 'targetPath' => '0', 'quantity' => 1 },
            new Map<String, Object>{ 'removed' => true, 'productIdentifier' => 'ALSO-GONE', 'targetPath' => '0', 'quantity' => 1 }
        });
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(false, o.success, 'a line that cannot be priced refuses the run');
        System.assert(o.errorMessage.contains('NO-SUCH-PRODUCT') && o.errorMessage.contains('Remove that line from Assign and repeat'), o.errorMessage);
        System.assert(!o.errorMessage.contains('nothing was saved'), 'the call cannot promise that of a run split in two: ' + o.errorMessage);
        System.assert(!o.errorMessage.contains('ALSO-GONE'), 'a line the user removed is not named: ' + o.errorMessage);
        System.assertEquals(0, [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :q.Id], 'no line is added');
    }

    @IsTest
    static void testIdentifiersWithoutEntry_OrdersAndDeduplicatesAndNamesWithCount() {
        insertPortableProduct('HAS-1');
        List<String> missing = RLM_SetUpQuoteInvocable.identifiersWithoutEntry(
            new List<String>{ 'B-GONE', ' ', 'HAS-1', 'HAS-1, extra', 'A-GONE', 'B-GONE ', null }, Test.getStandardPricebookId());
        System.assertEquals(new List<String>{ 'B-GONE', 'A-GONE' }, missing, 'first-seen order, once each, blanks and priced names left out');
        List<String> many = new List<String>{ 'a', 'b', 'c', 'd', 'e', 'f', 'g' };
        System.assertEquals('a, b, c, d, e and 2 more', RLM_SetUpQuoteInvocable.namesWithCount(many), 'the first five and a count');
        System.assertEquals('a, b', RLM_SetUpQuoteInvocable.namesWithCount(new List<String>{ 'a', 'b' }), 'a short list is named in full');
    }

    @IsTest
    static void testGetRepeatBuyLines_FlagsALineWhoseProductHasNoEntry() {
        Map<String, PricebookEntry> catalog = insertDemoCatalog();
        Quote q = insertTestQuote('Repeat Unpriced Source');
        insertLine(q.Id, null, catalog.get('QB-SRV-IMP'), 1);
        insertLine(q.Id, null, catalog.get('QB-SRV-ISE'), 1);
        Product2 retired = new Product2(Id = catalog.get('QB-SRV-ISE').Product2Id);
        List<PricebookEntry> entries = [SELECT Id FROM PricebookEntry WHERE Product2Id = :retired.Id AND Pricebook2Id = :Test.getStandardPricebookId()];
        for (PricebookEntry pbe : entries) pbe.IsActive = false;
        update entries;
        List<Object> payload = (List<Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.getRepeatBuyLines(JSON.serialize(new List<Object>{ String.valueOf(q.Id) })));
        Map<String, Boolean> pricedByCode = new Map<String, Boolean>();
        for (Object l : (List<Object>) ((Map<String, Object>) payload[0]).get('lines')) {
            Map<String, Object> line = (Map<String, Object>) l;
            pricedByCode.put((String) line.get('productCode'), (Boolean) line.get('canBePriced'));
        }
        System.assertEquals(true, pricedByCode.get('QB-SRV-IMP'), 'a product with an active entry can be priced');
        System.assertEquals(false, pricedByCode.get('QB-SRV-ISE'), 'a product with no active entry cannot');
    }

    @IsTest
    static void testExecute_DeletingGroupsWhileARunIsActiveIsRefusedAndDeletesNothing() {
        Quote q = insertTestQuote('Delete During Run');
        QuoteLineGroup grp = insertGroup(q.Id, 'Keep me', null, 1);
        insert as system new RLM_Setup_Quote_Run__c(
            RLM_Quote_Id__c = String.valueOf(q.Id), RLM_Mode__c = 'CSV', RLM_Status__c = RLM_SetUpQuoteRunStore.WAITING,
            RLM_Current_Batch__c = 1, RLM_Started_At__c = System.now()
        );
        RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput(q.Id, '{"parents":[]}');
        in0.groupsToDeleteJson = JSON.serialize(new List<Id>{ grp.Id });
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(false, o.success, 'a delete under an active run is refused');
        System.assert(o.errorMessage.contains(RLM_SetUpQuoteRunStore.ACTIVE_RUN_MESSAGE), o.errorMessage);
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineGroup WHERE Id = :grp.Id], 'the group is still there');
    }

    // ---- a removal runs on its own ----

    @IsTest
    static void testGroupRemoval_WithOtherWorkIsRefusedBeforeAnyWrite() {
        Map<String, PricebookEntry> catalog = insertDemoCatalog();
        Quote q = insertTestQuote('Removal Alone');
        QuoteLineGroup doomed = insertGroup(q.Id, 'Doomed', null, 1);
        QuoteLineGroup stays = insertGroup(q.Id, 'Stays', null, 2);
        insertLine(q.Id, doomed.Id, catalog.get('QB-SRV-IMP'), 1);
        String row = '[{"path":"0","productIdentifier":"QB-SRV-IMP","quantity":1}]';

        List<RLM_SetUpQuoteInvocable.Input> combined = new List<RLM_SetUpQuoteInvocable.Input>();
        RLM_SetUpQuoteInvocable.Input withCsv = makeModifyInput(q.Id, '{"parents":[]}');
        withCsv.csvImportLineItemsJson = row;
        combined.add(withCsv);
        RLM_SetUpQuoteInvocable.Input withRename = makeModifyInput(q.Id, '{"parents":[]}');
        withRename.groupRenamesJson = JSON.serialize(new Map<String, String>{ String.valueOf(stays.Id) => 'Renamed' });
        combined.add(withRename);
        RLM_SetUpQuoteInvocable.Input withSubgroup = makeModifyInput(q.Id, '{"parents":[]}');
        withSubgroup.newSubgroupsJson = JSON.serialize(new List<Object>{
            new Map<String, Object>{ 'tempId' => 'tmp-1', 'name' => 'Brand new', 'parentGroupId' => String.valueOf(stays.Id) }
        });
        combined.add(withSubgroup);
        RLM_SetUpQuoteInvocable.Input withNewGroup = makeModifyInput(q.Id, '{"parents":[{"name":"New","path":"0","children":[]}]}');
        combined.add(withNewGroup);
        RLM_SetUpQuoteInvocable.Input withRepeatBuy = makeModifyInput(q.Id, '{"parents":[]}');
        withRepeatBuy.repeatBuyAssignmentsJson = JSON.serialize(new List<Object>{
            new Map<String, Object>{ 'productIdentifier' => 'QB-SRV-IMP', 'targetPath' => '0', 'quantity' => 1 }
        });
        combined.add(withRepeatBuy);
        RLM_SetUpQuoteInvocable.Input withPlan = makeModifyInput(q.Id, '{"parents":[]}');
        withPlan.planCsvImportLineItemsJson = row;
        combined.add(withPlan);
        RLM_SetUpQuoteInvocable.Input withRepeatBuyPlan = makeModifyInput(q.Id, '{"parents":[]}');
        withRepeatBuyPlan.planRepeatBuyAssignmentsJson = withRepeatBuy.repeatBuyAssignmentsJson;
        combined.add(withRepeatBuyPlan);
        RLM_SetUpQuoteInvocable.Input withFavorite = makeModifyInput(q.Id, '{"parents":[]}');
        withFavorite.favoriteDeveloperName = 'Any_Favorite';
        combined.add(withFavorite);
        RLM_SetUpQuoteInvocable.Input withGroupCounts = makeModifyInput(q.Id, '{"parents":[]}');
        withGroupCounts.existingGroupCountsJson = JSON.serialize(new Map<String, Object>{ String.valueOf(stays.Id) => 2 });
        combined.add(withGroupCounts);
        RLM_SetUpQuoteInvocable.Input withProductCounts = makeModifyInput(q.Id, '{"parents":[]}');
        withProductCounts.productCountsJson = '{"QB-SRV-IMP":1}';
        combined.add(withProductCounts);
        RLM_SetUpQuoteInvocable.Input withUngrouped = makeModifyInput(q.Id, '{"parents":[]}');
        withUngrouped.ungroupedProductCount = 1;
        combined.add(withUngrouped);
        RLM_SetUpQuoteInvocable.Input withParentNames = makeModifyInput(q.Id, '{"parents":[]}');
        withParentNames.parentGroupNames = new List<String>{ 'New' };
        combined.add(withParentNames);

        for (RLM_SetUpQuoteInvocable.Input inp : combined) {
            inp.groupsToDeleteJson = JSON.serialize(new List<Id>{ doomed.Id });
            Integer dmlBefore = Limits.getDmlStatements();
            RLM_SetUpQuoteInvocable.Output o = runOne(inp);
            System.assertEquals(false, o.success, 'a removal with other work is refused');
            System.assert(o.errorMessage.contains(RLM_SetUpQuoteInvocable.REMOVAL_RUNS_ALONE_MESSAGE), o.errorMessage);
            System.assertEquals(dmlBefore, Limits.getDmlStatements(), 'the refusal comes before any write');
        }
        System.assertEquals(2, [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :q.Id], 'no group is removed or added');
        System.assertEquals('Stays', [SELECT Name FROM QuoteLineGroup WHERE Id = :stays.Id].Name, 'no group is renamed');
        System.assertEquals(1, [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :q.Id], 'the removed group\'s line is still there and none is added');

        RLM_SetUpQuoteInvocable.Input alone = makeModifyInput(q.Id, '{"parents":[]}');
        alone.groupsToDeleteJson = JSON.serialize(new List<Id>{ doomed.Id });
        alone.groupRenamesJson = '{}';
        alone.largeDeal = true;
        RLM_SetUpQuoteInvocable.Output aloneOut = runOne(alone);
        System.assertEquals(true, aloneOut.success, 'a removal on its own goes ahead: ' + aloneOut.errorMessage);
        System.assertEquals(0, [SELECT COUNT() FROM QuoteLineGroup WHERE Id = :doomed.Id], 'the group is removed');
        System.assertEquals(0, [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :q.Id], 'with its line');
        System.assertEquals(false, [SELECT IsLargeDeal FROM Quote WHERE Id = :q.Id].IsLargeDeal,
            'a removal writes nothing else, not even the Large Deal mark');
    }

    @IsTest
    static void testCreateWithRepeatBuyPlan_AnUnpriceableLineRefusesBeforeTheQuoteExists() {
        insertDemoCatalog();
        RLM_SetUpQuoteInvocable.Input in0 = makeCreateInput('Plan Shell', '{"parents":[]}');
        in0.planRepeatBuyAssignmentsJson = JSON.serialize(new List<Object>{
            new Map<String, Object>{ 'productIdentifier' => 'NO-SUCH-PRODUCT', 'targetPath' => '0', 'quantity' => 1 }
        });
        Integer quotesBefore = countQuotes();
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(false, o.success, 'the line is refused');
        System.assert(o.errorMessage.contains('NO-SUCH-PRODUCT'), o.errorMessage);
        System.assertEquals(quotesBefore, countQuotes(), 'no quote was created');
    }

    @IsTest
    static void testCreateWithCsvPlan_AFileRowWithNoProductRefusesBeforeTheQuoteExists() {
        insertPortableProduct('PLAN-4');
        RLM_SetUpQuoteInvocable.Input in0 = makeCreateInput('Plan Csv Shell', '{"parents":[]}');
        in0.planCsvImportLineItemsJson = '[' + portableRow('NO-SUCH-PRODUCT', 'OneTime', null, null, '1') + ']';
        Integer quotesBefore = countQuotes();
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(false, o.success, 'the row is refused');
        System.assert(o.errorMessage.contains('NO-SUCH-PRODUCT'), o.errorMessage);
        System.assertEquals(quotesBefore, countQuotes(), 'no quote was created');
    }

    @IsTest
    static void testValidatePortableCsvImport_RefusesWhatIsNotAListOfRows() {
        insertPortableProduct('PORT-6');
        for (String bad : new List<String>{ 'oops', '[5]', '{"a":1}', '[]', '[{"productIdentifier":"PORT-6"}, 7]', null }) {
            Map<String, Object> res = (Map<String, Object>) JSON.deserializeUntyped(
                RLM_SetUpQuoteInvocable.validatePortableCsvImport(bad, null, null, null));
            System.assertEquals(false, res.get('success'), 'refused: ' + bad);
            System.assert(String.isNotBlank(String.valueOf(res.get('errorMessage'))), 'with a message: ' + bad);
        }
    }

    @IsTest
    static void testValidatePortableCsvImport_AFileOfTheEarlierLayoutIsResolvedOnce() {
        Map<String, PricebookEntry> catalog = insertDemoCatalog();
        List<Object> rows = new List<Object>();
        List<String> codes = new List<String>(catalog.keySet());
        for (String code : codes) rows.add(new Map<String, Object>{ 'productIdentifier' => code, 'quantity' => 1 });
        List<String> distinct = new List<String>(codes);
        Id pricebookId = Test.getStandardPricebookId();

        Integer before = Limits.getQueryRows();
        RLM_ProductCatalogPbeService.resolveProductsToPBEMap(distinct, pricebookId);
        Integer oneResolution = Limits.getQueryRows() - before;

        before = Limits.getQueryRows();
        Map<String, Object> res = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(JSON.serialize(rows), null, null, null));
        Integer validation = Limits.getQueryRows() - before;
        System.assertEquals(true, res.get('success'), 'every row has an entry');
        System.assert(oneResolution >= codes.size(), 'the lookup reads rows: ' + oneResolution);
        System.assert(validation < 2 * oneResolution, 'the rows are looked up once, not twice: ' + validation + ' rows against ' + oneResolution + ' for one lookup');
    }

    @IsTest
    static void testGetRepeatBuyLines_ReturnsGroupedAndUngroupedLinesPerQuote() {
        Map<String, PricebookEntry> catalog = insertDemoCatalog();
        Quote q = insertTestQuote('Repeat Source');
        QuoteLineGroup zeta = insertGroup(q.Id, 'Zeta', null, 1);
        insertLine(q.Id, zeta.Id, catalog.get('QB-SRV-IMP'), 3);
        insertLine(q.Id, null, catalog.get('QB-SRV-ISE'), 2);
        Quote gone = insertTestQuote('Repeat Gone');
        Id goneId = gone.Id;
        delete gone;

        String linesJson = RLM_SetUpQuoteInvocable.getRepeatBuyLines(JSON.serialize(new List<Object>{ String.valueOf(q.Id), 'not-an-id', null, '', String.valueOf(goneId) }));
        List<Object> payload = (List<Object>) JSON.deserializeUntyped(linesJson);
        System.assertEquals(1, payload.size(), 'malformed, blank and deleted quotes are skipped');
        Map<String, Object> entry = (Map<String, Object>) payload[0];
        System.assertEquals(String.valueOf(q.Id), (String) entry.get('quoteId'), 'the quote is named');
        System.assertEquals('Draft', (String) entry.get('status'), 'the status is carried');
        System.assert(((String) entry.get('quoteLabel')).startsWith('Repeat Source ('), 'the label is name and number');
        Map<String, Integer> qtyByGroup = new Map<String, Integer>();
        for (Object l : (List<Object>) entry.get('lines')) {
            Map<String, Object> line = (Map<String, Object>) l;
            qtyByGroup.put((String) line.get('groupName'), ((Decimal) line.get('historicalQuantity')).intValue());
            System.assertEquals(line.get('historicalQuantity'), line.get('editableQuantity'), 'the editable quantity starts at the historical one');
        }
        System.assertEquals(new Map<String, Integer>{ 'Zeta' => 3, 'Ungrouped' => 2 }, qtyByGroup, 'grouped and ungrouped lines keep their quantities');

        System.assertEquals('[]', RLM_SetUpQuoteInvocable.getRepeatBuyLines(null), 'no selection, no lines');
        System.assertEquals('[]', RLM_SetUpQuoteInvocable.getRepeatBuyLines('["not-an-id"]'), 'only malformed ids, no lines');
    }

    @IsTest
    static void testGetRepeatBuyLines_RefusesMoreThanTheQuoteLimit() {
        List<Object> ids = new List<Object>();
        for (Integer i = 0; i <= RLM_SetUpQuoteInvocable.MAX_REPEAT_BUY_QUOTES; i++) {
            ids.add('0Q0' + String.valueOf(1000 + i).leftPad(12, '0'));
        }
        try {
            RLM_SetUpQuoteInvocable.getRepeatBuyLines(JSON.serialize(ids));
            Assert.fail('an oversized selection must be refused');
        } catch (RLM_SetUpQuoteInvocable.RLM_SetUpQuoteException e) {
            System.assertEquals('Select at most ' + RLM_SetUpQuoteInvocable.MAX_REPEAT_BUY_QUOTES + ' quotes for repeat buy.', e.getMessage(), 'the limit is named');
        }
    }

    @IsTest
    static void testGetRecentQuotesForRepeatBuy_ListsTheAccountsQuotes() {
        Quote q = insertTestQuote('Recent Source');
        Quote loaded = [SELECT AccountId, QuoteNumber FROM Quote WHERE Id = :q.Id];
        List<Map<String, String>> rows = RLM_SetUpQuoteInvocable.getRecentQuotesForRepeatBuy(loaded.AccountId);
        System.assertEquals(1, rows.size(), 'the account has one quote');
        System.assertEquals(String.valueOf(q.Id), rows[0].get('value'), 'the option value is the quote id');
        System.assertEquals('Recent Source (' + loaded.QuoteNumber + ')', rows[0].get('label'), 'the label is name and number');
        System.assertEquals('Draft', rows[0].get('status'), 'the status is carried');
        System.assertEquals(0, RLM_SetUpQuoteInvocable.getRecentQuotesForRepeatBuy(' ').size(), 'a blank account lists nothing');
    }

    // ---- LWC reads ----

    @IsTest
    static void testGetSetUpQuoteStatus_ReportsUnreadableQuotes() {
        Map<String, Object> bad = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteInvocable.getSetUpQuoteStatus('not-an-id', null));
        System.assertEquals(false, bad.get('success'), 'a malformed id is a failure, not an exception');
        System.assertNotEquals(null, bad.get('errorMessage'), 'the failure is explained');

        Quote gone = insertTestQuote('Status Gone');
        Id goneId = gone.Id;
        delete gone;
        Map<String, Object> missing = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteInvocable.getSetUpQuoteStatus(String.valueOf(goneId), null));
        System.assertEquals(false, missing.get('success'), 'a quote that cannot be read is a failure');
    }

    @IsTest
    static void testDetectQuoteProductSetMode_FollowsTheProductsOnTheQuote() {
        Quote q = insertTestQuote('Mode Quote');
        System.assertEquals('QUANTUMBIT', RLM_SetUpQuoteInvocable.detectQuoteProductSetMode(q.Id), 'an empty quote is a QuantumBit quote');
        System.assertEquals('QUANTUMBIT', RLM_SetUpQuoteInvocable.detectQuoteProductSetMode('not-an-id'), 'an unreadable id falls back to QuantumBit');

        PricebookEntry sample = insertDemoEntry('S54319-F1-A1', demoModel('OneTime', null, null));
        insertLine(q.Id, null, sample, 1);
        System.assertEquals('SAMPLE', RLM_SetUpQuoteInvocable.detectQuoteProductSetMode(q.Id), 'a quote of only sample products is a sample quote');

        PricebookEntry other = insertDemoEntry('QB-SRV-IMP', demoModel('OneTime', null, null));
        insertLine(q.Id, null, other, 1);
        System.assertEquals('QUANTUMBIT', RLM_SetUpQuoteInvocable.detectQuoteProductSetMode(q.Id), 'any other product makes it a QuantumBit quote');
    }

    @IsTest
    static void testGetQuoteHierarchy_CountsLinesAndSurvivesABadId() {
        Map<String, PricebookEntry> catalog = insertDemoCatalog();
        Quote q = insertTestQuote('Hierarchy Counts');
        QuoteLineGroup parent = insertGroup(q.Id, 'Parent', null, 1);
        QuoteLineGroup child = insertGroup(q.Id, 'Child', parent.Id, 1);
        insertLine(q.Id, child.Id, catalog.get('QB-SRV-IMP'), 1);
        insertLine(q.Id, child.Id, catalog.get('QB-SRV-ISE'), 1);

        Map<String, Object> tree = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteInvocable.getQuoteHierarchy(q.Id));
        List<Object> parents = (List<Object>) tree.get('parents');
        System.assertEquals(1, parents.size(), 'one root group');
        Map<String, Object> root = (Map<String, Object>) parents[0];
        List<Object> kids = (List<Object>) root.get('children');
        System.assertEquals(1, kids.size(), 'the child nests under the root');
        System.assertEquals(2, Integer.valueOf(String.valueOf(((Map<String, Object>) kids[0]).get('lineItemCount'))), 'the child carries its line count');
        System.assertEquals(0, Integer.valueOf(String.valueOf(tree.get('ungroupedLineItemCount'))), 'no line sits outside a group yet');

        insertLine(q.Id, null, catalog.get('QB-SRV-IMP'), 1);
        Map<String, Object> withUngrouped = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteInvocable.getQuoteHierarchy(q.Id));
        System.assertEquals(1, Integer.valueOf(String.valueOf(withUngrouped.get('ungroupedLineItemCount'))), 'a line outside any group is counted on its own');
        Map<String, Object> rootAgain = (Map<String, Object>) ((List<Object>) withUngrouped.get('parents'))[0];
        Map<String, Object> childAgain = (Map<String, Object>) ((List<Object>) rootAgain.get('children'))[0];
        System.assertEquals(2, Integer.valueOf(String.valueOf(childAgain.get('lineItemCount'))), 'the ungrouped line is not counted in a group');

        Map<String, Object> empty = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteInvocable.getQuoteHierarchy('not-an-id'));
        System.assertEquals(0, ((List<Object>) empty.get('parents')).size(), 'a malformed id gives an empty hierarchy');
    }

    // ---- pure helpers ----

    @IsTest
    static void testInputFromMap_ReadsTheTreeAndFlatFields() {
        RLM_SetUpQuoteInvocable.Input in0 = RLM_SetUpQuoteInvocable.inputFromMap(new Map<String, Object>{
            'isCreate' => true, 'newQuoteName' => 'From Map',
            'parentGroupNames' => new List<Object>{ 'A', null, 'B' },
            'subgroupNamesPerParent' => 'not a list',
            'productCountsPerParent' => new List<Object>{ '1,2' },
            'numTopLevel' => 3, 'numNestedPerTop' => 2, 'productCountsCSV' => '1,1',
            'transactionType' => 'Amend', 'skipConfiguration' => true, 'largeDeal' => true
        });
        System.assertEquals(new List<String>{ 'A', '', 'B' }, in0.parentGroupNames, 'a null name reads as blank');
        System.assertEquals(null, in0.subgroupNamesPerParent, 'a value that is not a list reads as none');
        System.assertEquals(new List<String>{ '1,2' }, in0.productCountsPerParent, 'counts are read');
        System.assertEquals(3, in0.numTopLevel, 'top-level count');
        System.assertEquals(2, in0.numNestedPerTop, 'nested count');
        System.assertEquals('1,1', in0.productCountsCSV, 'flat counts');
        System.assertEquals(true, in0.largeDeal, 'large deal');
        System.assertEquals('Amend', in0.transactionType, 'transaction type');
        System.assertEquals(true, in0.skipConfiguration, 'skip configuration');
    }

    @IsTest
    static void testCountCsvImportLinesForPreview_CountsOnlyRowsThatWouldLand() {
        insertPortableProduct('PREV-1');
        String hierarchy = '{"parents":[{"name":"A","path":"0","children":[{"name":"B"}]}]}';
        String row0 = '{"path":"0","productIdentifier":"PREV-1","quantity":"1"}';
        String rowChild = '{"path":"0-0","productIdentifier":"PREV-1, extra","quantity":"1"}';
        String rowStray = '{"path":"9","productIdentifier":"PREV-1","quantity":"1"}';
        String rowNoPath = '{"productIdentifier":"PREV-1","quantity":"1"}';
        String rowUnknown = '{"path":"0","productIdentifier":"NOPE","quantity":"1"}';
        String rowBlank = '{"path":"0","productIdentifier":" ","quantity":"1"}';
        String csv = '[' + String.join(new List<String>{ row0, rowChild, rowStray, rowNoPath, rowUnknown, rowBlank }, ',') + ']';
        System.assertEquals(3, RLM_SetUpQuoteInvocable.countCsvImportLinesForPreview(hierarchy, csv),
            'a path in the tree, a comma-suffixed code and a pathless row land; a stray path, an unknown and a blank code do not');
        System.assertEquals(4, RLM_SetUpQuoteInvocable.countCsvImportLinesForPreview('{"parents":[]}', csv),
            'with no groups every known row is imported ungrouped, whatever its path');
        System.assertEquals(0, RLM_SetUpQuoteInvocable.countCsvImportLinesForPreview(hierarchy, ' '), 'no file, no lines');
        System.assertEquals(0, RLM_SetUpQuoteInvocable.countCsvImportLinesForPreview(hierarchy, 'not json'), 'an unreadable file, no lines');
        System.assertEquals(0, RLM_SetUpQuoteInvocable.countCsvImportLinesForPreview(hierarchy, '[]'), 'an empty file, no lines');
    }

    @IsTest
    static void testCollectHierarchyPaths_ComputesPathsOfNestedChildren() {
        Set<String> paths = new Set<String>();
        RLM_SetUpQuoteInvocable.collectHierarchyPathsIntoSet(
            '{"parents":[{"name":"A","children":[{"name":"B","children":[{"name":"C"}]},{"name":"D"}]},{"name":"E","path":"7"}]}', paths);
        System.assertEquals(new Set<String>{ '0', '0-0', '0-0-0', '0-1', '7' }, paths, 'paths come from position unless a node carries its own');
        Set<String> none = new Set<String>();
        RLM_SetUpQuoteInvocable.collectHierarchyPathsIntoSet('{"other":1}', none);
        RLM_SetUpQuoteInvocable.collectHierarchyPathsIntoSet(' ', none);
        System.assertEquals(0, none.size(), 'no parents and no text add no paths');
    }

    @IsTest
    static void testSumProductCountsJsonValues_ReadsIntegersDecimalsAndStrings() {
        System.assertEquals(8, RLM_SetUpQuoteInvocable.sumProductCountsJsonValues('{"a":2,"b":2.9,"c":"4","d":null,"e":-3}'),
            'integers, truncated decimals and numeric strings add up; null and negatives do not');
    }

    @IsTest
    static void testParseCsvQuantity_FallsBackToOneForUnreadableValues() {
        System.assertEquals(1, RLM_SetUpQuoteInvocable.parseCsvQuantity('abc'), 'text reads as one');
        System.assertEquals(1, RLM_SetUpQuoteInvocable.parseCsvQuantity(' '), 'blank reads as one');
    }

    @IsTest
    static void testStrictPortableDetectionIgnoresAnUnreadableVersion() {
        System.assertEquals(false, RLM_SetUpQuoteInvocable.hasStrictPortableRows('[{"portableVersion":"abc","productIdentifier":"X"}]'),
            'a version that is not a number is not strict');
    }

    @IsTest
    static void testModifyWithAnUnreadableQuoteIdIsRefusedWhenTheCsvIsStrict() {
        RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput('not-an-id', '{"parents":[]}');
        in0.csvImportLineItemsJson = '[{"portableVersion":2,"productIdentifier":"X","sellingModelType":"OneTime","quantity":"1"}]';
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(false, o.success, 'a malformed quote id is refused');
        System.assertEquals('Quote creation failed: A valid Quote Id is required for the expanded CSV check.', o.errorMessage, 'the strict file names the missing quote');
    }

    // ---- a check approves only the product the line or row names ----

    @IsTest
    static void testRepeatBuy_ALineIsCheckedAndAddedByItsOwnProduct() {
        ProductSellingModel oneTime = demoModel('OneTime', null, null);
        PricebookEntry plusEntry = insertDemoEntry('BASE,Plus', oneTime);
        PricebookEntry baseEntry = insertDemoEntry('BASE', oneTime);
        PricebookEntry oldEntry = insertDemoEntry('CORE,Old', oneTime);
        insertDemoEntry('CORE', oneTime);
        Quote source = insertTestQuote('Repeat Own Product Source');
        insertLine(source.Id, null, plusEntry, 1);
        insertLine(source.Id, null, oldEntry, 1);
        insertLine(source.Id, null, baseEntry, 1);
        // BASE,Plus stays active with no entry; CORE,Old loses its entry and is retired.
        update new PricebookEntry(Id = plusEntry.Id, IsActive = false);
        update new PricebookEntry(Id = oldEntry.Id, IsActive = false);
        update new Product2(Id = oldEntry.Product2Id, IsActive = false);

        List<Object> payload = (List<Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.getRepeatBuyLines(JSON.serialize(new List<Object>{ String.valueOf(source.Id) })));
        Map<String, Boolean> pricedByCode = new Map<String, Boolean>();
        Map<String, Object> productIdByCode = new Map<String, Object>();
        for (Object l : (List<Object>) ((Map<String, Object>) payload[0]).get('lines')) {
            Map<String, Object> line = (Map<String, Object>) l;
            pricedByCode.put((String) line.get('productCode'), (Boolean) line.get('canBePriced'));
            productIdByCode.put((String) line.get('productCode'), line.get('productId'));
        }
        System.assertEquals(false, pricedByCode.get('BASE,Plus'), 'an active product with no entry is not priced by another product\'s code');
        System.assertEquals(false, pricedByCode.get('CORE,Old'), 'a retired product is not priced by another product\'s code');
        System.assertEquals(true, pricedByCode.get('BASE'), 'a priced product is priced');
        System.assertEquals(String.valueOf(plusEntry.Product2Id), String.valueOf(productIdByCode.get('BASE,Plus')), 'each line names its product');

        Quote target = insertTestQuote('Repeat Own Product Target');
        QuoteLineGroup alpha = insertGroup(target.Id, 'Alpha', null, 1);
        for (Map<String, Object> row : new List<Map<String, Object>>{
            new Map<String, Object>{ 'productIdentifier' => 'CORE,Old', 'productId' => String.valueOf(oldEntry.Product2Id), 'targetPath' => '0', 'quantity' => 1 },
            new Map<String, Object>{ 'productIdentifier' => 'BASE,Plus', 'targetPath' => '0', 'quantity' => 1 }
        }) {
            RLM_SetUpQuoteInvocable.Input in0 = makeModifyInput(target.Id, '{"parents":[{"name":"Alpha","path":"0"}]}');
            in0.repeatBuyAssignmentsJson = JSON.serialize(new List<Object>{ row });
            RLM_SetUpQuoteInvocable.Output o = runOne(in0);
            String identifier = (String) row.get('productIdentifier');
            System.assertEquals(false, o.success, identifier + ' is refused, not swapped for another product');
            System.assert(o.errorMessage.contains(identifier), o.errorMessage);
            System.assertEquals(0, [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :target.Id], 'and nothing is added');
        }
    }

    @IsTest
    static void testCsvOfTheEarlierLayout_ARowNamingAnUnpricedProductIsNotSwappedForItsPrefix() {
        ProductSellingModel oneTime = demoModel('OneTime', null, null);
        PricebookEntry plusEntry = insertDemoEntry('BASE,Plus', oneTime);
        insertDemoEntry('BASE', oneTime);
        update new PricebookEntry(Id = plusEntry.Id, IsActive = false);
        Map<String, Object> res = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteInvocable.validatePortableCsvImport(
            '[{"path":null,"productIdentifier":"BASE,Plus","quantity":1}]', null, null, null));
        System.assertEquals(false, res.get('success'), String.valueOf(res));
        System.assert(String.valueOf(res.get('errorMessage')).contains('BASE,Plus'), String.valueOf(res));
        // A trailing part that names no product still falls back to the code before it.
        res = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteInvocable.validatePortableCsvImport(
            '[{"path":null,"productIdentifier":"BASE,2","quantity":1}]', null, null, null));
        System.assertEquals(true, res.get('success'), String.valueOf(res));
    }

    @IsTest
    static void testCsvOfTheEarlierLayout_TheCheckNamesTheRowsThatAddTheSampleBundle() {
        ProductSellingModel oneTime = demoModel('OneTime', null, null);
        insertDemoEntry(RLM_SetUpQuoteProductSets.SAMPLE_BUNDLE_IDENTIFIER, oneTime);
        insertDemoEntry('PLAIN', oneTime);
        String bundle = RLM_SetUpQuoteProductSets.SAMPLE_BUNDLE_IDENTIFIER;
        Map<String, Object> res = (Map<String, Object>) JSON.deserializeUntyped(RLM_SetUpQuoteInvocable.validatePortableCsvImport(
            JSON.serialize(new List<Object>{
                new Map<String, Object>{ 'path' => null, 'productIdentifier' => bundle + ',2', 'quantity' => 1 },
                new Map<String, Object>{ 'path' => null, 'productIdentifier' => ' ' + bundle + ' ', 'quantity' => 1 },
                new Map<String, Object>{ 'path' => null, 'productIdentifier' => 'PLAIN', 'quantity' => 1 }
            }), null, null, null));
        System.assertEquals(true, res.get('success'), String.valueOf(res));
        Set<String> named = new Set<String>();
        for (Object o : (List<Object>) res.get('bundleIdentifiers')) named.add((String) o);
        System.assertEquals(new Set<String>{ bundle + ',2', bundle }, named, 'a cell the server reads as the bundle is named as written, trimmed');
    }

    @IsTest
    static void testCsvOfTheEarlierLayout_ARowNamingNoProductIsRefused() {
        insertPortableProduct('BLANK-OK');
        for (String rows : new List<String>{
            '[{}]', '[{"productIdentifier":""}]', '[{"productIdentifier":" "}]',
            '[{"productIdentifier":"BLANK-OK"},{"productIdentifier":""}]'
        }) {
            Map<String, Object> res = (Map<String, Object>) JSON.deserializeUntyped(
                RLM_SetUpQuoteInvocable.validatePortableCsvImport(rows, null, null, null));
            System.assertEquals(false, res.get('success'), 'refused: ' + rows);
            System.assert(String.valueOf(res.get('errorMessage')).contains('no product'), String.valueOf(res));
        }
        RLM_SetUpQuoteInvocable.Input in0 = makeCreateInput('Blank Plan Shell', '{"parents":[]}');
        in0.planCsvImportLineItemsJson = '[{"productIdentifier":""}]';
        Integer quotesBefore = countQuotes();
        RLM_SetUpQuoteInvocable.Output o = runOne(in0);
        System.assertEquals(false, o.success, 'a plan with no product refuses the empty quote');
        System.assertEquals(quotesBefore, countQuotes(), 'no quote was created');
    }

    @IsTest
    static void testValidatePortableCsvImport_AFileOfTheEarlierLayoutReadsNoEntries() {
        List<Object> rows = new List<Object>();
        List<String> codes = new List<String>();
        for (Integer i = 0; i < 5; i++) {
            insertPortableProduct('ROWS-' + i);
            codes.add('ROWS-' + i);
            rows.add(new Map<String, Object>{ 'productIdentifier' => 'ROWS-' + i, 'quantity' => 1 });
        }
        Id pricebookId = Test.getStandardPricebookId();
        Integer before = Limits.getQueryRows();
        RLM_ProductCatalogPbeService.resolveProductsToPBEMap(codes, pricebookId);
        Integer withEntries = Limits.getQueryRows() - before;

        before = Limits.getQueryRows();
        Map<String, Object> res = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(JSON.serialize(rows), null, null, null));
        Integer validation = Limits.getQueryRows() - before;
        System.assertEquals(true, res.get('success'), String.valueOf(res));
        System.assert(validation < withEntries, 'the check reads products, not each entry: ' + validation + ' rows against ' + withEntries);
    }

    @IsTest
    static void testValidatePortableCsvImport_RepeatedRowsAreCountedAsEveryRow() {
        String formatRows = '[' + portableRow('NOPE-A', 'OneTime', null, null, '1') + ',' + portableRow('NOPE-B', 'Monthly', null, null, '1') + ','
            + portableRow('NOPE-B', 'Monthly', null, null, '1') + ',' + portableRow('NOPE-A', 'OneTime', null, null, '1') + ']';
        String message = String.valueOf(((Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(formatRows, null, null, null))).get('errorMessage'));
        System.assert(message.contains('Selling model type must be OneTime, Evergreen or TermDefined (2 rows, first at row 2: \'NOPE-B\')'), message);

        String productRows = '[' + portableRow('NOPE-A', 'OneTime', null, null, '1') + ',' + portableRow('NOPE-B', 'OneTime', null, null, '1') + ','
            + portableRow('NOPE-B', 'OneTime', null, null, '2') + ',' + portableRow('NOPE-B', 'OneTime', null, null, '1') + ']';
        message = String.valueOf(((Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(productRows, null, null, null))).get('errorMessage'));
        System.assert(message.contains('No active product matches the identifier (4 rows, first at row 1: \'NOPE-A\')'), message);

        String unnamed = '[{"productIdentifier":"X"},{"productIdentifier":""},{"productIdentifier":" "},{"quantity":1}]';
        message = String.valueOf(((Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(unnamed, null, null, null))).get('errorMessage'));
        System.assert(message.contains('3 row(s) name no product'), message);

        insertPortableProduct('REPEAT-1');
        insertPortableProduct('REPEAT-2');
        String legacy = '[{"productIdentifier":"REPEAT-1"},{"productIdentifier":"REPEAT-2"},{"productIdentifier":"REPEAT-1"},'
            + '{"productIdentifier":"REPEAT-1","quantity":3},{"productIdentifier":"REPEAT-2"}]';
        Map<String, Object> res = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(legacy, null, null, null));
        System.assertEquals(true, res.get('success'), String.valueOf(res));
        System.assertEquals(5, res.get('lineItemCount'), 'every row is a line, repeated or not');
    }

    @IsTest
    static void testValidatePortableCsvImport_ALongFileOfRepeatedRowsKeepsNoCopy() {
        insertPortableProduct('HEAP-1');
        String row = '{"path":"Group A","productIdentifier":"HEAP-1","quantity":1}';
        List<String> parts = new List<String>();
        for (Integer i = 0; i < 15000; i++) {
            parts.add(row);
        }
        String rowsJson = '[' + String.join(parts, ',') + ']';
        parts = null;
        Integer heapBefore = Limits.getHeapSize();
        Map<String, Object> res = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_SetUpQuoteInvocable.validatePortableCsvImport(rowsJson, null, null, null));
        Integer kept = Limits.getHeapSize() - heapBefore;
        System.assertEquals(true, res.get('success'), String.valueOf(res));
        System.assertEquals(15000, res.get('lineItemCount'), 'every row is counted');
        System.assert(kept < rowsJson.length() / 10, 'the check keeps no copy of the file: ' + kept + ' bytes kept for a file of ' + rowsJson.length());
    }
}
