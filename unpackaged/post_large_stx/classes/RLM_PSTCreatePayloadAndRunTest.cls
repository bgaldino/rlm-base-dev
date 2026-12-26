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
}
