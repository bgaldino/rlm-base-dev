@IsTest
private class RLM_SetUpQuoteLinePreviewTest {

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    /** Inserts a minimal Quote with required related records (Account, Opportunity). */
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

    /**
     * Calls previewQuoteLineCounts and deserializes the response JSON.
     * Asserts the result is valid JSON and returns the map.
     */
    private static Map<String, Object> preview(Map<String, Object> payload) {
        String previewJson = RLM_SetUpQuoteLinePreview.previewQuoteLineCounts(JSON.serialize(payload));
        System.assertNotEquals(null, previewJson, 'previewQuoteLineCounts must return non-null JSON');
        return (Map<String, Object>) JSON.deserializeUntyped(previewJson);
    }

    // -------------------------------------------------------------------------
    // Blank / invalid inputs
    // -------------------------------------------------------------------------

    @IsTest
    static void testPreview_BlankJson_ReturnsZeroResponse() {
        Test.startTest();
        String result = RLM_SetUpQuoteLinePreview.previewQuoteLineCounts(null);
        Test.stopTest();

        Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(result);
        System.assertEquals(null, out.get('error'), 'Blank input should produce no error');
        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('projectedTotal'))));
    }

    @IsTest
    static void testPreview_EmptyString_ReturnsZeroResponse() {
        Test.startTest();
        String result = RLM_SetUpQuoteLinePreview.previewQuoteLineCounts('');
        Test.stopTest();

        Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(result);
        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('projectedTotal'))));
    }

    @IsTest
    static void testPreview_InvalidJson_ReturnsError() {
        Test.startTest();
        String result = RLM_SetUpQuoteLinePreview.previewQuoteLineCounts('not-valid-json');
        Test.stopTest();

        Map<String, Object> out = (Map<String, Object>) JSON.deserializeUntyped(result);
        System.assertNotEquals(null, out.get('error'), 'Invalid JSON must produce an error message');
    }

    // -------------------------------------------------------------------------
    // Create mode — no existing quote
    // -------------------------------------------------------------------------

    @IsTest
    static void testPreview_CreateMode_NoHierarchy_ReturnsZero() {
        Test.startTest();
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => true,
            'hierarchyJson' => '{"parents":[]}'
        });
        Test.stopTest();

        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('currentTotal'))));
        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('projectedTotal'))));
    }

    @IsTest
    static void testPreview_CreateMode_WithProductCounts_SumsCorrectly() {
        // productCountsJson has paths 0, 0-0, 0-1 with total 7
        String hierarchyJson = '{"parents":[{"name":"G","path":"0","children":['
            + '{"name":"G-A","path":"0-0","children":[]},'
            + '{"name":"G-B","path":"0-1","children":[]}'
            + ']}]}';
        String productCountsJson = '{"0":2,"0-0":3,"0-1":2}';

        Test.startTest();
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => true,
            'hierarchyJson' => hierarchyJson,
            'productCountsJson' => productCountsJson
        });
        Test.stopTest();

        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('currentTotal'))),
            'No existing quote, so currentTotal must be 0');
        System.assertEquals(7, Integer.valueOf(String.valueOf(out.get('newLinesFromHierarchy'))),
            'New lines should sum product counts: 2+3+2=7');
        System.assertEquals(7, Integer.valueOf(String.valueOf(out.get('projectedTotal'))));
    }

    // -------------------------------------------------------------------------
    // Modify mode — existing quote line items
    // -------------------------------------------------------------------------

    @IsTest
    static void testPreview_ModifyMode_InvalidQuoteId_ReturnsError() {
        Test.startTest();
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => 'NOT_AN_ID',
            'hierarchyJson' => '{"parents":[]}'
        });
        Test.stopTest();

        System.assertNotEquals(null, out.get('error'), 'Invalid Id should produce an error');
    }

    @IsTest
    static void testPreview_ModifyMode_ValidQuote_CurrentTotalReflectsExistingLines() {
        Quote q = insertTestQuote('Preview Modify Test');

        Test.startTest();
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'hierarchyJson' => '{"parents":[]}'
        });
        Test.stopTest();

        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('currentTotal'))),
            'Freshly created quote should have 0 line items');
        System.assertEquals(null, out.get('error'));
    }

    // -------------------------------------------------------------------------
    // expandDeletedGroupIds — frontier BFS via previewQuoteLineCounts
    // -------------------------------------------------------------------------

    @IsTest
    static void testDeletedGroupsBFS_ParentAndChildIncluded() {
        Quote q = insertTestQuote('BFS Delete Test');

        // Create a parent group → child group → line item in child
        QuoteLineGroup parent = new QuoteLineGroup(QuoteId = q.Id, Name = 'Parent', SortOrder = 1);
        insert parent;
        QuoteLineGroup child = new QuoteLineGroup(
            QuoteId = q.Id, Name = 'Child', ParentQuoteLineGroupId = parent.Id, SortOrder = 1);
        insert child;

        // Create a PBE so we can insert a QuoteLineItem in the child group
        Id pbId = Test.getStandardPricebookId();
        Product2 prod = new Product2(Name = 'BFS Test Product', IsActive = true);
        insert prod;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = pbId, Product2Id = prod.Id, UnitPrice = 10.00, IsActive = true);
        insert pbe;
        QuoteLineItem li = new QuoteLineItem(
            QuoteId = q.Id, QuoteLineGroupId = child.Id,
            Product2Id = prod.Id, PricebookEntryId = pbe.Id,
            Quantity = 1, UnitPrice = 10.00);
        insert li;

        // groupsToDeleteJson references only the parent — BFS should expand to child too
        String groupsToDeleteJson = JSON.serialize(new List<Id>{ parent.Id });

        Test.startTest();
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => groupsToDeleteJson,
            'hierarchyJson' => '{"parents":[]}'
        });
        Test.stopTest();

        System.assertEquals(1, Integer.valueOf(String.valueOf(out.get('linesRemovedFromDeletes'))),
            'BFS should expand to child group and count its line item as removed');
        System.assertNotEquals(null, out);
    }

    @IsTest
    static void testDeletedGroupsBFS_EmptyGroupsJson_NoLinesRemoved() {
        Quote q = insertTestQuote('BFS Empty Delete Test');

        Test.startTest();
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => '[]',
            'hierarchyJson' => '{"parents":[]}'
        });
        Test.stopTest();

        System.assertEquals(0, Integer.valueOf(String.valueOf(out.get('linesRemovedFromDeletes'))));
    }

    @IsTest
    static void testDeletedGroupsBFS_DeepNesting_AllDescendantsExpanded() {
        Quote q = insertTestQuote('BFS Deep Nesting Test');

        // Build: root → level1 → level2 (3 levels of nesting)
        QuoteLineGroup root = new QuoteLineGroup(QuoteId = q.Id, Name = 'Root', SortOrder = 1);
        insert root;
        QuoteLineGroup level1 = new QuoteLineGroup(
            QuoteId = q.Id, Name = 'Level1', ParentQuoteLineGroupId = root.Id, SortOrder = 1);
        insert level1;
        QuoteLineGroup level2 = new QuoteLineGroup(
            QuoteId = q.Id, Name = 'Level2', ParentQuoteLineGroupId = level1.Id, SortOrder = 1);
        insert level2;

        Id pbId = Test.getStandardPricebookId();
        Product2 prod = new Product2(Name = 'Deep BFS Product', IsActive = true);
        insert prod;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = pbId, Product2Id = prod.Id, UnitPrice = 5.00, IsActive = true);
        insert pbe;
        // Line item sits in the deepest group only
        insert new QuoteLineItem(
            QuoteId = q.Id, QuoteLineGroupId = level2.Id,
            Product2Id = prod.Id, PricebookEntryId = pbe.Id,
            Quantity = 1, UnitPrice = 5.00);

        String groupsToDeleteJson = JSON.serialize(new List<Id>{ root.Id });

        Test.startTest();
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => groupsToDeleteJson,
            'hierarchyJson' => '{"parents":[]}'
        });
        Test.stopTest();

        System.assertEquals(1, Integer.valueOf(String.valueOf(out.get('linesRemovedFromDeletes'))),
            'BFS should traverse all 3 levels and count the line item in level2');
    }

    // -------------------------------------------------------------------------
    // CSV products that need a choice with no default
    // -------------------------------------------------------------------------

    // One selling model per type is allowed, so every entry of a test shares it.
    private static ProductSellingModel csvModel;

    private static void insertCsvEntry(Product2 product) {
        if (csvModel == null) {
            csvModel = new ProductSellingModel(Name = 'Preview One Time', SellingModelType = 'OneTime', Status = 'Active');
            insert csvModel;
        }
        ProductSellingModel model = csvModel;
        insert new ProductSellingModelOption(Product2Id = product.Id, ProductSellingModelId = model.Id, IsDefault = true);
        insert new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true,
            ProductSellingModelId = model.Id
        );
    }

    private static Map<String, Object> previewCsv(String productCode) {
        return preview(new Map<String, Object>{
            'isCreate' => true,
            'hierarchyJson' => '{"parents":[]}',
            'csvImportLineItemsJson' => JSON.serialize(new List<Object>{
                new Map<String, Object>{ 'productIdentifier' => productCode, 'path' => '' }
            })
        });
    }

    @IsTest
    static void testPreview_CsvProductNeedingAChoice_CarriesAWarningAndStillCounts() {
        Product2 product = RLM_ProductConfigShapeTest.productNeedingAChoice('PREVIEW-CHOICE');
        insertCsvEntry(product);

        Map<String, Object> out = previewCsv('PREVIEW-CHOICE');

        System.assertEquals(1, Integer.valueOf(String.valueOf(out.get('newLinesFromHierarchy'))),
            'A named product is never dropped');
        System.assert(String.valueOf(out.get('configurationWarning')).contains('PREVIEW-CHOICE'));
    }

    @IsTest
    static void testPreview_CsvRowWhoseGroupIsNotInTheHierarchy_IsNotNamed_InEitherLayout() {
        Product2 stray = RLM_ProductConfigShapeTest.productNeedingAChoice('PREVIEW-STRAY');
        insertCsvEntry(stray);
        Product2 kept = plainProduct('PREVIEW-KEPT', 'PREVIEW-KEPT');
        insertCsvEntry(kept);
        String hierarchy = '{"parents":[{"name":"A","path":"0"}]}';
        for (Boolean expanded : new List<Boolean>{ false, true }) {
            Map<String, Object> strayRow = expanded ? expandedRow('PREVIEW-STRAY') : new Map<String, Object>{ 'productIdentifier' => 'PREVIEW-STRAY' };
            strayRow.put('path', '9');
            Map<String, Object> keptRow = expanded ? expandedRow('PREVIEW-KEPT') : new Map<String, Object>{ 'productIdentifier' => 'PREVIEW-KEPT' };
            keptRow.put('path', '0');
            Map<String, Object> out = preview(new Map<String, Object>{
                'isCreate' => true,
                'hierarchyJson' => hierarchy,
                'csvImportLineItemsJson' => JSON.serialize(new List<Object>{ strayRow, keptRow })
            });
            System.assertEquals(1, Integer.valueOf(String.valueOf(out.get('newLinesFromHierarchy'))),
                'The import drops the row whose group is not in the hierarchy (expanded: ' + expanded + ')');
            System.assertEquals(null, out.get('configurationWarning'),
                'The advice names only the products the kept rows add (expanded: ' + expanded + ')');

            strayRow.put('path', '0');
            out = preview(new Map<String, Object>{
                'isCreate' => true,
                'hierarchyJson' => hierarchy,
                'csvImportLineItemsJson' => JSON.serialize(new List<Object>{ strayRow, keptRow })
            });
            System.assert(String.valueOf(out.get('configurationWarning')).contains('PREVIEW-STRAY'),
                'In a group of the hierarchy the row lands and is named (expanded: ' + expanded + '): ' + out.get('configurationWarning'));
        }
    }

    @IsTest
    static void testPreview_CsvProductWithoutTheShape_HasNoWarning() {
        Product2 product = new Product2(Name = 'PREVIEW-PLAIN', ProductCode = 'PREVIEW-PLAIN', IsActive = true);
        insert product;
        insertCsvEntry(product);

        Map<String, Object> out = previewCsv('PREVIEW-PLAIN');

        System.assertEquals(null, out.get('configurationWarning'));
    }

    private static Product2 plainProduct(String name, String code) {
        Product2 product = new Product2(Name = name, ProductCode = code, IsActive = true);
        insert product;
        return product;
    }

    private static String csvWarningFor(List<Map<String, Object>> rows) {
        return RLM_SetUpQuoteLinePreview.csvConfigurationWarning(JSON.serialize(rows));
    }

    private static Map<String, Object> expandedRow(String identifier) {
        return new Map<String, Object>{
            'productIdentifier' => identifier,
            'portableVersion' => 2,
            'sellingModelType' => 'OneTime'
        };
    }

    @IsTest
    static void testPreview_ExpandedCsvIdentifierInAnotherCase_StillWarns() {
        Product2 product = RLM_ProductConfigShapeTest.productNeedingAChoice('PREVIEW-CASE');
        insertCsvEntry(product);

        String warning = csvWarningFor(new List<Map<String, Object>>{ expandedRow('preview-case') });

        System.assert(warning != null && warning.contains('PREVIEW-CASE'), 'Import matches without regard to case: ' + warning);
    }

    @IsTest
    static void testPreview_ExpandedCsvQuotedNameWithAComma_WarnsAboutThatProductOnly() {
        Product2 whole = plainProduct('Kit, Blue', 'PREVIEW-KIT-BLUE');
        insertCsvEntry(whole);
        Product2 prefix = RLM_ProductConfigShapeTest.productNeedingAChoice('Kit');
        insertCsvEntry(prefix);

        System.assertEquals(null, csvWarningFor(new List<Map<String, Object>>{ expandedRow('Kit, Blue') }),
            'The expanded import takes the whole value, so Kit is not on this row');
        System.assertEquals(null, csvWarningFor(new List<Map<String, Object>>{ new Map<String, Object>{ 'productIdentifier' => 'Kit, Blue' } }),
            'The older import tries the whole value first too');
    }

    @IsTest
    static void testPreview_OlderCsvFallsBackToTheTextBeforeTheLastComma_AsImportDoes() {
        Product2 prefix = RLM_ProductConfigShapeTest.productNeedingAChoice('Kit');
        insertCsvEntry(prefix);

        String older = csvWarningFor(new List<Map<String, Object>>{ new Map<String, Object>{ 'productIdentifier' => 'Kit, Extra' } });
        System.assert(older != null && older.contains('Kit'), 'The older import adds Kit for this row: ' + older);
        System.assertEquals(null, csvWarningFor(new List<Map<String, Object>>{ expandedRow('Kit, Extra') }),
            'The expanded import refuses a value that names no product, so it adds nothing');
    }

    @IsTest
    static void testPreview_ExpandedCsvValueMatchingOneCodeAndAnotherName_CodeWinsAndWarns() {
        Product2 byCode = RLM_ProductConfigShapeTest.productNeedingAChoice('PREVIEW-AMBIG');
        insertCsvEntry(byCode);
        Product2 byName = new Product2(Name = 'PREVIEW-AMBIG', ProductCode = 'PREVIEW-AMBIG-OTHER', IsActive = true);
        insert byName;
        insertCsvEntry(byName);

        // The code wins over the name, as import does: one product, so it warns.
        String warning = csvWarningFor(new List<Map<String, Object>>{ expandedRow('PREVIEW-AMBIG') });
        System.assert(warning != null && warning.contains('PREVIEW-AMBIG'), warning);
    }

    @IsTest
    static void testPreview_ExpandedCsvValueMatchingTwoProductsByCode_AddsNothingSoDoesNotWarn() {
        Product2 first = RLM_ProductConfigShapeTest.productNeedingAChoice('PREVIEW-SHARED-CODE');
        insertCsvEntry(first);
        Product2 second = new Product2(Name = 'PREVIEW-SHARED-CODE-TWO', ProductCode = 'PREVIEW-SHARED-CODE', IsActive = true);
        insert second;
        insertCsvEntry(second);

        System.assertEquals(null, csvWarningFor(new List<Map<String, Object>>{ expandedRow('PREVIEW-SHARED-CODE') }),
            'Two products share the code, so the expanded import leaves the identifier out');
    }

    @IsTest
    static void testPreview_TheProductCapCountsOnlyDistinctProducts_AndAFlaggedOneAmongTheCapIsNamed() {
        Product2 flagged = RLM_ProductConfigShapeTest.productNeedingAChoice('PREVIEW-CAP');
        insertCsvEntry(flagged);
        List<Map<String, Object>> rows = new List<Map<String, Object>>{ expandedRow('PREVIEW-CAP') };
        for (Integer i = 0; i < 199; i++) {
            rows.add(expandedRow('NO-SUCH-' + i));
        }
        // Repeats that differ only in case: more than 200 rows, still 200 distinct products.
        rows.add(expandedRow('preview-cap'));
        rows.add(expandedRow('no-such-0'));
        rows.add(expandedRow('No-Such-1'));
        System.assert(rows.size() > 200, 'The file has more than 200 rows: ' + rows.size());

        String atTheCap = csvWarningFor(rows);
        System.assert(atTheCap != null && atTheCap.contains('PREVIEW-CAP'),
            'At 200 distinct products the check runs, whatever the row count: ' + atTheCap);

        rows.add(expandedRow('NO-SUCH-200'));
        System.assertEquals(null, csvWarningFor(rows), 'One distinct product over the cap skips the advice');
    }

    @IsTest
    static void testPreview_OlderCsvAdviceUsesTheProductsTheCountFound_WithoutReadingTheCatalogAgain() {
        Product2 product = RLM_ProductConfigShapeTest.productNeedingAChoice('PREVIEW-ONCE');
        insertCsvEntry(product);
        String csv = JSON.serialize(new List<Object>{
            new Map<String, Object>{ 'productIdentifier' => 'PREVIEW-ONCE', 'path' => '' }
        });

        Integer before = Limits.getQueries();
        RLM_SetUpQuoteInvocable.countCsvImportLinesForPreview('{"parents":[]}', csv);
        Integer countQueries = Limits.getQueries() - before;
        before = Limits.getQueries();
        RLM_ProductConfigShape.warningFor(new Set<Id>{ product.Id });
        Integer checkQueries = Limits.getQueries() - before;
        before = Limits.getQueries();
        Map<String, Object> out = previewCsv('PREVIEW-ONCE');
        Integer previewQueries = Limits.getQueries() - before;

        System.assert(String.valueOf(out.get('configurationWarning')).contains('PREVIEW-ONCE'),
            'The advice still names the product: ' + out.get('configurationWarning'));
        System.assertEquals(countQueries + checkQueries, previewQueries,
            'The preview reads the catalog once, for the count, and the advice reuses what it found');
    }

    @IsTest
    static void testPreview_ExpandedCsvWithTheLengthColumns_IsReadAsExpanded() {
        Product2 prefix = RLM_ProductConfigShapeTest.productNeedingAChoice('Kit');
        insertCsvEntry(prefix);
        Product2 product = RLM_ProductConfigShapeTest.productNeedingAChoice('PREVIEW-LENGTH');
        insertCsvEntry(product);
        Map<String, Object> lengthRow = expandedRow('preview-length');
        lengthRow.put('portableVersion', 3);
        Map<String, Object> commaRow = expandedRow('Kit, Extra');
        commaRow.put('portableVersion', '3');

        String warning = csvWarningFor(new List<Map<String, Object>>{ lengthRow });
        System.assert(warning != null && warning.contains('PREVIEW-LENGTH'),
            'A version 3 row matches without regard to case, as its import does: ' + warning);
        System.assertEquals(null, csvWarningFor(new List<Map<String, Object>>{ commaRow }),
            'A version 3 row takes the whole value, so Kit is not on this row');
    }

    @IsTest
    static void testPreview_ACheckThatCannotFinishWithinTheRowBudgetGivesNoWarning() {
        Product2 product = RLM_ProductConfigShapeTest.productNeedingAChoice('PREVIEW-BUDGET');
        insertCsvEntry(product);
        RLM_ProductConfigShape.checkRowBudget = 2;

        System.assertEquals(null, csvWarningFor(new List<Map<String, Object>>{ new Map<String, Object>{ 'productIdentifier' => 'PREVIEW-BUDGET' } }));
    }

    @IsTest
    static void testPreview_CsvThatIsNotJson_GivesNoWarning() {
        System.assertEquals(null, RLM_SetUpQuoteLinePreview.csvConfigurationWarning('not json'));

        // A very large file skips the advice rather than risk the preview.
        List<Object> many = new List<Object>();
        for (Integer i = 0; i < 201; i++) {
            many.add(new Map<String, Object>{ 'productIdentifier' => 'CODE-' + i });
        }
        System.assertEquals(null, RLM_SetUpQuoteLinePreview.csvConfigurationWarning(JSON.serialize(many)));
    }

    // -------------------------------------------------------------------------
    // Modify mode: groups removed and counts added to existing groups
    // -------------------------------------------------------------------------

    @IsTest
    static void testPreview_DeletedGroupsAndTheirChildrenAreCounted() {
        Quote q = insertTestQuote('Preview Delete Groups');
        QuoteLineGroup root = new QuoteLineGroup(Name = 'Root', QuoteId = q.Id);
        insert root;
        QuoteLineGroup child = new QuoteLineGroup(Name = 'Child', QuoteId = q.Id, ParentQuoteLineGroupId = root.Id);
        insert child;
        PricebookEntry pbe = insertEntry('PREVIEW-DEL-1');
        insertLines(q, root, pbe, 1);
        insertLines(q, child, pbe, 2);

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => JSON.serialize(new List<Object>{ root.Id, 'not-an-id', '', null })
        });

        System.assertEquals(null, out.get('error'));
        System.assertEquals(3, num(out, 'currentTotal'));
        System.assertEquals(3, num(out, 'linesRemovedFromDeletes'), 'The deleted group and its child group both count');
    }

    @IsTest
    static void testPreview_DeleteListWithNoUsableIdsRemovesNothing() {
        Quote q = insertTestQuote('Preview Delete Nothing');
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => JSON.serialize(new List<Object>{ 'not-an-id', '' })
        });
        System.assertEquals(null, out.get('error'));

        Map<String, Object> notAList = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => '{"not":"a list"}'
        });
        System.assertEquals(null, notAList.get('error'));
    }

    @IsTest
    static void testPreview_ACountForAnotherQuotesGroupIsIgnored() {
        Quote q = insertTestQuote('Preview Counts Own');
        Quote other = insertTestQuote('Preview Counts Other');
        QuoteLineGroup own = new QuoteLineGroup(Name = 'Own', QuoteId = q.Id);
        QuoteLineGroup foreign = new QuoteLineGroup(Name = 'Foreign', QuoteId = other.Id);
        insert new List<QuoteLineGroup>{ own, foreign };

        Map<String, Object> counts = new Map<String, Object>{
            String.valueOf(own.Id) => 2,
            String.valueOf(foreign.Id) => 5,
            'tempGroup-1' => '3'
        };
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'existingGroupCountsJson' => JSON.serialize(counts)
        });

        System.assertEquals(null, out.get('error'));
        System.assertEquals(5, num(out, 'netExistingGroupDelta'),
            'The quote\'s own group (2) and the new subgroup (3) count; the other quote\'s group (5) does not');
    }

    @IsTest
    static void testPreview_CountsOfEveryValueTypeAreRead() {
        Quote q = insertTestQuote('Preview Counts Types');
        QuoteLineGroup one = new QuoteLineGroup(Name = 'One', QuoteId = q.Id);
        QuoteLineGroup two = new QuoteLineGroup(Name = 'Two', QuoteId = q.Id);
        QuoteLineGroup three = new QuoteLineGroup(Name = 'Three', QuoteId = q.Id);
        QuoteLineGroup gone = new QuoteLineGroup(Name = 'Gone', QuoteId = q.Id);
        insert new List<QuoteLineGroup>{ one, two, three, gone };
        insertLines(q, gone, insertEntry('PREVIEW-TYPES-1'), 2);

        Map<String, Object> counts = new Map<String, Object>{
            String.valueOf(one.Id) => 1,
            String.valueOf(two.Id) => 2.5,
            String.valueOf(three.Id) => 'abc',
            String.valueOf(gone.Id) => 4,
            't-null' => null
        };
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => JSON.serialize(new List<Object>{ gone.Id }),
            'existingGroupCountsJson' => JSON.serialize(counts)
        });

        System.assertEquals(null, out.get('error'));
        System.assertEquals(2, num(out, 'linesRemovedFromDeletes'));
        System.assertEquals(3, num(out, 'netExistingGroupDelta'),
            'Integer 1 and decimal 2.5 (as 2) count; text, null and the deleted group add nothing');
    }

    @IsTest
    static void testPreview_UnreadableCountsSurfaceAMessage() {
        Quote q = insertTestQuote('Preview Counts Bad');
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'existingGroupCountsJson' => 'not-json'
        });
        System.assertNotEquals(null, out.get('error'));

        Map<String, Object> empty = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'existingGroupCountsJson' => '{}'
        });
        System.assertEquals(null, empty.get('error'));
    }

    // -------------------------------------------------------------------------
    // Fixtures for the cases below
    // -------------------------------------------------------------------------

    private static PricebookEntry insertEntry(String code) {
        Product2 prod = new Product2(Name = code, ProductCode = code, IsActive = true);
        insert prod;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(), Product2Id = prod.Id, UnitPrice = 10.00, IsActive = true);
        insert pbe;
        return pbe;
    }

    private static void insertLines(Quote q, QuoteLineGroup grp, PricebookEntry pbe, Integer count) {
        List<QuoteLineItem> lines = new List<QuoteLineItem>();
        for (Integer i = 0; i < count; i++) {
            lines.add(new QuoteLineItem(
                QuoteId = q.Id, QuoteLineGroupId = grp == null ? null : grp.Id,
                Product2Id = pbe.Product2Id, PricebookEntryId = pbe.Id,
                Quantity = 1, UnitPrice = 10.00));
        }
        insert lines;
    }

    private static Integer num(Map<String, Object> out, String key) {
        return Integer.valueOf(String.valueOf(out.get(key)));
    }

    // -------------------------------------------------------------------------
    // Ungrouped lines and product-set mode
    // -------------------------------------------------------------------------

    @IsTest
    static void testPreview_CreateMode_UngroupedCountIsAddedWithoutAHierarchy() {
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => true,
            'hierarchyJson' => '{"parents":[]}',
            'ungroupedProductCount' => 4
        });

        System.assertEquals(null, out.get('error'));
        System.assertEquals(4, num(out, 'newLinesFromHierarchy'));
        System.assertEquals(4, num(out, 'projectedTotal'));
    }

    @IsTest
    static void testPreview_CreateMode_UngroupedAddsToHierarchyCounts() {
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => true,
            'productSetMode' => 'sample',
            'hierarchyJson' => '{"parents":[{"name":"G","path":"0","children":[]}]}',
            'productCountsJson' => '{"0":3}',
            'ungroupedProductCount' => '2'
        });

        System.assertEquals(5, num(out, 'newLinesFromHierarchy'), '3 grouped + 2 ungrouped');
        System.assertEquals(5, num(out, 'projectedTotal'));
    }

    @IsTest
    static void testPreview_CreateMode_NegativeAndNonNumericCountsCountAsZero() {
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => true,
            'hierarchyJson' => '{"parents":[{"name":"G","path":"0","children":[]}]}',
            'productCountsJson' => '{"0":-4,"1":"abc","2":2.9}',
            'ungroupedProductCount' => -1
        });

        System.assertEquals(2, num(out, 'newLinesFromHierarchy'), 'Only the 2.9 truncated to 2 counts');
    }

    @IsTest
    static void testPreview_CreateMode_ProductCountsIgnoredWithoutParents() {
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => true,
            'hierarchyJson' => '{"parents":[]}',
            'productCountsJson' => '{"0":9}'
        });

        System.assertEquals(0, num(out, 'newLinesFromHierarchy'));
    }

    // -------------------------------------------------------------------------
    // CSV import lines
    // -------------------------------------------------------------------------

    @IsTest
    static void testPreview_Csv_CountsOnlyResolvableLinesAndHonoursHierarchyPaths() {
        insertEntry('CSV-ONE');
        insertEntry('CSV-TWO');
        String csv = JSON.serialize(new List<Object>{
            new Map<String, Object>{ 'productIdentifier' => 'CSV-ONE', 'path' => '0' },
            new Map<String, Object>{ 'productIdentifier' => 'CSV-TWO', 'path' => '9' },
            new Map<String, Object>{ 'productIdentifier' => 'CSV-TWO' },
            new Map<String, Object>{ 'productIdentifier' => 'CSV-ONE,Extra Suffix', 'path' => '0-0' },
            new Map<String, Object>{ 'productIdentifier' => 'NO-SUCH-PRODUCT', 'path' => '0' },
            new Map<String, Object>{ 'productIdentifier' => '  ', 'path' => '0' },
            new Map<String, Object>{ 'path' => '0' }
        });

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => true,
            'hierarchyJson' => '{"parents":[{"name":"G","path":"0","children":[{"name":"C","path":"0-0","children":[]}]}]}',
            'csvImportLineItemsJson' => csv,
            // Ignored: a CSV replaces the product-count allocation.
            'productCountsJson' => '{"0":50}',
            'ungroupedProductCount' => 50
        });

        // path 0 (counted), path 9 not in the hierarchy (dropped), no path (ungrouped, counted),
        // 0-0 with a comma suffix resolved by its prefix (counted); unknown/blank/missing identifiers dropped.
        System.assertEquals(3, num(out, 'newLinesFromHierarchy'));
        System.assertEquals(3, num(out, 'projectedTotal'));
    }

    @IsTest
    static void testPreview_Csv_WithEmptyHierarchyCountsEveryResolvableLine() {
        insertEntry('CSV-FLAT');
        String csv = JSON.serialize(new List<Object>{
            new Map<String, Object>{ 'productIdentifier' => 'CSV-FLAT', 'path' => '7' },
            new Map<String, Object>{ 'productIdentifier' => 'CSV-FLAT' }
        });

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => true,
            'hierarchyJson' => '{"parents":[]}',
            'csvImportLineItemsJson' => csv
        });

        System.assertEquals(2, num(out, 'newLinesFromHierarchy'), 'Ungrouped CSV lines ignore the path');
    }

    @IsTest
    static void testPreview_Csv_MalformedJsonCountsNothing() {
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => true,
            'hierarchyJson' => '{"parents":[]}',
            'csvImportLineItemsJson' => 'not json'
        });

        System.assertEquals(null, out.get('error'));
        System.assertEquals(0, num(out, 'newLinesFromHierarchy'));
    }

    // -------------------------------------------------------------------------
    // Deleted groups
    // -------------------------------------------------------------------------

    @IsTest
    static void testDeletedGroups_InvalidEntriesAreSkippedAndValidOnesStillCount() {
        Quote q = insertTestQuote('Delete Mixed Ids');
        PricebookEntry pbe = insertEntry('DEL-MIXED');
        QuoteLineGroup grp = new QuoteLineGroup(QuoteId = q.Id, Name = 'G', SortOrder = 1);
        insert grp;
        insertLines(q, grp, pbe, 2);
        insertLines(q, null, pbe, 1);

        String groupsToDeleteJson = '[null, "", "not-an-id", "' + grp.Id + '"]';
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => groupsToDeleteJson,
            'hierarchyJson' => '{"parents":[]}'
        });

        System.assertEquals(3, num(out, 'currentTotal'));
        System.assertEquals(2, num(out, 'linesRemovedFromDeletes'));
        System.assertEquals(1, num(out, 'projectedTotal'));
        System.assertEquals(null, out.get('error'));
    }

    @IsTest
    static void testDeletedGroups_OnlyInvalidEntriesRemoveNothing() {
        Quote q = insertTestQuote('Delete Only Invalid');
        insertLines(q, null, insertEntry('DEL-INVALID'), 2);

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => '["nope", ""]',
            'hierarchyJson' => '{"parents":[]}'
        });

        System.assertEquals(0, num(out, 'linesRemovedFromDeletes'));
        System.assertEquals(2, num(out, 'projectedTotal'));
    }

    @IsTest
    static void testDeletedGroups_MalformedJsonRemovesNothing() {
        Quote q = insertTestQuote('Delete Malformed');
        insertLines(q, null, insertEntry('DEL-MALFORMED'), 1);

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => '{"not":"a list"}',
            'hierarchyJson' => '{"parents":[]}'
        });

        System.assertEquals(0, num(out, 'linesRemovedFromDeletes'));
        System.assertEquals(1, num(out, 'projectedTotal'));
        System.assertEquals(null, out.get('error'));
    }

    @IsTest
    static void testDeletedGroups_GroupOfAnotherQuoteIsNotTraversed() {
        Quote target = insertTestQuote('Delete Target');
        Quote other = insertTestQuote('Delete Other');
        PricebookEntry pbe = insertEntry('DEL-OWNERSHIP');
        QuoteLineGroup foreign = new QuoteLineGroup(QuoteId = other.Id, Name = 'Foreign', SortOrder = 1);
        insert foreign;
        insertLines(other, foreign, pbe, 2);
        insertLines(target, null, pbe, 1);

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => target.Id,
            'groupsToDeleteJson' => JSON.serialize(new List<Id>{ foreign.Id }),
            'hierarchyJson' => '{"parents":[]}'
        });

        System.assertEquals(1, num(out, 'currentTotal'));
        System.assertEquals(0, num(out, 'linesRemovedFromDeletes'), 'A group of another quote is ignored');
        System.assertEquals(1, num(out, 'projectedTotal'));
    }

    @IsTest
    static void testDeletedGroups_CreateModeRemovesNothingEvenWithValidIds() {
        Quote q = insertTestQuote('Delete Create Mode');
        QuoteLineGroup grp = new QuoteLineGroup(QuoteId = q.Id, Name = 'G', SortOrder = 1);
        insert grp;
        insertLines(q, grp, insertEntry('DEL-CREATE'), 1);

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => true,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => JSON.serialize(new List<Id>{ grp.Id }),
            'hierarchyJson' => '{"parents":[]}'
        });

        System.assertEquals(0, num(out, 'currentTotal'), 'Create mode never reads the existing quote');
        System.assertEquals(0, num(out, 'linesRemovedFromDeletes'));
        System.assertEquals(0, num(out, 'projectedTotal'));
    }

    // -------------------------------------------------------------------------
    // Existing group counts
    // -------------------------------------------------------------------------

    @IsTest
    static void testExistingGroupCounts_OwnedAndTempGroupsCountForeignAndDeletedDoNot() {
        Quote q = insertTestQuote('Existing Counts');
        Quote other = insertTestQuote('Existing Counts Other');
        PricebookEntry pbe = insertEntry('EXISTING-COUNTS');
        QuoteLineGroup kept = new QuoteLineGroup(QuoteId = q.Id, Name = 'Kept', SortOrder = 1);
        QuoteLineGroup deleted = new QuoteLineGroup(QuoteId = q.Id, Name = 'Deleted', SortOrder = 2);
        QuoteLineGroup foreign = new QuoteLineGroup(QuoteId = other.Id, Name = 'Foreign', SortOrder = 1);
        insert new List<QuoteLineGroup>{ kept, deleted, foreign };
        insertLines(q, deleted, pbe, 2);

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => JSON.serialize(new List<Id>{ deleted.Id }),
            'existingGroupCountsJson' => JSON.serialize(new Map<String, Object>{
                String.valueOf(kept.Id) => 3,
                String.valueOf(deleted.Id) => 8,
                String.valueOf(foreign.Id) => 6,
                'tempId-1' => '2',
                'tempId-2' => -5
            }),
            'hierarchyJson' => '{"parents":[{"name":"G","path":"0","children":[]}]}',
            'productCountsJson' => '{"0":2}'
        });

        System.assertEquals(2, num(out, 'currentTotal'));
        System.assertEquals(2, num(out, 'linesRemovedFromDeletes'));
        System.assertEquals(5, num(out, 'netExistingGroupDelta'), 'kept 3 + temp 2; deleted, foreign and negative add nothing');
        System.assertEquals(2, num(out, 'newLinesFromHierarchy'));
        System.assertEquals(2 - 2 + 5 + 2, num(out, 'projectedTotal'));
        System.assertEquals(null, out.get('error'));
    }

    @IsTest
    static void testExistingGroupCounts_UnreadableCountsSurfaceAnErrorAndKeepTheDeleteMath() {
        Quote q = insertTestQuote('Existing Counts Error');
        QuoteLineGroup grp = new QuoteLineGroup(QuoteId = q.Id, Name = 'G', SortOrder = 1);
        insert grp;
        insertLines(q, grp, insertEntry('EXISTING-ERR'), 3);

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'groupsToDeleteJson' => JSON.serialize(new List<Id>{ grp.Id }),
            'existingGroupCountsJson' => '[1, 2]',
            'hierarchyJson' => '{"parents":[]}',
            'ungroupedProductCount' => 9
        });

        System.assertNotEquals(null, out.get('error'));
        System.assert(String.valueOf(out.get('error')).contains('existing group product counts'), String.valueOf(out.get('error')));
        System.assertEquals(3, num(out, 'currentTotal'));
        System.assertEquals(3, num(out, 'linesRemovedFromDeletes'));
        System.assertEquals(0, num(out, 'netExistingGroupDelta'));
        System.assertEquals(0, num(out, 'newLinesFromHierarchy'), 'The error response omits new lines');
        System.assertEquals(0, num(out, 'projectedTotal'));
    }

    @IsTest
    static void testExistingGroupCounts_EmptyObjectAddsNothing() {
        Quote q = insertTestQuote('Existing Counts Empty');
        insertLines(q, null, insertEntry('EXISTING-EMPTY'), 2);

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'existingGroupCountsJson' => '{}',
            'hierarchyJson' => '{"parents":[]}'
        });

        System.assertEquals(0, num(out, 'netExistingGroupDelta'));
        System.assertEquals(2, num(out, 'projectedTotal'));
    }

    @IsTest
    static void testExistingGroupCounts_OnlyTempGroupsNeedNoQuoteLookup() {
        Quote q = insertTestQuote('Existing Counts Temp Only');

        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'quoteId' => q.Id,
            'existingGroupCountsJson' => '{"new-a":4,"new-b":1.0}',
            'hierarchyJson' => '{"parents":[]}'
        });

        System.assertEquals(5, num(out, 'netExistingGroupDelta'));
        System.assertEquals(5, num(out, 'projectedTotal'));
    }

    @IsTest
    static void testModifyMode_BlankQuoteIdReadsNoExistingLines() {
        Map<String, Object> out = preview(new Map<String, Object>{
            'isCreate' => false,
            'hierarchyJson' => '{"parents":[]}',
            'existingGroupCountsJson' => '{"new-a":4}',
            'ungroupedProductCount' => 1
        });

        System.assertEquals(0, num(out, 'currentTotal'));
        System.assertEquals(0, num(out, 'netExistingGroupDelta'), 'Existing-group adds need a quote');
        System.assertEquals(1, num(out, 'projectedTotal'));
    }
}
