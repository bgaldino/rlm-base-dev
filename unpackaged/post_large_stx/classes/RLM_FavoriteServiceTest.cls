@IsTest
private class RLM_FavoriteServiceTest {
    private static RLM_FavoriteService.Recipe makeRecipe() {
        RLM_FavoriteService.Recipe recipe = new RLM_FavoriteService.Recipe();
        recipe.version = 1;
        recipe.displayName = 'Gold';
        recipe.priceBookId = '01s000000000001AAA';
        recipe.priceBookName = 'Standard Price Book';
        recipe.currencyCode = 'USD';

        recipe.bulkBundle = new RLM_FavoriteService.BundleRule();
        recipe.bulkBundle.pbeId = '01u000000000001AAA';
        recipe.bulkBundle.expansion = 7;
        recipe.bulkBundle.divisor = 50;
        recipe.bulkBundle.maxQuantity = 50;

        recipe.largeBundle = new RLM_FavoriteService.BundleRule();
        recipe.largeBundle.pbeId = '01u000000000002AAA';
        recipe.largeBundle.expansion = 150;
        recipe.largeBundle.threshold = 1000;
        recipe.largeBundle.excludedTargets = new List<Integer>{ 5000 };

        recipe.singleProducts = new List<RLM_FavoriteService.SingleRule>();
        for (Integer i = 0; i < 10; i++) {
            RLM_FavoriteService.SingleRule oneTime = new RLM_FavoriteService.SingleRule();
            oneTime.pbeId = 'one-' + i;
            oneTime.sellingModel = 'OneTime';
            recipe.singleProducts.add(oneTime);
        }
        RLM_FavoriteService.SingleRule evergreen = new RLM_FavoriteService.SingleRule();
        evergreen.pbeId = 'evergreen';
        evergreen.sellingModel = 'Evergreen';
        recipe.singleProducts.add(evergreen);
        RLM_FavoriteService.SingleRule termed = new RLM_FavoriteService.SingleRule();
        termed.pbeId = 'termed';
        termed.sellingModel = 'TermDefined';
        recipe.singleProducts.add(termed);
        return recipe;
    }

    private static RLM_FavoriteService.Recipe makeValidRecipe(Id priceBookId, Id pbeId) {
        RLM_FavoriteService.Recipe recipe = makeRecipe();
        recipe.priceBookId = String.valueOf(priceBookId);
        recipe.bulkBundle.pbeId = String.valueOf(pbeId);
        recipe.largeBundle.pbeId = String.valueOf(pbeId);
        for (RLM_FavoriteService.SingleRule single : recipe.singleProducts) {
            single.pbeId = String.valueOf(pbeId);
        }
        return recipe;
    }

    private static RLM_FavoriteService.Recipe makeProductSetRecipe(
        Id priceBookId,
        Id pbeId,
        String productSetCode,
        String memberProductCode
    ) {
        RLM_FavoriteService.Recipe recipe = new RLM_FavoriteService.Recipe();
        recipe.version = 1;
        recipe.displayName = 'Back-to-School Essentials';
        recipe.priceBookId = String.valueOf(priceBookId);
        recipe.priceBookName = 'Standard Price Book';
        recipe.currencyCode = 'USD';
        recipe.productSetCode = productSetCode;
        recipe.singleProducts = new List<RLM_FavoriteService.SingleRule>();
        RLM_FavoriteService.SingleRule single =
            new RLM_FavoriteService.SingleRule();
        single.pbeId = String.valueOf(pbeId);
        single.sellingModel = 'OneTime';
        single.productCode = memberProductCode;
        single.sequence = 1;
        single.quantity = 2;
        recipe.singleProducts.add(single);
        return recipe;
    }

    @IsTest
    static void allocationPreservesGoldFiveThousandBehavior() {
        RLM_FavoriteService.Allocation allocation = RLM_FavoriteService.allocate(5000, makeRecipe());

        System.assertEquals(50, allocation.bundleIds.get('01u000000000001AAA'));
        System.assertEquals(false, allocation.bundleIds.containsKey('01u000000000002AAA'));
        System.assertEquals(388, allocation.oneTimeIds.get('one-0'));
        System.assertEquals(387, allocation.evergreenIds.get('evergreen'));
        System.assertEquals(387, allocation.termedIds.get('termed'));
        System.assertEquals(4650, sum(allocation.oneTimeIds) + sum(allocation.evergreenIds) + sum(allocation.termedIds));
    }

