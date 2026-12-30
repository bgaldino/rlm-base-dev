@IsTest
private class RLM_DemoProductCodesTest {

    @IsTest
    static void testOrderedDemoProductIdentifiers() {
        List<String> ordered = RLM_DemoProductCodes.orderedDemoProductIdentifiers();
        System.assert(!ordered.isEmpty(), 'Ordered demo identifiers must be non-empty');
        System.assert(ordered.contains(RLM_DemoProductCodes.EVERGREEN_PRODUCT_IDENTIFIER), 'Includes evergreen');
        System.assert(ordered.contains(RLM_DemoProductCodes.TERMED_PRODUCT_IDENTIFIER), 'Includes termed');
        // Standalone-probe one-times are excluded from the PST rotation
        System.assert(
            !ordered.contains('PROD-2035320005'),
            'Rotation excludes the standalone line-probe one-time codes'
        );
    }

    @IsTest
    static void testIdentifierPredicates() {
        System.assertEquals(true, RLM_DemoProductCodes.isOneTimeIdentifier('QB-SRV-IMP'));
        System.assertEquals(false, RLM_DemoProductCodes.isOneTimeIdentifier(RLM_DemoProductCodes.EVERGREEN_PRODUCT_IDENTIFIER));
        System.assertEquals(false, RLM_DemoProductCodes.isOneTimeIdentifier(null));

        System.assertEquals(true, RLM_DemoProductCodes.isEvergreenIdentifier(RLM_DemoProductCodes.EVERGREEN_PRODUCT_IDENTIFIER));
        System.assertEquals(true, RLM_DemoProductCodes.isTermedIdentifier(RLM_DemoProductCodes.TERMED_PRODUCT_IDENTIFIER));

        System.assertEquals(true, RLM_DemoProductCodes.isStandaloneLineProbeOneTime('PROD-2035320005'));
        System.assertEquals(false, RLM_DemoProductCodes.isStandaloneLineProbeOneTime('QB-SRV-IMP'));
        System.assertEquals(false, RLM_DemoProductCodes.isStandaloneLineProbeOneTime(null));
    }

    @IsTest
    static void testBulkBundleBudget_FallbackWhenNoCatalog() {
        // No QB-BDL-SRVC product in a bare test org → catalog subtree unresolved → fallback budget
        System.assertEquals(null, RLM_DemoProductCodes.countBulkBundleCatalogSubtreeIncludingRoot(null));
        Integer budget = RLM_DemoProductCodes.bulkBundleLineBudgetPerUnitForAllocation(Test.getStandardPricebookId());
        // No QB-BDL-SRVC PBE in a bare test org → catalog count is null → exact fallback
        // value BULK_BUNDLE_LINE_BUDGET_FALLBACK_PER_UNIT (= 3, private constant in RLM_DemoProductCodes)
        System.assertEquals(3, budget, 'Budget falls back to BULK_BUNDLE_LINE_BUDGET_FALLBACK_PER_UNIT (3)');
    }

    // -------------------------------------------------------------------------
    // Identifier lists
    // -------------------------------------------------------------------------

    @IsTest
    static void testRotationIdentifiers_ExcludeEveryStandaloneProbe() {
        List<String> all = RLM_DemoProductCodes.ONE_TIME_PRODUCT_IDENTIFIERS;
        List<String> probes = RLM_DemoProductCodes.STANDALONE_LINE_PROBE_ONE_TIME_IDENTIFIERS;
        List<String> rotation = RLM_DemoProductCodes.ONE_TIME_ROTATION_IDENTIFIERS;

        System.assertEquals(10, all.size());
        System.assertEquals(3, probes.size());
        System.assertEquals(all.size() - probes.size(), rotation.size(), 'Rotation is the full list minus the probes');
        for (String probe : probes) {
            System.assert(all.contains(probe), 'Every probe stays in the full list: ' + probe);
            System.assert(!rotation.contains(probe), 'No probe is in the rotation: ' + probe);
        }
        // The remaining identifiers keep their declared order.
        System.assertEquals('PROD-1768772247', rotation[0]);
        System.assertEquals('QB-BET X710SFP', rotation[rotation.size() - 1]);
    }

    @IsTest
    static void testOrderedDemoProductIdentifiers_RotationThenEvergreenThenTermed() {
        List<String> ordered = RLM_DemoProductCodes.orderedDemoProductIdentifiers();
        Integer rotationSize = RLM_DemoProductCodes.ONE_TIME_ROTATION_IDENTIFIERS.size();

        System.assertEquals(rotationSize + 2, ordered.size());
        for (Integer i = 0; i < rotationSize; i++) {
            System.assertEquals(RLM_DemoProductCodes.ONE_TIME_ROTATION_IDENTIFIERS[i], ordered[i]);
        }
        System.assertEquals(RLM_DemoProductCodes.EVERGREEN_PRODUCT_IDENTIFIER, ordered[rotationSize]);
        System.assertEquals(RLM_DemoProductCodes.TERMED_PRODUCT_IDENTIFIER, ordered[rotationSize + 1]);
    }

