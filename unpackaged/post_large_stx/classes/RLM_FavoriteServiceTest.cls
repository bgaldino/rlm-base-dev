@IsTest
private class RLM_FavoriteServiceTest {
    /** The currency a recipe is certified in: the running user's, which is what a quote created here defaults to. */
    private static String testCurrency() {
        return UserInfo.getDefaultCurrency();
    }

    private static RLM_FavoriteService.Recipe makeRecipe() {
        RLM_FavoriteService.Recipe recipe = new RLM_FavoriteService.Recipe();
        recipe.version = 1;
        recipe.displayName = 'Gold';
        recipe.priceBookId = '01s000000000001AAA';
        recipe.priceBookName = 'Standard Price Book';
        recipe.currencyCode = testCurrency();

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
        recipe.currencyCode = testCurrency();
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
        recipe.currencyCode = testCurrency();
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
            RLM_FavoriteService.runFavorite(null, 'Gold', 5001)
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
                1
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
                    100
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
    static void runFavoriteRejectsProjectedStandardTotalAboveOneThousand() {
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
                    1000
                )
            );

        System.assertEquals(false, result.get('success'));
        System.assert(
            String.valueOf(result.get('errorMessage')).contains(
                '1,000-line standard quote limit'
            )
        );
        // Nothing was enqueued: the validation failed before the Add Products job.
        System.assertEquals(0, Limits.getQueueableJobs());
        String quoteIdText = String.valueOf(quoteRow.Id);
        System.assertEquals(
            0,
            [SELECT COUNT() FROM RLM_Add_Products_Run__c WHERE RLM_Quote_Id__c = :quoteIdText WITH SYSTEM_MODE]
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
        insert as system new RLM_Add_Products_Run__c(RLM_Quote_Id__c = quoteIdText, RLM_Status__c = 'Running');
        RLM_FavoriteService.recipeOverrides.put(
            'RefusedTest',
            makeValidRecipe(priceBookId, pbe.Id)
        );

        Map<String, Object> result = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.runFavorite(quoteRow.Id, 'RefusedTest', 1)
        );

        System.assertEquals(false, result.get('success'));
        System.assert(
            String.valueOf(result.get('errorMessage')).contains('may still be adding lines'),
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
            [SELECT RLM_Status__c FROM RLM_Add_Products_Run__c WHERE RLM_Quote_Id__c = :quoteIdText WITH SYSTEM_MODE].RLM_Status__c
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
        // The seed task certifies the Standard Price Book only, so it is not offered as the fix.
        System.assert(
            !String.valueOf(result.get('errorMessage')).contains('Re-certify it with'),
            String.valueOf(result.get('errorMessage'))
        );
        System.assertEquals(
            otherPriceBook.Id,
            [SELECT Pricebook2Id FROM Quote WHERE Id = :quoteRow.Id].Pricebook2Id
        );
    }

    // Favorite rows are custom metadata, which a test cannot insert, so a row stands in
    // through activeRowOverrides.
    @IsTest
    static void getActiveFavoritesReturnsParseableOptions() {
        Id priceBookId = Test.getStandardPricebookId();
        PricebookEntry pbe = insertEntry(priceBookId, 'FAVORITE-LIST-GOLD');
        RLM_FavoriteService.activeRowOverrides = new List<RLM_Favorite__mdt>{
            new RLM_Favorite__mdt(
                DeveloperName = 'ListGold',
                RLM_Display_Name__c = 'List Gold',
                RLM_Active__c = true,
                RLM_Recipe_JSON__c = JSON.serialize(makeValidRecipe(priceBookId, pbe.Id))
            )
        };

        List<Object> favorites = (List<Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.getActiveFavorites()
        );

        System.assertEquals(1, favorites.size());
        Map<String, Object> row = (Map<String, Object>) favorites[0];
        System.assertEquals('ListGold', row.get('value'));
        System.assertEquals('List Gold', row.get('label'));
        System.assertEquals(false, row.containsKey('memberCount'));
    }