    @IsTest
    static void allocationUsesMeasuredLargeAndBulkBundleExpansion() {
        RLM_FavoriteService.Allocation allocation = RLM_FavoriteService.allocate(3000, makeRecipe());

        System.assertEquals(50, allocation.bundleIds.get('01u000000000001AAA'));
        System.assertEquals(1, allocation.bundleIds.get('01u000000000002AAA'));
        System.assertEquals(2500, sum(allocation.oneTimeIds) + sum(allocation.evergreenIds) + sum(allocation.termedIds));
    }

    @IsTest
    static void allocationAccumulatesSharedBundlePbeQuantity() {
        RLM_FavoriteService.Recipe recipe = makeRecipe();
        recipe.largeBundle.pbeId = recipe.bulkBundle.pbeId;

        RLM_FavoriteService.Allocation allocation =
            RLM_FavoriteService.allocate(3000, recipe);

        System.assertEquals(51, allocation.bundleIds.get(recipe.bulkBundle.pbeId));
        System.assertEquals(
            2500,
            sum(allocation.oneTimeIds) +
            sum(allocation.evergreenIds) +
            sum(allocation.termedIds)
        );
    }

    @IsTest
    static void allocationSupportsSmallStandaloneOnlyTarget() {
        RLM_FavoriteService.Allocation allocation = RLM_FavoriteService.allocate(1, makeRecipe());

        System.assertEquals(1, allocation.oneTimeIds.get('one-0'));
        System.assertEquals(true, allocation.bundleIds.isEmpty());
    }

    @IsTest
    static void productSetAllocationUsesExactRoundRobinLines() {
        RLM_FavoriteService.Recipe recipe = new RLM_FavoriteService.Recipe();
        recipe.version = 1;
        recipe.displayName = 'Back-to-School Essentials';
        recipe.priceBookId = '01s000000000001AAA';
        recipe.currencyCode = 'USD';
        recipe.productSetCode = 'SUQ-SET-ESSENTIALS';
        recipe.singleProducts = new List<RLM_FavoriteService.SingleRule>();
        for (Integer index = 0; index < 3; index++) {
            RLM_FavoriteService.SingleRule single =
                new RLM_FavoriteService.SingleRule();
            single.pbeId = 'one-' + index;
            single.sellingModel = 'OneTime';
            single.productCode = 'SUQ-BULK-' + index;
            single.sequence = index + 1;
            single.quantity = 2;
            recipe.singleProducts.add(single);
        }

        RLM_FavoriteService.Allocation allocation =
            RLM_FavoriteService.allocate(100, recipe);

        System.assertEquals(34, allocation.oneTimeIds.get('one-0'));
        System.assertEquals(33, allocation.oneTimeIds.get('one-1'));
        System.assertEquals(33, allocation.oneTimeIds.get('one-2'));
        System.assertEquals(100, sum(allocation.oneTimeIds));
        System.assertEquals(true, allocation.bundleIds.isEmpty());
    }

    @IsTest
    static void productSetBlankOrZeroCountDefaultsToMemberCount() {
        RLM_FavoriteService.Recipe recipe = new RLM_FavoriteService.Recipe();
        recipe.singleProducts = new List<RLM_FavoriteService.SingleRule>{
            new RLM_FavoriteService.SingleRule(),
            new RLM_FavoriteService.SingleRule(),
            new RLM_FavoriteService.SingleRule()
        };

        System.assertEquals(
            3,
            RLM_FavoriteService.productSetTargetCount(recipe, null)
        );
        System.assertEquals(
            3,
            RLM_FavoriteService.productSetTargetCount(recipe, 0)
        );
        System.assertEquals(
            100,
            RLM_FavoriteService.productSetTargetCount(recipe, 100)
        );
    }

