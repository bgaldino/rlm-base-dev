/**
 * Resolves org-certified Favorite recipes and runs the existing Add Products engine.
 * Runtime never discovers or substitutes products; operators must revalidate stale recipes.
 */
public with sharing class RLM_FavoriteService {
    public static final String DEFAULT_FAVORITE = 'Gold';
    public static final Integer MIN_COUNT = 1;
    public static final Integer MAX_COUNT = 5000;
    public static final Integer LARGE_DEAL_COUNT_THRESHOLD = 2000;
    public static final Integer LARGE_DEAL_QUOTE_LINE_LIMIT = 15000;
    private static final String REVALIDATE_MESSAGE =
        'Favorite configuration is missing or stale. Re-certify it with the seed_large_stx_favorites task before trying again.';
    private static final String REVALIDATE_PRODUCT_SET_MESSAGE =
        'Product Set configuration is missing or stale. Check the Product Set codes on the Favorite recipe, then re-certify it with the seed_large_stx_favorites task.';

    @TestVisible private static Map<String, Recipe> recipeOverrides = new Map<String, Recipe>();

    public class FavoriteConfigurationException extends Exception {}

    public class Recipe {
        public Integer version;
        public String displayName;
        public String priceBookId;
        public String priceBookName;
        public String currencyCode;
        public String productSetCode;
        public BundleRule bulkBundle;
        public BundleRule largeBundle;
        public List<SingleRule> singleProducts;
    }

    public class BundleRule {
        public String pbeId;
        public Integer expansion;
        public Integer divisor;
        public Integer maxQuantity;
        public Integer threshold;
        public List<Integer> excludedTargets;
    }

    public class SingleRule {
        public String pbeId;
        public String sellingModel;
        public String productCode;
        public Integer sequence;
        public Decimal quantity;
    }

    public class Allocation {
        public Map<String, Object> oneTimeIds = new Map<String, Object>();
        public Map<String, Object> evergreenIds = new Map<String, Object>();
        public Map<String, Object> termedIds = new Map<String, Object>();
        public Map<String, Object> bundleIds = new Map<String, Object>();
    }

    public class ValidationContext {
        public Recipe recipe;
        public Integer existingLineCount;
        public Boolean isLargeDeal;
    }

    public static Id certifiedPriceBookId(String favoriteDeveloperName) {
        return Id.valueOf(resolveRecipe(favoriteDeveloperName).priceBookId);
    }

    public static String certifiedCurrencyCode(String favoriteDeveloperName) {
        return resolveRecipe(favoriteDeveloperName).currencyCode;
    }

    @AuraEnabled(cacheable=true)
    public static String getActiveFavorites() {
        return JSON.serialize(activeRecipeOptions(false));
    }

    @AuraEnabled(cacheable=true)
    public static String getActiveProductSets() {
        return JSON.serialize(activeRecipeOptions(true));
    }

    private static List<Map<String, Object>> activeRecipeOptions(
        Boolean productSetsOnly
    ) {
        List<Map<String, Object>> result = new List<Map<String, Object>>();
        for (RLM_Favorite__mdt row : [
            SELECT DeveloperName, Display_Name__c, Recipe_JSON__c
            FROM RLM_Favorite__mdt
            WHERE Active__c = true
            WITH USER_MODE
            ORDER BY Display_Name__c
        ]) {
            Integer memberCount;
            try {
                Recipe recipe = (Recipe) JSON.deserialize(
                    row.Recipe_JSON__c,
                    Recipe.class
                );
                Boolean isProductSet = String.isNotBlank(recipe.productSetCode);
                if (isProductSet != productSetsOnly) continue;
                validateRecipeShape(recipe);
                if (isProductSet) {
                    validateProductSetCatalog(recipe, loadValidPbes(recipe));
                    memberCount = recipe.singleProducts.size();
                }
            } catch (Exception ignoredInvalidRecipe) {
                continue;
            }
            Map<String, Object> option = new Map<String, Object>{
                'value' => row.DeveloperName,
                'label' => String.isBlank(row.Display_Name__c) ? row.DeveloperName : row.Display_Name__c
            };
            if (productSetsOnly) option.put('memberCount', memberCount);
            result.add(option);
        }
        return result;
    }

    @AuraEnabled
    public static String prepareNewProductSetQuote(
        Id quoteId,
        String productSetDeveloperName
    ) {
        try {
            requireProductSetRecipe(productSetDeveloperName);
            return prepareNewFavoriteQuote(quoteId, productSetDeveloperName);
        } catch (FavoriteConfigurationException e) {
            return JSON.serialize(new Map<String, Object>{
                'success' => false,
                'quoteId' => quoteId,
                'errorMessage' => e.getMessage()
            });
        } catch (Exception e) {
            return unexpectedFailure(quoteId, e);
        }
    }

    @AuraEnabled
    public static String runProductSet(
        Id quoteId,
        String productSetDeveloperName,
        Integer targetCount,
        Integer startLineCount,
        Boolean showTimerBanner
    ) {
        try {
            Recipe recipe = requireProductSetRecipe(productSetDeveloperName);
            return runFavorite(
                quoteId,
                productSetDeveloperName,
                productSetTargetCount(recipe, targetCount),
                startLineCount,
                showTimerBanner
            );
        } catch (FavoriteConfigurationException e) {
            return JSON.serialize(new Map<String, Object>{
                'success' => false,
                'quoteId' => quoteId,
                'errorMessage' => e.getMessage()
            });
        } catch (Exception e) {
            return unexpectedFailure(quoteId, e);
        }
    }

    @AuraEnabled
    public static Integer resolveProductSetTargetCount(
        String productSetDeveloperName,
        Integer targetCount
    ) {
        try {
            Recipe recipe = requireProductSetRecipe(productSetDeveloperName);
            validateProductSetCatalog(recipe, loadValidPbes(recipe));
            Integer resolved = productSetTargetCount(recipe, targetCount);
            // The run refuses a count outside 1 to 5000, so the preview does too.
            validateRequestedCount(resolved);
            return resolved;
        } catch (FavoriteConfigurationException e) {
            AuraHandledException handled = new AuraHandledException(e.getMessage());
            handled.setMessage(e.getMessage());
            throw handled;
        } catch (Exception e) {
            System.debug(LoggingLevel.ERROR, 'Product Set check failed: ' + e.getMessage() + '\n' + e.getStackTraceString());
            String fixed = 'The Product Set could not be checked. Ask an administrator to check the debug log.';
            AuraHandledException handled = new AuraHandledException(fixed);
            handled.setMessage(fixed);
            throw handled;
        }
    }

    private static String unexpectedFailure(Id quoteId, Exception e) {
        System.debug(LoggingLevel.ERROR, 'Favorite request failed: ' + e.getMessage() + '\n' + e.getStackTraceString());
        return JSON.serialize(new Map<String, Object>{
            'success' => false,
            'quoteId' => quoteId,
            'errorMessage' => 'The Favorite request failed. Ask an administrator to check the debug log.'
        });
    }

    @TestVisible
    private static Integer productSetTargetCount(
        Recipe recipe,
        Integer targetCount
    ) {
        return targetCount == null || targetCount == 0
            ? recipe.singleProducts.size()
            : targetCount;
    }

    /**
     * Persists missing certified quote context on an empty Favorite quote.
     * Existing Price Books are never switched.
     */
    @AuraEnabled
    public static String prepareNewFavoriteQuote(Id quoteId, String favoriteDeveloperName) {
        // Errors are returned, not thrown, so roll back a Price Book default whose
        // Favorite then fails validation.
        Savepoint beforePrepare = Database.setSavepoint();
        try {
            prepareMissingQuoteContext(quoteId, favoriteDeveloperName);
            ValidationContext context = validateForQuote(quoteId, favoriteDeveloperName);
            return JSON.serialize(new Map<String, Object>{
                'success' => true,
                'quoteId' => quoteId,
                'priceBookId' => context.recipe.priceBookId,
                'currencyCode' => context.recipe.currencyCode
            });
        } catch (FavoriteConfigurationException e) {
            Database.rollback(beforePrepare);
            return JSON.serialize(new Map<String, Object>{
                'success' => false,
                'quoteId' => quoteId,
                'errorMessage' => e.getMessage()
            });
        } catch (Exception e) {
            Database.rollback(beforePrepare);
            System.debug(LoggingLevel.ERROR, 'Unable to prepare quote for Favorite: ' + e.getMessage() + '\n' + e.getStackTraceString());
            return JSON.serialize(new Map<String, Object>{
                'success' => false,
                'quoteId' => quoteId,
                'errorMessage' => 'Unable to prepare the quote for this Favorite. Ask an administrator to check the debug log.'
            });
        }
    }

    public static void prepareMissingQuoteContext(
        Id quoteId,
        String favoriteDeveloperName
    ) {
        if (quoteId == null) {
            throw new FavoriteConfigurationException('Quote Id is required.');
        }
        Recipe recipe = resolveRecipe(favoriteDeveloperName);
        Map<String, Schema.SObjectField> quoteFields =
            Schema.SObjectType.Quote.fields.getMap();
        String quoteSoql = 'SELECT Id, Pricebook2Id, LineItemCount';
        if (UserInfo.isMultiCurrencyOrganization()) {
            quoteSoql += ', CurrencyIsoCode';
        }
        quoteSoql += ' FROM Quote WHERE Id = :quoteId WITH USER_MODE LIMIT 1';
        Quote quoteRow = Database.query(quoteSoql);
        if (quoteRow.Pricebook2Id != null) {
            return;
        }
        assertCanEdit(quoteId);

        Integer persistedLines = [
            SELECT COUNT()
            FROM QuoteLineItem
            WHERE QuoteId = :quoteId
            WITH USER_MODE
        ];
        if (
            persistedLines != 0 ||
            (quoteRow.LineItemCount != null && quoteRow.LineItemCount != 0)
        ) {
            throw new FavoriteConfigurationException(
                'A Price Book can be defaulted only on an empty Quote.'
            );
        }
        if (
            !Schema.sObjectType.Quote.isUpdateable() ||
            !Schema.sObjectType.Quote.fields.Pricebook2Id.isUpdateable()
        ) {
            throw new FavoriteConfigurationException(
                'The running user cannot set the certified Price Book.'
            );
        }

        Quote updateRow = new Quote(
            Id = quoteId,
            Pricebook2Id = Id.valueOf(recipe.priceBookId)
        );
        Boolean currencyMissingOrDifferent =
            UserInfo.isMultiCurrencyOrganization() &&
            String.isNotBlank(recipe.currencyCode) &&
            String.valueOf(quoteRow.get('CurrencyIsoCode')) !=
                recipe.currencyCode;
        if (currencyMissingOrDifferent) {
            if (
                !quoteFields.get('CurrencyIsoCode').getDescribe().isUpdateable()
            ) {
                throw new FavoriteConfigurationException(
                    'The running user cannot set the certified currency.'
                );
            }
            updateRow.put('CurrencyIsoCode', recipe.currencyCode);
        }
        update as user updateRow;
    }

    /**
     * UI entry point. A quote not marked Large Deal holds at most 2,000 lines; a
     * Large Deal quote holds at most LARGE_DEAL_QUOTE_LINE_LIMIT lines.
     * The existing Add Products queueable remains the execution engine.
     */
    @AuraEnabled
    public static String runFavorite(
        Id quoteId,
        String favoriteDeveloperName,
        Integer targetCount,
        Integer startLineCount,
        Boolean showTimerBanner
    ) {
        // This method returns its errors instead of throwing them, so the transaction
        // commits; the rollback keeps a refused or failed start from leaving the run
        // marked Running or the quote's Price Book changed.
        Savepoint beforeStart = Database.setSavepoint();
        try {
            String favoriteName = normalizeFavoriteName(favoriteDeveloperName);
            validateRequestedCount(targetCount);
            prepareMissingQuoteContext(quoteId, favoriteName);
            ValidationContext context = validateForQuote(quoteId, favoriteName);
            assertCapacity(context, targetCount);

            Integer effectiveStartLineCount =
                startLineCount == null ? context.existingLineCount : startLineCount;
            RLM_DemoInvocableAction.enqueueValidatedFavorite(
                quoteId,
                targetCount,
                effectiveStartLineCount,
                showTimerBanner,
                favoriteName
            );

            return JSON.serialize(new Map<String, Object>{
                'success' => true,
                'quoteId' => quoteId,
                'favoriteName' => favoriteName,
                'requestedCount' => targetCount,
                'startLineCount' => effectiveStartLineCount,
                'largeDeal' => context.isLargeDeal
            });
        } catch (FavoriteConfigurationException e) {
            Database.rollback(beforeStart);
            return JSON.serialize(new Map<String, Object>{
                'success' => false,
                'quoteId' => quoteId,
                'errorMessage' => e.getMessage()
            });
        } catch (Exception e) {
            Database.rollback(beforeStart);
            System.debug(LoggingLevel.ERROR, 'Favorite could not start: ' + e.getMessage() + '\n' + e.getStackTraceString());
            return JSON.serialize(new Map<String, Object>{
                'success' => false,
                'quoteId' => quoteId,
                'errorMessage' => 'The Favorite could not start. Ask an administrator to check the debug log.'
            });
        }
    }

    /** One place for the line ceilings: 2,000 standard, the certified limit for a Large Deal quote. */
    public static void assertCapacity(ValidationContext context, Integer targetCount) {
        if (
            context.isLargeDeal != true &&
            context.existingLineCount + targetCount > LARGE_DEAL_COUNT_THRESHOLD
        ) {
            throw new FavoriteConfigurationException(
                'Favorite would exceed the 2,000-line standard quote limit. ' +
                'Mark the quote as Large Deal in the Set Up Quote builder, then run this Favorite again. ' +
                'Current lines: ' + context.existingLineCount +
                ', requested: ' + targetCount + '.'
            );
        }
        if (
            context.isLargeDeal == true &&
            context.existingLineCount + targetCount > LARGE_DEAL_QUOTE_LINE_LIMIT
        ) {
            throw new FavoriteConfigurationException(
                'Favorite would exceed the certified ' +
                LARGE_DEAL_QUOTE_LINE_LIMIT +
                '-line Large Deal quote capacity. Current lines: ' +
                context.existingLineCount +
                ', requested: ' +
                targetCount +
                '. Request fewer lines or use a different quote.'
            );
        }
    }

    public static ValidationContext validateForQuote(Id quoteId, String favoriteDeveloperName) {
        if (quoteId == null) {
            throw new FavoriteConfigurationException('Quote Id is required.');
        }
        Recipe recipe = resolveRecipe(favoriteDeveloperName);
        Set<String> requiredPbeIds = collectPbeIds(recipe);
        if (requiredPbeIds.isEmpty()) {
            throw new FavoriteConfigurationException(REVALIDATE_MESSAGE);
        }

        Map<String, Schema.SObjectField> quoteFields = Schema.SObjectType.Quote.fields.getMap();
        String quoteSoql = 'SELECT Pricebook2Id, LineItemCount';
        if (quoteFields.containsKey('IsLargeDeal')) quoteSoql += ', IsLargeDeal';
        if (UserInfo.isMultiCurrencyOrganization()) quoteSoql += ', CurrencyIsoCode';
        quoteSoql += ' FROM Quote WHERE Id = :quoteId WITH USER_MODE LIMIT 1';
        Quote quoteRow;
        try {
            quoteRow = Database.query(quoteSoql);
        } catch (Exception e) {
            System.debug(LoggingLevel.ERROR, 'Unable to validate the quote for Favorites: ' + e.getMessage());
            throw new FavoriteConfigurationException('Unable to read this quote. Check that you can view it, then run the Favorite again.');
        }

        assertCanEdit(quoteId);

        if (String.isBlank(recipe.priceBookId) || String.valueOf(quoteRow.Pricebook2Id) != recipe.priceBookId) {
            throw new FavoriteConfigurationException(
                'This Favorite is certified for a different Price Book. Re-certify it with the seed_large_stx_favorites task.'
            );
        }
        if (
            UserInfo.isMultiCurrencyOrganization() &&
            String.isNotBlank(recipe.currencyCode) &&
            String.valueOf(quoteRow.get('CurrencyIsoCode')) != recipe.currencyCode
        ) {
            throw new FavoriteConfigurationException(
                'This Favorite is certified for ' + recipe.currencyCode + '. Re-certify it for this currency with the seed_large_stx_favorites task.'
            );
        }

        Map<String, PricebookEntry> validPbes = loadValidPbes(recipe);
        if (validPbes.size() != requiredPbeIds.size()) {
            throw configurationException(recipe);
        }
        if (String.isNotBlank(recipe.productSetCode)) {
            validateProductSetCatalog(recipe, validPbes);
        }

        ValidationContext result = new ValidationContext();
        result.recipe = recipe;
        result.existingLineCount = quoteRow.LineItemCount == null ? 0 : Integer.valueOf(quoteRow.LineItemCount);
        result.isLargeDeal =
            quoteFields.containsKey('IsLargeDeal') && quoteRow.get('IsLargeDeal') == true;
        return result;
    }

    /**
     * The platform save that adds the lines runs with full access rights, so confirm the
     * running user may edit this quote; read access alone is not enough.
     * UserRecordAccess answers for the running user and takes no USER_MODE clause.
     */
    private static void assertCanEdit(Id quoteId) {
        List<UserRecordAccess> access = [
            SELECT RecordId, HasEditAccess
            FROM UserRecordAccess
            WHERE UserId = :UserInfo.getUserId() AND RecordId = :quoteId
            LIMIT 1
        ];
        if (access.isEmpty() || access[0].HasEditAccess != true) {
            throw new FavoriteConfigurationException(
                'You need edit access to this quote to add Favorite products.'
            );
        }
    }

    public static Recipe resolveRecipe(String favoriteDeveloperName) {
        String favoriteName = normalizeFavoriteName(favoriteDeveloperName);
        if (Test.isRunningTest() && recipeOverrides.containsKey(favoriteName)) {
            Recipe overrideRecipe = recipeOverrides.get(favoriteName);
            validateRecipeShape(overrideRecipe);
            return overrideRecipe;
        }

        // Custom Metadata static accessors truncate Long Text Area values. Use SOQL so the
        // complete JSON recipe is available at runtime.
        List<RLM_Favorite__mdt> rows = [
            SELECT Active__c, Display_Name__c, Recipe_JSON__c
            FROM RLM_Favorite__mdt
            WHERE DeveloperName = :favoriteName
            WITH USER_MODE
            LIMIT 1
        ];
        RLM_Favorite__mdt row = rows.isEmpty() ? null : rows[0];
        if (row == null || row.Active__c != true || String.isBlank(row.Recipe_JSON__c)) {
            throw new FavoriteConfigurationException(REVALIDATE_MESSAGE);
        }
        try {
            Recipe recipe = (Recipe) JSON.deserialize(row.Recipe_JSON__c, Recipe.class);
            if (String.isBlank(recipe.displayName)) recipe.displayName = row.Display_Name__c;
            validateRecipeShape(recipe);
            return recipe;
        } catch (FavoriteConfigurationException e) {
            throw e;
        } catch (Exception e) {
            System.debug(LoggingLevel.ERROR, 'Favorite recipe JSON is not valid: ' + e.getMessage());
            throw new FavoriteConfigurationException(REVALIDATE_MESSAGE);
        }
    }

    public static Allocation allocate(Integer requestedCount, Recipe recipe) {
        validateRequestedCount(requestedCount);
        validateRecipeShape(recipe);

        Allocation result = new Allocation();
        Integer currentLineCount = 0;
        BundleRule large = recipe.largeBundle;
        Boolean excludedLargeTarget =
            large != null &&
            large.excludedTargets != null &&
            large.excludedTargets.contains(requestedCount);
        if (
            large != null &&
            String.isNotBlank(large.pbeId) &&
            large.threshold != null &&
            requestedCount > large.threshold &&
            !excludedLargeTarget
        ) {
            Integer largeExpansion = positiveOrDefault(large.expansion, 1);
            if (largeExpansion > requestedCount) {
                throw new FavoriteConfigurationException(REVALIDATE_MESSAGE);
            }
            Integer existingLargeQuantity = result.bundleIds.containsKey(large.pbeId)
                ? Integer.valueOf(result.bundleIds.get(large.pbeId))
                : 0;
            result.bundleIds.put(large.pbeId, existingLargeQuantity + 1);
            currentLineCount += largeExpansion;
        }

        BundleRule bulkRule = recipe.bulkBundle;
        if (bulkRule != null && String.isNotBlank(bulkRule.pbeId)) {
            Integer divisor = positiveOrDefault(bulkRule.divisor, 50);
            Integer expansion = positiveOrDefault(bulkRule.expansion, 1);
            Integer desiredBundles = requestedCount / divisor;
            Integer bundlesToAdd = Math.min(
                desiredBundles,
                positiveOrDefault(bulkRule.maxQuantity, desiredBundles)
            );
            while (bundlesToAdd > 0 && currentLineCount + (bundlesToAdd * expansion) > requestedCount) {
                bundlesToAdd--;
            }
            if (bundlesToAdd > 0) {
                Integer existingBulkQuantity = result.bundleIds.containsKey(bulkRule.pbeId)
                    ? Integer.valueOf(result.bundleIds.get(bulkRule.pbeId))
                    : 0;
                result.bundleIds.put(
                    bulkRule.pbeId,
                    existingBulkQuantity + bundlesToAdd
                );
                currentLineCount += bundlesToAdd * expansion;
            }
        }

        Integer singlesNeeded = requestedCount - currentLineCount;
        for (Integer i = 0; i < singlesNeeded; i++) {
            SingleRule single = recipe.singleProducts.get(Math.mod(i, recipe.singleProducts.size()));
            Map<String, Object> targetMap = mapForSellingModel(result, single.sellingModel);
            Integer currentValue = targetMap.containsKey(single.pbeId)
                ? Integer.valueOf(targetMap.get(single.pbeId))
                : 0;
            targetMap.put(single.pbeId, currentValue + 1);
        }
        return result;
    }

    private static Map<String, Object> mapForSellingModel(Allocation allocation, String sellingModel) {
        String normalized = normalizeSellingModel(sellingModel);
        if (normalized == 'onetime') return allocation.oneTimeIds;
        if (normalized == 'evergreen') return allocation.evergreenIds;
        if (normalized == 'termed' || normalized == 'termdefined') return allocation.termedIds;
        throw new FavoriteConfigurationException('Unsupported Favorite selling model: ' + sellingModel);
    }

    private static Set<String> collectPbeIds(Recipe recipe) {
        Set<String> result = new Set<String>();
        if (recipe.bulkBundle != null && String.isNotBlank(recipe.bulkBundle.pbeId)) {
            result.add(recipe.bulkBundle.pbeId);
        }
        if (recipe.largeBundle != null && String.isNotBlank(recipe.largeBundle.pbeId)) {
            result.add(recipe.largeBundle.pbeId);
        }
        for (SingleRule single : recipe.singleProducts) {
            if (single != null && String.isNotBlank(single.pbeId)) result.add(single.pbeId);
        }
        return result;
    }

    /** Records and maps are keyed by 18-character Ids; a recipe may carry the 15-character form. */
    private static String fullId(String value) {
        if (String.isNotBlank(value) && value.length() == 15) {
            try {
                return String.valueOf(Id.valueOf(value));
            } catch (Exception notAnId) {
                return value;
            }
        }
        return value;
    }

    private static void validateRecipeShape(Recipe recipe) {
        if (
            recipe == null ||
            String.isBlank(recipe.priceBookId) ||
            String.isBlank(recipe.currencyCode) ||
            recipe.singleProducts == null ||
            recipe.singleProducts.isEmpty()
        ) {
            throw new FavoriteConfigurationException(REVALIDATE_MESSAGE);
        }
        recipe.priceBookId = fullId(recipe.priceBookId);
        if (recipe.bulkBundle != null) recipe.bulkBundle.pbeId = fullId(recipe.bulkBundle.pbeId);
        if (recipe.largeBundle != null) recipe.largeBundle.pbeId = fullId(recipe.largeBundle.pbeId);
        for (SingleRule single : recipe.singleProducts) {
            if (single != null) single.pbeId = fullId(single.pbeId);
            if (
                single == null ||
                String.isBlank(single.pbeId) ||
                !new Set<String>{ 'onetime', 'evergreen', 'termed', 'termdefined' }.contains(
                    normalizeSellingModel(single.sellingModel)
                )
            ) {
                throw new FavoriteConfigurationException(REVALIDATE_MESSAGE);
            }
            if (
                String.isNotBlank(recipe.productSetCode) &&
                (
                    normalizeSellingModel(single.sellingModel) != 'onetime' ||
                    String.isBlank(single.productCode) ||
                    single.sequence == null ||
                    single.sequence < 1 ||
                    single.quantity == null ||
                    single.quantity != RLM_PSTCreatePayloadAndRun.ONE_TIME_LINE_QUANTITY
                )
            ) {
                throw new FavoriteConfigurationException(
                    REVALIDATE_PRODUCT_SET_MESSAGE
                );
            }
        }
        if (
            String.isNotBlank(recipe.productSetCode) &&
            (
                (recipe.bulkBundle != null &&
                    String.isNotBlank(recipe.bulkBundle.pbeId)) ||
                (recipe.largeBundle != null &&
                    String.isNotBlank(recipe.largeBundle.pbeId))
            )
        ) {
            throw new FavoriteConfigurationException(
                REVALIDATE_PRODUCT_SET_MESSAGE
            );
        }
    }

    private static Recipe requireProductSetRecipe(String developerName) {
        Recipe recipe = resolveRecipe(developerName);
        if (String.isBlank(recipe.productSetCode)) {
            throw new FavoriteConfigurationException(
                REVALIDATE_PRODUCT_SET_MESSAGE
            );
        }
        return recipe;
    }

    private static Map<String, PricebookEntry> loadValidPbes(Recipe recipe) {
        Set<String> requiredPbeIds = collectPbeIds(recipe);
        Map<String, PricebookEntry> result = new Map<String, PricebookEntry>();
        if (requiredPbeIds.isEmpty()) return result;
        Map<String, Schema.SObjectField> pbeFields =
            Schema.SObjectType.PricebookEntry.fields.getMap();
        String pbeSoql =
            'SELECT Id, Pricebook2Id, IsActive, IsDerived, Product2Id, Product2.IsActive, ' +
            'ProductSellingModelId';
        if (pbeFields.containsKey('CurrencyIsoCode')) {
            pbeSoql += ', CurrencyIsoCode';
        }
        pbeSoql += ' FROM PricebookEntry WHERE Id IN :requiredPbeIds WITH USER_MODE';
        List<PricebookEntry> rows;
        try {
            rows = Database.query(pbeSoql);
        } catch (QueryException e) {
            // A malformed entry Id in the Favorite, or no access to a field read here.
            System.debug(LoggingLevel.ERROR, 'Unable to read the Favorite price book entries: ' + e.getMessage());
            throw new FavoriteConfigurationException(REVALIDATE_MESSAGE);
        }
        for (PricebookEntry pbe : rows) {
            Boolean currencyMatches =
                !pbeFields.containsKey('CurrencyIsoCode') ||
                String.isBlank(recipe.currencyCode) ||
                String.valueOf(pbe.get('CurrencyIsoCode')) ==
                    recipe.currencyCode;
            if (
                pbe.IsActive == true &&
                pbe.IsDerived != true &&
                pbe.Product2.IsActive == true &&
                String.valueOf(pbe.Pricebook2Id) == recipe.priceBookId &&
                currencyMatches
            ) {
                result.put(String.valueOf(pbe.Id), pbe);
            }
        }
        return result;
    }

    private static void validateProductSetCatalog(
        Recipe recipe,
        Map<String, PricebookEntry> pbeById
    ) {
        List<Product2> sets = [
            SELECT Id, ProductCode, IsActive, Type, ProductClass
            FROM Product2
            WHERE ProductCode = :recipe.productSetCode
            WITH USER_MODE
            LIMIT 2
        ];
        if (
            sets.size() != 1 ||
            sets[0].IsActive != true ||
            sets[0].Type != 'Set' ||
            sets[0].ProductClass != 'Set'
        ) {
            throw new FavoriteConfigurationException(
                REVALIDATE_PRODUCT_SET_MESSAGE
            );
        }
        List<ProductRelatedComponent> members = [
            SELECT ChildProductId, ChildProduct.ProductCode,
                ChildProduct.IsActive, ChildSellingModelId, Quantity, Sequence
            FROM ProductRelatedComponent
            WHERE ParentProductId = :sets[0].Id
            AND IsComponentRequired = false
            AND IsDefaultComponent = true
            WITH USER_MODE
            ORDER BY Sequence, ChildProduct.ProductCode
        ];
        if (members.size() != recipe.singleProducts.size()) {
            throw new FavoriteConfigurationException(
                REVALIDATE_PRODUCT_SET_MESSAGE
            );
        }
        for (Integer index = 0; index < members.size(); index++) {
            ProductRelatedComponent member = members[index];
            SingleRule single = recipe.singleProducts[index];
            PricebookEntry pbe = pbeById.get(single.pbeId);
            if (
                pbe == null ||
                member.ChildProduct.IsActive != true ||
                member.ChildProductId != pbe.Product2Id ||
                member.ChildProduct.ProductCode != single.productCode ||
                member.Sequence != single.sequence ||
                member.Quantity != single.quantity ||
                (
                    member.ChildSellingModelId != null &&
                    member.ChildSellingModelId != pbe.ProductSellingModelId
                )
            ) {
                throw new FavoriteConfigurationException(
                    REVALIDATE_PRODUCT_SET_MESSAGE
                );
            }
        }
    }

    private static FavoriteConfigurationException configurationException(
        Recipe recipe
    ) {
        return new FavoriteConfigurationException(
            String.isNotBlank(recipe.productSetCode)
                ? REVALIDATE_PRODUCT_SET_MESSAGE
                : REVALIDATE_MESSAGE
        );
    }

    public static void validateRequestedCount(Integer targetCount) {
        if (targetCount == null || targetCount < MIN_COUNT || targetCount > MAX_COUNT) {
            throw new FavoriteConfigurationException('Favorite count must be between 1 and 5000.');
        }
    }

    private static Integer positiveOrDefault(Integer value, Integer defaultValue) {
        return value != null && value > 0 ? value : defaultValue;
    }

    private static String normalizeSellingModel(String sellingModel) {
        return String.isBlank(sellingModel)
            ? ''
            : sellingModel.replace('_', '').replace('-', '').toLowerCase();
    }

    private static String normalizeFavoriteName(String favoriteDeveloperName) {
        return String.isBlank(favoriteDeveloperName) ? DEFAULT_FAVORITE : favoriteDeveloperName.trim();
    }
}
