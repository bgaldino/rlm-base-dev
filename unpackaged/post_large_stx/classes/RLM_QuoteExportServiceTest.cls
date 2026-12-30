@IsTest
private class RLM_QuoteExportServiceTest {
    private class Fixture {
        Quote quoteRow;
        Product2 product;
        ProductSellingModel sellingModel;
        PricebookEntry pbe;
    }

    private static Quote createQuote(String name) {
        Account account = new Account(Name = name + ' Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = name + ' Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = name,
            OpportunityId = opportunity.Id,
            Pricebook2Id = Test.getStandardPricebookId(),
            Status = 'Draft'
        );
        insert quoteRow;
        return quoteRow;
    }

    private static Fixture createFixture(String suffix) {
        Fixture fixture = new Fixture();
        fixture.quoteRow = createQuote('Quote Export ' + suffix);
        fixture.product = new Product2(
            Name = 'Export Product ' + suffix,
            ProductCode = 'EXPORT-' + suffix,
            IsActive = true
        );
        insert fixture.product;
        fixture.sellingModel = new ProductSellingModel(
            Name = 'Export One Time ' + suffix,
            SellingModelType = 'OneTime',
            Status = 'Active'
        );
        insert fixture.sellingModel;
        insert new ProductSellingModelOption(
            Product2Id = fixture.product.Id,
            ProductSellingModelId = fixture.sellingModel.Id,
            IsDefault = true
        );
        fixture.pbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = fixture.product.Id,
            ProductSellingModelId = fixture.sellingModel.Id,
            UnitPrice = 25,
            IsActive = true
        );
        insert fixture.pbe;
        return fixture;
    }

    private static QuoteLineItem addLine(
        Fixture fixture,
        Id groupId,
        Decimal quantity,
        Integer sortOrder
    ) {
        QuoteLineItem line = new QuoteLineItem(
            QuoteId = fixture.quoteRow.Id,
            QuoteLineGroupId = groupId,
            Product2Id = fixture.product.Id,
            PricebookEntryId = fixture.pbe.Id,
            Quantity = quantity,
            UnitPrice = fixture.pbe.UnitPrice,
            SortOrder = sortOrder
        );
        insert line;
        return line;
    }

    private static Map<String, Object> parse(String jsonValue) {
        return (Map<String, Object>) JSON.deserializeUntyped(jsonValue);
    }

    @IsTest
    static void completeExportCreatesExactFileAndPreservesEmptyLeaf() {
        Fixture fixture = createFixture('CSV');
        fixture.product.ProductCode = 'EXPORT,"CSV"';
        update fixture.product;
        QuoteLineGroup root = new QuoteLineGroup(
            QuoteId = fixture.quoteRow.Id,
            Name = 'Region, "West"',
            SortOrder = 1
        );
        QuoteLineGroup emptyRoot = new QuoteLineGroup(
            QuoteId = fixture.quoteRow.Id,
            Name = 'Empty Region',
            SortOrder = 2
        );
        insert new List<QuoteLineGroup>{ root, emptyRoot };
        QuoteLineGroup leaf = new QuoteLineGroup(
            QuoteId = fixture.quoteRow.Id,
            ParentQuoteLineGroupId = root.Id,
            Name = 'Floor 1',
            SortOrder = 1
        );
        insert leaf;
        addLine(fixture, leaf.Id, 2, 1);

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        System.assertEquals(true, started.get('success'));
        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        System.assertEquals(true, status.get('completed'));
        System.assertEquals(false, status.get('failed'));
        Id versionId = Id.valueOf(String.valueOf(status.get('contentVersionId')));
        ContentVersion versionRow = [
            SELECT ContentDocumentId, PathOnClient, VersionData
            FROM ContentVersion
            WHERE Id = :versionId
        ];
        ContentDocumentLink quoteLink = [
            SELECT ShareType, Visibility
            FROM ContentDocumentLink
            WHERE LinkedEntityId = :fixture.quoteRow.Id
            AND ContentDocumentId = :versionRow.ContentDocumentId
            LIMIT 1
        ];
        String csv = versionRow.VersionData.toString();
        System.assert(
            csv.startsWith(
                'Group 1,Group 2,Group 3,Group 4,Group 5,Bundle Product,Product,' +
                'Selling Model Type,Pricing Term,Pricing Term Unit,Quantity,Pricing Term Count\r\n'
            )
        );
        System.assert(
            csv.contains(
                '"Region, ""West""",Floor 1,,,,,"EXPORT,""CSV""",OneTime,,,2,'
            )
        );
        System.assert(csv.contains('Empty Region,,,,,,,,,,,'));
        System.assertEquals(
            1,
            [
                SELECT COUNT()
                FROM ContentDocumentLink
                WHERE LinkedEntityId = :fixture.quoteRow.Id
                AND ContentDocumentId = :versionRow.ContentDocumentId
            ]
        );
        System.assertEquals('V', quoteLink.ShareType);
        System.assertEquals('AllUsers', quoteLink.Visibility);
        Map<String, Object> summary =
            (Map<String, Object>) status.get('summary');
        System.assertEquals(3, summary.get('groupCount'));
        System.assertEquals(1, summary.get('emptyGroupCount'));
        System.assertEquals(1, summary.get('exportedRootCount'));
    }

    @IsTest
    static void duplicateUngroupedRootsRemainSeparateAndOrdered() {
        Fixture fixture = createFixture('DUPLICATE');
        addLine(fixture, null, 1, 2);
        addLine(fixture, null, 3, 1);

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        ContentVersion fileRow = [
            SELECT VersionData
            FROM ContentVersion
            WHERE Id = :Id.valueOf(
                String.valueOf(status.get('contentVersionId'))
            )
        ];
        List<String> rows = fileRow.VersionData.toString().split('\r\n');
        System.assertEquals(3, rows.size());
        System.assertEquals(
            ',,,,,,EXPORT-DUPLICATE,OneTime,,,3,',
            rows[1]
        );
        System.assertEquals(
            ',,,,,,EXPORT-DUPLICATE,OneTime,,,1,',
            rows[2]
        );
    }

    @IsTest
    static void emptyQuoteFailsWithoutCreatingRunOrFile() {
        Quote quoteRow = createQuote('Empty Quote Export');

        Test.startTest();
        Map<String, Object> result = parse(
            RLM_QuoteExportService.startExport(quoteRow.Id)
        );
        Test.stopTest();

        System.assertEquals(false, result.get('success'));
        System.assert(
            String.valueOf(result.get('errorMessage')).contains(
                'no product roots'
            )
        );
        System.assertEquals(
            0,
            [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WHERE RLM_Mode__c = 'EXPORT']
        );
        System.assertEquals(
            0,
            [
                SELECT COUNT()
                FROM ContentVersion
                WHERE Title LIKE 'quote-export-%'
            ]
        );
    }

    @IsTest
    static void productOnNonLeafGroupFailsAtomically() {
        Fixture fixture = createFixture('NONLEAF');
        QuoteLineGroup root = new QuoteLineGroup(
            QuoteId = fixture.quoteRow.Id,
            Name = 'Root',
            SortOrder = 1
        );
        insert root;
        insert new QuoteLineGroup(
            QuoteId = fixture.quoteRow.Id,
            ParentQuoteLineGroupId = root.Id,
            Name = 'Child',
            SortOrder = 1
        );
        addLine(fixture, root.Id, 1, 1);

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        System.assertEquals(true, status.get('failed'));
        System.assert(
            String.valueOf(status.get('errorMessage')).contains(
                'child groups'
            )
        );
        System.assertEquals(null, status.get('contentVersionId'));
        System.assertEquals(
            0,
            [
                SELECT COUNT()
                FROM ContentVersion
                WHERE Title LIKE 'quote-export-%'
            ]
        );
    }

    @IsTest
    static void quantityValidationPreservesPositiveDecimals() {
        System.assert(
            RLM_QuoteExportService.isPositiveQuantity(1.5)
        );
        System.assert(
            !RLM_QuoteExportService.isPositiveQuantity(0)
        );
    }

    @IsTest
    static void hierarchyBeyondFiveLevelsFailsWithoutFile() {
        Fixture fixture = createFixture('DEPTH');
        Id parentId;
        for (Integer depth = 1; depth <= 6; depth++) {
            QuoteLineGroup groupRow = new QuoteLineGroup(
                QuoteId = fixture.quoteRow.Id,
                ParentQuoteLineGroupId = parentId,
                Name = 'Depth ' + depth,
                SortOrder = depth
            );
            insert groupRow;
            parentId = groupRow.Id;
        }
        addLine(fixture, parentId, 1, 1);

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        System.assertEquals(true, status.get('failed'));
        System.assert(
            String.valueOf(status.get('errorMessage')).contains(
                'exceeds the five'
            )
        );
        System.assertEquals(null, status.get('contentVersionId'));
    }

    @IsTest
    static void importerIncompatibleIdentifierLineBreakIsRejected() {
        try {
            RLM_QuoteExportService.validateCsvIdentity(
                'EXPORT\nLINEBREAK',
                'Product identifier'
            );
            System.assert(false, 'Expected line-break rejection.');
        } catch (RLM_QuoteExportService.QuoteExportException expectedError) {
            System.assert(expectedError.getMessage().contains('line break'));
        }
    }

    @IsTest
    static void uniqueProductNameFallbackCompletes() {
        Fixture fixture = createFixture('NAME-FALLBACK');
        fixture.product.ProductCode = null;
        update fixture.product;
        addLine(fixture, null, 4, 1);

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        System.assertEquals(true, status.get('completed'));
        ContentVersion versionRow = [
            SELECT VersionData
            FROM ContentVersion
            WHERE Id = :Id.valueOf(
                String.valueOf(status.get('contentVersionId'))
            )
        ];
        System.assert(
            versionRow.VersionData.toString().contains(
                ',Export Product NAME-FALLBACK,OneTime,,,4,'
            )
        );
    }

    @IsTest
    static void multipleSellingModelsExportExactSourceSemantics() {
        Fixture fixture = createFixture('SELLING-MODEL');
        ProductSellingModel alternateModel = new ProductSellingModel(
            Name = 'Export Evergreen',
            SellingModelType = 'Evergreen',
            PricingTerm = 1,
            PricingTermUnit = 'Months',
            Status = 'Active'
        );
        insert alternateModel;
        insert new ProductSellingModelOption(
            Product2Id = fixture.product.Id,
            ProductSellingModelId = alternateModel.Id,
            IsDefault = false
        );
        insert new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = fixture.product.Id,
            ProductSellingModelId = alternateModel.Id,
            UnitPrice = 30,
            IsActive = true
        );
        addLine(fixture, null, 1, 1);

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        System.assertEquals(true, status.get('completed'));
        ContentVersion versionRow = [
            SELECT VersionData
            FROM ContentVersion
            WHERE Id = :Id.valueOf(
                String.valueOf(status.get('contentVersionId'))
            )
        ];
        System.assert(
            versionRow.VersionData.toString().contains(
                ',EXPORT-SELLING-MODEL,OneTime,,,1,'
            )
        );
    }

    @IsTest
    static void termedRootExportsItsTermAndUnit() {
        Fixture fixture = createFixture('TERMED');
        ProductSellingModel termedModel = new ProductSellingModel(
            Name = 'Export Evergreen Termed',
            SellingModelType = 'Evergreen',
            PricingTerm = 1,
            PricingTermUnit = 'Months',
            Status = 'Active'
        );
        insert termedModel;
        insert new ProductSellingModelOption(
            Product2Id = fixture.product.Id,
            ProductSellingModelId = termedModel.Id,
            IsDefault = false
        );
        PricebookEntry termedPbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = fixture.product.Id,
            ProductSellingModelId = termedModel.Id,
            UnitPrice = 30,
            IsActive = true
        );
        insert termedPbe;
        insert new QuoteLineItem(
            QuoteId = fixture.quoteRow.Id,
            Product2Id = fixture.product.Id,
            PricebookEntryId = termedPbe.Id,
            Quantity = 2,
            UnitPrice = termedPbe.UnitPrice,
            BillingFrequency = 'Monthly',
            SortOrder = 1
        );

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        System.assertEquals(true, status.get('completed'), JSON.serialize(status));
        ContentVersion versionRow = [
            SELECT VersionData
            FROM ContentVersion
            WHERE Id = :Id.valueOf(
                String.valueOf(status.get('contentVersionId'))
            )
        ];
        List<String> rows = versionRow.VersionData.toString().split('\r\n');
        System.assertEquals(2, rows.size());
        System.assertEquals(',,,,,,EXPORT-TERMED,Evergreen,1,Months,2,', rows[1]);
    }

    @IsTest
    static void aTermDefinedLineExportsItsLengthExactlyAsStored() {
        System.assertEquals('1.5', RLM_QuoteExportService.lengthCell('TermDefined', 'Annual', 1.5));
        System.assertEquals('3', RLM_QuoteExportService.lengthCell('TermDefined', 'Annual', 3.000));
        System.assertEquals(
            '2.392857142857143',
            RLM_QuoteExportService.lengthCell('TermDefined', 'Annual', 2.392857142857143),
            'not rounded'
        );
        System.assertEquals(
            '1.2486338797814207',
            RLM_QuoteExportService.lengthCell('TermDefined', 'Annual', 1.2486338797814207)
        );
    }

    @IsTest
    static void onlyATermDefinedLineWithALengthCarriesOne() {
        System.assertEquals(null, RLM_QuoteExportService.lengthCell('OneTime', 'Annual', 1), 'one-time');
        System.assertEquals(null, RLM_QuoteExportService.lengthCell('Evergreen', 'Annual', 1), 'evergreen');
        System.assertEquals(null, RLM_QuoteExportService.lengthCell(null, 'Annual', 1), 'no selling model');
        System.assertEquals(null, RLM_QuoteExportService.lengthCell('TermDefined', 'Annual', null), 'no count');
        System.assertEquals(null, RLM_QuoteExportService.lengthCell('TermDefined', 'Days', 3), 'a unit the import does not date by');
        System.assertEquals(null, RLM_QuoteExportService.lengthCell('TermDefined', null, 3), 'no unit');
        System.assertEquals(null, RLM_QuoteExportService.lengthCell('TermDefined', 'Annual', 0), 'zero');
    }

    @IsTest
    static void finishedJobWithoutARecordedEndIsReportedFailed() {
        Fixture fixture = createFixture('UNRECORDED');
        addLine(fixture, null, 1, 1);

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        Id runId = Id.valueOf(String.valueOf(started.get('runId')));
        Map<String, Object> done = parse(RLM_QuoteExportService.getExportStatus(runId));
        System.assertEquals(true, done.get('completed'), JSON.serialize(done));
        System.assertEquals(
            true,
            parse(RLM_QuoteExportService.getExportStatus(runId)).get('completed'),
            'A completed run must not be overwritten once its job reads Completed.'
        );

        update as system new RLM_Setup_Quote_Run__c(
            Id = runId,
            RLM_Status__c = 'ExportGenerating'
        );
        RLM_QuoteExportService.getExportStatus(runId);
        Map<String, Object> reread = parse(RLM_QuoteExportService.getExportStatus(runId));
        System.assertEquals(true, reread.get('failed'), JSON.serialize(reread));
    }

    @IsTest
    static void invalidIdsAreRefusedWithAFixedMessage() {
        for (String badId : new List<String>{ null, '', 'not-an-id' }) {
            Map<String, Object> started = parse(RLM_QuoteExportService.startExport(badId));
            System.assertEquals(false, started.get('success'), JSON.serialize(started));
            System.assertEquals(
                'A valid Quote or export request id is required.',
                started.get('errorMessage')
            );
            Map<String, Object> status = parse(RLM_QuoteExportService.getExportStatus(badId));
            System.assertEquals(false, status.get('success'), JSON.serialize(status));
            System.assertEquals(
                'A valid Quote or export request id is required.',
                status.get('errorMessage')
            );
        }
    }

    @IsTest
    static void startRefusesAQuoteOverTheRecordBudget() {
        Fixture fixture = createFixture('BUDGET-START');
        addLine(fixture, null, 1, 1);
        Integer minimum = RLM_QuoteExportService.minimumJobQueryRows(0, 1, 1);

        RLM_QuoteExportService.queryRowLimitOverride = minimum - 1;
        Map<String, Object> refused = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        System.assertEquals(false, refused.get('success'), JSON.serialize(refused));
        System.assert(
            String.valueOf(refused.get('errorMessage')).contains('too large to export'),
            JSON.serialize(refused)
        );
        System.assertEquals(
            0,
            [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WHERE RLM_Mode__c = 'EXPORT' WITH SYSTEM_MODE]
        );

        RLM_QuoteExportService.queryRowLimitOverride = minimum;
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        System.assertEquals(true, started.get('success'), JSON.serialize(started));
    }

    @IsTest
    static void jobFailsWithoutAFileWhenTooFewRecordsAreLeft() {
        Fixture fixture = createFixture('BUDGET-JOB');
        addLine(fixture, null, 1, 1);
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        System.assertEquals(true, started.get('success'), JSON.serialize(started));
        Id runId = Id.valueOf(String.valueOf(started.get('runId')));

        // The job's reads before the guard use some of this, so the guard cannot pass.
        RLM_QuoteExportService.queryRowLimitOverride = Limits.getQueryRows() + 50;
        RLM_QuoteExportService.generateExport(runId);

        RLM_Setup_Quote_Run__c run = [
            SELECT RLM_Status__c, RLM_Last_Error__c
            FROM RLM_Setup_Quote_Run__c
            WHERE Id = :runId
            WITH SYSTEM_MODE
        ];
        System.assertEquals('Failed', run.RLM_Status__c);
        System.assert(run.RLM_Last_Error__c.contains('too large to export'), run.RLM_Last_Error__c);
        System.assertEquals(
            0,
            [SELECT COUNT() FROM ContentDocumentLink WHERE LinkedEntityId = :fixture.quoteRow.Id]
        );
    }

    @IsTest
    static void jobReadsNoMoreRecordsThanTheStartMinimum() {
        Fixture fixture = createFixture('BUDGET-MEASURE');
        QuoteLineGroup groupRow = new QuoteLineGroup(
            QuoteId = fixture.quoteRow.Id,
            Name = 'Budget Group',
            SortOrder = 1
        );
        insert groupRow;
        addLine(fixture, groupRow.Id, 1, 1);
        addLine(fixture, groupRow.Id, 2, 2);
        Product2 secondProduct = new Product2(
            Name = 'Export Product BUDGET-SECOND',
            ProductCode = 'EXPORT-BUDGET-SECOND',
            IsActive = true
        );
        insert secondProduct;
        insert new ProductSellingModelOption(
            Product2Id = secondProduct.Id,
            ProductSellingModelId = fixture.sellingModel.Id,
            IsDefault = true
        );
        PricebookEntry secondPbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = secondProduct.Id,
            ProductSellingModelId = fixture.sellingModel.Id,
            UnitPrice = 30,
            IsActive = true
        );
        insert secondPbe;
        insert new QuoteLineItem(
            QuoteId = fixture.quoteRow.Id,
            QuoteLineGroupId = groupRow.Id,
            Product2Id = secondProduct.Id,
            PricebookEntryId = secondPbe.Id,
            Quantity = 3,
            UnitPrice = secondPbe.UnitPrice,
            SortOrder = 3
        );
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Id runId = Id.valueOf(String.valueOf(started.get('runId')));

        Integer before = Limits.getQueryRows();
        RLM_QuoteExportService.generateExport(runId);
        Integer used = Limits.getQueryRows() - before;

        Map<String, Object> status = parse(RLM_QuoteExportService.getExportStatus(runId));
        System.assertEquals(true, status.get('completed'), JSON.serialize(status));
        // Two products, each with one code and one entry: the start minimum is the whole job.
        System.assert(
            used <= RLM_QuoteExportService.minimumJobQueryRows(1, 3, 2),
            'The job read ' + used + ' records.'
        );
    }

    @IsTest
    static void activeSetUpQuoteRunBlocksTheExport() {
        Fixture fixture = createFixture('ACTIVE-RUN');
        addLine(fixture, null, 1, 1);
        insert as system new RLM_Setup_Quote_Run__c(
            RLM_Quote_Id__c = String.valueOf(fixture.quoteRow.Id),
            RLM_Mode__c = 'CSV',
            RLM_Status__c = RLM_SetUpQuoteRunStore.WAITING,
            RLM_Current_Batch__c = 1,
            RLM_Started_At__c = System.now()
        );

        Test.startTest();
        Map<String, Object> result = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        System.assertEquals(false, result.get('success'));
        System.assert(
            String.valueOf(result.get('errorMessage')).contains('still adding lines'),
            JSON.serialize(result)
        );
        System.assertEquals(
            0,
            [SELECT COUNT() FROM RLM_Setup_Quote_Run__c WHERE RLM_Mode__c = 'EXPORT' WITH SYSTEM_MODE]
        );
    }

    @IsTest
    static void importerProductCodePrecedenceMismatchFails() {
        Quote quoteRow = createQuote('Ambiguous Quote Export');
        Product2 source = new Product2(
            Name = 'EXPORT-COLLISION',
            IsActive = true
        );
        Product2 codeWinner = new Product2(
            Name = 'Different Product',
            ProductCode = 'EXPORT-COLLISION',
            IsActive = true
        );
        insert new List<Product2>{ source, codeWinner };
        PricebookEntry sourcePbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = source.Id,
            UnitPrice = 10,
            IsActive = true
        );
        PricebookEntry otherPbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = codeWinner.Id,
            UnitPrice = 20,
            IsActive = true
        );
        insert new List<PricebookEntry>{ sourcePbe, otherPbe };
        insert new QuoteLineItem(
            QuoteId = quoteRow.Id,
            Product2Id = source.Id,
            PricebookEntryId = sourcePbe.Id,
            Quantity = 1,
            UnitPrice = 10
        );

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(quoteRow.Id)
        );
        Test.stopTest();

        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        System.assertEquals(true, status.get('failed'));
        System.assert(
            String.valueOf(status.get('errorMessage')).contains(
                'missing or ambiguous'
            )
        );
    }

    @IsTest
    static void normalizedSiblingCollisionFails() {
        Fixture fixture = createFixture('GROUP-COLLISION');
        QuoteLineGroup first = new QuoteLineGroup(
            QuoteId = fixture.quoteRow.Id,
            Name = 'Sales West',
            SortOrder = 1
        );
        QuoteLineGroup second = new QuoteLineGroup(
            QuoteId = fixture.quoteRow.Id,
            Name = 'SalesWest',
            SortOrder = 2
        );
        insert new List<QuoteLineGroup>{ first, second };
        addLine(fixture, first.Id, 1, 1);

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        System.assertEquals(true, status.get('failed'));
        System.assert(
            String.valueOf(status.get('errorMessage')).contains(
                'same CSV path'
            )
        );
    }

    @IsTest
    static void snapshotComparisonDetectsEveryMutationWatermark() {
        RLM_QuoteExportService.Snapshot expected =
            new RLM_QuoteExportService.Snapshot();
        expected.quoteLastModified = System.now();
        expected.groupCount = 1;
        expected.groupLastModified = System.now();
        expected.physicalLineCount = 2;
        expected.rootLineCount = 1;
        expected.lineLastModified = System.now();
        RLM_QuoteExportService.Snapshot changed =
            (RLM_QuoteExportService.Snapshot) JSON.deserialize(
                JSON.serialize(expected),
                RLM_QuoteExportService.Snapshot.class
            );
        changed.physicalLineCount = 3;

        try {
            RLM_QuoteExportService.assertSnapshotUnchanged(expected, changed);
            System.assert(false, 'Expected snapshot mismatch.');
        } catch (RLM_QuoteExportService.QuoteExportException expectedError) {
            System.assert(
                expectedError.getMessage().contains('Quote changed')
            );
        }
    }

    @IsTest
    static void csvEscapingIsRfcCompatible() {
        System.assertEquals(
            '"A,""B"""',
            RLM_QuoteExportService.escapeCsv('A,"B"')
        );
        System.assertEquals(
            'plain',
            RLM_QuoteExportService.escapeCsv('plain')
        );
        System.assertEquals('', RLM_QuoteExportService.escapeCsv(null));
    }

    @IsTest
    static void entriesInOtherCurrenciesDoNotBlockTheExport() {
        // Only a multi-currency org with a second active currency has such entries.
        if (!UserInfo.isMultiCurrencyOrganization()) {
            return;
        }
        String defaultCurrency = UserInfo.getDefaultCurrency();
        List<SObject> otherCurrencies = Database.query(
            'SELECT IsoCode FROM CurrencyType WHERE IsActive = true AND IsoCode != :defaultCurrency LIMIT 1'
        );
        if (otherCurrencies.isEmpty()) {
            return;
        }
        Fixture fixture = createFixture('CURRENCY');
        PricebookEntry otherEntry = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = fixture.product.Id,
            ProductSellingModelId = fixture.sellingModel.Id,
            UnitPrice = 30,
            IsActive = true
        );
        otherEntry.put('CurrencyIsoCode', String.valueOf(otherCurrencies[0].get('IsoCode')));
        insert otherEntry;
        addLine(fixture, null, 2, 1);

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        System.assertEquals(true, status.get('completed'), JSON.serialize(status));
    }

    @IsTest
    static void terminalCleanupLeavesTheExportedFile() {
        Fixture fixture = createFixture('CLEANUP');
        addLine(fixture, null, 1, 1);

        Test.startTest();
        Map<String, Object> started = parse(
            RLM_QuoteExportService.startExport(fixture.quoteRow.Id)
        );
        Test.stopTest();

        Map<String, Object> status = parse(
            RLM_QuoteExportService.getExportStatus(
                String.valueOf(started.get('runId'))
            )
        );
        System.assertEquals(true, status.get('completed'));
        Id versionId = Id.valueOf(String.valueOf(status.get('contentVersionId')));
        System.assertEquals(
            null,
            [
                SELECT RLM_Payload_Content_Version_Id__c
                FROM RLM_Setup_Quote_Run__c
                WHERE Id = :String.valueOf(started.get('runId'))
                WITH SYSTEM_MODE
            ][0].RLM_Payload_Content_Version_Id__c
        );

        RLM_SetUpQuoteAsyncService.cleanupTerminalStorage();

        System.assertEquals(
            1,
            [SELECT COUNT() FROM ContentVersion WHERE Id = :versionId]
        );
    }
}
