public with sharing class RLM_PSTCreatePayloadAndRun {

    public static List<Map<String, Object>> ONE_TIME_PRODUCTS;
    public static List<Map<String, Object>> TERMED_PRODUCTS;
    public static List<Map<String, Object>> BUNDLE_PRODUCTS;
    public static List<Map<String, Object>> EVERGREEN_PRODUCTS;
    public static List<String> ACCOUNT_IDS;
    public static List<String> OPPORTUNITY_IDS;
    public static String STANDARD_PRICEBOOK_ID;
    public static List<String> ATTRIBUTE_DEFINITION_IDS;

    /** Quantity on every one-time line this builder creates; a Product Set recipe must match it. */
    public static final Integer ONE_TIME_LINE_QUANTITY = 2;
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

    public static Map<String, String> pricingTermMap = new Map<String, String>{
        'Months' => 'Monthly',
                'Annual' => 'Annual',
                'Quarterly' => 'Quarterly',
                'Semi-Annual' => 'Semi-Annual'
    };

    public static RevSalesTrxn.PlaceSalesTransactionResponse createPayloadAndCallPST(RLM_PSTAddPayloadRequest request) {
        specifiedOneTimeIds = request.oneTimeIds;
        specifiedEvergreenIds = request.evergreenIds;
        specifiedTermedIds = request.termedIds;
        specifiedBundleIds = request.bundleIds;
        CURRENCY_CODE = request.currencyCode;
        namedEntriesOnly = hasEntries(specifiedOneTimeIds) ||
            hasEntries(specifiedEvergreenIds) ||
            hasEntries(specifiedTermedIds) ||
            hasEntries(specifiedBundleIds);
        ONE_TIME_PRODUCTS = getOneTimeProducts();
        TERMED_PRODUCTS = getTermedProducts();
        EVERGREEN_PRODUCTS = getEverGreenProducts();
        BUNDLE_PRODUCTS = getBundleProducts();
        // Only a new header uses the sampled account or opportunity and the Standard Price Book.
        Boolean newHeader = String.isBlank(request.headerId);
        ACCOUNT_IDS = newHeader ? getAccounts() : new List<String>();
        OPPORTUNITY_IDS = newHeader ? getOpportunities() : new List<String>();
        STANDARD_PRICEBOOK_ID = newHeader ? getStandardPricebookId() : null;
        ATTRIBUTE_DEFINITION_IDS = getAttributes();

        Boolean isUpdateRequest = !String.isBlank(request.headerId);
        Boolean isQuote = request.headerType == RLM_PSTAddPayloadRequest.HeaderType.Quote;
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


        // list of records to pass
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords = new List<RevSalesTrxn.RecordWithReferenceRequest>();

        // create the header record
        createHeader(request, listOfRecords, isUpdateRequest);

        if (isUpdateRequest) {
            List<String> lineItemsIDs;
            List<String> groupIds;
            List<String> attributeIds;

            // Existing lines and groups are read only when the request deletes or updates them.
            Boolean editsExisting = request.numberLinesDelete > 0 ||
                request.numberGroupsDelete > 0 ||
                request.itemFieldsToUpdate != null;
            if (editsExisting && isQuote) {
                lineItemsIDs = getQuoteLineItemIds(request.headerId);
                groupIds = getGroupIds(request.headerId);
            } else if (editsExisting) {
                lineItemsIDs = getOrderItemIds(request.headerId);
                groupIds = getOrderGroupIds(request.headerId);
            }

            if (request.numberLinesDelete > 0) {
                deleteLineItems(listOfRecords, lineItemsIDs, request.numberLinesDelete, isQuote);
            }

            if (request.numberGroupsDelete > 0) {
                deleteGroups(listOfRecords, groupIds, request.numberGroupsDelete, isQuote);
            }

            if (request.itemFieldsToUpdate != null) {
                updateLineItems(listOfRecords, lineItemsIDs, 'refLineItem', request.itemFieldsToUpdate, isQuote);
            }
        }

        Integer oneTimeCount = request.oneTimeCount;
        Integer termedCount = request.termedCount;
        Integer bundleCount = request.bundleCount;
        Integer evergreenCount = request.evergreenCount;
        Integer numberofGroups = request.numberOfGroups;
        Boolean nestedGroups = request.nestedGroups;

        List<Map<String,Object>> oneTimeFields = createProductFields(isQuote, false, false, ONE_TIME_PRODUCTS, 10.99, ONE_TIME_LINE_QUANTITY, specifiedOneTimeIds.isEmpty());
        List<Map<String,Object>> termedFields = createProductFields(isQuote, true, false, TERMED_PRODUCTS, 49.99, 5, specifiedTermedIds.isEmpty());
        List<Map<String,Object>> bundleFields = createProductFields(isQuote, false, false, BUNDLE_PRODUCTS, 200.99, 1, specifiedBundleIds.isEmpty());
        List<Map<String,Object>> evergreenFields = createProductFields(isQuote, false, true, EVERGREEN_PRODUCTS, 150.99, 15, specifiedEvergreenIds.isEmpty());

        List<String> oneTimeIds;
        List<String> termedIds;
        List<String> bundleIds;
        List<String> evergreenIds;

        if (numberofGroups > 0 ) {
            List<String> groupsIds = addGroups(listOfRecords, 'refGroup', '@{refHeader.id}', 'Group', numberofGroups, isQuote, nestedGroups);

            oneTimeIds = addGroupsToQuoteLineItems(listOfRecords, groupsIds, 'refOneTime', oneTimeFields, oneTimeCount, isQuote, specifiedOneTimeIds.isEmpty());
            termedIds = addGroupsToQuoteLineItems(listOfRecords, groupsIds, 'refTermed', termedFields, termedCount, isQuote, specifiedTermedIds.isEmpty());
            bundleIds = addGroupsToQuoteLineItems(listOfRecords, groupsIds, 'refBundle', bundleFields, bundleCount, isQuote, specifiedBundleIds.isEmpty());
            evergreenIds = addGroupsToQuoteLineItems(listOfRecords, groupsIds, 'refEvergreen', evergreenFields, evergreenCount, isQuote, specifiedEvergreenIds.isEmpty());
        } else {
            oneTimeIds = addLineItems(listOfRecords, 'refOneTime', oneTimeFields, oneTimeCount, isQuote, specifiedOneTimeIds.isEmpty());
            termedIds = addLineItems(listOfRecords, 'refTermed', termedFields, termedCount, isQuote, specifiedTermedIds.isEmpty());
            bundleIds = addLineItems(listOfRecords, 'refBundle', bundleFields, bundleCount, isQuote, specifiedBundleIds.isEmpty());
            evergreenIds = addLineItems(listOfRecords, 'refEvergreen', evergreenFields, evergreenCount, isQuote, specifiedEvergreenIds.isEmpty());
        }

        if (request.withAttributes) {
            addAttributes(listOfRecords, 'refAttributeOneTime', oneTimeIds, getRandomElement(ATTRIBUTE_DEFINITION_IDS), isQuote);
            addAttributes(listOfRecords, 'refAttributeTermed', termedIds, getRandomElement(ATTRIBUTE_DEFINITION_IDS), isQuote);
            addAttributes(listOfRecords, 'refAttributeBundle', bundleIds, getRandomElement(ATTRIBUTE_DEFINITION_IDS), isQuote);
            addAttributes(listOfRecords, 'refAttributeEvergreen', evergreenIds, getRandomElement(ATTRIBUTE_DEFINITION_IDS), isQuote);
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


    public static void createHeader(RLM_PSTAddPayloadRequest request, List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords, Boolean isUpdate) {
        RLM_PSTAddPayloadRequest.HeaderType headerType = request.headerType;
        RevSalesTrxn.RecordResource headerRecord;
        Schema.SObjectType headerTypeObject;


        if (headerType == RLM_PSTAddPayloadRequest.HeaderType.Quote) {
            headerTypeObject = Quote.getSObjectType();
        } else {
            headerTypeObject = Order.getSObjectType();
        }
        if (isUpdate) {
            headerRecord = new RevSalesTrxn.RecordResource(headerTypeObject, 'PATCH', request.headerId);
        } else {
            headerRecord = new RevSalesTrxn.RecordResource(headerTypeObject, 'POST');
        }

        Map<String, Object> recordFields = new Map<String, Object>();
        if (!isUpdate) {
            recordFields.put('Name', request.salesTransactionName);
            recordFields.put('Pricebook2Id', STANDARD_PRICEBOOK_ID);

            if (headerType == RLM_PSTAddPayloadRequest.HeaderType.Order) {
                recordFields.put('AccountId', getRandomElement(ACCOUNT_IDS));
                recordFields.put('EffectiveDate', '2025-10-29');
                recordFields.put('Status', 'Draft');
            } else {
                recordFields.put('OpportunityId', getRandomElement(OPPORTUNITY_IDS));
            }
        }

        if (!String.isBlank(request.transactionProcessingType)) {
            recordFields.put('TransactionType', request.transactionProcessingType);
        }
        if (!recordFields.isEmpty()) {
            headerRecord.fieldValues = recordFields;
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

    public static List<Map<String,Object>> createProductFields(Boolean isQuote, Boolean isTermed, Boolean isEvergreen, List<Map<String, Object>> products, Decimal price, Integer quantity, Boolean withRandomProducts) {

        List<Map<String, Object>> listProductFieldValues = new List<Map<String, Object>>();

        for (Map<String, Object> productIds : products) {
            Map<String, Object> productFieldValues = new Map<String, Object>();
            productFieldValues.put('Product2Id', productIds.get('Product2Id'));
            productFieldValues.put('PricebookEntryId', productIds.get('PricebookEntryId'));
            productFieldValues.put('Quantity', quantity);
            productFieldValues.put('UnitPrice', price);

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


    public static List<String> addAttributes(List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords, String referenceIdPrefix, List<String> qliIds, String attributeDefinitionId, Boolean isQuote) {
        List<String> refQaIds = new List<String>();

        Integer recordRefCounter = 0;
        for (String qliId : qliIds) {
            RevSalesTrxn.RecordResource qaRecord = new RevSalesTrxn.RecordResource(isQuote ? QuoteLineItemAttribute.getSObjectType() : OrderItemAttribute.getSObjectType(), 'POST');

            Map<String, Object> qAFieldValues = new Map<String, Object>();
            qAFieldValues.put(isQuote ? 'QuoteLineItemId' : 'OrderItemId', qliId);
            qAFieldValues.put('AttributeDefinitionId', attributeDefinitionId);
            qaRecord.fieldValues = qAFieldValues;
            RevSalesTrxn.RecordWithReferenceRequest qaRecordReference = new RevSalesTrxn.RecordWithReferenceRequest(referenceIdPrefix + recordRefCounter, qaRecord);
            listOfRecords.add(qaRecordReference);
            refQaIds.add('@{'+ referenceIdPrefix + recordRefCounter + '.id}');
            recordRefCounter++;
        }

        return refQaIds;
    }

    public static void deleteLineItems(List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords, List<String> qliIds, Integer linesToDelete, Boolean isQuote) {
        for (Integer i = 0; i < linesToDelete; i++) {
            String qliId = qliIds.get(i);

            SObjectType lineItemType = isQuote ? QuoteLineItem.getSObjectType() : OrderItem.getSObjectType();

            RevSalesTrxn.RecordResource quoteLineItemRecord = new RevSalesTrxn.RecordResource(lineItemType, 'DELETE', qliId);

            RevSalesTrxn.RecordWithReferenceRequest quoteLineItemReference = new RevSalesTrxn.RecordWithReferenceRequest('delete_' + qliId, quoteLineItemRecord);

            listOfRecords.add(quoteLineItemReference);
        }
    }

    public static void deleteGroups(List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords, List<String> groupIds, Integer groupsToDelete, Boolean isQuote) {
        for (Integer i = 0; i < groupsToDelete; i++) {
            String groupId = groupIds.get(i);

            List<String> childGroups;
            if (isQuote) {
                childGroups = getGroupChildIds(groupId);
            } else {
                childGroups = getOrderGroupChildIds(groupId);
            }

            if (childGroups.size() > 0) {
                deleteGroups(listOfRecords, childGroups, childGroups.size(), isQuote);
            }

            List<String> childItems;
            if (isQuote) {
                childItems = getQuoteLineItemIdsInGroup(groupId);
            } else {
                childItems = getOrderItemIdsInGroup(groupId);
            }

            deleteLineItems(listOfRecords, childItems, childItems.size(), isQuote);

            SObjectType groupType = isQuote ? QuoteLineGroup.getSObjectType() : OrderItemGroup.getSObjectType();

            RevSalesTrxn.RecordResource groupRecord = new RevSalesTrxn.RecordResource(groupType, 'DELETE', groupId);
            RevSalesTrxn.RecordWithReferenceRequest groupReference = new RevSalesTrxn.RecordWithReferenceRequest('delete_' + groupId, groupRecord);

            listOfRecords.add(groupReference);
        }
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
                Schema.SObjectType.PricebookEntry.fields.getMap().containsKey('CurrencyIsoCode')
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

        // Finalize Query
        // Entries named by id are never capped, so every validated entry is added; the
        // sampled default set keeps its 500-row ceiling.
        soqlQuery += 'AND IsDerived = false WITH USER_MODE';
        if (!named) {
            soqlQuery += ' LIMIT 500';
        }

        // Execute Query
        for (PricebookEntry pbe : Database.query(soqlQuery)) {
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

    /**
     * @description Retrieves a list of Account IDs.
     * @return A list of Account record IDs.
     */
    public static List<String> getAccounts() {
        List<String> accountIds = new List<String>();
        // Sample of Account Ids for a new Order. No IsPartner filter: that field exists only
        // where partner accounts are enabled, and a static reference would not compile elsewhere.
        for (Account acc : [SELECT Id FROM Account WHERE IsDeleted = FALSE AND Type = NULL WITH USER_MODE LIMIT 200]) {
            accountIds.add(acc.Id);
        }
        return accountIds;
    }

    /**
     * @description Retrieves a list of Opportunity IDs.
     * @return A list of Opportunity record IDs.
     */
    public static List<String> getOpportunities() {
        List<String> opportunityIds = new List<String>();
        // Simple query to fetch a sample of Opportunity Ids
        for (Opportunity opp : [SELECT Id FROM Opportunity WITH USER_MODE LIMIT 200]) {
            opportunityIds.add(opp.Id);
        }
        return opportunityIds;
    }


    /**
     * @description Retrieves a list of Attribute IDs.
     * @return A list of Attribute record IDs.
     */
    public static List<String> getAttributes() {
        List<String> attributeIds = new List<String>();
        // Query to fetch a sample of AttributeDefinition Ids
        for (AttributeDefinition att : [SELECT Id FROM AttributeDefinition WHERE PicklistId = null WITH USER_MODE LIMIT 200]) {
            attributeIds.add(att.Id);
        }
        return attributeIds;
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

    public static List<String> getGroupIds(String quoteId) {

        List<QuoteLineGroup> existingGroupsToUpdate = [
        SELECT Id FROM QuoteLineGroup
        WHERE QuoteId = :quoteId AND ParentQuoteLineGroupId = null WITH USER_MODE
        ];

        List<String> groupIds = new List<String>();

        for (QuoteLineGroup groupToUpdate : existingGroupsToUpdate) {
            groupIds.add(groupToUpdate.Id);
        }

        return groupIds;
    }

    public static List<String> getQuoteLineItemIdsInGroup(String groupId) {
        List<QuoteLineItem> qlis = [
        SELECT Id FROM QuoteLineItem
        WHERE QuoteLineGroupId = :groupId WITH USER_MODE LIMIT 5000
        ];

        List<String> qliIds = new List<String>();

        for (QuoteLineItem qli : qlis) {
            qliIds.add(qli.Id);
        }

        return qliIds;
    }

    public static List<String> getOrderItemIdsInGroup(String groupId) {
        List<OrderItem> ois = [
        SELECT Id FROM OrderItem
        WHERE OrderItemGroupId = :groupId WITH USER_MODE LIMIT 5000
        ];

        List<String> oiIds = new List<String>();

        for (OrderItem oi : ois) {
            oiIds.add(oi.Id);
        }

        return oiIds;
    }

    public static List<String> getGroupChildIds(String groupId) {

        List<QuoteLineGroup> existingGroupsToUpdate = [
        SELECT Id FROM QuoteLineGroup
        WHERE ParentQuoteLineGroupId = :groupId WITH USER_MODE
        ];

        List<String> groupIds = new List<String>();

        for (QuoteLineGroup groupToUpdate : existingGroupsToUpdate) {
            groupIds.add(groupToUpdate.Id);
        }

        return groupIds;
    }


    public static List<String> getAttributeIds(List<String> qliIds) {
        List<QuoteLineItemAttribute> existingQaToUpdate = [
        SELECT Id FROM QuoteLineItemAttribute
        WHERE QuoteLineItemId In :qliIds WITH USER_MODE
        ];

        List<String> qaIds = new List<String>();

        for (QuoteLineItemAttribute qa : existingQaToUpdate) {
            qaIds.add(qa.Id);
        }

        return qaIds;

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

    public static List<String> getOrderGroupIds(String orderId) {

        List<OrderItemGroup> existingOrderGroupsToUpdate = [
        SELECT Id FROM OrderItemGroup
        WHERE OrderId = :orderId AND ParentOrderItemGroupId = null WITH USER_MODE
        ];

        List<String> orderGroupIds = new List<String>();

        for (OrderItemGroup groupToUpdate : existingOrderGroupsToUpdate) {
            orderGroupIds.add(groupToUpdate.Id);
        }

        return orderGroupIds;
    }

    public static List<String> getOrderGroupChildIds(String groupId) {

        List<OrderItemGroup> existingOrderGroupsToUpdate = [
        SELECT Id FROM OrderItemGroup
        WHERE ParentOrderItemGroupId = :groupId WITH USER_MODE
        ];

        List<String> orderGroupIds = new List<String>();

        for (OrderItemGroup groupToUpdate : existingOrderGroupsToUpdate) {
            orderGroupIds.add(groupToUpdate.Id);
        }

        return orderGroupIds;
    }


    public static List<String> getOrderAttributeIds(List<String> oiIds) {
        List<OrderItemAttribute> existingOaToUpdate = [
        SELECT Id FROM OrderItemAttribute
        WHERE OrderItemId In :oiIds WITH USER_MODE
        ];

        List<String> oiaIds = new List<String>();

        for (OrderItemAttribute oa : existingOaToUpdate) {
            oiaIds.add(oa.Id);
        }

        return oiaIds;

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