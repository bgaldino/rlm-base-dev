public with sharing class RLM_PSTCreatePayloadAndRun {

    public static List<Map<String, Object>> ONE_TIME_PRODUCTS;
    public static List<Map<String, Object>> TERMED_PRODUCTS;
    public static List<Map<String, Object>> BUNDLE_PRODUCTS;
    public static List<Map<String, Object>> EVERGREEN_PRODUCTS;

    /**
     * Quantity on every line this builder creates, by role. A Favorite recipe names entries
     * and how many lines to add, not a quantity per line, so the quantity is fixed here;
     * a project that wants other quantities changes these four constants. Every line is
     * priced at its price book entry's UnitPrice, not at a constant.
     * A Product Set recipe must carry ONE_TIME_LINE_QUANTITY for each member.
     */
    public static final Integer ONE_TIME_LINE_QUANTITY = 2;
    public static final Integer TERMED_LINE_QUANTITY = 5;
    public static final Integer BUNDLE_LINE_QUANTITY = 1;
    public static final Integer EVERGREEN_LINE_QUANTITY = 15;
    public static Map<String, Object> specifiedOneTimeIds;
    public static Map<String, Object> specifiedEvergreenIds;
    public static Map<String, Object> specifiedTermedIds;
    public static Map<String, Object> specifiedBundleIds;
    /**
     * True when the request names entries for any role. A role with no named entries
     * then adds nothing, so its sampled product query is skipped.
     */
    private static Boolean namedEntriesOnly = false;

    public static String CURRENCY_CODE;

    /**
     * Products the sampled set may draw from when the request asks for discovery; null means
     * the whole Standard Price Book. Set once per request by buildRecords.
     */
    private static Set<Id> discoveryProductIds;

    private static final Integer DISCOVERY_PAGE_SIZE = 100;
    // A catalog listing that needs more pages than this is cut off: 1,000 products.
    private static final Integer DISCOVERY_MAX_PAGES = 10;

    /** The one place a run asks the platform to list products, so a test can stand in for it. */
    public interface DiscoveryGateway {
        Map<String, Object> getProducts(Map<String, Object> inputs);
    }

    /**
     * Runs the Get Products action with no procedure named, so the procedures chosen in the
     * org's Product Discovery Settings apply.
     */
    public class PlatformDiscoveryGateway implements DiscoveryGateway {
        public Map<String, Object> getProducts(Map<String, Object> inputs) {
            Invocable.Action action = Invocable.Action.createStandardAction('getProducts');
            for (String name : inputs.keySet()) {
                action.setInvocationParameter(name, inputs.get(name));
            }
            List<Invocable.Action.Result> results = action.invoke();
            if (results == null || results.isEmpty() || !results[0].isSuccess()) {
                System.debug(LoggingLevel.ERROR, 'Get Products failed: ' + (results == null || results.isEmpty() ? 'no result' : String.valueOf(results[0].getErrors())));
                throw new RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException(DISCOVERY_FAILED_MESSAGE);
            }
            // The outputs are platform-typed records; their JSON form is the documented one.
            return (Map<String, Object>) JSON.deserializeUntyped(JSON.serialize(results[0].getOutputParameters()));
        }
    }

    private static final String DISCOVERY_FAILED_MESSAGE =
        'Product discovery could not list products. Ask an administrator to check the Product Discovery Settings and the debug log.';

    @TestVisible private static DiscoveryGateway discoveryGateway = new PlatformDiscoveryGateway();

    public static Map<String, String> pricingTermMap = new Map<String, String>{
        'Months' => 'Monthly',
                'Annual' => 'Annual',
                'Quarterly' => 'Quarterly',
                'Semi-Annual' => 'Semi-Annual'
    };

    public static RevSalesTrxn.PlaceSalesTransactionResponse createPayloadAndCallPST(RLM_PSTAddPayloadRequest request) {
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords = buildRecords(request);
        RevSalesTrxn.PricingPreferenceEnum pricingPrefEnum;
        RevSalesTrxn.ConfigurationExecutionEnum configurationExecutionEnum;
        RevSalesTrxn.TaxPreferenceEnum taxPrefEnum;
        RevSalesTrxn.PersistPreferenceEnum persistPrefEnum;

        if (!request.runConfig) {
            configurationExecutionEnum = RevSalesTrxn.ConfigurationExecutionEnum.SKIP;
        } else {
            configurationExecutionEnum = RevSalesTrxn.ConfigurationExecutionEnum.FORCE;
        }

        if (!request.runPricing) {
            pricingPrefEnum = RevSalesTrxn.PricingPreferenceEnum.SKIP;
        } else {
            pricingPrefEnum = RevSalesTrxn.PricingPreferenceEnum.FORCE;
        }

        if (!request.runTax) {
            taxPrefEnum = RevSalesTrxn.TaxPreferenceEnum.SKIP;
        }

        if(!request.runPersist) {
            persistPrefEnum = RevSalesTrxn.PersistPreferenceEnum.SKIP;
        }

        RevSalesTrxn.GraphRequest graph = new RevSalesTrxn.GraphRequest('PSTApexRequest', listOfRecords);
        RevSalesTrxn.PlaceSalesTransactionResponse resp;
        if (!String.isBlank(request.contextId)) {
            resp = RevSalesTrxn.PlaceSalesTransactionExecutor.execute(graph, pricingPrefEnum, configurationExecutionEnum, new RevSalesTrxn.ConfigurationOptionsInput(), request.contextId, null, taxPrefEnum, persistPrefEnum);
        } else {
            resp = RevSalesTrxn.PlaceSalesTransactionExecutor.execute(graph, pricingPrefEnum, configurationExecutionEnum, new RevSalesTrxn.ConfigurationOptionsInput(), null, null, taxPrefEnum, persistPrefEnum);
        }

        System.debug('Graph Request Size: ' + listOfRecords.size());
        return resp;
    }

    /**
     * The graph of records the platform save receives: the header, then the lines of each
     * role. Separate from the call so the payload can be checked without a platform save.
     */
    @TestVisible
    private static List<RevSalesTrxn.RecordWithReferenceRequest> buildRecords(RLM_PSTAddPayloadRequest request) {
        // Lines are always added to an existing quote or order; this class creates no header.
        if (String.isBlank(request.headerId)) {
            throw new RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException('A header id is required.');
        }
        specifiedOneTimeIds = request.oneTimeIds;
        specifiedEvergreenIds = request.evergreenIds;
        specifiedTermedIds = request.termedIds;
        specifiedBundleIds = request.bundleIds;
        CURRENCY_CODE = request.currencyCode;
        namedEntriesOnly = hasEntries(specifiedOneTimeIds) ||
            hasEntries(specifiedEvergreenIds) ||
            hasEntries(specifiedTermedIds) ||
            hasEntries(specifiedBundleIds);
        discoveryProductIds = null;
        try {
            if (request.useDiscovery == true && !namedEntriesOnly) {
                discoveryProductIds = discoverProductIds(request);
                if (discoveryProductIds.isEmpty()) {
                    throw new RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException(
                        'Product discovery listed no products for this quote, so there is nothing to pick from.'
                    );
                }
            }
            ONE_TIME_PRODUCTS = loadRole('one-time', request.oneTimeCount, specifiedOneTimeIds, 0);
            TERMED_PRODUCTS = loadRole('termed', request.termedCount, specifiedTermedIds, 1);
            EVERGREEN_PRODUCTS = loadRole('evergreen', request.evergreenCount, specifiedEvergreenIds, 2);
            BUNDLE_PRODUCTS = loadRole('bundle', request.bundleCount, specifiedBundleIds, 3);
        } finally {
            // The filter belongs to this request only, a refused one included.
            discoveryProductIds = null;
        }
        Boolean isQuote = request.headerType == RLM_PSTAddPayloadRequest.HeaderType.Quote;

        // list of records to pass
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords = new List<RevSalesTrxn.RecordWithReferenceRequest>();

        // create the header record
        createHeader(request, listOfRecords);

        // Existing lines are read only when the request updates them.
        if (request.itemFieldsToUpdate != null) {
            List<String> lineItemsIDs = isQuote ? getQuoteLineItemIds(request.headerId) : getOrderItemIds(request.headerId);
            updateLineItems(listOfRecords, lineItemsIDs, 'refLineItem', request.itemFieldsToUpdate, isQuote);
        }

        Integer oneTimeCount = request.oneTimeCount;
        Integer termedCount = request.termedCount;
        Integer bundleCount = request.bundleCount;
        Integer evergreenCount = request.evergreenCount;
        Integer numberofGroups = request.numberOfGroups;
        Boolean nestedGroups = request.nestedGroups;

        List<Map<String,Object>> oneTimeFields = createProductFields(isQuote, false, false, ONE_TIME_PRODUCTS, ONE_TIME_LINE_QUANTITY, specifiedOneTimeIds.isEmpty());
        List<Map<String,Object>> termedFields = createProductFields(isQuote, true, false, TERMED_PRODUCTS, TERMED_LINE_QUANTITY, specifiedTermedIds.isEmpty());
        List<Map<String,Object>> bundleFields = createProductFields(isQuote, false, false, BUNDLE_PRODUCTS, BUNDLE_LINE_QUANTITY, specifiedBundleIds.isEmpty());
        List<Map<String,Object>> evergreenFields = createProductFields(isQuote, false, true, EVERGREEN_PRODUCTS, EVERGREEN_LINE_QUANTITY, specifiedEvergreenIds.isEmpty());

        if (numberofGroups > 0 ) {
            List<String> groupsIds = addGroups(listOfRecords, 'refGroup', '@{refHeader.id}', 'Group', numberofGroups, isQuote, nestedGroups);

            addGroupsToQuoteLineItems(listOfRecords, groupsIds, 'refOneTime', oneTimeFields, oneTimeCount, isQuote, specifiedOneTimeIds.isEmpty());
            addGroupsToQuoteLineItems(listOfRecords, groupsIds, 'refTermed', termedFields, termedCount, isQuote, specifiedTermedIds.isEmpty());
            addGroupsToQuoteLineItems(listOfRecords, groupsIds, 'refBundle', bundleFields, bundleCount, isQuote, specifiedBundleIds.isEmpty());
            addGroupsToQuoteLineItems(listOfRecords, groupsIds, 'refEvergreen', evergreenFields, evergreenCount, isQuote, specifiedEvergreenIds.isEmpty());
        } else {
            addLineItems(listOfRecords, 'refOneTime', oneTimeFields, oneTimeCount, isQuote, specifiedOneTimeIds.isEmpty());
            addLineItems(listOfRecords, 'refTermed', termedFields, termedCount, isQuote, specifiedTermedIds.isEmpty());
            addLineItems(listOfRecords, 'refBundle', bundleFields, bundleCount, isQuote, specifiedBundleIds.isEmpty());
            addLineItems(listOfRecords, 'refEvergreen', evergreenFields, evergreenCount, isQuote, specifiedEvergreenIds.isEmpty());
        }
        return listOfRecords;
    }


    /** Products the last sampled read left out because they need a choice with no default. */
    private static Set<Id> lastExcluded = new Set<Id>();

    /**
     * One role's products. A role that adds no lines is not read. A role asked to sample lines
     * with nothing left to sample is refused here, before a line is built from nothing.
     */
    private static List<Map<String, Object>> loadRole(String role, Integer count, Map<String, Object> named, Integer kind) {
        Boolean sampled = !hasEntries(named) && count != null && count > 0;
        if (!sampled && !hasEntries(named)) {
            return new List<Map<String, Object>>();
        }
        lastExcluded = new Set<Id>();
        List<Map<String, Object>> products = kind == 0 ? getOneTimeProducts()
            : kind == 1 ? getTermedProducts()
            : kind == 2 ? getEverGreenProducts()
            : getBundleProducts();
        if (sampled && products.isEmpty()) {
            // Entries that were read and then left out name their own reason; discovery is blamed
            // only when it left nothing to read.
            String why = namedEntriesOnly
                ? ' Another role names its entries, so set this role\'s count to 0 or name its entries too.'
                : !lastExcluded.isEmpty()
                    ? ' Left out because they need a choice with no default: ' + lastExcluded.size() + '.'
                    : (discoveryProductIds != null
                        ? ' Product discovery listed none of this kind for the quote, or the Standard Price Book lists no entry for it.'
                        : ' The Standard Price Book is not readable or lists no entry for this kind.');
            throw new RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException(
                'No ' + role + ' product is left to sample.' + why
            );
        }
        return products;
    }

    /**
     * The products Get Products lists for the request, page by page. The end is a page with no
     * products: a cursor still comes back after the last page. The org's Product Discovery
     * Settings choose the procedures; none is named here. Pricing and qualification stay on, so
     * a product the org does not qualify or price is left out. The list only narrows the
     * sampled set: its price book entries, roles, currency and exclusions are still read as before.
     */
    @TestVisible
    private static Set<Id> discoverProductIds(RLM_PSTAddPayloadRequest request) {
        Set<Id> found = new Set<Id>();
        Id standardPricebookId = getStandardPricebookId();
        String cursor = null;
        for (Integer page = 0; page < DISCOVERY_MAX_PAGES; page++) {
            Map<String, Object> inputs = new Map<String, Object>{ 'limit' => DISCOVERY_PAGE_SIZE };
            if (standardPricebookId != null) {
                inputs.put('priceBookId', String.valueOf(standardPricebookId));
            }
            if (String.isNotBlank(request.currencyCode)) {
                inputs.put('currencyCode', request.currencyCode);
            }
            if (String.isNotBlank(request.discoveryCatalogId)) {
                inputs.put('catalogId', request.discoveryCatalogId);
            }
            if (request.headerType == RLM_PSTAddPayloadRequest.HeaderType.Quote) {
                inputs.put('transactionId', request.headerId);
            }
            if (String.isNotBlank(cursor)) {
                inputs.put('cursor', cursor);
            }
            Map<String, Object> output = discoveryGateway.getProducts(inputs);
            Object results = output == null ? null : output.get('results');
            List<Object> listed = results instanceof List<Object> ? (List<Object>) results : null;
            if (listed == null || listed.isEmpty()) {
                break;
            }
            for (Object entry : listed) {
                if (!(entry instanceof Map<String, Object>)) {
                    continue;
                }
                Map<String, Object> product = (Map<String, Object>) entry;
                Object productId = product.get('id');
                if (productId != null) {
                    try {
                        found.add(Id.valueOf(String.valueOf(productId)));
                    } catch (StringException e) {
                        System.debug(LoggingLevel.WARN, 'Discovery listed a value that is not an Id: ' + productId);
                    }
                }
            }
            Object next = output.get('cursor');
            cursor = next == null ? null : String.valueOf(next);
            if (String.isBlank(cursor)) {
                break;
            }
        }
        return found;
    }

    public static void createHeader(RLM_PSTAddPayloadRequest request, List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords) {
        RLM_PSTAddPayloadRequest.HeaderType headerType = request.headerType;
        Schema.SObjectType headerTypeObject = headerType == RLM_PSTAddPayloadRequest.HeaderType.Quote
            ? Quote.getSObjectType()
            : Order.getSObjectType();
        RevSalesTrxn.RecordResource headerRecord = new RevSalesTrxn.RecordResource(headerTypeObject, 'PATCH', request.headerId);

        if (!String.isBlank(request.transactionProcessingType)) {
            headerRecord.fieldValues = new Map<String, Object>{ 'TransactionType' => request.transactionProcessingType };
        }

        RevSalesTrxn.RecordWithReferenceRequest quoteReference = new RevSalesTrxn.RecordWithReferenceRequest('refHeader', headerRecord);
        listOfRecords.add(quoteReference);
    }


    public static List<String> addLineItems(List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords, String referenceIdPrefix, List<Map<String, Object>> fields, Integer count, Boolean isQuote, Boolean withRandomProducts) {
        List<String> refQliIds = new List<String>();
        if (withRandomProducts) {
            for(Integer i = 0; i < count; i++) {
                RevSalesTrxn.RecordResource qliRecord = new RevSalesTrxn.RecordResource(isQuote ? QuoteLineItem.getSObjectType() : OrderItem.getSObjectType(), 'POST');
                Map<String, Object> randomFields = getRandomElement(fields);
                qliRecord.fieldValues = randomFields.clone();
                RevSalesTrxn.RecordWithReferenceRequest qliReference = new RevSalesTrxn.RecordWithReferenceRequest(referenceIdPrefix + i, qliRecord);
                listOfRecords.add(qliReference);
                refQliIds.add('@{'+ referenceIdPrefix + i + '.id}');
            }
        } else {
            Integer productCount = 0;
            for (Map<String, Object> fieldOfProduct : fields) {
                Integer itemQuantity = (Integer)fieldOfProduct.get('QuantityToAdd');

                for (Integer i = 0; i<itemQuantity; i++) {
                    RevSalesTrxn.RecordResource qliRecord = new RevSalesTrxn.RecordResource(isQuote ? QuoteLineItem.getSObjectType() : OrderItem.getSObjectType(), 'POST');
                    Map<String, Object> clonedFields = fieldOfProduct.clone();
                    clonedFields.remove('QuantityToAdd');
                    qliRecord.fieldValues = clonedFields;
                    RevSalesTrxn.RecordWithReferenceRequest qliReference = new RevSalesTrxn.RecordWithReferenceRequest(referenceIdPrefix + productCount, qliRecord);
                    listOfRecords.add(qliReference);
                    refQliIds.add('@{'+ referenceIdPrefix + productCount + '.id}');
                    productCount++;
                }
            }

        }


        return refQliIds;
    }

    private static String isoDay(Date day) {
        return Datetime.newInstanceGmt(day, Time.newInstance(0, 0, 0, 0))
            .formatGmt('yyyy-MM-dd\'T\'HH:mm:ss.SSS\'Z\'');
    }

    /** Each line carries its price book entry's UnitPrice (read in getProducts) and the role's fixed quantity. */
    public static List<Map<String,Object>> createProductFields(Boolean isQuote, Boolean isTermed, Boolean isEvergreen, List<Map<String, Object>> products, Integer quantity, Boolean withRandomProducts) {

        List<Map<String, Object>> listProductFieldValues = new List<Map<String, Object>>();

        for (Map<String, Object> productIds : products) {
            Map<String, Object> productFieldValues = new Map<String, Object>();
            productFieldValues.put('Product2Id', productIds.get('Product2Id'));
            productFieldValues.put('PricebookEntryId', productIds.get('PricebookEntryId'));
            productFieldValues.put('Quantity', quantity);
            productFieldValues.put('UnitPrice', productIds.get('UnitPrice'));

            if(!withRandomProducts) {
                productFieldValues.put('QuantityToAdd', productIds.get('QuantityToAdd'));
            }


            if (isQuote) {
                productFieldValues.put('QuoteId', '@{refHeader.id}');
                String pricingTermKey = (String)productIds.get('PricingTermUnit');
                String billingFrequency = pricingTermMap.get(pricingTermKey);

                if (isTermed) {
                    productFieldValues.put('StartDate', isoDay(Date.today()));
                    productFieldValues.put('EndDate', isoDay(Date.today().addYears(1)));
                    productFieldValues.put('PeriodBoundary', 'Anniversary');
                    productFieldValues.put('BillingFrequency', billingFrequency);
                }

                if (isEvergreen) {
                    productFieldValues.put('StartDate', isoDay(Date.today()));
                    productFieldValues.put('PeriodBoundary', 'Anniversary');
                    productFieldValues.put('BillingFrequency', billingFrequency);
                }

            } else {
                productFieldValues.put('OrderId', '@{refHeader.id}');

                if (isTermed) {
                    productFieldValues.put('PeriodBoundary', 'Anniversary');
                }

                if (isEvergreen) {
                    productFieldValues.put('PeriodBoundary', 'Anniversary');
                }
            }

            listProductFieldValues.add(productFieldValues.clone());
        }

        return listProductFieldValues;
    }


    public static List<String> addGroups(List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords, String referenceIdPrefix, String quoteId, String groupNamePrefix, Integer count, Boolean isQuote, Boolean withNestedGroups) {

        List<String> refGroupIds = new List<String>();
        List<String> parentGroupIds = new List<String>();
        if (withNestedGroups) {
            for(Integer i = 1; i <= count; i++) {
                SObjectType groupType = isQuote ? QuoteLineGroup.getSObjectType() : OrderItemGroup.getSObjectType();
                RevSalesTrxn.RecordResource groupRecord = new RevSalesTrxn.RecordResource(groupType, 'POST');

                Map<String, Object> groupFieldValues = new Map<String, Object>();
                groupFieldValues.put('Name', groupNamePrefix + i);
                groupFieldValues.put(isQuote ? 'QuoteId' : 'OrderId', quoteId);
                groupRecord.fieldValues = groupFieldValues;

                String currentRefId = referenceIdPrefix + i;
                RevSalesTrxn.RecordWithReferenceRequest groupReference = new RevSalesTrxn.RecordWithReferenceRequest(currentRefId, groupRecord);
                listOfRecords.add(groupReference);
                parentGroupIds.add('@{' + currentRefId + '.id}');
            }

            for(Integer i = count + 1; i <= count * 2; i++) {
                SObjectType groupType = isQuote ? QuoteLineGroup.getSObjectType() : OrderItemGroup.getSObjectType();
                RevSalesTrxn.RecordResource groupRecord = new RevSalesTrxn.RecordResource(groupType, 'POST');

                Map<String, Object> groupFieldValues = new Map<String, Object>();
                groupFieldValues.put('Name', groupNamePrefix + i);
                groupFieldValues.put(isQuote ? 'QuoteId' : 'OrderId', quoteId);
                String parentId = parentGroupIds.get(i-count-1);
                groupFieldValues.put(isQuote ? 'ParentQuoteLineGroupId' : 'ParentOrderItemGroupId', parentId);
                groupRecord.fieldValues = groupFieldValues;

                String currentRefId = referenceIdPrefix + i;
                RevSalesTrxn.RecordWithReferenceRequest groupReference = new RevSalesTrxn.RecordWithReferenceRequest(currentRefId, groupRecord);
                listOfRecords.add(groupReference);
                refGroupIds.add('@{' + currentRefId + '.id}');
            }
        } else {
            for(Integer i = 1; i <= count; i++) {
                SObjectType groupType = isQuote ? QuoteLineGroup.getSObjectType() : OrderItemGroup.getSObjectType();
                RevSalesTrxn.RecordResource groupRecord = new RevSalesTrxn.RecordResource(groupType, 'POST');

                Map<String, Object> groupFieldValues = new Map<String, Object>();
                groupFieldValues.put('Name', groupNamePrefix + i);
                groupFieldValues.put(isQuote ? 'QuoteId' : 'OrderId', quoteId);
                groupRecord.fieldValues = groupFieldValues;

                String currentRefId = referenceIdPrefix + i;
                RevSalesTrxn.RecordWithReferenceRequest groupReference = new RevSalesTrxn.RecordWithReferenceRequest(currentRefId, groupRecord);
                listOfRecords.add(groupReference);
                refGroupIds.add('@{' + currentRefId + '.id}');
            }
        }

        return refGroupIds;
    }


    public static List<String> addGroupsToQuoteLineItems(List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords, List<String> groupIds, String referenceIdPrefix, List<Map<String, Object>> fields, Integer count, Boolean isQuote, Boolean withRandomProducts) {
        List<String> refQliIds = new List<String>();

        if (groupIds == null || groupIds.isEmpty()) {
            System.debug('No groups were provided. Exiting method.');
            return refQliIds;
        }
        if (withRandomProducts) {
            for(Integer i = 0; i < count; i++) {
                String groupId = getRandomElement(groupIds);
                Map<String, Object> randomFields = getRandomElement(fields);
                SObjectType lineItemType = isQuote ? QuoteLineItem.getSObjectType() : OrderItem.getSObjectType();
                RevSalesTrxn.RecordResource qliRecord = new RevSalesTrxn.RecordResource(lineItemType, 'POST');

                Map<String, Object> recordFields = randomFields.clone();
                recordFields.put(isQuote? 'QuoteLineGroupId' : 'OrderItemGroupId', groupId);
                qliRecord.fieldValues = recordFields;

                String currentRefId = referenceIdPrefix + i;
                RevSalesTrxn.RecordWithReferenceRequest qliReference = new RevSalesTrxn.RecordWithReferenceRequest(currentRefId, qliRecord);
                listOfRecords.add(qliReference);
                refQliIds.add('@{' + currentRefId + '.id}');
            }
        } else {
            Integer productCount = 0;
            for (Map<String, Object> fieldOfProduct : fields) {
                Integer itemQuantity = (Integer)fieldOfProduct.get('QuantityToAdd');

                for (Integer i = 0; i<itemQuantity; i++) {
                    String groupId = getRandomElement(groupIds);
                    RevSalesTrxn.RecordResource qliRecord = new RevSalesTrxn.RecordResource(isQuote ? QuoteLineItem.getSObjectType() : OrderItem.getSObjectType(), 'POST');
                    Map<String, Object> clonedFields = fieldOfProduct.clone();
                    clonedFields.remove('QuantityToAdd');
                    clonedFields.put(isQuote? 'QuoteLineGroupId' : 'OrderItemGroupId', groupId);
                    qliRecord.fieldValues = clonedFields;
                    RevSalesTrxn.RecordWithReferenceRequest qliReference = new RevSalesTrxn.RecordWithReferenceRequest(referenceIdPrefix + productCount, qliRecord);
                    listOfRecords.add(qliReference);
                    refQliIds.add('@{'+ referenceIdPrefix + productCount + '.id}');
                    productCount++;
                }
            }
        }


        return refQliIds;
    }


    public static void updateLineItems(List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords, List<String> qliIds, String referenceIdPrefix, Map<String, Object> fieldsToUpdate, Boolean isQuote) {
        Integer recordRefCounter = 0;
        for (String qli : qliIds) {
            RevSalesTrxn.RecordResource recordToPatch = new RevSalesTrxn.RecordResource(isQuote ? QuoteLineItem.getSObjectType() : OrderItem.getSObjectType(), 'PATCH', qli);

            recordToPatch.fieldValues = fieldsToUpdate;

            RevSalesTrxn.RecordWithReferenceRequest recordReference = new RevSalesTrxn.RecordWithReferenceRequest(referenceIdPrefix + recordRefCounter, recordToPatch);
            listOfRecords.add(recordReference);

            recordRefCounter++;
        }
    }


    /**
     * @description Retrieves the ID of the standard pricebook.
     * @return Id of the standard pricebook, or null if not found.
     */
    public static Id getStandardPricebookId() {
        try {
            return [SELECT Id FROM Pricebook2 WHERE IsStandard = true WITH USER_MODE LIMIT 1].Id;
        } catch (QueryException e) {
            System.debug(LoggingLevel.ERROR, 'No standard pricebook found. Error: ' + e.getMessage());
            return null;
        }
    }

    /**
     * @description Retrieves products based on different filters.
     * Corresponds to products where SellingModelType is 'OneTime'.
     * @return A list of maps, where each map represents a product with its IDs and info.
     */
    public static List<Map<String, Object>> getProducts(Boolean isBundle, String productSellingModel, Map<String, Object> priceBookEntryIds) {
        List<Map<String, Object>> productMaps = new List<Map<String, Object>>();

        Boolean named = hasEntries(priceBookEntryIds);
        if (!named && namedEntriesOnly) {
            // Another role names its entries, so this role adds no lines.
            return productMaps;
        }

        Set<String> targetPricebookIds = new Set<String>();
        if (named) {
            targetPricebookIds.addAll(priceBookEntryIds.keySet());
        }

        // The Standard Price Book is read only to sample entries; a user who cannot see it gets none.
        String standardPbId;
        if (!named) {
            standardPbId = getStandardPricebookId();
            if (standardPbId == null) {
                return productMaps;
            }
        }

        String soqlQuery;

        // Check if the list is null or empty to decide which base query to use
        if (!named) {
            soqlQuery = 'SELECT Id, Product2Id, UnitPrice, Product2.Name, ProductSellingModel.PricingTermUnit ' +
                    'FROM PricebookEntry ' +
                    'WHERE IsActive = true ' +
                    'AND Pricebook2Id = :standardPbId ' +
                    'AND ProductSellingModel.SellingModelType = :productSellingModel ';
        } else {
            // Filter by the list of IDs using the 'IN' clause
            soqlQuery = 'SELECT Id, Product2Id, UnitPrice, Product2.Name, ProductSellingModel.PricingTermUnit ' +
                    'FROM PricebookEntry ' +
                    'WHERE Id IN :targetPricebookIds ';
        }

        // Append Currency Filter (Assuming CURRENCY_CODE is a class constant)
        if (
                String.isNotBlank(CURRENCY_CODE) &&
                Schema.SObjectType.PricebookEntry.fields.getMap().containsKey('currencyisocode')
        ) {
            soqlQuery += 'AND CurrencyIsoCode = :CURRENCY_CODE ';
        }

        // Append Bundle Filter. Entries named by id are trusted: the caller chose them
        // for this role and validated them, so the filter would only drop lines silently.
        if (isBundle != null && !named) {
            if (isBundle) {
                soqlQuery += 'AND Product2.Type = \'Bundle\' ';
            } else {
                soqlQuery += 'AND Product2.Type != \'Bundle\' ';
            }
        }

        // Discovery narrows the sampled set to the products it listed.
        if (!named && discoveryProductIds != null) {
            soqlQuery += 'AND Product2Id IN :discoveryProductIds ';
        }

        // Derived entries are skipped only in the sampled default set, and only when the user
        // can read IsDerived (a user without a pricing license cannot). Entries named by id
        // were certified non-derived by the seed task and are not re-filtered.
        Schema.SObjectField isDerivedField = Schema.SObjectType.PricebookEntry.fields.getMap().get('isderived');
        if (!named && isDerivedField != null && isDerivedField.getDescribe().isAccessible()) {
            soqlQuery += 'AND IsDerived = false ';
        }

        // Finalize Query
        // Entries named by id are never capped, so every validated entry is added; the
        // sampled default set keeps its 500-row ceiling.
        soqlQuery += 'WITH USER_MODE';
        if (!named) {
            soqlQuery += ' LIMIT 500';
        }

        // Execute Query
        List<PricebookEntry> entries = Database.query(soqlQuery);
        // The sampled set leaves out products that need a choice the catalog does not make
        // (a required attribute with no default). A product the user names is never dropped.
        Map<Id, String> needingAChoice = new Map<Id, String>();
        if (!named && !entries.isEmpty()) {
            Set<Id> sampledProductIds = new Set<Id>();
            for (PricebookEntry pbe : entries) {
                sampledProductIds.add(pbe.Product2Id);
            }
            try {
                needingAChoice = RLM_ProductConfigShape.needingAChoice(sampledProductIds);
            } catch (RLM_ProductConfigShape.CheckUnavailableException e) {
                // Products not fully checked are never sampled as if they were fine.
                throw new RLM_PSTAddPayloadRequest.PSTAddPayloadRequestException(
                    'The sampled products could not be checked for a required choice within the query limit. Name entries, or narrow the products with discovery.'
                );
            }
        }
        for (PricebookEntry pbe : entries) {
            if (needingAChoice.containsKey(pbe.Product2Id)) {
                lastExcluded.add(pbe.Product2Id);
                continue;
            }
            productMaps.add(new Map<String, Object>{
                'PricebookEntryId' => pbe.Id,
                        'Product2Id'       => pbe.Product2Id,
                        'Name'             => pbe.Product2.Name,
                        'UnitPrice'        => pbe.UnitPrice,
                        'PricingTermUnit'  => pbe.ProductSellingModel?.PricingTermUnit,
                        'QuantityToAdd' =>  named ? priceBookEntryIds.get(pbe.Id) : null
            });
        }

        return productMaps;
    }

    private static Boolean hasEntries(Map<String, Object> entries) {
        return entries != null && !entries.isEmpty();
    }

    /**
     * @description Retrieves One-Time, standalone products from the standard pricebook.
     * Corresponds to products where SellingModelType is 'OneTime'.
     * @return A list of maps, where each map represents a product with its IDs and info.
     */
    public static List<Map<String,Object>> getOneTimeProducts() {
        return getProducts(false, 'OneTime', specifiedOneTimeIds);
    }

    /**
     * @description Retrieves Term-Defined, standalone products from the standard pricebook.
     * Corresponds to products where SellingModelType is 'TermDefined'.
     * @return A list of maps representing termed products.
     */
    public static List<Map<String,Object>> getTermedProducts() {
        return getProducts(false, 'TermDefined', specifiedTermedIds);
    }

    /**
     * @description Retrieves Evergreen, standalone products from the standard pricebook.
     * Corresponds to products where SellingModelType is 'Evergreen'.
     * @return A list of maps representing termed products.
     */
    public static List<Map<String,Object>> getEverGreenProducts() {
        return getProducts(false, 'Evergreen', specifiedEvergreenIds);
    }

    /**
     * @description Retrieves Bundle products from the standard pricebook.
     * Corresponds to products where Product2.Type is 'Bundle'.
     * @return A list of maps representing bundle products.
     */
    public static List<Map<String,Object>> getBundleProducts() {
        return getProducts(true, 'OneTime', specifiedBundleIds);
    }

    public static List<String> getQuoteLineItemIds(String quoteId) {
        List<QuoteLineItem> existingQlisToUpdate = [
        SELECT Id FROM QuoteLineItem
        WHERE QuoteId = :quoteId WITH USER_MODE LIMIT 5000
        ];

        List<String> qliIds = new List<String>();

        for (QuoteLineItem qli : existingQlisToUpdate) {
            qliIds.add(qli.Id);
        }

        return qliIds;
    }

    public static List<String> getOrderItemIds(String orderId) {
        List<OrderItem> existingOIisToUpdate = [
        SELECT Id FROM OrderItem
        WHERE OrderId = :orderId WITH USER_MODE LIMIT 5000
        ];

        List<String> oiIds = new List<String>();

        for (OrderItem oi : existingOIisToUpdate) {
            oiIds.add(oi.Id);
        }

        return oiIds;
    }

    public static Map<String,Object> getRandomElement(List<Map<String,Object>> elementList) {
        if (elementList == null || elementList.isEmpty()) {
            return null;
        }
        // Calculate a random index within the bounds of the list size
        Integer listSize = elementList.size();
        Integer randomIndex = (Integer)Math.floor(Math.random() * listSize);
        return elementList.get(randomIndex);
    }

    /**
     * @description Selects a random element from a list of strings.
     * @param elementList The list of strings from which to pick an element.
     * @return A single random string from the list.
     */
    public static String getRandomElement(List<String> elementList) {
        if (elementList == null || elementList.isEmpty()) {
            return null;
        }
        Integer listSize = elementList.size();
        Integer randomIndex = (Integer)Math.floor(Math.random() * listSize);
        return elementList.get(randomIndex);
    }
}