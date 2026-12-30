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

    /** A one-time selling model and a Standard Price Book entry on it, so the sampler can pick the product. */
    private static PricebookEntry insertSampledEntry(Product2 product, ProductSellingModel model) {
        insert new ProductSellingModelOption(Product2Id = product.Id, ProductSellingModelId = model.Id, IsDefault = true);
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = product.Id,
            UnitPrice = ENTRY_PRICE,
            IsActive = true,
            ProductSellingModelId = model.Id
        );
        insert pbe;
        return pbe;
    }

    private static ProductSellingModel insertOneTimeModel() {
        // The sampler finds the Standard Price Book by IsStandard, which a test sees only once it is active.
        update new Pricebook2(Id = Test.getStandardPricebookId(), IsActive = true);
        ProductSellingModel model = new ProductSellingModel(
            Name = 'PST Sample One Time',
            SellingModelType = 'OneTime',
            Status = 'Active'
        );
        insert model;
        return model;
    }

    private static RLM_PSTAddPayloadRequest sampledRequest(Boolean useDiscovery, String catalogId) {
        return RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId('0Q0000000000001CAA')
            .withOneTimeCount(1)
            .withDiscovery(useDiscovery)
            .withDiscoveryCatalogId(catalogId)
            .build();
    }

    private static List<Id> sampledProductIds() {
        List<Id> sampled = new List<Id>();
        for (Map<String, Object> product : RLM_PSTCreatePayloadAndRun.ONE_TIME_PRODUCTS) {
            sampled.add((Id) product.get('Product2Id'));
        }
        return sampled;
    }

    @IsTest
    static void theSampledSetLeavesOutAProductThatNeedsAChoice() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 plain = new Product2(Name = 'PST-PLAIN', ProductCode = 'PST-PLAIN', IsActive = true);
        insert plain;
        insertSampledEntry(plain, model);
        Product2 needsAChoice = RLM_ProductConfigShapeTest.productNeedingAChoice('PST-CHOICE');
        insertSampledEntry(needsAChoice, model);

        RLM_PSTCreatePayloadAndRun.buildRecords(sampledRequest(false, null));

        System.assertEquals(new List<Id>{ plain.Id }, sampledProductIds());
    }

    @IsTest
    static void aProductTheUserNamesIsNotLeftOutForNeedingAChoice() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 needsAChoice = RLM_ProductConfigShapeTest.productNeedingAChoice('PST-NAMED');
        PricebookEntry pbe = insertSampledEntry(needsAChoice, model);

        List<Map<String, Object>> products = namedProducts(pbe, 1);

        System.assertEquals(1, products.size());
        System.assertEquals(needsAChoice.Id, (Id) products[0].get('Product2Id'));
    }

    /** Stands in for Get Products: serves the given pages, then an empty one, and records every call. */
    private class FakeDiscovery implements RLM_PSTCreatePayloadAndRun.DiscoveryGateway {
        List<List<Id>> pages;
        List<Map<String, Object>> calls = new List<Map<String, Object>>();

        FakeDiscovery(List<List<Id>> pages) {
            this.pages = pages;
        }

        public Map<String, Object> getProducts(Map<String, Object> inputs) {
            calls.add(inputs);
            Integer index = calls.size() - 1;
            List<Object> results = new List<Object>();
            if (index < pages.size()) {
                for (Id productId : pages[index]) {
                    results.add(new Map<String, Object>{ 'id' => String.valueOf(productId) });
                }
            }
            // A cursor comes back even after the last page.
            return new Map<String, Object>{ 'results' => results, 'cursor' => 'cursor-' + calls.size() };
        }
    }

    private class OddIdDiscovery implements RLM_PSTCreatePayloadAndRun.DiscoveryGateway {
        Id good;
        Integer calls = 0;
        OddIdDiscovery(Id good) {
            this.good = good;
        }
        public Map<String, Object> getProducts(Map<String, Object> inputs) {
            calls++;
            List<Object> results = new List<Object>();
            if (calls == 1) {
                results.add(new Map<String, Object>{ 'id' => 'not-an-id' });
                results.add(new Map<String, Object>{ 'id' => String.valueOf(good) });
            }
            return new Map<String, Object>{ 'results' => results };
        }
    }

    private class NonMapEntryDiscovery implements RLM_PSTCreatePayloadAndRun.DiscoveryGateway {
        Id good;
        Integer calls = 0;
        NonMapEntryDiscovery(Id good) {
            this.good = good;
        }
        public Map<String, Object> getProducts(Map<String, Object> inputs) {
            calls++;
            List<Object> results = new List<Object>();
            if (calls == 1) {
                results.add('a plain string');
                results.add(null);
                results.add(new Map<String, Object>{ 'id' => String.valueOf(good) });
            }
            return new Map<String, Object>{ 'results' => results };
        }
    }

    @IsTest
    static void discoverySkipsAListedEntryThatIsNotAMap() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 listed = new Product2(Name = 'PST-NONMAP', ProductCode = 'PST-NONMAP', IsActive = true);
        insert listed;
        insertSampledEntry(listed, model);
        RLM_PSTCreatePayloadAndRun.discoveryGateway = new NonMapEntryDiscovery(listed.Id);

        RLM_PSTCreatePayloadAndRun.buildRecords(sampledRequest(true, null));

        System.assertEquals(new List<Id>{ listed.Id }, sampledProductIds());
    }

    @IsTest
    static void discoverySkipsAListedValueThatIsNotAnId() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 listed = new Product2(Name = 'PST-ODD', ProductCode = 'PST-ODD', IsActive = true);
        insert listed;
        insertSampledEntry(listed, model);
        RLM_PSTCreatePayloadAndRun.discoveryGateway = new OddIdDiscovery(listed.Id);

        RLM_PSTCreatePayloadAndRun.buildRecords(sampledRequest(true, null));

        System.assertEquals(new List<Id>{ listed.Id }, sampledProductIds());
    }

    @IsTest
    static void discoveryNarrowsTheSampledSetToTheListedProducts() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 listed = new Product2(Name = 'PST-LISTED', ProductCode = 'PST-LISTED', IsActive = true);
        Product2 unlisted = new Product2(Name = 'PST-UNLISTED', ProductCode = 'PST-UNLISTED', IsActive = true);
        insert new List<Product2>{ listed, unlisted };
        insertSampledEntry(listed, model);
        insertSampledEntry(unlisted, model);
        FakeDiscovery fake = new FakeDiscovery(new List<List<Id>>{ new List<Id>{ listed.Id } });
        RLM_PSTCreatePayloadAndRun.discoveryGateway = fake;

        RLM_PSTCreatePayloadAndRun.buildRecords(sampledRequest(true, '0ZS000000000001AAA'));

        System.assertEquals(new List<Id>{ listed.Id }, sampledProductIds());
        // The second call is the empty page that ends the listing.
        System.assertEquals(2, fake.calls.size());
        Map<String, Object> first = fake.calls[0];
        System.assertEquals(100, first.get('limit'));
        System.assertEquals('0ZS000000000001AAA', first.get('catalogId'));
        System.assertEquals('0Q0000000000001CAA', first.get('transactionId'));
        System.assertEquals(String.valueOf(Test.getStandardPricebookId()), first.get('priceBookId'));
        System.assertEquals(false, first.containsKey('cursor'));
        // No procedure is named, so the org's Product Discovery Settings apply.
        System.assertEquals(false, first.containsKey('pricingProcedure'));
        System.assertEquals(false, first.containsKey('qualificationProcedure'));
        System.assertEquals('cursor-1', fake.calls[1].get('cursor'));
    }

    @IsTest
    static void discoveryWithoutACatalogNamesNoCatalog() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 listed = new Product2(Name = 'PST-ALL', ProductCode = 'PST-ALL', IsActive = true);
        insert listed;
        insertSampledEntry(listed, model);
        FakeDiscovery fake = new FakeDiscovery(new List<List<Id>>{ new List<Id>{ listed.Id } });
        RLM_PSTCreatePayloadAndRun.discoveryGateway = fake;

        RLM_PSTCreatePayloadAndRun.buildRecords(sampledRequest(true, null));

        System.assertEquals(false, fake.calls[0].containsKey('catalogId'));
    }

    @IsTest
    static void discoveryStopsAtThePageCap() {
        List<List<Id>> pages = new List<List<Id>>();
        for (Integer i = 0; i < 12; i++) {
            pages.add(new List<Id>{ Test.getStandardPricebookId() });
        }
        FakeDiscovery fake = new FakeDiscovery(pages);
        RLM_PSTCreatePayloadAndRun.discoveryGateway = fake;

        RLM_PSTCreatePayloadAndRun.discoverProductIds(sampledRequest(true, null));

        System.assertEquals(10, fake.calls.size());
    }

    @IsTest
    static void discoveryThatListsNothingIsRefusedWithAReason() {
        RLM_PSTCreatePayloadAndRun.discoveryGateway = new FakeDiscovery(new List<List<Id>>());
        try {
            RLM_PSTCreatePayloadAndRun.buildRecords(sampledRequest(true, null));
            System.assert(false, 'Expected an empty listing to be refused.');
        } catch (RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException expected) {
            System.assert(expected.getMessage().contains('listed no products'), expected.getMessage());
        }
    }

    @IsTest
    static void namedEntriesNeverCallDiscovery() {
        PricebookEntry pbe = insertEntry('PST-NODISCOVERY');
        FakeDiscovery fake = new FakeDiscovery(new List<List<Id>>());
        RLM_PSTCreatePayloadAndRun.discoveryGateway = fake;
        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId('0Q0000000000001CAA')
            .withOneTimeIds(new Map<String, Object>{ String.valueOf(pbe.Id) => 1 })
            .withDiscovery(true)
            .build();

        RLM_PSTCreatePayloadAndRun.buildRecords(request);

        System.assertEquals(0, fake.calls.size());
    }

    @IsTest
    static void withoutDiscoveryTheListingIsNeverAsked() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 plain = new Product2(Name = 'PST-OFF', ProductCode = 'PST-OFF', IsActive = true);
        insert plain;
        insertSampledEntry(plain, model);
        FakeDiscovery fake = new FakeDiscovery(new List<List<Id>>());
        RLM_PSTCreatePayloadAndRun.discoveryGateway = fake;

        RLM_PSTCreatePayloadAndRun.buildRecords(sampledRequest(false, null));

        System.assertEquals(0, fake.calls.size());
        System.assertEquals(new List<Id>{ plain.Id }, sampledProductIds());
    }

    // ---- Building the request graph from products already chosen: no data needed ----

    private static List<Map<String, Object>> twoProducts() {
        return new List<Map<String, Object>>{
            new Map<String, Object>{
                'Product2Id' => '01tx00000000001AAA', 'PricebookEntryId' => '01ux00000000001AAA',
                'UnitPrice' => 5, 'PricingTermUnit' => 'Months'
            },
            new Map<String, Object>{
                'Product2Id' => '01tx00000000002AAA', 'PricebookEntryId' => '01ux00000000002AAA',
                'UnitPrice' => 7, 'PricingTermUnit' => 'Annual'
            }
        };
    }

    @IsTest
    static void aTermedQuoteLineCarriesItsPeriodAndBillingFrequency() {
        List<Map<String, Object>> quoteFields = RLM_PSTCreatePayloadAndRun.createProductFields(true, true, false, twoProducts(), 5, true);
        System.assertEquals('Anniversary', quoteFields[0].get('PeriodBoundary'));
        System.assert(quoteFields[0].containsKey('BillingFrequency'));
        System.assert(quoteFields[0].containsKey('EndDate'));

        List<Map<String, Object>> evergreenFields = RLM_PSTCreatePayloadAndRun.createProductFields(true, false, true, twoProducts(), 15, true);
        System.assertEquals('Anniversary', evergreenFields[1].get('PeriodBoundary'));
        System.assertEquals(false, evergreenFields[1].containsKey('EndDate'));

        List<Map<String, Object>> orderFields = RLM_PSTCreatePayloadAndRun.createProductFields(false, true, false, twoProducts(), 5, true);
        System.assertEquals('@{refHeader.id}', orderFields[0].get('OrderId'));
        System.assertEquals('Anniversary', orderFields[0].get('PeriodBoundary'));
        List<Map<String, Object>> orderEvergreen = RLM_PSTCreatePayloadAndRun.createProductFields(false, false, true, twoProducts(), 15, true);
        System.assertEquals('Anniversary', orderEvergreen[0].get('PeriodBoundary'));
    }

    @IsTest
    static void groupsAreFlatOrNestedAndLineGroupsFollowThem() {
        List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        List<String> flat = RLM_PSTCreatePayloadAndRun.addGroups(records, 'g', '@{refHeader.id}', 'Group', 3, true, false);
        System.assertEquals(3, flat.size());
        System.assertEquals(3, records.size());

        records = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        List<String> nested = RLM_PSTCreatePayloadAndRun.addGroups(records, 'g', '@{refHeader.id}', 'Group', 2, true, true);
        // Two parents, and a child under each: the children are the ones lines are placed in.
        System.assertEquals(4, records.size());
        System.assertEquals(2, nested.size());
        List<RevSalesTrxn.RecordWithReferenceRequest> orderRecords = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        System.assertEquals(2, RLM_PSTCreatePayloadAndRun.addGroups(orderRecords, 'g', '@{refHeader.id}', 'Group', 2, false, false).size());
        System.assertEquals(2, RLM_PSTCreatePayloadAndRun.addGroups(orderRecords, 'g', '@{refHeader.id}', 'Group', 2, false, true).size());

        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(true, false, false, twoProducts(), 2, true);
        List<RevSalesTrxn.RecordWithReferenceRequest> lines = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        System.assertEquals(4, RLM_PSTCreatePayloadAndRun.addGroupsToQuoteLineItems(lines, flat, 'l', fields, 4, true, true).size());
        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.addGroupsToQuoteLineItems(lines, new List<String>(), 'l', fields, 4, true, true).size());
        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.addGroupsToQuoteLineItems(lines, null, 'l', fields, 4, true, true).size());

        // Named products carry their own quantity.
        List<Map<String, Object>> named = RLM_PSTCreatePayloadAndRun.createProductFields(false, false, false, twoProducts(), 2, false);
        named[0].put('QuantityToAdd', 2);
        named[1].put('QuantityToAdd', 1);
        System.assertEquals(3, RLM_PSTCreatePayloadAndRun.addGroupsToQuoteLineItems(lines, flat, 'n', named, 0, false, false).size());
    }

    @IsTest
    static void linesAreAddedRandomlyOrByTheirNamedQuantity() {
        List<Map<String, Object>> fields = RLM_PSTCreatePayloadAndRun.createProductFields(true, false, false, twoProducts(), 2, true);
        List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        System.assertEquals(5, RLM_PSTCreatePayloadAndRun.addLineItems(records, 'r', fields, 5, true, true).size());

        List<Map<String, Object>> named = RLM_PSTCreatePayloadAndRun.createProductFields(true, false, false, twoProducts(), 2, false);
        named[0].put('QuantityToAdd', 3);
        named[1].put('QuantityToAdd', 2);
        System.assertEquals(5, RLM_PSTCreatePayloadAndRun.addLineItems(records, 'n', named, 0, true, false).size());
    }

    @IsTest
    static void existingLinesAreUpdatedAndTheHeaderCarriesItsTransactionType() {
        List<RevSalesTrxn.RecordWithReferenceRequest> records = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        RLM_PSTCreatePayloadAndRun.updateLineItems(
            records, new List<String>{ '0QL000000000001AAA', '0QL000000000002AAA' }, 'u',
            new Map<String, Object>{ 'Quantity' => 3 }, true
        );
        System.assertEquals(2, records.size());

        RLM_PSTAddPayloadRequest typed = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Order)
            .withHeaderId('801000000000001AAA')
            .withTransactionProcessingType('Amend')
            .build();
        List<RevSalesTrxn.RecordWithReferenceRequest> header = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        RLM_PSTCreatePayloadAndRun.createHeader(typed, header);
        System.assertEquals(1, header.size());

        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.getQuoteLineItemIds('0Q0000000000001AAA').size());
        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.getOrderItemIds('801000000000001AAA').size());
    }

    @IsTest
    static void aRandomPickComesFromTheList() {
        System.assertEquals(null, RLM_PSTCreatePayloadAndRun.getRandomElement(new List<String>()));
        System.assertEquals(null, RLM_PSTCreatePayloadAndRun.getRandomElement(new List<Map<String, Object>>()));
        System.assertEquals('only', RLM_PSTCreatePayloadAndRun.getRandomElement(new List<String>{ 'only' }));
    }

    @IsTest
    static void aSampledRequestWithGroupsAndCountsBuildsTheWholeGraph() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 plain = new Product2(Name = 'PST-GRAPHED', ProductCode = 'PST-GRAPHED', IsActive = true);
        insert plain;
        insertSampledEntry(plain, model);
        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId('0Q0000000000001CAA')
            .withOneTimeCount(3)
            .withNumberOfGroups(2)
            .withItemFieldsToUpdate(new Map<String, Object>{ 'Quantity' => 2 })
            .build();

        List<RevSalesTrxn.RecordWithReferenceRequest> records = RLM_PSTCreatePayloadAndRun.buildRecords(request);

        // The header, two groups and three lines.
        System.assertEquals(6, records.size());
    }

    private static void assertRefused(RLM_PSTAddPayloadRequest request, String expectedMessage) {
        try {
            RLM_PSTCreatePayloadAndRun.buildRecords(request);
            System.assert(false, 'Expected the request to be refused.');
        } catch (RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException expected) {
            System.assertEquals(expectedMessage, expected.getMessage());
        }
    }

    @IsTest
    static void aRoleWithNothingLeftAfterDiscoveryIsRefusedByName() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 unlisted = new Product2(Name = 'PST-EMPTY-DISC', ProductCode = 'PST-EMPTY-DISC', IsActive = true);
        Product2 elsewhere = new Product2(Name = 'PST-ELSEWHERE', ProductCode = 'PST-ELSEWHERE', IsActive = true);
        insert new List<Product2>{ unlisted, elsewhere };
        insertSampledEntry(unlisted, model);
        // Discovery lists a product that has no one-time entry.
        RLM_PSTCreatePayloadAndRun.discoveryGateway = new FakeDiscovery(new List<List<Id>>{ new List<Id>{ elsewhere.Id } });

        assertRefused(
            sampledRequest(true, null),
            'No one-time product is left to sample. Product discovery listed none of this kind for the quote, or the Standard Price Book lists no entry for it.'
        );
    }

    @IsTest
    static void aRoleWithNoEntryToSampleWithoutDiscoveryNamesThePriceBook() {
        insertOneTimeModel();

        assertRefused(
            sampledRequest(false, null),
            'No one-time product is left to sample. The Standard Price Book is not readable or lists no entry for this kind.'
        );
    }

    @IsTest
    static void aRoleEmptiedByTheConfigurationCheckDoesNotBlameDiscovery() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 listed = RLM_ProductConfigShapeTest.productNeedingAChoice('PST-DISC-CFG');
        insertSampledEntry(listed, model);
        RLM_PSTCreatePayloadAndRun.discoveryGateway = new FakeDiscovery(new List<List<Id>>{ new List<Id>{ listed.Id } });

        assertRefused(
            sampledRequest(true, null),
            'No one-time product is left to sample. Left out because they need a choice with no default: 1.'
        );
    }

    private static void assertARefusedRequestLeavesNoDiscoveryFilter(List<List<Id>> discoveryPages, Id eligibleProductId) {
        RLM_PSTCreatePayloadAndRun.discoveryGateway = new FakeDiscovery(discoveryPages);
        try {
            RLM_PSTCreatePayloadAndRun.buildRecords(sampledRequest(true, null));
            System.assert(false, 'Expected the request to be refused.');
        } catch (RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException expected) {
            System.assert(expected.getMessage().contains('discovery listed'), expected.getMessage());
        }

        List<Map<String, Object>> later = RLM_PSTCreatePayloadAndRun.getOneTimeProducts();
        System.assertEquals(1, later.size(),
            'A later read in the same transaction is not narrowed by the refused request\'s discovery list');
        System.assertEquals(eligibleProductId, (Id) later[0].get('Product2Id'));
    }

    @IsTest
    static void aRequestRefusedForAnEmptyDiscoveryListLeavesNoFilterOnLaterReads() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 eligible = new Product2(Name = 'PST-LEAK-EMPTY', ProductCode = 'PST-LEAK-EMPTY', IsActive = true);
        insert eligible;
        insertSampledEntry(eligible, model);

        assertARefusedRequestLeavesNoDiscoveryFilter(new List<List<Id>>(), eligible.Id);
    }

    @IsTest
    static void aRequestRefusedForARoleDiscoveryEmptiedLeavesNoFilterOnLaterReads() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 eligible = new Product2(Name = 'PST-LEAK-ROLE', ProductCode = 'PST-LEAK-ROLE', IsActive = true);
        Product2 elsewhere = new Product2(Name = 'PST-LEAK-ELSE', ProductCode = 'PST-LEAK-ELSE', IsActive = true);
        insert new List<Product2>{ eligible, elsewhere };
        insertSampledEntry(eligible, model);

        assertARefusedRequestLeavesNoDiscoveryFilter(new List<List<Id>>{ new List<Id>{ elsewhere.Id } }, eligible.Id);
    }

    @IsTest
    static void aSampledRoleThatCannotBeCheckedWithinTheRowBudgetIsRefusedNotSampledUnchecked() {
        ProductSellingModel model = insertOneTimeModel();
        insertSampledEntry(RLM_ProductConfigShapeTest.productNeedingAChoice('PST-BUDGET'), model);
        RLM_ProductConfigShape.checkRowBudget = 2;

        try {
            RLM_PSTCreatePayloadAndRun.buildRecords(sampledRequest(false, null));
            System.assert(false, 'Expected the request to be refused.');
        } catch (RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException expected) {
            System.assert(expected.getMessage().contains('could not be checked'), expected.getMessage());
        }
    }

    @IsTest
    static void aRoleWithNothingLeftAfterTheConfigurationCheckIsRefusedByName() {
        ProductSellingModel model = insertOneTimeModel();
        insertSampledEntry(RLM_ProductConfigShapeTest.productNeedingAChoice('PST-EMPTY-CFG'), model);

        assertRefused(
            sampledRequest(false, null),
            'No one-time product is left to sample. Left out because they need a choice with no default: 1.'
        );
    }

    @IsTest
    static void aProductNeedingAChoiceWithSeveralSampledEntriesIsCountedOnce() {
        update new Pricebook2(Id = Test.getStandardPricebookId(), IsActive = true);
        ProductSellingModel monthly = new ProductSellingModel(
            Name = 'PST Sample Term Monthly', SellingModelType = 'TermDefined',
            PricingTerm = 1, PricingTermUnit = 'Months', Status = 'Active'
        );
        ProductSellingModel annual = new ProductSellingModel(
            Name = 'PST Sample Term Annual', SellingModelType = 'TermDefined',
            PricingTerm = 1, PricingTermUnit = 'Annual', Status = 'Active'
        );
        insert new List<ProductSellingModel>{ monthly, annual };
        Product2 needsAChoice = RLM_ProductConfigShapeTest.productNeedingAChoice('PST-EMPTY-TWICE');
        insertSampledEntry(needsAChoice, monthly);
        insertSampledEntry(needsAChoice, annual);

        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId('0Q0000000000001CAA')
            .withTermedCount(1)
            .build();
        assertRefused(
            request,
            'No termed product is left to sample. Left out because they need a choice with no default: 1.'
        );
    }

    @IsTest
    static void aSampledRoleIsRefusedWhenAnotherRoleNamesItsEntries() {
        PricebookEntry pbe = insertEntry('PST-OTHER-NAMED');
        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId('0Q0000000000001CAA')
            .withOneTimeIds(new Map<String, Object>{ String.valueOf(pbe.Id) => 1 })
            .withTermedCount(2)
            .build();

        assertRefused(
            request,
            'No termed product is left to sample. Another role names its entries, so set this role\'s count to 0 or name its entries too.'
        );
    }

    @IsTest
    static void aRoleThatAddsNoLinesIsNotRead() {
        ProductSellingModel model = insertOneTimeModel();
        Product2 plain = new Product2(Name = 'PST-UNREAD', ProductCode = 'PST-UNREAD', IsActive = true);
        insert plain;
        // A one-time entry exists, so a read of the role would find it.
        insertSampledEntry(plain, model);
        RLM_PSTAddPayloadRequest request = RLM_PSTAddPayloadRequest.builder()
            .withHeaderType(RLM_PSTAddPayloadRequest.HeaderType.Quote)
            .withHeaderId('0Q0000000000001CAA')
            .build();

        System.assertEquals(1, RLM_PSTCreatePayloadAndRun.buildRecords(request).size());
        System.assertEquals(0, RLM_PSTCreatePayloadAndRun.ONE_TIME_PRODUCTS.size());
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