    @IsTest
    static void aFavoriteNamingAProductThatNeedsAChoiceCarriesAWarning() {
        Id priceBookId = Test.getStandardPricebookId();
        PricebookEntry plain = insertEntry(priceBookId, 'FAVORITE-LIST-PLAIN');
        Product2 needsAChoice = RLM_ProductConfigShapeTest.productNeedingAChoice('FAVORITE-LIST-CHOICE');
        PricebookEntry choice = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = needsAChoice.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert choice;
        RLM_FavoriteService.activeRowOverrides = new List<RLM_Favorite__mdt>{
            new RLM_Favorite__mdt(
                DeveloperName = 'ListPlain',
                RLM_Display_Name__c = 'List Plain',
                RLM_Active__c = true,
                RLM_Recipe_JSON__c = JSON.serialize(makeValidRecipe(priceBookId, plain.Id))
            ),
            new RLM_Favorite__mdt(
                DeveloperName = 'ListChoice',
                RLM_Display_Name__c = 'List Choice',
                RLM_Active__c = true,
                RLM_Recipe_JSON__c = JSON.serialize(makeValidRecipe(priceBookId, choice.Id))
            )
        };

        List<Object> favorites = (List<Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.getActiveFavorites()
        );

        System.assertEquals(2, favorites.size(), 'A warning never removes a Favorite from the list');
        Map<String, Object> byValue = new Map<String, Object>();
        for (Object favorite : favorites) {
            Map<String, Object> row = (Map<String, Object>) favorite;
            byValue.put(String.valueOf(row.get('value')), row);
        }
        System.assertEquals(false, ((Map<String, Object>) byValue.get('ListPlain')).containsKey('configurationWarning'));
        String warning = String.valueOf(((Map<String, Object>) byValue.get('ListChoice')).get('configurationWarning'));
        System.assert(warning.contains('FAVORITE-LIST-CHOICE'), warning);
        System.assert(!warning.contains('still added as named'), 'A list entry does not know the count, so it cannot promise a line: ' + warning);
    }

