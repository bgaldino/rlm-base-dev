@IsTest
private class RLM_ProductCatalogPbeServiceTest {

    @IsTest
    static void testResolveStandardPricebook2Id() {
        Test.startTest();
        Id pbId = RLM_ProductCatalogPbeService.resolveStandardPricebook2Id();
        Test.stopTest();
        System.assertNotEquals(null, pbId, 'Standard price book Id must resolve in test context');
    }

    @IsTest
    static void testResolveProductsToPBEMap_EmptyInputs() {
        System.assertEquals(0, RLM_ProductCatalogPbeService.resolveProductsToPBEMap(null, Test.getStandardPricebookId()).size());
        System.assertEquals(0, RLM_ProductCatalogPbeService.resolveProductsToPBEMap(new List<String>{ 'X' }, null).size());
        System.assertEquals(
            0,
            RLM_ProductCatalogPbeService.resolveProductsToPBEMap(new List<String>{ 'NO-SUCH-CODE' }, Test.getStandardPricebookId()).size(),
            'Unknown identifiers resolve to empty map'
        );
    }

    @IsTest
    static void testResolveProductsToPBEMap_MatchesByCode() {
        Id pbId = Test.getStandardPricebookId();
        Product2 prod = new Product2(Name = 'Catalog Test Product', ProductCode = 'TESTCODE', IsActive = true);
        insert prod;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = pbId,
            Product2Id = prod.Id,
            UnitPrice = 12.00,
            IsActive = true
        );
        insert pbe;

        Test.startTest();
        Map<String, PricebookEntry> byCode = RLM_ProductCatalogPbeService.resolveProductsToPBEMap(new List<String>{ 'TESTCODE' }, pbId);
        PricebookEntry single = RLM_ProductCatalogPbeService.resolveProductToPBE('TESTCODE', pbId);
        PricebookEntry missing = RLM_ProductCatalogPbeService.resolveProductToPBE('NOPE', pbId);
        PricebookEntry blank = RLM_ProductCatalogPbeService.resolveProductToPBE(null, pbId);
        Test.stopTest();

        System.assert(byCode.containsKey('TESTCODE'), 'Map resolves the seeded product code');
        System.assertEquals(prod.Id, byCode.get('TESTCODE').Product2Id, 'Resolved PBE points at the seeded product');
        System.assertNotEquals(null, single, 'Single resolve returns the PBE');
        System.assertEquals(null, missing, 'Unknown code resolves to null');
        System.assertEquals(null, blank, 'Blank identifier resolves to null');
    }

    private static Product2 productWithEntry(String name, String code) {
        Product2 prod = new Product2(Name = name, ProductCode = code, IsActive = true);
        insert prod;
        insert new PricebookEntry(Pricebook2Id = Test.getStandardPricebookId(), Product2Id = prod.Id, UnitPrice = 5, IsActive = true);
        return prod;
    }

    @IsTest
    static void testCommaFallback_NotTakenWhenTheWholeCellNamesAProductInAnotherCase() {
        Id pbId = Test.getStandardPricebookId();
        Product2 large = productWithEntry('Widget, Large', 'CASE-WL');
        Product2 widget = productWithEntry('Widget', 'CASE-W');
        productWithEntry('Box Ten', 'CASE-BOX,Ten');
        productWithEntry('Box', 'CASE-BOX');
        List<String> cells = new List<String>{ 'Widget, large', 'CASE-BOX,TEN', 'Widget, Large', 'Widget, Other' };

        Test.startTest();
        Map<String, PricebookEntry> resolved = RLM_ProductCatalogPbeService.resolveIdentifiers(cells, pbId);
        Set<String> priced = RLM_ProductCatalogPbeService.identifiersWithEntry(cells, pbId);
        Test.stopTest();

        // The earlier layout matches with exact case, so a cell naming a product in another case
        // matches nothing, rather than the product its part before the comma names.
        System.assertEquals(null, resolved.get('Widget, large'), 'a name in another case takes no fallback: ' + resolved);
        System.assertEquals(null, resolved.get('CASE-BOX,TEN'), 'a code in another case takes no fallback: ' + resolved);
        System.assert(!priced.contains('Widget, large') && !priced.contains('CASE-BOX,TEN'), 'the check agrees: ' + priced);
        System.assertEquals(large.Id, resolved.get('Widget, Large').Product2Id, 'the exact name matches its product');
        System.assertEquals(widget.Id, resolved.get('Widget, Other').Product2Id, 'a cell naming no product falls back');
        System.assert(priced.contains('Widget, Large') && priced.contains('Widget, Other'), String.valueOf(priced));
    }

    @IsTest
    static void testDuplicateCode_TheOldestProductWins() {
        Id pbId = Test.getStandardPricebookId();
        Product2 first = productWithEntry('Duplicate One', 'CASE-DUP');
        productWithEntry('Duplicate Two', 'CASE-DUP');

        Test.startTest();
        PricebookEntry pbe = RLM_ProductCatalogPbeService.resolveProductToPBE('CASE-DUP', pbId);
        Test.stopTest();

        System.assertEquals(first.Id, pbe.Product2Id, 'of two products with one code the first created wins');
    }
}