    @IsTest
    static void testPredicates_BlankAndMismatchedInputs() {
        System.assertEquals(false, RLM_DemoProductCodes.isOneTimeIdentifier(''));
        System.assertEquals(false, RLM_DemoProductCodes.isOneTimeIdentifier('   '));
        System.assertEquals(false, RLM_DemoProductCodes.isOneTimeIdentifier('NOT-A-DEMO-CODE'));
        System.assertEquals(true, RLM_DemoProductCodes.isOneTimeIdentifier('PROD-2035320005'), 'Probes are still one-times');
        System.assertEquals(false, RLM_DemoProductCodes.isEvergreenIdentifier(RLM_DemoProductCodes.TERMED_PRODUCT_IDENTIFIER));
        System.assertEquals(false, RLM_DemoProductCodes.isEvergreenIdentifier(null));
        System.assertEquals(false, RLM_DemoProductCodes.isTermedIdentifier(RLM_DemoProductCodes.EVERGREEN_PRODUCT_IDENTIFIER));
        System.assertEquals(false, RLM_DemoProductCodes.isTermedIdentifier(null));
        System.assertEquals(false, RLM_DemoProductCodes.isStandaloneLineProbeOneTime(''));
        System.assertEquals(true, RLM_DemoProductCodes.isStandaloneLineProbeOneTime('PROD-77740090'));
        System.assertEquals(true, RLM_DemoProductCodes.isStandaloneLineProbeOneTime('PROD-1776230868'));
    }

    // -------------------------------------------------------------------------
    // Bulk bundle catalog subtree (BFS over ProductRelatedComponent)
    // -------------------------------------------------------------------------

    private static Product2 insertProduct(String code) {
        Product2 p = new Product2(Name = code, ProductCode = code, Type = 'Set', IsActive = true);
        insert p;
        insert new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(),
            Product2Id = p.Id,
            UnitPrice = 1,
            IsActive = true
        );
        return p;
    }

    private static void link(Product2 parent, Product2 child, ProductRelationshipType relationshipType, Integer sequence) {
        insert new ProductRelatedComponent(
            ParentProductId = parent.Id,
            ChildProductId = child.Id,
            ProductRelationshipTypeId = relationshipType.Id,
            Quantity = 1,
            Sequence = sequence,
            IsComponentRequired = false,
            IsDefaultComponent = true,
            IsQuantityEditable = false
        );
    }

    private static ProductRelationshipType insertRelationshipType() {
        ProductRelationshipType relationshipType = new ProductRelationshipType(
            Name = 'Demo Codes Set to Set Component Relationship',
            MainProductRoleCat = 'Set',
            AssociatedProductRoleCat = 'SetComponent'
        );
        insert relationshipType;
        return relationshipType;
    }

    @IsTest
    static void testBulkBundleSubtree_CountsRootAndEveryDescendantOnce() {
        Product2 root = insertProduct(RLM_DemoProductCodes.BULK_BUNDLE_PRODUCT_IDENTIFIER);
        Product2 childA = insertProduct('DEMO-CHILD-A');
        Product2 childB = insertProduct('DEMO-CHILD-B');
        Product2 grandchild = insertProduct('DEMO-GRANDCHILD');
        ProductRelationshipType relationshipType = insertRelationshipType();
        link(root, childA, relationshipType, 1);
        link(root, childB, relationshipType, 2);
        link(childA, grandchild, relationshipType, 1);
        // A second path to the same grandchild must not be counted twice.
        link(childB, grandchild, relationshipType, 1);

        Test.startTest();
        Integer count = RLM_DemoProductCodes.countBulkBundleCatalogSubtreeIncludingRoot(Test.getStandardPricebookId());
        Integer budget = RLM_DemoProductCodes.bulkBundleLineBudgetPerUnitForAllocation(Test.getStandardPricebookId());
        Test.stopTest();

        System.assertEquals(4, count, 'Root + 2 children + 1 shared grandchild');
        System.assertEquals(4, budget, 'The budget follows the catalog subtree size');
    }

    @IsTest
    static void testBulkBundleSubtree_RootWithoutComponentsCountsItself() {
        insertProduct(RLM_DemoProductCodes.BULK_BUNDLE_PRODUCT_IDENTIFIER);

        System.assertEquals(
            1,
            RLM_DemoProductCodes.countBulkBundleCatalogSubtreeIncludingRoot(Test.getStandardPricebookId())
        );
        System.assertEquals(
            1,
            RLM_DemoProductCodes.bulkBundleLineBudgetPerUnitForAllocation(Test.getStandardPricebookId())
        );
    }

    @IsTest
    static void testBulkBundleSubtree_NullPricebookFallsBack() {
        insertProduct(RLM_DemoProductCodes.BULK_BUNDLE_PRODUCT_IDENTIFIER);

        System.assertEquals(null, RLM_DemoProductCodes.countBulkBundleCatalogSubtreeIncludingRoot(null));
        System.assertEquals(3, RLM_DemoProductCodes.bulkBundleLineBudgetPerUnitForAllocation(null));
    }
}
