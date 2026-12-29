@IsTest
private class RLM_PSTCreatePayloadAndRunTest {
    private static final Decimal ENTRY_PRICE = 123.45;

    private static PricebookEntry insertEntry(String code) {
        Product2 product = new Product2(Name = code, ProductCode = code, IsActive = true);
        insert product;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = product.Id,
            UnitPrice = ENTRY_PRICE,
            IsActive = true
        );
        insert pbe;
        return pbe;
    }

    /** The products one role reads for a named entry, as the builder reads them. */
    private static List<Map<String, Object>> namedProducts(PricebookEntry pbe, Integer count) {
        RLM_PSTCreatePayloadAndRun.specifiedOneTimeIds = new Map<String, Object>{ String.valueOf(pbe.Id) => count };
        RLM_PSTCreatePayloadAndRun.CURRENCY_CODE = null;
        return RLM_PSTCreatePayloadAndRun.getOneTimeProducts();
    }

    @IsTest
    static void everyLineIsPricedAtItsEntrysUnitPriceNotAConstant() {
        PricebookEntry pbe = insertEntry('PST-PRICE');
        List<Map<String, Object>> products = namedProducts(pbe, 2);
        System.assertEquals(1, products.size());

        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(
            true, false, false, products, RLM_PSTCreatePayloadAndRun.ONE_TIME_LINE_QUANTITY, false
        );

        System.assertEquals(1, fields.size());
        System.assertEquals(ENTRY_PRICE, (Decimal) fields[0].get('UnitPrice'));
        System.assertEquals(pbe.Id, (Id) fields[0].get('PricebookEntryId'));
        System.assertEquals(pbe.Product2Id, (Id) fields[0].get('Product2Id'));
        System.assertEquals(2, fields[0].get('QuantityToAdd'));
        System.assertEquals('@{refHeader.id}', fields[0].get('QuoteId'));
    }

    @IsTest
    static void theRolesKeepTheirDocumentedFixedQuantities() {
        PricebookEntry pbe = insertEntry('PST-QTY');
        List<Map<String, Object>> products = namedProducts(pbe, 1);
        System.assertEquals(2, RLM_PSTCreatePayloadAndRun.ONE_TIME_LINE_QUANTITY);
        System.assertEquals(5, RLM_PSTCreatePayloadAndRun.TERMED_LINE_QUANTITY);
        System.assertEquals(1, RLM_PSTCreatePayloadAndRun.BUNDLE_LINE_QUANTITY);
        System.assertEquals(15, RLM_PSTCreatePayloadAndRun.EVERGREEN_LINE_QUANTITY);

        Map<Integer, Boolean> termedByQuantity = new Map<Integer, Boolean>{
            RLM_PSTCreatePayloadAndRun.ONE_TIME_LINE_QUANTITY => false,
            RLM_PSTCreatePayloadAndRun.TERMED_LINE_QUANTITY => true
        };
        for (Integer quantity : termedByQuantity.keySet()) {
            List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(
                true, termedByQuantity.get(quantity), false, products, quantity, false
            );
            System.assertEquals(quantity, fields[0].get('Quantity'));
            // The price does not depend on the role.
            System.assertEquals(ENTRY_PRICE, (Decimal) fields[0].get('UnitPrice'));
        }
    }

    @IsTest
    static void theGraphHoldsTheHeaderAndOneLinePerRequestedUnit() {
        PricebookEntry pbe = insertEntry('PST-GRAPH');
        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId('0Q0000000000001CAA')
            .withOneTimeIds(new Map<String, Object>{ String.valueOf(pbe.Id) => 3 })
            .build();

        List<RevSalesTrxn.RecordWithReferenceRequest> records =
            RLM_PSTCreatePayloadAndRun.buildRecords(request);

        // The header, then three one-time lines; no other role names an entry, so none adds lines.
        System.assertEquals(4, records.size());
        System.assertEquals(
            ENTRY_PRICE,
            (Decimal) RLM_PSTCreatePayloadAndRun.ONE_TIME_PRODUCTS[0].get('UnitPrice')
        );
        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.TERMED_PRODUCTS.size());
        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.EVERGREEN_PRODUCTS.size());
        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.BUNDLE_PRODUCTS.size());
    }

    @IsTest
    static void aRequestWithoutAHeaderIsRefused() {
        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .build();
        try {
            RLM_PSTCreatePayloadAndRun.buildRecords(request);
            System.assert(false, 'Expected a request with no header to be refused.');
        } catch (RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException expected) {
            System.assert(expected.getMessage().contains('header id'), expected.getMessage());
        }
    }

    // -------------------------------------------------------------------------
    // Fixtures
    // -------------------------------------------------------------------------

    private static final String HEADER_ID = '0Q0000000000001CAA';

    private static Map<String, Object> productMap(String term) {
        return new Map<String, Object>{
            'PricebookEntryId' => '01u000000000001AAA',
            'Product2Id' => '01t000000000001AAA',
            'UnitPrice' => 50.5,
            'PricingTermUnit' => term,
            'QuantityToAdd' => 2
        };
    }

    private static void resetState() {
        RLM_PSTCreatePayloadAndRun.specifiedOneTimeIds = null;
        RLM_PSTCreatePayloadAndRun.specifiedTermedIds = null;
        RLM_PSTCreatePayloadAndRun.specifiedEvergreenIds = null;
        RLM_PSTCreatePayloadAndRun.specifiedBundleIds = null;
        RLM_PSTCreatePayloadAndRun.CURRENCY_CODE = null;
    }

    private static Map<String, Object> idMap(PricebookEntry pbe, Integer count) {
        return new Map<String, Object>{ String.valueOf(pbe.Id) => count };
    }

    // -------------------------------------------------------------------------
    // createProductFields by role and header type
    // -------------------------------------------------------------------------

    @IsTest
    static void aTermedQuoteLineCarriesItsTermDatesAndBillingFrequency() {
        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(
            true, true, false, new List<Map<String, Object>>{ productMap('Months'), productMap('Annual') }, 5, true
        );

        System.assertEquals(2, fields.size());
        System.assertEquals('Monthly', fields[0].get('BillingFrequency'));
        System.assertEquals('Annual', fields[1].get('BillingFrequency'));
        System.assertEquals('Anniversary', fields[0].get('PeriodBoundary'));
        String start = (String) fields[0].get('StartDate');
        String finish = (String) fields[0].get('EndDate');
        System.assertEquals(
            Datetime.newInstanceGmt(Date.today(), Time.newInstance(0, 0, 0, 0)).formatGmt('yyyy-MM-dd\'T\'HH:mm:ss.SSS\'Z\''),
            start
        );
        System.assertEquals(
            Datetime.newInstanceGmt(Date.today().addYears(1), Time.newInstance(0, 0, 0, 0))
                .formatGmt('yyyy-MM-dd\'T\'HH:mm:ss.SSS\'Z\''),
            finish
        );
        // Random products carry no per-line add count.
        System.assertEquals(false, fields[0].containsKey('QuantityToAdd'));
    }

    @IsTest
    static void anEvergreenQuoteLineHasAStartDateButNoEndDate() {
        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(
            true, false, true, new List<Map<String, Object>>{ productMap('Quarterly') }, 15, false
        );

        System.assertEquals('Quarterly', fields[0].get('BillingFrequency'));
        System.assertEquals('Anniversary', fields[0].get('PeriodBoundary'));
        System.assert(fields[0].containsKey('StartDate'));
        System.assertEquals(false, fields[0].containsKey('EndDate'));
        System.assertEquals(2, fields[0].get('QuantityToAdd'));
    }

    @IsTest
    static void aOneTimeQuoteLineHasNoTermFields() {
        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(
            true, false, false, new List<Map<String, Object>>{ productMap(null) }, 2, true
        );

        for (String key : new List<String>{ 'StartDate', 'EndDate', 'PeriodBoundary', 'BillingFrequency' }) {
            System.assertEquals(false, fields[0].containsKey(key), key);
        }
    }

    @IsTest
    static void anUnmappedTermUnitLeavesTheBillingFrequencyEmpty() {
        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(
            true, true, false, new List<Map<String, Object>>{ productMap('Fortnights'), productMap(null) }, 5, true
        );

        System.assertEquals(null, fields[0].get('BillingFrequency'));
        System.assertEquals(null, fields[1].get('BillingFrequency'));
    }

    @IsTest
    static void orderLinesPointAtTheOrderHeaderAndOnlyTermedAndEvergreenGetABoundary() {
        List<Map<String, Object>> products = new List<Map<String, Object>>{ productMap('Months') };

        Map<String, Object> oneTime = RLM_PSTCreatePayloadAndRun.createProductFields(false, false, false, products, 2, true)[0];
        Map<String, Object> termed = RLM_PSTCreatePayloadAndRun.createProductFields(false, true, false, products, 5, true)[0];
        Map<String, Object> evergreen = RLM_PSTCreatePayloadAndRun.createProductFields(false, false, true, products, 15, true)[0];

        for (Map<String, Object> line : new List<Map<String, Object>>{ oneTime, termed, evergreen }) {
            System.assertEquals('@{refHeader.id}', line.get('OrderId'));
            System.assertEquals(false, line.containsKey('QuoteId'));
            System.assertEquals(false, line.containsKey('BillingFrequency'));
            System.assertEquals(false, line.containsKey('StartDate'));
        }
        System.assertEquals(false, oneTime.containsKey('PeriodBoundary'));
        System.assertEquals('Anniversary', termed.get('PeriodBoundary'));
        System.assertEquals('Anniversary', evergreen.get('PeriodBoundary'));
    }

    // -------------------------------------------------------------------------
    // Line and group records
    // -------------------------------------------------------------------------

    @IsTest
    static void namedLinesAreAddedOncePerRequestedUnitWithoutTheAddCount() {
        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(
            true, false, false, new List<Map<String, Object>>{ productMap(null), productMap(null) }, 2, false
        );
        List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();

        List<String> refs = RLM_PSTCreatePayloadAndRun.addLineItems(records, 'refOneTime', fields, 99, true, false);

        System.assertEquals(4, records.size(), 'Two products x QuantityToAdd 2; the count argument is ignored');
        System.assertEquals(
            new List<String>{ '@{refOneTime0.id}', '@{refOneTime1.id}', '@{refOneTime2.id}', '@{refOneTime3.id}' },
            refs
        );
    }

    @IsTest
    static void randomLinesAreAddedOncePerRequestedCount() {
        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(
            false, false, false, new List<Map<String, Object>>{ productMap(null) }, 2, true
        );
        List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();

        List<String> refs = RLM_PSTCreatePayloadAndRun.addLineItems(records, 'refBundle', fields, 3, false, true);

        System.assertEquals(3, records.size());
        System.assertEquals(
            new List<String>{ '@{refBundle0.id}', '@{refBundle1.id}', '@{refBundle2.id}' },
            refs
        );
    }

    @IsTest
    static void flatGroupsReturnOneReferencePerGroupInOrder() {
        List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();

        List<String> refs = RLM_PSTCreatePayloadAndRun.addGroups(records, 'refGroup', '@{refHeader.id}', 'Group', 3, true, false);

        System.assertEquals(3, records.size());
        System.assertEquals(new List<String>{ '@{refGroup1.id}', '@{refGroup2.id}', '@{refGroup3.id}' }, refs);
    }

    @IsTest
    static void nestedGroupsCreateParentsAndChildrenAndReturnOnlyTheChildReferences() {
        for (Boolean isQuote : new List<Boolean>{ true, false }) {
            List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();

            List<String> refs = RLM_PSTCreatePayloadAndRun.addGroups(records, 'refGroup', '@{refHeader.id}', 'Group', 2, isQuote, true);

            System.assertEquals(4, records.size(), 'Two parents then two children');
            System.assertEquals(new List<String>{ '@{refGroup3.id}', '@{refGroup4.id}' }, refs, 'Lines go to the children');
        }
    }

    @IsTest
    static void groupedNamedLinesAreAddedOncePerRequestedUnit() {
        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(
            true, false, false, new List<Map<String, Object>>{ productMap(null) }, 2, false
        );
        List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();

        List<String> refs = RLM_PSTCreatePayloadAndRun.addGroupsToQuoteLineItems(
            records, new List<String>{ '@{refGroup1.id}' }, 'refOneTime', fields, 99, true, false
        );

        System.assertEquals(2, records.size());
        System.assertEquals(new List<String>{ '@{refOneTime0.id}', '@{refOneTime1.id}' }, refs);
    }

    @IsTest
    static void groupedRandomLinesAreAddedOncePerRequestedCountForOrdersToo() {
        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(
            false, false, false, new List<Map<String, Object>>{ productMap(null) }, 2, true
        );
        List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();

        List<String> refs = RLM_PSTCreatePayloadAndRun.addGroupsToQuoteLineItems(
            records, new List<String>{ '@{refGroup1.id}', '@{refGroup2.id}' }, 'refTermed', fields, 4, false, true
        );

        System.assertEquals(4, records.size());
        System.assertEquals(4, refs.size());
        System.assertEquals('@{refTermed3.id}', refs[3]);
    }

    @IsTest
    static void groupedLinesWithoutGroupsAddNothing() {
        List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        List<Map<String, Object>> fields = new List<Map<String, Object>>{ productMap(null) };

        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.addGroupsToQuoteLineItems(records, null, 'r', fields, 3, true, true).size());
        System.assertEquals(
            0,
            RLM_PSTCreatePayloadAndRun.addGroupsToQuoteLineItems(records, new List<String>(), 'r', fields, 3, true, false).size()
        );
        System.assertEquals(0, records.size());
    }

    @IsTest
    static void oneUpdateRecordIsAddedPerExistingLine() {
        List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();

        RLM_PSTCreatePayloadAndRun.updateLineItems(
            records, new List<String>{ '0QL000000000001GAA', '0QL000000000002GAA' }, 'refLineItem',
            new Map<String, Object>{ 'Quantity' => 9 }, true
        );
        RLM_PSTCreatePayloadAndRun.updateLineItems(
            records, new List<String>{ '802000000000001AAA' }, 'refLineItem', new Map<String, Object>{ 'Quantity' => 9 }, false
        );

        System.assertEquals(3, records.size());
        RLM_PSTCreatePayloadAndRun.updateLineItems(records, new List<String>(), 'refLineItem', null, true);
        System.assertEquals(3, records.size(), 'No lines, nothing to patch');
    }

    @IsTest
    static void aHeaderRecordIsAddedForQuotesAndOrdersWithOrWithoutAProcessingType() {
        for (RLM_PSTAddPayloadRequest.HeaderType headerType : RLM_PSTAddPayloadRequest.HeaderType.values()) {
            List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();
            RLM_PSTCreatePayloadAndRun.createHeader(
                RLM_PSTAddPayloadRequest.builder().withHeaderType(headerType).withHeaderId(HEADER_ID).build(), records
            );
            RLM_PSTCreatePayloadAndRun.createHeader(
                RLM_PSTAddPayloadRequest.builder().withHeaderType(headerType).withHeaderId(HEADER_ID)
                    .withTransactionProcessingType('Standard').build(),
                records
            );
            System.assertEquals(2, records.size(), String.valueOf(headerType));
        }
    }

    // -------------------------------------------------------------------------
    // Product reads
    // -------------------------------------------------------------------------

    @IsTest
    static void namedEntriesAreReadWithTheirAddCountAndNoTypeFilter() {
        resetState();
        PricebookEntry pbe = insertEntry('PST-NAMED');

        List<Map<String, Object>> products = RLM_PSTCreatePayloadAndRun.getProducts(true, 'OneTime', idMap(pbe, 3));

        System.assertEquals(1, products.size(), 'A non-bundle entry named for a bundle role is trusted');
        System.assertEquals(pbe.Id, (Id) products[0].get('PricebookEntryId'));
        System.assertEquals(pbe.Product2Id, (Id) products[0].get('Product2Id'));
        System.assertEquals('PST-NAMED', products[0].get('Name'));
        System.assertEquals(ENTRY_PRICE, (Decimal) products[0].get('UnitPrice'));
        System.assertEquals(3, products[0].get('QuantityToAdd'));
        System.assertEquals(null, products[0].get('PricingTermUnit'), 'No selling model on the entry');
    }

    @IsTest
    static void aCurrencyFilterInTheOrgCurrencyKeepsTheNamedEntry() {
        resetState();
        PricebookEntry pbe = insertEntry('PST-CURRENCY');
        RLM_PSTCreatePayloadAndRun.CURRENCY_CODE = UserInfo.getDefaultCurrency();

        List<Map<String, Object>> products = RLM_PSTCreatePayloadAndRun.getProducts(false, 'OneTime', idMap(pbe, 1));

        System.assertEquals(1, products.size());
    }

    @IsTest
    static void theSampledSetIsEmptyWhenAnotherRoleNamesItsEntries() {
        PricebookEntry pbe = insertEntry('PST-ONLY-NAMED');
        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Order)
            .withHeaderId(HEADER_ID)
            .withTermedIds(idMap(pbe, 2))
            .withTermedCount(2)
            .build();

        List<RevSalesTrxn.RecordWithReferenceRequest> records = RLM_PSTCreatePayloadAndRun.buildRecords(request);

        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.ONE_TIME_PRODUCTS.size(), 'The unnamed role samples nothing');
        System.assertEquals(1, RLM_PSTCreatePayloadAndRun.TERMED_PRODUCTS.size());
        System.assertEquals(
            'Anniversary',
            RLM_PSTCreatePayloadAndRun.createProductFields(
                false, true, false, RLM_PSTCreatePayloadAndRun.TERMED_PRODUCTS, 5, false
            )[0].get('PeriodBoundary')
        );
        System.assertEquals(3, records.size(), 'Order header, then two units of the named termed entry');
    }

    // -------------------------------------------------------------------------
    // Payload assembly
    // -------------------------------------------------------------------------

    @IsTest
    static void theGraphHoldsTheGroupsAndTheNamedLinesPlacedInThem() {
        PricebookEntry one = insertEntry('PST-GROUPED-ONE');
        PricebookEntry two = insertEntry('PST-GROUPED-TWO');
        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId(HEADER_ID)
            .withTransactionProcessingType('Standard')
            .withNumberOfGroups(2)
            .withOneTimeIds(idMap(one, 2))
            .withEvergreenIds(idMap(two, 1))
            .build();

        List<RevSalesTrxn.RecordWithReferenceRequest> records = RLM_PSTCreatePayloadAndRun.buildRecords(request);

        // header + 2 groups + 2 one-time lines + 1 evergreen line
        System.assertEquals(6, records.size());
        System.assertEquals(1, RLM_PSTCreatePayloadAndRun.EVERGREEN_PRODUCTS.size());
        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.BUNDLE_PRODUCTS.size());
    }

    @IsTest
    static void theGraphNestsGroupsWhenAsked() {
        PricebookEntry pbe = insertEntry('PST-NESTED');
        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Order)
            .withHeaderId(HEADER_ID)
            .withNumberOfGroups(2)
            .withNestedGroups(true)
            .withBundleIds(idMap(pbe, 3))
            .build();

        List<RevSalesTrxn.RecordWithReferenceRequest> records = RLM_PSTCreatePayloadAndRun.buildRecords(request);

        // header + 2 parent groups + 2 child groups + 3 bundle lines
        System.assertEquals(8, records.size());
        System.assertEquals(
            RLM_PSTCreatePayloadAndRun.BUNDLE_LINE_QUANTITY,
            RLM_PSTCreatePayloadAndRun.createProductFields(
                false, false, false, RLM_PSTCreatePayloadAndRun.BUNDLE_PRODUCTS, RLM_PSTCreatePayloadAndRun.BUNDLE_LINE_QUANTITY, false
            )[0].get('Quantity')
        );
    }

    @IsTest
    static void aRequestThatUpdatesLinesPatchesEachExistingLineOfItsHeaderType() {
        PricebookEntry pbe = insertEntry('PST-UPDATE');
        Account acct = new Account(Name = 'PST Update Account');
        insert acct;
        Opportunity opp = new Opportunity(
            Name = 'PST Update Opp', AccountId = acct.Id, StageName = 'Prospecting', CloseDate = Date.today().addDays(30)
        );
        insert opp;
        Quote quote = new Quote(Name = 'PST Update Quote', Pricebook2Id = Test.getStandardPricebookId(), OpportunityId = opp.Id, Status = 'Draft');
        insert quote;
        insert new List<QuoteLineItem>{
            new QuoteLineItem(QuoteId = quote.Id, Product2Id = pbe.Product2Id, PricebookEntryId = pbe.Id, Quantity = 1, UnitPrice = 1),
            new QuoteLineItem(QuoteId = quote.Id, Product2Id = pbe.Product2Id, PricebookEntryId = pbe.Id, Quantity = 1, UnitPrice = 1)
        };

        System.assertEquals(2, RLM_PSTCreatePayloadAndRun.getQuoteLineItemIds(quote.Id).size());
        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.getOrderItemIds(quote.Id).size());

        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId(String.valueOf(quote.Id))
            .withItemFieldsToUpdate(new Map<String, Object>{ 'Quantity' => 4 })
            .build();
        List<RevSalesTrxn.RecordWithReferenceRequest> records = RLM_PSTCreatePayloadAndRun.buildRecords(request);

        System.assertEquals(3, records.size(), 'Header and one patch per existing line; no new lines requested');

        // The same header id typed as an order reads order items, so the quote's lines are not patched.
        RLM_PSTAddPayloadRequest orderRequest = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Order)
            .withHeaderId(String.valueOf(quote.Id))
            .withItemFieldsToUpdate(new Map<String, Object>{ 'Quantity' => 4 })
            .build();
        System.assertEquals(1, RLM_PSTCreatePayloadAndRun.buildRecords(orderRequest).size());
    }

    // -------------------------------------------------------------------------
    // Random pickers and standard price book
    // -------------------------------------------------------------------------

    @IsTest
    static void randomPickersReturnAnElementOfTheListOrNull() {
        System.assertEquals(null, RLM_PSTCreatePayloadAndRun.getRandomElement((List<String>) null));
        System.assertEquals(null, RLM_PSTCreatePayloadAndRun.getRandomElement(new List<String>()));
        System.assertEquals('only', RLM_PSTCreatePayloadAndRun.getRandomElement(new List<String>{ 'only' }));
        System.assertEquals(null, RLM_PSTCreatePayloadAndRun.getRandomElement((List<Map<String, Object>>) null));
        System.assertEquals(null, RLM_PSTCreatePayloadAndRun.getRandomElement(new List<Map<String, Object>>()));
        Map<String, Object> only = new Map<String, Object>{ 'k' => 'v' };
        System.assertEquals(only, RLM_PSTCreatePayloadAndRun.getRandomElement(new List<Map<String, Object>>{ only }));

        Set<String> choices = new Set<String>{ 'a', 'b', 'c' };
        for (Integer i = 0; i < 20; i++) {
            System.assert(choices.contains(RLM_PSTCreatePayloadAndRun.getRandomElement(new List<String>(choices))));
        }
    }

    // -------------------------------------------------------------------------
    // Place Sales Transaction call: the header check precedes any platform call
    // -------------------------------------------------------------------------

    @IsTest
    static void placingAGraphWithoutAHeaderIsRefusedBeforeAnyPlatformCall() {
        try {
            RLM_PSTCreatePayloadAndRun.createPayloadAndCallPST(
                RLM_PSTAddPayloadRequest.builder()
                    .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Order)
                    .withRunConfig(false).withRunPricing(false).withRunTax(false).withRunPersist(false)
                    .build()
            );
            System.assert(false, 'Expected a request with no header to be refused.');
        } catch (RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException expected) {
            System.assert(expected.getMessage().contains('header id'), expected.getMessage());
        }
    }
}