    @IsTest
    static void allocationRejectsOutOfRangeCounts() {
        try {
            RLM_FavoriteService.allocate(5001, makeRecipe());
            System.assert(false, 'Expected Favorite count validation failure.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('between 1 and 5000'));
        }
    }

    @IsTest
    static void runFavoriteReturnsOperatorFacingValidationError() {
        Map<String, Object> result = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.runFavorite(null, 'Gold', 5001, 0, false)
        );

        System.assertEquals(false, result.get('success'));
        System.assert(String.valueOf(result.get('errorMessage')).contains('between 1 and 5000'));
    }

    @IsTest
    static void runFavoritePreparesCertifiedPriceBookForEmptyStandardQuote() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 product = new Product2(
            Name = 'Favorite Direct Shell Product',
            ProductCode = 'FAVORITE-DIRECT-SHELL',
            IsActive = true
        );
        insert product;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert pbe;
        Account account = new Account(Name = 'Favorite Direct Shell Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = 'Favorite Direct Shell Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = 'Empty Direct Favorite Shell',
            OpportunityId = opportunity.Id,
            Status = 'Draft'
        );
        insert quoteRow;
        RLM_FavoriteService.recipeOverrides.put(
            'DirectShellTest',
            makeValidRecipe(priceBookId, pbe.Id)
        );

