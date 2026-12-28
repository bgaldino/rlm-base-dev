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
            'No one-time product is left to sample. Product discovery listed none of this kind for the quote.'
        );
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
}