    @IsTest
    static void aFavoriteWhoseOnlyChoiceProductIsOnAnInactiveEntryCarriesNoWarning() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 needsAChoice = RLM_ProductConfigShapeTest.productNeedingAChoice('FAVORITE-LIST-INACTIVE');
        PricebookEntry inactive = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = needsAChoice.Id,
            UnitPrice = 1,
            IsActive = false
        );
        insert inactive;
        RLM_FavoriteService.activeRowOverrides = new List<RLM_Favorite__mdt>{
            new RLM_Favorite__mdt(
                DeveloperName = 'ListInactive',
                RLM_Display_Name__c = 'List Inactive',
                RLM_Active__c = true,
                RLM_Recipe_JSON__c = JSON.serialize(makeValidRecipe(priceBookId, inactive.Id))
            )
        };

        List<Object> favorites = (List<Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.getActiveFavorites()
        );

        System.assertEquals(1, favorites.size());
        System.assertEquals(
            false,
            ((Map<String, Object>) favorites[0]).containsKey('configurationWarning'),
            'The run skips an inactive entry, so the list does not warn about it'
        );
    }

    @IsTest
    static void getActiveProductSetsReturnsParseableOptions() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 setProduct = new Product2(
            Name = 'List Set',
            ProductCode = 'LIST-SET',
            Type = 'Set',
            IsActive = true
        );
        insert setProduct;
        PricebookEntry pbe = insertEntry(priceBookId, 'LIST-SET-MEMBER');
        ProductRelationshipType relationshipType = new ProductRelationshipType(
            Name = 'List Set to Set Component Relationship',
            MainProductRoleCat = 'Set',
            AssociatedProductRoleCat = 'SetComponent'
        );
        insert relationshipType;
        insert new ProductRelatedComponent(
            ParentProductId = setProduct.Id,
            ChildProductId = pbe.Product2Id,
            ProductRelationshipTypeId = relationshipType.Id,
            Quantity = 2,
            Sequence = 1,
            IsComponentRequired = false,
            IsDefaultComponent = true,
            IsQuantityEditable = false
        );
        RLM_FavoriteService.activeRowOverrides = new List<RLM_Favorite__mdt>{
            new RLM_Favorite__mdt(
                DeveloperName = 'ListSet',
                RLM_Display_Name__c = 'List Set Favorite',
                RLM_Active__c = true,
                RLM_Recipe_JSON__c = JSON.serialize(
                    makeProductSetRecipe(priceBookId, pbe.Id, 'LIST-SET', 'LIST-SET-MEMBER')
                )
            )
        };

        List<Object> productSets = (List<Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.getActiveProductSets()
        );

        System.assertEquals(1, productSets.size());
        Map<String, Object> row = (Map<String, Object>) productSets[0];
        System.assertEquals('ListSet', row.get('value'));
        System.assertEquals('List Set Favorite', row.get('label'));
        System.assertEquals(1, row.get('memberCount'));
    }

    @IsTest
    static void productSetEntryPointsReportAnUnknownSetWithoutThrowing() {
        Id quoteId = '0Q0000000000008CAA';
        Map<String, Object> run = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.runProductSet(quoteId, 'NoSuchProductSet', 0)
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

    private static RLM_FavoriteService.ValidationContext contextWith(Integer existingLines, Boolean largeDeal) {
        RLM_FavoriteService.ValidationContext context = new RLM_FavoriteService.ValidationContext();
        context.existingLineCount = existingLines;
        context.isLargeDeal = largeDeal;
        return context;
    }

    private static String refusalFor(RLM_FavoriteService.ValidationContext context, Integer target) {
        try {
            RLM_FavoriteService.assertCapacity(context, target);
        } catch (RLM_FavoriteService.FavoriteConfigurationException refused) {
            return refused.getMessage();
        }
        return null;
    }

    @IsTest
    static void standardQuoteCeilingIsOneThousandLines() {
        System.assertEquals(1000, RLM_FavoriteService.STANDARD_QUOTE_LINE_LIMIT);
        System.assertEquals(null, refusalFor(contextWith(900, false), 100));
        String refused = refusalFor(contextWith(900, false), 101);
        System.assert(refused != null && refused.contains('1,000-line standard quote limit'), refused);
        System.assertEquals(null, refusalFor(contextWith(0, false), 1000));
        System.assert(refusalFor(contextWith(0, false), 1001) != null);
    }

    @IsTest
    static void largeDealCeilingIsFifteenThousandLines() {
        System.assertEquals(15000, RLM_FavoriteService.LARGE_DEAL_QUOTE_LINE_LIMIT);
        // Far above the standard ceiling and still allowed.
        System.assertEquals(null, refusalFor(contextWith(14000, true), 1000));
        String refused = refusalFor(contextWith(14000, true), 1001);
        System.assert(refused != null && refused.contains('15,000-line Large Deal'), refused);
    }

    @IsTest
    static void fieldLookupIsCaseInsensitiveBecauseSchemaKeysAreLowercase() {
        Map<String, Schema.SObjectField> fields = new Map<String, Schema.SObjectField>{ 'islargedeal' => null };
        System.assertEquals(true, RLM_FavoriteService.hasField(fields, 'IsLargeDeal'));
        System.assertEquals(false, RLM_FavoriteService.hasField(fields, 'NotAField'));
        // The real describe map is lowercase, which is what made the mixed-case check miss.
        Map<String, Schema.SObjectField> quoteFields = Schema.SObjectType.Quote.fields.getMap();
        System.assertEquals(true, RLM_FavoriteService.hasField(quoteFields, 'Pricebook2Id'));
    }

    private static Quote insertQuote(Id priceBookId, String name) {
        Account account = new Account(Name = name + ' Account');
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = name + ' Opportunity',
            AccountId = account.Id,
            StageName = 'Prospecting',
            CloseDate = Date.today().addDays(30),
            Pricebook2Id = priceBookId
        );
        insert opportunity;
        Quote quoteRow = new Quote(
            Name = name,
            Pricebook2Id = priceBookId,
            OpportunityId = opportunity.Id,
            Status = 'Draft'
        );
        insert quoteRow;
        return quoteRow;
    }

    private static PricebookEntry insertEntry(Id priceBookId, String code) {
        Product2 product = new Product2(Name = code, ProductCode = code, IsActive = true);
        insert product;
        PricebookEntry pbe = new PricebookEntry(
            Pricebook2Id = priceBookId,
            Product2Id = product.Id,
            UnitPrice = 1,
            IsActive = true
        );
        insert pbe;
        return pbe;
    }

    @IsTest
    static void largeDealFlagOnTheQuoteIsReadFromTheLowercaseDescribeKey() {
        System.assert(
            Schema.SObjectType.Quote.fields.getMap().containsKey('islargedeal'),
            'This test needs the Quote.IsLargeDeal field.'
        );
        Id priceBookId = Test.getStandardPricebookId();
        PricebookEntry pbe = insertEntry(priceBookId, 'FAVORITE-LARGE-FLAG');
        Quote quoteRow = insertQuote(priceBookId, 'Favorite Large Flag Quote');
        quoteRow.put('IsLargeDeal', true);
        update quoteRow;
        RLM_FavoriteService.recipeOverrides.put('LargeFlagTest', makeValidRecipe(priceBookId, pbe.Id));

        RLM_FavoriteService.ValidationContext context =
            RLM_FavoriteService.validateForQuote(quoteRow.Id, 'LargeFlagTest');

        System.assertEquals(true, context.isLargeDeal);
    }

    @IsTest
    static void aNonQuoteIdIsRefused() {
        Account account = new Account(Name = 'Not A Quote');
        insert account;
        try {
            RLM_FavoriteService.validateForQuote(account.Id, 'Gold');
            System.assert(false, 'Expected an Account Id to be refused.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('valid quote Id'), expected.getMessage());
        }
    }

    @IsTest
    static void aQuoteTheUserCannotReadGetsAnAccessMessageNotACertificationMessage() {
        List<Profile> profiles = [SELECT Id FROM Profile WHERE Name = 'Minimum Access - Salesforce' LIMIT 1];
        System.assert(!profiles.isEmpty(), 'This test needs the Minimum Access - Salesforce profile (a profile without Quote access).');
        Id priceBookId = Test.getStandardPricebookId();
        PricebookEntry pbe = insertEntry(priceBookId, 'FAVORITE-NO-ACCESS');
        Quote quoteRow = insertQuote(priceBookId, 'Favorite No Access Quote');
        RLM_FavoriteService.recipeOverrides.put('NoAccessTest', makeValidRecipe(priceBookId, pbe.Id));
        User reader = new User(
            Alias = 'rlmnoac',
            Email = 'rlm.no.access@example.com',
            EmailEncodingKey = 'UTF-8',
            LastName = 'No Access',
            LanguageLocaleKey = 'en_US',
            LocaleSidKey = 'en_US',
            ProfileId = profiles[0].Id,
            TimeZoneSidKey = 'America/Los_Angeles',
            Username = 'rlm.no.access.' + String.valueOf(Crypto.getRandomInteger()) + '@example.com'
        );
        System.runAs(new User(Id = UserInfo.getUserId())) {
            insert reader;
        }

        String message;
        System.runAs(reader) {
            Map<String, Object> result = (Map<String, Object>) JSON.deserializeUntyped(
                RLM_FavoriteService.runFavorite(quoteRow.Id, 'NoAccessTest', 1)
            );
            System.assertEquals(false, result.get('success'));
            message = String.valueOf(result.get('errorMessage'));
        }
        System.assertEquals('You do not have access to this quote.', message);
    }

    @IsTest
    static void aProductSetRecipeThatNoLongerMatchesDoesNotSendTheOperatorToTheSeedTask() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 setProduct = new Product2(
            Name = 'Stale Set',
            ProductCode = 'STALE-SET',
            Type = 'Set',
            IsActive = true
        );
        insert setProduct;
        PricebookEntry pbe = insertEntry(priceBookId, 'STALE-SET-MEMBER');
        Quote quoteRow = insertQuote(priceBookId, 'Stale Set Quote');
        // The set has no members, so the recipe's member does not match the catalog.
        RLM_FavoriteService.recipeOverrides.put(
            'StaleSetTest',
            makeProductSetRecipe(priceBookId, pbe.Id, 'STALE-SET', 'STALE-SET-MEMBER')
        );

        try {
            RLM_FavoriteService.validateForQuote(quoteRow.Id, 'StaleSetTest');
            System.assert(false, 'Expected the stale Product Set to be refused.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('Product Set codes'), expected.getMessage());
            System.assert(!expected.getMessage().contains('Re-certify it with'), expected.getMessage());
            System.assert(expected.getMessage().contains('does not write Product Set recipes'), expected.getMessage());
        }
    }

    @IsTest
    static void aQuoteOnAnotherPriceBookIsNotToldToUseTheSeedTaskToFixIt() {
        Id certifiedPriceBookId = Test.getStandardPricebookId();
        Pricebook2 otherPriceBook = new Pricebook2(Name = 'Other Validate Price Book', IsActive = true);
        insert otherPriceBook;
        PricebookEntry certifiedPbe = insertEntry(certifiedPriceBookId, 'FAVORITE-OTHER-BOOK');
        Quote quoteRow = insertQuote(otherPriceBook.Id, 'Favorite Other Book Quote');
        RLM_FavoriteService.recipeOverrides.put(
            'OtherBookTest',
            makeValidRecipe(certifiedPriceBookId, certifiedPbe.Id)
        );

        try {
            RLM_FavoriteService.validateForQuote(quoteRow.Id, 'OtherBookTest');
            System.assert(false, 'Expected a quote on another Price Book to be refused.');
        } catch (RLM_FavoriteService.FavoriteConfigurationException expected) {
            System.assert(expected.getMessage().contains('different Price Book'), expected.getMessage());
            System.assert(!expected.getMessage().contains('Re-certify it with'), expected.getMessage());
            System.assert(expected.getMessage().contains('Standard Price Book only'), expected.getMessage());
        }
    }

    @IsTest
    static void productSetListQueriesOncePerObjectNoMatterHowManyFavorites() {
        Id priceBookId = Test.getStandardPricebookId();
        Product2 setProduct = new Product2(
            Name = 'Many Set',
            ProductCode = 'MANY-SET',
            Type = 'Set',
            IsActive = true
        );
        insert setProduct;
        PricebookEntry pbe = insertEntry(priceBookId, 'MANY-SET-MEMBER');
        ProductRelationshipType relationshipType = new ProductRelationshipType(
            Name = 'Many Set to Set Component Relationship',
            MainProductRoleCat = 'Set',
            AssociatedProductRoleCat = 'SetComponent'
        );
        insert relationshipType;
        insert new ProductRelatedComponent(
            ParentProductId = setProduct.Id,
            ChildProductId = pbe.Product2Id,
            ProductRelationshipTypeId = relationshipType.Id,
            Quantity = 2,
            Sequence = 1,
            IsComponentRequired = false,
            IsDefaultComponent = true,
            IsQuantityEditable = false
        );

        // More than 34 Favorites: the earlier code ran three queries each and passed the
        // 100-query limit at 34. Custom metadata cannot be inserted, so the rows are in memory.
        Integer favoriteCount = 40;
        List<RLM_Favorite__mdt> rows = new List<RLM_Favorite__mdt>();
        for (Integer i = 0; i < favoriteCount; i++) {
            rows.add(new RLM_Favorite__mdt(
                DeveloperName = 'ManySet' + i,
                RLM_Display_Name__c = 'Many ' + i,
                RLM_Active__c = true,
                RLM_Recipe_JSON__c = JSON.serialize(
                    makeProductSetRecipe(priceBookId, pbe.Id, 'MANY-SET', 'MANY-SET-MEMBER')
                )
            ));
        }
        // One whose set is not in the catalog is left out, and does not cost the others.
        rows.add(new RLM_Favorite__mdt(
            DeveloperName = 'ManySetGone',
            RLM_Display_Name__c = 'Many Gone',
            RLM_Active__c = true,
            RLM_Recipe_JSON__c = JSON.serialize(
                makeProductSetRecipe(priceBookId, pbe.Id, 'NO-SUCH-SET', 'MANY-SET-MEMBER')
            )
        ));
        // One that is not a Product Set recipe is not a Product Set option.
        rows.add(new RLM_Favorite__mdt(
            DeveloperName = 'ManyGold',
            RLM_Display_Name__c = 'Many Gold',
            RLM_Active__c = true,
            RLM_Recipe_JSON__c = JSON.serialize(makeValidRecipe(priceBookId, pbe.Id))
        ));
        RLM_FavoriteService.activeRowOverrides = rows;

        Integer queriesBefore = Limits.getQueries();
        List<Object> options = (List<Object>) JSON.deserializeUntyped(
            RLM_FavoriteService.getActiveProductSets()
        );
        Integer queriesUsed = Limits.getQueries() - queriesBefore;

        System.assertEquals(favoriteCount, options.size());
        // Three for the list and, with no required attribute in this data, two for the configuration
        // check, so five here and at most six allowed (eight when a required attribute exists, which
        // this data does not have). None grows with the number of Favorites.
        System.assert(queriesUsed <= 6, 'Expected at most 6 queries for the list and its configuration check, used ' + queriesUsed);
        Set<String> values = new Set<String>();
        for (Object option : options) {
            values.add(String.valueOf(((Map<String, Object>) option).get('value')));
        }
        System.assert(!values.contains('ManySetGone'));
        System.assert(!values.contains('ManyGold'));
    }

    private static Integer sum(Map<String, Object> values) {
        Integer result = 0;
        for (Object value : values.values()) result += (Integer) value;
        return result;
    }
}
