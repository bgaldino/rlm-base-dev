public with sharing class RLM_MFG_ServiceContractQuote {

    @InvocableMethod(label='Create Service Contract Quote' description='Creates a service contract quote for one or more assets and returns the quote id. Takes one request per call.' category='Quote')
    public static List<String> createUpdateQuote(List<svcContractRequest> svcContractRequests) {
        // One request per call, on purpose: the callers are screen flows, which send one.
        // A flow that runs for many records sends one request per record in a single call,
        // so refuse those instead of reading only the first request.
        if (svcContractRequests != null && svcContractRequests.size() > 1) {
            throw new RLM_MFG_ServiceContractQuoteException(
                'Create Service Contract Quote: only one request at a time is supported, but ' + svcContractRequests.size()
                + ' were received. Nothing was created. Call this action from a screen flow, not from a'
                + ' flow that runs for many records at once.');
        }
        if (svcContractRequests == null || svcContractRequests.isEmpty()
                || svcContractRequests[0].assets == null || svcContractRequests[0].assets.isEmpty()) {
            return new List<String>();
        }

        List<RevSalesTrxn.RecordWithReferenceRequest> records = quoteRecords(svcContractRequests[0]);
        if (records.isEmpty()) {
            return new List<String>();
        }

        // ── Execute Place Sales Transaction ───────────────────────────────────────
        // RLM_SalesTransactionContext (QuoteEntitiesMapping, isDefault=true) is applied
        // automatically by PST for Quote transactions. CoveredAsset__c registered as
        // INPUTOUTPUT on SalesTransactionItem allows PST to preserve RLM_MFG_Covered_Asset__c.
        RevSalesTrxn.ConfigurationOptionsInput configOptions = new RevSalesTrxn.ConfigurationOptionsInput();
        configOptions.validateProductCatalog    = false;
        configOptions.validateAmendRenewCancel  = false;
        configOptions.executeConfigurationRules = false;
        configOptions.addDefaultConfiguration  = false;

        RevSalesTrxn.GraphRequest graph = new RevSalesTrxn.GraphRequest('svcContractGraph', records);

        RevSalesTrxn.PlaceSalesTransactionResponse resp =
            RevSalesTrxn.PlaceSalesTransactionExecutor.execute(
                graph,
                RevSalesTrxn.PricingPreferenceEnum.SYSTEM,
                RevSalesTrxn.ConfigurationExecutionEnum.SKIP,
                configOptions,
                null
            );

        if (resp == null || !resp.isSuccess) {
            String errDetail = (resp != null && resp.errorResponse != null)
                ? String.valueOf(resp.errorResponse) : 'PST execution failed';
            throw new RLM_MFG_ServiceContractQuoteException(errDetail);
        }

        return new List<String>{ resp.salesTransactionId };
    }

    // The quote, a line for each parent asset, the lines of the required components and their
    // relationships. Empty when no asset is a parent. Separate from the execution, which a test cannot run.
    @TestVisible
    private static List<RevSalesTrxn.RecordWithReferenceRequest> quoteRecords(svcContractRequest req) {
        List<Id> myAssetIds = new List<Id>();
        for (sObject myObject : req.assets) {
            myAssetIds.add(myObject.Id);
        }

        // Restrict to root (parent) assets only — child asset IDs are discarded
        List<Asset> myAssets = [SELECT Id, AccountId FROM Asset WHERE Id IN :myAssetIds AND ParentId = null WITH USER_MODE];
        if (myAssets.isEmpty()) {
            return new List<RevSalesTrxn.RecordWithReferenceRequest>();
        }

        Id accountId = myAssets[0].AccountId;

        // Resolve account name and address to populate quote fields
        List<Account> accounts = [
            SELECT Id, Name, BillingStreet, BillingCity, BillingPostalCode, BillingCountry,
                   ShippingStreet, ShippingCity, ShippingPostalCode, ShippingCountry
            FROM Account WHERE Id = :accountId WITH USER_MODE LIMIT 1
        ];
        Account acct = accounts.isEmpty() ? null : accounts[0];

        // Primary contact for the account — used for BillToContactId / ContactId
        List<Contact> contacts = [SELECT Id FROM Contact WHERE AccountId = :accountId WITH USER_MODE LIMIT 1];
        Id contactId = contacts.isEmpty() ? null : contacts[0].Id;

        // Validate the two inputs bound directly into SOQL Id filters below, so a
        // malformed value is a friendly, catchable error rather than a raw QueryException.
        Id productId                   = toId(req.productId, 'product id');
        Id priceBookId                 = toId(req.priceBookId, 'price book id');
        String priceBookEntryId        = req.priceBookEntryId;
        String productRelationshipTypeId = req.productRelationshipTypeId;

        // Required bundle components for the selected service contract product
        List<ProductRelatedComponent> options = requiredComponents(productId);
        List<Id> optionIds = new List<Id>();
        for (ProductRelatedComponent prc : options) {
            optionIds.add(prc.ChildProductId);
        }

        Map<String, String> optionPBEs = componentEntries(optionIds, priceBookId);

        Map<Id, ProductSellingModelOption> defaultOptions = defaultSellingModels(options);

        // ── Quote header ──────────────────────────────────────────────────────────
        RevSalesTrxn.RecordResource quoteRecord = new RevSalesTrxn.RecordResource(Quote.getSobjectType(), 'POST');
        Map<String, Object> quoteFieldValues = new Map<String, Object>();
        String acctName = (acct != null && acct.Name != null) ? acct.Name : '';
        quoteFieldValues.put('Name', 'Service Contract Quote - ' + acctName);
        quoteFieldValues.put('QuoteAccountId', accountId);
        quoteFieldValues.put('Pricebook2Id', priceBookId);

        if (contactId != null) {
            quoteFieldValues.put('BillToContactId', contactId);
            quoteFieldValues.put('ContactId', contactId);
        }

        if (acct != null) {
            if (acct.BillingStreet    != null) quoteFieldValues.put('BillingStreet',     acct.BillingStreet);
            if (acct.BillingCity      != null) quoteFieldValues.put('BillingCity',       acct.BillingCity);
            if (acct.BillingPostalCode!= null) quoteFieldValues.put('BillingPostalCode', acct.BillingPostalCode);
            if (acct.BillingCountry   != null) quoteFieldValues.put('BillingCountry',    acct.BillingCountry);
            if (acct.ShippingStreet   != null) quoteFieldValues.put('ShippingStreet',    acct.ShippingStreet);
            if (acct.ShippingCity     != null) quoteFieldValues.put('ShippingCity',      acct.ShippingCity);
            if (acct.ShippingPostalCode!= null) quoteFieldValues.put('ShippingPostalCode',acct.ShippingPostalCode);
            if (acct.ShippingCountry  != null) quoteFieldValues.put('ShippingCountry',   acct.ShippingCountry);
        }

        quoteRecord.fieldValues = quoteFieldValues;
        RevSalesTrxn.RecordWithReferenceRequest quoteRef =
            new RevSalesTrxn.RecordWithReferenceRequest('refQuote', quoteRecord);

        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords =
            new List<RevSalesTrxn.RecordWithReferenceRequest>{ quoteRef };

        Date startDate    = Date.today().addDays(10);
        Date endDate      = Date.today().addDays(374);
        String startDateStr = String.valueOf(startDate);
        String endDateStr   = String.valueOf(endDate);

        // ── One QLI (+ required component QLIs + QLRs) per selected asset ────────
        // RLM_MFG_Covered_Asset__c is included in the graph and preserved by PST
        // via the CoveredAsset__c attribute registered in RLM_SalesTransactionContext.
        Integer assetCounter = 0;
        for (Asset myAsset : myAssets) {
            assetCounter++;
            String parentRef = 'refQuoteItem1_' + assetCounter;

            // Service contract product line
            RevSalesTrxn.RecordResource qliRecord = new RevSalesTrxn.RecordResource(QuoteLineItem.getSobjectType(), 'POST');
            Map<String, Object> qliFields = new Map<String, Object>();
            qliFields.put('Product2Id',             productId);
            qliFields.put('PricebookEntryId',        priceBookEntryId);
            qliFields.put('Quantity',                '1.0');
            qliFields.put('StartDate',               startDateStr);
            qliFields.put('EndDate',                 endDateStr);
            qliFields.put('PeriodBoundary',          'Anniversary');
            qliFields.put('BillingFrequency',        'Annual');
            qliFields.put('QuoteId',                 '@{refQuote.id}');
            qliFields.put('RLM_MFG_Covered_Asset__c', (String) myAsset.Id);
            qliRecord.fieldValues = qliFields;
            listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(parentRef, qliRecord));

            // Required bundle component lines + QuoteLineRelationships
            Integer optionCounter = 0;
            for (ProductRelatedComponent prc : options) {
                optionCounter++;
                String childRef = 'refQuoteItem_' + assetCounter + '_' + optionCounter;

                String componentPbeId = componentEntryId(prc, defaultOptions, optionPBEs);

                RevSalesTrxn.RecordResource optionRecord = new RevSalesTrxn.RecordResource(QuoteLineItem.getSobjectType(), 'POST');
                Map<String, Object> optionFields = new Map<String, Object>();
                optionFields.put('Product2Id',             prc.ChildProductId);
                optionFields.put('PricebookEntryId',        componentPbeId);
                // Preserve the required component's configured quantity; default to 1 when null.
                // prc.Quantity is a Double, so build the string directly to avoid a
                // Double-to-Decimal assignment and keep the existing "N.0" payload convention.
                String componentQty = (prc.Quantity != null) ? String.valueOf(prc.Quantity) : '1.0';
                optionFields.put('Quantity',                componentQty);
                optionFields.putAll(componentPeriod(
                    componentModel(prc, defaultOptions, optionPBEs), startDateStr, endDateStr));
                optionFields.put('QuoteId',                 '@{refQuote.id}');
                optionFields.put('RLM_MFG_Covered_Asset__c', (String) myAsset.Id);
                optionRecord.fieldValues = optionFields;
                listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(childRef, optionRecord));

                // Quote Line Relationship linking component to parent line
                RevSalesTrxn.RecordResource qlrRecord = new RevSalesTrxn.RecordResource(QuoteLineRelationship.getSobjectType(), 'POST');
                Map<String, Object> qlrFields = new Map<String, Object>();
                qlrFields.put('ProductRelationshipTypeId',  productRelationshipTypeId);
                qlrFields.put('ProductRelatedComponentId',  prc.Id);
                qlrFields.put('MainQuoteLineId',            '@{' + parentRef + '.id}');
                qlrFields.put('AssociatedQuoteLineId',      '@{' + childRef + '.id}');
                qlrFields.put('AssociatedQuoteLinePricing', componentPricing(prc));
                qlrRecord.fieldValues = qlrFields;
                listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(
                    'QuoteLineRelationship_' + assetCounter + '_' + optionCounter, qlrRecord));
            }
        }

        return listOfRecords;
    }

    public class svcContractRequest {
        @InvocableVariable(required=true)
        public List<sObject> assets;

        @InvocableVariable(required=true)
        public String productId;

        @InvocableVariable(required=true)
        public String priceBookId;

        @InvocableVariable(required=true)
        public String priceBookEntryId;

        @InvocableVariable(required=true)
        public String productRelationshipTypeId;
    }

    // Composite key for the component PricebookEntry lookup: a product may have one entry
    // per selling model in the same pricebook, so both parts identify the correct entry.
    @TestVisible
    private static String pbeKey(Id productId, Id sellingModelId) {
        return String.valueOf(productId) + ';' + String.valueOf(sellingModelId);
    }

    // Map child product + selling model -> PricebookEntry Id. A product can have one
    // entry per selling model and currency in the same pricebook, so key by the first two
    // and read only the currency of the quote, to avoid an arbitrary row winning. The quote
    // is created in the default currency of the user, as PST does when it gets none.
    @TestVisible
    private static Map<String, String> componentEntries(List<Id> optionIds, Id priceBookId) {
        String entrySoql = 'SELECT Id, Product2Id, ProductSellingModelId FROM PricebookEntry'
            + ' WHERE Product2Id IN :optionIds AND Pricebook2Id = :priceBookId AND IsActive = TRUE';
        Map<String, Object> entryBinds = new Map<String, Object>{
            'optionIds' => optionIds, 'priceBookId' => priceBookId
        };
        if (UserInfo.isMultiCurrencyOrganization()) {
            entrySoql += ' AND CurrencyIsoCode = :currencyCode';
            entryBinds.put('currencyCode', UserInfo.getDefaultCurrency());
        }
        List<PricebookEntry> pbes = Database.queryWithBinds(entrySoql, entryBinds, AccessLevel.USER_MODE);
        Map<String, String> optionPBEs = new Map<String, String>();
        for (PriceBookEntry pbe : pbes) {
            optionPBEs.put(pbeKey(pbe.Product2Id, pbe.ProductSellingModelId), pbe.Id);
        }
        return optionPBEs;
    }

    @TestVisible
    private static List<ProductRelatedComponent> requiredComponents(Id productId) {
        return [
            SELECT Id, Quantity, DoesBundlePriceIncludeChild,
                   ChildProductId, ChildProduct.Name, ChildSellingModelId, ChildSellingModel.Name,
                   ChildSellingModel.SellingModelType, ChildSellingModel.PricingTermUnit
            FROM ProductRelatedComponent
            WHERE ParentProductId = :productId AND IsComponentRequired = TRUE
            WITH USER_MODE
        ];
    }

    // Whether the bundle price covers the component, as its bundle row says. A line that is not
    // included is charged at its own price.
    @TestVisible
    private static String componentPricing(ProductRelatedComponent component) {
        return component.DoesBundlePriceIncludeChild ? 'IncludedInBundlePrice' : 'NotIncludedInBundlePrice';
    }

    // Default selling model option of each component product whose bundle row names no selling model.
    @TestVisible
    private static Map<Id, ProductSellingModelOption> defaultSellingModels(List<ProductRelatedComponent> components) {
        Set<Id> productIds = new Set<Id>();
        for (ProductRelatedComponent component : components) {
            if (component.ChildSellingModelId == null) {
                productIds.add(component.ChildProductId);
            }
        }
        Map<Id, ProductSellingModelOption> defaultOptions = new Map<Id, ProductSellingModelOption>();
        if (productIds.isEmpty()) {
            return defaultOptions;
        }
        for (ProductSellingModelOption option : [
            SELECT Product2Id, ProductSellingModelId, ProductSellingModel.Name,
                   ProductSellingModel.SellingModelType, ProductSellingModel.PricingTermUnit
            FROM ProductSellingModelOption
            WHERE Product2Id IN :productIds AND IsDefault = TRUE
            WITH USER_MODE
        ]) {
            defaultOptions.put(option.Product2Id, option);
        }
        return defaultOptions;
    }

    // Price book entry of a component: the one for the selling model that the bundle row names. When the
    // row names none, an entry without a selling model comes first, then the product's default selling
    // model. Without an entry the graph would fail with an unclear error, so this one says what is missing.
    @TestVisible
    private static String componentEntryId(
            ProductRelatedComponent component, Map<Id, ProductSellingModelOption> defaultOptions,
            Map<String, String> entries) {
        String entryId = entries.get(pbeKey(component.ChildProductId, component.ChildSellingModelId));
        if (entryId != null) {
            return entryId;
        }
        String productName = component.ChildProduct?.Name ?? component.ChildProductId;
        String modelName = component.ChildSellingModel?.Name ?? component.ChildSellingModelId;
        if (component.ChildSellingModelId == null) {
            ProductSellingModelOption option = defaultOptions.get(component.ChildProductId);
            if (option == null) {
                throw new RLM_MFG_ServiceContractQuoteException(
                    'The required component ' + productName + ' names no selling model in the bundle, and the product'
                    + ' has no default selling model. The service contract quote was not created.');
            }
            entryId = entries.get(pbeKey(component.ChildProductId, option.ProductSellingModelId));
            modelName = option.ProductSellingModel?.Name ?? option.ProductSellingModelId;
        }
        if (entryId == null) {
            throw new RLM_MFG_ServiceContractQuoteException(
                'No active price was found for the required component ' + productName + ' on the selling model '
                + modelName + ' in the selected price book'
                + (UserInfo.isMultiCurrencyOrganization() ? ', in ' + UserInfo.getDefaultCurrency() : '')
                + '. The service contract quote was not created.');
        }
        return entryId;
    }

    // Selling model of the entry that componentEntryId picks; null when that entry has none.
    @TestVisible
    private static ProductSellingModel componentModel(
            ProductRelatedComponent component, Map<Id, ProductSellingModelOption> defaultOptions,
            Map<String, String> entries) {
        if (component.ChildSellingModelId != null) {
            return component.ChildSellingModel;
        }
        return entries.containsKey(pbeKey(component.ChildProductId, null))
            ? null : defaultOptions.get(component.ChildProductId)?.ProductSellingModel;
    }

    // Dates and billing frequency of a component line. The platform refuses a billing frequency on a
    // one-time line, and one that differs from the pricing term unit needs a billing treatment. A component
    // priced without a selling model gets the annual terms of the contract line.
    @TestVisible
    private static Map<String, Object> componentPeriod(
            ProductSellingModel model, String startDate, String endDate) {
        Map<String, Object> fields = new Map<String, Object>();
        String type = model?.SellingModelType;
        if (type == 'OneTime') {
            return fields;
        }
        String unit = model?.PricingTermUnit ?? 'Annual';
        fields.put('StartDate', startDate);
        fields.put('PeriodBoundary', 'Anniversary');
        fields.put('BillingFrequency', unit == 'Months' ? 'Monthly' : unit);
        if (type != 'Evergreen') {
            fields.put('EndDate', endDate);
        }
        return fields;
    }

    // Validates a String invocable input as an Id, converting a malformed value into a
    // friendly, catchable error instead of a raw QueryException / StringException.
    private static Id toId(String value, String label) {
        try {
            return Id.valueOf(value);
        } catch (Exception e) {
            throw new RLM_MFG_ServiceContractQuoteException('Invalid ' + label + ': ' + value);
        }
    }

    public class RLM_MFG_ServiceContractQuoteException extends Exception {}
}
