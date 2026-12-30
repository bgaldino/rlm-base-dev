/**
 * Resolves org-certified Favorite recipes and runs the existing Add Products engine.
 * Runtime never discovers or substitutes products; operators must revalidate stale recipes.
 */
public with sharing class RLM_FavoriteService {
    public static final String DEFAULT_FAVORITE = 'Gold';
    public static final Integer MIN_COUNT = 1;
    public static final Integer MAX_COUNT = 5000;
    /** Lines a quote not marked Large Deal can hold (Help: Quote Line Items up to 1,000 per quote). */
    public static final Integer STANDARD_QUOTE_LINE_LIMIT = 1000;
    public static final Integer LARGE_DEAL_QUOTE_LINE_LIMIT = 15000;
    // The same limits as message text, with a thousands separator that does not depend on locale.
    private static final String STANDARD_QUOTE_LINE_LIMIT_TEXT = '1,000';
    private static final String LARGE_DEAL_QUOTE_LINE_LIMIT_TEXT = '15,000';
    private static final String REVALIDATE_MESSAGE =
        'Favorite configuration is missing or stale. Re-certify it with the seed_large_stx_favorites task before trying again.';
    private static final String UNREADABLE_ENTRIES_MESSAGE =
        'The Favorite\'s price book entries could not be read. Check that you can read its products and price book; if you can, ask an administrator to re-certify the Favorite with the seed_large_stx_favorites task.';
    // The seed task certifies Standard Price Book recipes only; it writes no Product Set recipe.
    private static final String REVALIDATE_PRODUCT_SET_MESSAGE =
        'Product Set configuration is missing or stale. Check the Product Set codes, members, sequence and quantities on the Favorite recipe against the catalog, then ask an administrator to update the Favorite record. The seed_large_stx_favorites task does not write Product Set recipes.';
    private static final String DIFFERENT_PRICE_BOOK_MESSAGE =
        'This Favorite is certified for a different Price Book than this quote uses. Use a quote on the Favorite\'s Price Book, or ask an administrator for a Favorite certified for this quote\'s Price Book. The seed_large_stx_favorites task certifies the Standard Price Book only.';
    private static final String NO_QUOTE_ACCESS_MESSAGE = 'You do not have access to this quote.';

    @TestVisible private static Map<String, Recipe> recipeOverrides = new Map<String, Recipe>();
    /** Test seam: Favorite rows are custom metadata, which a test cannot insert; when set, these stand in for the active rows. */
    @TestVisible private static List<RLM_Favorite__mdt> activeRowOverrides;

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

    private static List<RLM_Favorite__mdt> loadActiveRows() {
        if (Test.isRunningTest() && activeRowOverrides != null) {
            return activeRowOverrides;
        }
        try {
            return [
                SELECT DeveloperName, RLM_Display_Name__c, RLM_Recipe_JSON__c
                FROM RLM_Favorite__mdt
                WHERE RLM_Active__c = true
                WITH USER_MODE
                ORDER BY RLM_Display_Name__c
            ];
        } catch (Exception e) {
            System.debug(LoggingLevel.ERROR, 'Unable to read the active Favorites: ' + e.getMessage());
            throw new FavoriteConfigurationException(REVALIDATE_MESSAGE);
        }
    }

    /**
     * The active Favorites of one kind, as picklist options. A recipe that does not parse
     * or no longer matches the catalog is left out and logged. Product Set recipes are
     * checked against the catalog with one query per object for all of them, never one
     * set of queries per recipe: the list must not hit the query limit as Favorites grow.
     */
    private static List<Map<String, Object>> activeRecipeOptions(
        Boolean productSetsOnly
    ) {
        List<Map<String, Object>> result = new List<Map<String, Object>>();
        List<RLM_Favorite__mdt> keptRows = new List<RLM_Favorite__mdt>();
        List<Recipe> keptRecipes = new List<Recipe>();
        Set<String> pbeIds = new Set<String>();
        Set<String> setCodes = new Set<String>();
        for (RLM_Favorite__mdt row : loadActiveRows()) {
            try {
                Recipe recipe = (Recipe) JSON.deserialize(
                    row.RLM_Recipe_JSON__c,
                    Recipe.class
                );
                Boolean isProductSet = String.isNotBlank(recipe.productSetCode);
                if (isProductSet != productSetsOnly) continue;
                validateRecipeShape(recipe);
                if (isProductSet) {
                    for (String pbeId : collectPbeIds(recipe)) {
                        // A malformed Id would fail the one shared query for every recipe.
                        Id.valueOf(pbeId);
                        pbeIds.add(pbeId);
                    }
                    setCodes.add(recipe.productSetCode);
                }
                keptRows.add(row);
                keptRecipes.add(recipe);
            } catch (Exception invalidRecipe) {
                logLeftOut(row, invalidRecipe);
            }
        }
        if (keptRows.isEmpty()) return result;

        Map<String, PricebookEntry> pbeRows = new Map<String, PricebookEntry>();
        Map<String, List<Product2>> setsByCode = new Map<String, List<Product2>>();
        Map<Id, List<ProductRelatedComponent>> membersBySet =
            new Map<Id, List<ProductRelatedComponent>>();
        if (productSetsOnly) {
            try {
                pbeRows = queryPbes(pbeIds);
                setsByCode = queryProductSets(setCodes);
                Set<Id> setIds = new Set<Id>();
                for (List<Product2> sets : setsByCode.values()) {
                    for (Product2 setProduct : sets) setIds.add(setProduct.Id);
                }
                membersBySet = queryMembers(setIds);
            } catch (Exception unreadableCatalog) {
                System.debug(LoggingLevel.WARN, 'Product Set Favorites left out of the list; the catalog could not be read: ' + unreadableCatalog.getMessage());
                return result;
            }
        }

        List<Recipe> optionRecipes = new List<Recipe>();
        for (Integer index = 0; index < keptRows.size(); index++) {
            RLM_Favorite__mdt row = keptRows[index];
            Recipe recipe = keptRecipes[index];
            Integer memberCount;
            if (productSetsOnly) {
                try {
                    List<Product2> sets = setsByCode.containsKey(recipe.productSetCode)
                        ? setsByCode.get(recipe.productSetCode)
                        : new List<Product2>();
                    List<ProductRelatedComponent> members = new List<ProductRelatedComponent>();
                    if (sets.size() == 1 && membersBySet.containsKey(sets[0].Id)) {
                        members = membersBySet.get(sets[0].Id);
                    }
                    checkProductSet(recipe, filterValidPbes(recipe, pbeRows), sets, members);
                    memberCount = recipe.singleProducts.size();
                } catch (Exception invalidRecipe) {
                    logLeftOut(row, invalidRecipe);
                    continue;
                }
            }
            Map<String, Object> option = new Map<String, Object>{
                'value' => row.DeveloperName,
                'label' => String.isBlank(row.RLM_Display_Name__c) ? row.DeveloperName : row.RLM_Display_Name__c
            };
            if (productSetsOnly) option.put('memberCount', memberCount);
            result.add(option);
            optionRecipes.add(recipe);
        }
        addConfigurationWarnings(result, optionRecipes, pbeRows);
        return result;
    }

    private static Boolean isId(String value) {
        try {
            Id.valueOf(value);
            return true;
        } catch (Exception notAnId) {
            return false;
        }
    }

    /**
     * Adds a configurationWarning to each option whose products include one that needs a
     * choice with no default. Advice only: the Favorite still runs as recorded, and a check
     * that cannot read the catalog, or cannot finish inside its row allowance, leaves the
     * options without a warning. The wording promises no line: the count decides which
     * members are added. One query per
     * object for the whole list; a Product Set list reuses the entries it already read.
     */
    private static void addConfigurationWarnings(
        List<Map<String, Object>> options,
        List<Recipe> recipes,
        Map<String, PricebookEntry> alreadyRead
    ) {
        try {
            Set<String> pbeIds = new Set<String>();
            for (Recipe recipe : recipes) {
                for (String pbeId : collectPbeIds(recipe)) {
                    if (isId(pbeId)) pbeIds.add(pbeId);
                }
            }
            Map<String, PricebookEntry> pbes = alreadyRead.isEmpty() ? queryPbes(pbeIds) : alreadyRead;
            Set<Id> productIds = new Set<Id>();
            for (PricebookEntry pbe : pbes.values()) productIds.add(pbe.Product2Id);
            Map<Id, String> needingAChoice = RLM_ProductConfigShape.needingAChoice(productIds);
            if (needingAChoice.isEmpty()) return;
            for (Integer index = 0; index < options.size(); index++) {
                List<String> labels = new List<String>();
                // Only the entries the run itself would add: active, on the recipe's price book and currency.
                for (PricebookEntry pbe : filterValidPbes(recipes[index], pbes).values()) {
                    if (needingAChoice.containsKey(pbe.Product2Id)) {
                        String label = needingAChoice.get(pbe.Product2Id);
                        if (!labels.contains(label)) labels.add(label);
                    }
                }
                String warning = RLM_ProductConfigShape.warningText(labels, false);
                if (warning != null) options[index].put('configurationWarning', warning);
            }
        } catch (Exception e) {
            System.debug(LoggingLevel.WARN, 'Configuration check skipped for the Favorite list: ' + e.getMessage());
        }
    }

    private static void logLeftOut(RLM_Favorite__mdt row, Exception reason) {
        System.debug(LoggingLevel.WARN, 'Favorite ' + row.DeveloperName + ' left out of the list: ' + reason.getMessage());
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
        Integer targetCount
    ) {
        try {
            Recipe recipe = requireProductSetRecipe(productSetDeveloperName);
            return runFavorite(
                quoteId,
                productSetDeveloperName,
                productSetTargetCount(recipe, targetCount)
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
        // Read access first: the read below runs in user mode and would fail with a
        // message that sends the operator to an administrator.
        assertCanRead(quoteId);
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
                !quoteFields.get('currencyisocode').getDescribe().isUpdateable()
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
     * UI entry point. A quote not marked Large Deal holds at most 1,000 lines; a
     * Large Deal quote holds at most LARGE_DEAL_QUOTE_LINE_LIMIT lines.
     * The existing Add Products queueable remains the execution engine.
     */
    @AuraEnabled
    public static String runFavorite(
        Id quoteId,
        String favoriteDeveloperName,
        Integer targetCount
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

            RLM_FavoriteInvocable.enqueueValidatedFavorite(quoteId, targetCount, favoriteName);

            return JSON.serialize(new Map<String, Object>{
                'success' => true,
                'quoteId' => quoteId,
                'favoriteName' => favoriteName,
                'requestedCount' => targetCount,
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

    /** One place for the line ceilings: 1,000 standard, the certified limit for a Large Deal quote. */
    public static void assertCapacity(ValidationContext context, Integer targetCount) {
        if (
            context.isLargeDeal != true &&
            context.existingLineCount + targetCount > STANDARD_QUOTE_LINE_LIMIT
        ) {
            throw new FavoriteConfigurationException(
                'Favorite would exceed the ' + STANDARD_QUOTE_LINE_LIMIT_TEXT + '-line standard quote limit. ' +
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
                LARGE_DEAL_QUOTE_LINE_LIMIT_TEXT +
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
        assertCanRead(quoteId);
        Recipe recipe = resolveRecipe(favoriteDeveloperName);
        Set<String> requiredPbeIds = collectPbeIds(recipe);
        if (requiredPbeIds.isEmpty()) {
            throw new FavoriteConfigurationException(REVALIDATE_MESSAGE);
        }

        Map<String, Schema.SObjectField> quoteFields = Schema.SObjectType.Quote.fields.getMap();
        String quoteSoql = 'SELECT Pricebook2Id, LineItemCount';
        Boolean hasLargeDealField = hasField(quoteFields, 'IsLargeDeal');
        if (hasLargeDealField) quoteSoql += ', IsLargeDeal';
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
            throw new FavoriteConfigurationException(DIFFERENT_PRICE_BOOK_MESSAGE);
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
            hasLargeDealField && quoteRow.get('IsLargeDeal') == true;
        return result;
    }

    /** True when the object has the field; Schema getMap keys are lowercase, so compare lowercased. */
    @TestVisible
    private static Boolean hasField(Map<String, Schema.SObjectField> fields, String apiName) {
        return fields.containsKey(apiName.toLowerCase());
    }

    /**
     * The Id must be a quote the running user can read. UserRecordAccess answers for the
     * running user and takes no USER_MODE clause; it returns no row for a record that does
     * not exist or that the user cannot see.
     */
    private static void assertCanRead(Id quoteId) {
        if (quoteId.getSObjectType() != Quote.SObjectType) {
            throw new FavoriteConfigurationException('A valid quote Id is required.');
        }
        List<UserRecordAccess> access = [
            SELECT RecordId, HasReadAccess
            FROM UserRecordAccess
            WHERE UserId = :UserInfo.getUserId() AND RecordId = :quoteId
            LIMIT 1
        ];
        if (access.isEmpty() || access[0].HasReadAccess != true) {
            throw new FavoriteConfigurationException(NO_QUOTE_ACCESS_MESSAGE);
        }
    }

    /**
     * The platform save that adds the lines runs with full access rights, so confirm the
     * running user may edit this quote; read access alone is not enough.
     * UserRecordAccess answers for the running user and takes no USER_MODE clause.
     */
    public static void assertCanEdit(Id quoteId) {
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
            SELECT RLM_Active__c, RLM_Display_Name__c, RLM_Recipe_JSON__c
            FROM RLM_Favorite__mdt
            WHERE DeveloperName = :favoriteName
            WITH USER_MODE
            LIMIT 1
        ];
        RLM_Favorite__mdt row = rows.isEmpty() ? null : rows[0];
        if (row == null || row.RLM_Active__c != true || String.isBlank(row.RLM_Recipe_JSON__c)) {
            throw new FavoriteConfigurationException(REVALIDATE_MESSAGE);
        }
        try {
            Recipe recipe = (Recipe) JSON.deserialize(row.RLM_Recipe_JSON__c, Recipe.class);
            if (String.isBlank(recipe.displayName)) recipe.displayName = row.RLM_Display_Name__c;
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
        return filterValidPbes(recipe, queryPbes(collectPbeIds(recipe)));
    }

    /** One query for the entries of any number of recipes, keyed by Id. */
    private static Map<String, PricebookEntry> queryPbes(Set<String> requiredPbeIds) {
        Map<String, PricebookEntry> result = new Map<String, PricebookEntry>();
        if (requiredPbeIds.isEmpty()) return result;
        // IsDerived is left out: it cannot change after an entry is created, the seed task
        // certifies non-derived entries only, and a user without a pricing license cannot read it.
        String pbeSoql =
            'SELECT Id, Pricebook2Id, IsActive, Product2Id, Product2.IsActive, ' +
            'ProductSellingModelId';
        if (pbeHasCurrency()) {
            pbeSoql += ', CurrencyIsoCode';
        }
        pbeSoql += ' FROM PricebookEntry WHERE Id IN :requiredPbeIds WITH USER_MODE';
        List<PricebookEntry> rows;
        try {
            rows = Database.query(pbeSoql);
        } catch (QueryException e) {
            // No access to an object or field this query reads.
            System.debug(LoggingLevel.ERROR, 'Unable to read the Favorite price book entries: ' + e.getMessage());
            throw new FavoriteConfigurationException(UNREADABLE_ENTRIES_MESSAGE);
        }
        for (PricebookEntry pbe : rows) {
            result.put(String.valueOf(pbe.Id), pbe);
        }
        return result;
    }

    private static Boolean pbeHasCurrency() {
        return hasField(Schema.SObjectType.PricebookEntry.fields.getMap(), 'CurrencyIsoCode');
    }

    /** The entries of this recipe that are usable: active, on its price book and currency (the seed certified them non-derived). */
    private static Map<String, PricebookEntry> filterValidPbes(
        Recipe recipe,
        Map<String, PricebookEntry> pbeRows
    ) {
        Map<String, PricebookEntry> result = new Map<String, PricebookEntry>();
        Boolean hasCurrency = pbeHasCurrency();
        for (String pbeId : collectPbeIds(recipe)) {
            PricebookEntry pbe = pbeRows.get(pbeId);
            if (pbe == null) continue;
            Boolean currencyMatches =
                !hasCurrency ||
                String.isBlank(recipe.currencyCode) ||
                String.valueOf(pbe.get('CurrencyIsoCode')) ==
                    recipe.currencyCode;
            if (
                pbe.IsActive == true &&
                pbe.Product2.IsActive == true &&
                String.valueOf(pbe.Pricebook2Id) == recipe.priceBookId &&
                currencyMatches
            ) {
                result.put(String.valueOf(pbe.Id), pbe);
            }
        }
        return result;
    }

    /** One query for the Product Sets of any number of recipes, grouped by product code. */
    private static Map<String, List<Product2>> queryProductSets(Set<String> codes) {
        Map<String, List<Product2>> result = new Map<String, List<Product2>>();
        if (codes.isEmpty()) return result;
        for (Product2 setProduct : [
            SELECT Id, ProductCode, IsActive, Type, ProductClass
            FROM Product2
            WHERE ProductCode IN :codes
            WITH USER_MODE
        ]) {
            if (!result.containsKey(setProduct.ProductCode)) {
                result.put(setProduct.ProductCode, new List<Product2>());
            }
            result.get(setProduct.ProductCode).add(setProduct);
        }
        return result;
    }

    /** One query for the members of any number of Product Sets, grouped by set, in member order. */
    private static Map<Id, List<ProductRelatedComponent>> queryMembers(Set<Id> setIds) {
        Map<Id, List<ProductRelatedComponent>> result = new Map<Id, List<ProductRelatedComponent>>();
        if (setIds.isEmpty()) return result;
        for (ProductRelatedComponent member : [
            SELECT ParentProductId, ChildProductId, ChildProduct.ProductCode,
                ChildProduct.IsActive, ChildSellingModelId, Quantity, Sequence
            FROM ProductRelatedComponent
            WHERE ParentProductId IN :setIds
            AND IsComponentRequired = false
            AND IsDefaultComponent = true
            WITH USER_MODE
            ORDER BY Sequence, ChildProduct.ProductCode
        ]) {
            if (!result.containsKey(member.ParentProductId)) {
                result.put(member.ParentProductId, new List<ProductRelatedComponent>());
            }
            result.get(member.ParentProductId).add(member);
        }
        return result;
    }

    private static void validateProductSetCatalog(
        Recipe recipe,
        Map<String, PricebookEntry> pbeById
    ) {
        List<Product2> sets = queryProductSets(new Set<String>{ recipe.productSetCode })
            .get(recipe.productSetCode);
        if (sets == null) sets = new List<Product2>();
        List<ProductRelatedComponent> members = new List<ProductRelatedComponent>();
        if (sets.size() == 1) {
            Map<Id, List<ProductRelatedComponent>> bySet = queryMembers(new Set<Id>{ sets[0].Id });
            if (bySet.containsKey(sets[0].Id)) members = bySet.get(sets[0].Id);
        }
        checkProductSet(recipe, pbeById, sets, members);
    }

    /** Pure check of one recipe against the sets found for its code and the members of its set. */
    private static void checkProductSet(
        Recipe recipe,
        Map<String, PricebookEntry> pbeById,
        List<Product2> sets,
        List<ProductRelatedComponent> members
    ) {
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

    public static String normalizeFavoriteName(String favoriteDeveloperName) {
        return String.isBlank(favoriteDeveloperName) ? DEFAULT_FAVORITE : favoriteDeveloperName.trim();
    }
}