        Map<String, Object> result = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.runFavorite(
                quoteRow.Id,
                'DirectShellTest',
                1,
                null,
                false
            )
        );

        System.assertEquals(true, result.get('success'));
        System.assertEquals(
            priceBookId,
            [SELECT Pricebook2Id FROM Quote WHERE Id = :quoteRow.Id].Pricebook2Id
        );
    }

    @IsTest
    static void allocationRejectsLargeBundleThatOvershootsTarget() {
        RLM_FavoriteService.Recipe recipe = makeRecipe();
        recipe.largeBundle.threshold = 1;
        recipe.largeBundle.expansion = 10;
        try {
            RLM_FavoriteService.allocate(2, recipe);
            System.assert(false, 'Expected invalid expansion failure.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('seed_large_stx_favorites'));
        }
    }

    @IsTest
    static void validateForQuoteAcceptsActiveCertifiedRecipe() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 product = new Product2(Name = 'Favorite Test Product', ProductCode = 'FAVORITE-TEST', IsActive = true);
        insert product;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert pbe;

        Account account = new Account(Name = 'Favorite Test Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = 'Favorite Test Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = 'Favorite Validation Quote',
            Pricebook2Id = priceBookId,
            OpportunityId = opportunity.Id,
            Status = 'Draft'
        );
        insert quoteRow;

        RLM_FavoriteService.Recipe recipe = makeValidRecipe(priceBookId, pbe.Id);
        RLM_FavoriteService.recipeOverrides.put('ValidationTest', recipe);

        RLM_FavoriteService.ValidationContext context =
            RLM_FavoriteService.validateForQuote(quoteRow.Id, 'ValidationTest');

        System.assertEquals(String.valueOf(priceBookId), context.recipe.priceBookId);
        System.assertEquals(0, context.existingLineCount);
        System.assertEquals(false, context.isLargeDeal);
    }

    @IsTest
    static void validateForQuoteAcceptsCertifiedPcmProductSet() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 setProduct = new Product2(
            Name = 'Back-to-School Essentials',
            ProductCode = 'SUQ-SET-ESSENTIALS',
            Type = 'Set',
            ProductClass = 'Set',
            IsActive = true
        );
        Product2 memberProduct = new Product2(
            Name = 'Back-to-School Member',
            ProductCode = 'SUQ-BULK-MEMBER',
            IsActive = true
        );
        insert new List<Product2>{ setProduct, memberProduct };
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = memberProduct.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert pbe;
        ProductRelationshipType relationshipType =
            new ProductRelationshipType(
                Name = 'Test Set to Set Component Relationship',
                MainProductRoleCat = 'Set',
                AssociatedProductRoleCat = 'SetComponent'
            );
        insert relationshipType;
        insert new ProductRelatedComponent(
            ParentProductId = setProduct.Id,
            ChildProductId = memberProduct.Id,
            ProductRelationshipTypeId = relationshipType.Id,
            Quantity = 2,
            Sequence = 1,
            IsComponentRequired = false,
            IsDefaultComponent = true,
            IsQuantityEditable = false
        );
        Account account = new Account(Name = 'Product Set Test Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = 'Product Set Test Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = 'Product Set Validation Quote',
            Pricebook2Id = priceBookId,
            OpportunityId = opportunity.Id,
            Status = 'Draft'
        );
        insert quoteRow;
        RLM_FavoriteService.recipeOverrides.put(
            'SuqBulkEssentialsTest',
            makeProductSetRecipe(
                priceBookId,
                pbe.Id,
                setProduct.ProductCode,
                memberProduct.ProductCode
            )
        );

        RLM_FavoriteService.ValidationContext context =
            RLM_FavoriteService.validateForQuote(
                quoteRow.Id,
                'SuqBulkEssentialsTest'
            );

        System.assertEquals(
            'SUQ-SET-ESSENTIALS',
            context.recipe.productSetCode
        );
        System.assertEquals(0, context.existingLineCount);
        System.assertEquals(
            1,
            RLM_FavoriteService.resolveProductSetTargetCount(
                'SuqBulkEssentialsTest',
                0
            )
        );
        try {
            RLM_FavoriteService.resolveProductSetTargetCount(
                'SuqBulkEssentialsTest',
                5001
            );
            System.assert(false, 'Expected an out-of-range count to be refused.');
        } catch (AuraHandledException expected) {
            System.assert(
                expected.getMessage().contains('between 1 and 5000')
            );
        }
    }

    @IsTest
    static void productSetWrapperRejectsFavoriteRecipe() {
        RLM_FavoriteService.recipeOverrides.put('GoldOnlyTest', makeRecipe());

        Map<String, Object> result =
            (Map<String, Object>) JSON.deserializeUntyped(
                RLM_FavoriteService.runProductSet(
                    null,
                    'GoldOnlyTest',
                    100,
                    0,
                    false
                )
            );

        System.assertEquals(false, result.get('success'));
        System.assert(
            String.valueOf(result.get('errorMessage')).contains(
                'Product Set codes'
            )
        );
        try {
            RLM_FavoriteService.resolveProductSetTargetCount(
                'GoldOnlyTest',
                null
            );
            System.assert(false, 'Expected Product Set resolution to fail.');
        } catch (AuraHandledException expected) {
            System.assert(
                expected.getMessage().contains('Product Set codes')
            );
        }
    }

    @IsTest
    static void runFavoriteRejectsProjectedStandardTotalAboveTwoThousand() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 product = new Product2(
            Name = 'Favorite Standard Guard Product',
            ProductCode = 'FAVORITE-STANDARD-GUARD',
            IsActive = true
        );
        insert product;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert pbe;
        Account account = new Account(Name = 'Favorite Standard Guard Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = 'Favorite Standard Guard Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = 'Favorite Standard Guard Quote',
            Pricebook2Id = priceBookId,
            OpportunityId = opportunity.Id,
            Status = 'Draft'
        );
        insert quoteRow;
        insert new QuoteLineItem(
            QuoteId = quoteRow.Id,
            PricebookEntryId = pbe.Id,
            Quantity = 1,
            UnitPrice = 1
        );
        RLM_FavoriteService.recipeOverrides.put(
            'StandardGuardTest',
            makeValidRecipe(priceBookId, pbe.Id)
        );

        Map<String, Object> result =
            (Map<String, Object>) JSON.deserializeUntyped(
                RLM_FavoriteService.runFavorite(
                    quoteRow.Id,
                    'StandardGuardTest',
                    2000,
                    null,
                    false
                )
            );

        System.assertEquals(false, result.get('success'));
        System.assert(
            String.valueOf(result.get('errorMessage')).contains(
                '2,000-line standard quote limit'
            )
        );
        // Nothing was enqueued: the validation failed before the Add Products job.
        System.assertEquals(0, Limits.getQueueableJobs());
        String quoteIdText = String.valueOf(quoteRow.Id);
        System.assertEquals(
            0,
            [SELECT COUNT() FROM RLM_Add_Products_Run__c WHERE Quote_Id__c = :quoteIdText]
        );
    }

    @IsTest
    static void prepareNewFavoriteQuotePersistsCertifiedPriceBook() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 product = new Product2(
            Name = 'Favorite Shell Product',
            ProductCode = 'FAVORITE-SHELL',
            IsActive = true
        );
        insert product;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert pbe;
        Account account = new Account(Name = 'Favorite Shell Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = 'Favorite Shell Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = 'Empty Favorite Shell',
            OpportunityId = opportunity.Id,
            Status = 'Draft'
        );
        insert quoteRow;
        RLM_FavoriteService.recipeOverrides.put(
            'ShellTest',
            makeValidRecipe(priceBookId, pbe.Id)
        );

        Map<String, Object> result = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.prepareNewFavoriteQuote(quoteRow.Id, 'ShellTest')
        );

        System.assertEquals(true, result.get('success'));
        System.assertEquals(
            priceBookId,
            [SELECT Pricebook2Id FROM Quote WHERE Id = :quoteRow.Id].Pricebook2Id
        );
    }

    @IsTest
    static void refusedStartLeavesQuoteAndRunUnchanged() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 product = new Product2(
            Name = 'Favorite Refused Product',
            ProductCode = 'FAVORITE-REFUSED',
            IsActive = true
        );
        insert product;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert pbe;
        Account account = new Account(Name = 'Favorite Refused Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = 'Favorite Refused Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30)
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = 'Favorite Refused Quote',
            OpportunityId = opportunity.Id,
            Status = 'Draft'
        );
        insert quoteRow;
        String quoteIdText = String.valueOf(quoteRow.Id);
        insert new RLM_Add_Products_Run__c(Quote_Id__c = quoteIdText, Status__c = 'Running');
        RLM_FavoriteService.recipeOverrides.put(
            'RefusedTest',
            makeValidRecipe(priceBookId, pbe.Id)
        );

        Map<String, Object> result = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.runFavorite(quoteRow.Id, 'RefusedTest', 1, null, false)
        );

        System.assertEquals(false, result.get('success'));
        System.assert(
            String.valueOf(result.get('errorMessage')).contains('already running'),
            String.valueOf(result.get('errorMessage'))
        );
        // The Price Book default set before the refusal is rolled back.
        System.assertEquals(
            null,
            [SELECT Pricebook2Id FROM Quote WHERE Id = :quoteRow.Id].Pricebook2Id
        );
        System.assertEquals(0, Limits.getQueueableJobs());
        System.assertEquals(
            'Running',
            [SELECT Status__c FROM RLM_Add_Products_Run__c WHERE Quote_Id__c = :quoteIdText].Status__c
        );
    }

    @IsTest
    // A quote that already holds lines always has a Price Book, so the guards for a quote
    // with lines and no Price Book cannot be reached from data; this covers the reachable
    // case: a quote on another Price Book is reported, never switched.
    static void prepareNewFavoriteQuoteDoesNotSwitchQuoteOnAnotherPriceBook() {
        Id certifiedPriceBookId = Test.getStandardPricebookId();
        Pricebook2 otherPriceBook = new Pricebook2(
            Name = 'Other Favorite Price Book',
            IsActive = true
        );
        insert otherPriceBook;
        Product2 product = new Product2(
            Name = 'Favorite Mismatch Product',
            ProductCode = 'FAVORITE-MISMATCH',
            IsActive = true
        );
        insert product;
        PricebookEntry certifiedPbe = new PricebookEntry(
            Pricebook2Id = certifiedPriceBookId,
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert certifiedPbe;
        PricebookEntry otherPbe = new PricebookEntry(
            Pricebook2Id = otherPriceBook.Id,
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert otherPbe;
        Account account = new Account(Name = 'Favorite Mismatch Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = 'Favorite Mismatch Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30),
            Pricebook2Id = otherPriceBook.Id
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = 'Non-empty Favorite Quote',
            OpportunityId = opportunity.Id,
            Pricebook2Id = otherPriceBook.Id,
            Status = 'Draft'
        );
        insert quoteRow;
        insert new QuoteLineItem(
            QuoteId = quoteRow.Id,
            PricebookEntryId = otherPbe.Id,
            Quantity = 1,
            UnitPrice = 1
        );
        RLM_FavoriteService.recipeOverrides.put(
            'MismatchTest',
            makeValidRecipe(certifiedPriceBookId, certifiedPbe.Id)
        );

        Map<String, Object> result = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.prepareNewFavoriteQuote(quoteRow.Id, 'MismatchTest')
        );

        System.assertEquals(false, result.get('success'));
        System.assert(
            String.valueOf(result.get('errorMessage')).contains('different Price Book')
        );
        System.assertEquals(
            otherPriceBook.Id,
            [SELECT Pricebook2Id FROM Quote WHERE Id = :quoteRow.Id].Pricebook2Id
        );
    }

    // Favorite rows are custom metadata, which a test cannot insert, and none ship with
    // these classes; these two tests check the JSON parses and, once Favorites are
    // seeded, that each option carries its keys.
    @IsTest
    static void getActiveFavoritesReturnsParseableOptions() {
        List<Object> favorites = (List<Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.getActiveFavorites()
        );
        for (Object option : favorites) {
            Map<String, Object> row = (Map<String, Object>) option;
            System.assert(String.isNotBlank((String) row.get('value')));
            System.assert(String.isNotBlank((String) row.get('label')));
            System.assertEquals(false, row.containsKey('memberCount'));
        }
    }

    @IsTest
    static void getActiveProductSetsReturnsParseableOptions() {
        List<Object> productSets = (List<Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.getActiveProductSets()
        );
        for (Object option : productSets) {
            Map<String, Object> row = (Map<String, Object>) option;
            System.assert(String.isNotBlank((String) row.get('value')));
            System.assert(row.get('memberCount') != null);
        }
    }

    @IsTest
    static void productSetEntryPointsReportAnUnknownSetWithoutThrowing() {
        Id quoteId = '0Q0000000000008CAA';
        Map<String, Object> run = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.runProductSet(quoteId, 'NoSuchProductSet', 0, null, false)
        );
        System.assertEquals(false, run.get('success'));
        System.assert(String.isNotBlank(String.valueOf(run.get('errorMessage'))));
        Map<String, Object> prepared = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.prepareNewProductSetQuote(quoteId, 'NoSuchProductSet')
        );
        System.assertEquals(false, prepared.get('success'));
        try {
            RLM_FavoriteService.resolveProductSetTargetCount('NoSuchProductSet', 0);
            System.assert(false, 'Expected an unknown Product Set to be refused.');
        } catch (AuraHandledException expected) {
            System.assert(String.isNotBlank(expected.getMessage()));
        }
    }

    @IsTest
    static void recipeIdsInFifteenCharacterFormAreMatchedToEighteen() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 product = new Product2(
            Name = 'Favorite Short Id Product',
            ProductCode = 'FAVORITE-SHORT-ID',
            IsActive = true
        );
        insert product;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert pbe;
        RLM_FavoriteService.Recipe recipe = makeValidRecipe(priceBookId, pbe.Id);
        recipe.priceBookId = String.valueOf(priceBookId).left(15);
        recipe.bulkBundle.pbeId = String.valueOf(pbe.Id).left(15);
        recipe.largeBundle.pbeId = String.valueOf(pbe.Id).left(15);
        for (RLM_FavoriteService.SingleRule single : recipe.singleProducts) {
            single.pbeId = String.valueOf(pbe.Id).left(15);
        }
        RLM_FavoriteService.recipeOverrides.put('ShortIdTest', recipe);

        RLM_FavoriteService.Recipe resolved = RLM_FavoriteService.resolveRecipe('ShortIdTest');

        System.assertEquals(String.valueOf(priceBookId), resolved.priceBookId);
        System.assertEquals(String.valueOf(pbe.Id), resolved.bulkBundle.pbeId);
        System.assertEquals(String.valueOf(pbe.Id), resolved.singleProducts[0].pbeId);
    }

    private static Integer sum(Map<String, Object> values) {
        Integer result = 0;
        for (Object value : values.values()) result += (Integer) value;
        return result;
    }
}
