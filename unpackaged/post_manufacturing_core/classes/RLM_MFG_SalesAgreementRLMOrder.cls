public with sharing class RLM_MFG_SalesAgreementRLMOrder {

    @InvocableMethod(label='Create Order from Sales Agreement' description='Creates an RLM order from a sales agreement using Place Sales Transaction. Takes one sales agreement per call.' category='Order')
    public static List<String> createOrder(List<saProductListEntries> saProducts) {
        // One request per call, on purpose: the callers are screen flows, which send one.
        // A flow that runs for many records sends one request per record in a single call,
        // so refuse those instead of reading only the first request.
        if (saProducts != null && saProducts.size() > 1) {
            throw new RLM_MFG_SalesAgreementOrderException(
                'Create Order from Sales Agreement: only one request at a time is supported, but ' + saProducts.size()
                + ' were received. Nothing was created. Call this action from a screen flow, not from a'
                + ' flow that runs for many records at once.');
        }
        if (saProducts == null || saProducts.isEmpty()
                || saProducts[0].salesagreementProductSchedules == null
                || saProducts[0].salesagreementProductSchedules.isEmpty()) {
            return new List<String>();
        }

        // ── Execute Place Sales Transaction ───────────────────────────────────────
        RevSalesTrxn.ConfigurationOptionsInput configOptions =
            new RevSalesTrxn.ConfigurationOptionsInput();
        configOptions.validateProductCatalog    = false;
        configOptions.validateAmendRenewCancel  = false;
        configOptions.executeConfigurationRules = false;
        configOptions.addDefaultConfiguration  = false;

        RevSalesTrxn.GraphRequest graph =
            new RevSalesTrxn.GraphRequest('salesAgreementOrderGraph', orderRecords(saProducts[0]));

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
                ? String.valueOf(resp.errorResponse) : 'PST order execution failed';
            throw new RLM_MFG_SalesAgreementOrderException(errDetail);
        }

        return new List<String>{ resp.salesTransactionId };
    }

    // The order, its app usage and one order product for each schedule. Separate from the execution,
    // which a test cannot run.
    @TestVisible
    private static List<RevSalesTrxn.RecordWithReferenceRequest> orderRecords(saProductListEntries req) {
        List<SalesAgreementProductSchedule> schedules =
            (List<SalesAgreementProductSchedule>) req.salesagreementProductSchedules;

        Id accountId    = toId(req.customerAcctId, 'customer account id');
        String pbId     = req.priceBookId;
        String saId     = req.salesAgreementId;
        String ctrId    = req.contractId;
        String orderDateStr = String.valueOf(req.orderDate);

        // Resolve account address for billing and shipping population
        List<Account> accounts = [
            SELECT Id, Name,
                   BillingStreet, BillingCity, BillingState, BillingPostalCode, BillingCountry,
                   ShippingStreet, ShippingCity, ShippingState, ShippingPostalCode, ShippingCountry
            FROM Account WHERE Id = :accountId WITH USER_MODE LIMIT 1
        ];
        Account acct = accounts.isEmpty() ? null : accounts[0];

        // Primary contact for the account — used for BillToContactId
        List<Contact> contacts = [SELECT Id FROM Contact WHERE AccountId = :accountId WITH USER_MODE LIMIT 1];
        Id contactId = contacts.isEmpty() ? null : contacts[0].Id;

        // ── Order header ──────────────────────────────────────────────────────────
        RevSalesTrxn.RecordResource orderRecord =
            new RevSalesTrxn.RecordResource(Order.getSobjectType(), 'POST');
        Map<String, Object> orderFields = new Map<String, Object>();
        orderFields.put('AccountId',       accountId);
        orderFields.put('Pricebook2Id',    pbId);
        orderFields.put('EffectiveDate',   orderDateStr);
        orderFields.put('SalesAgreementId', saId);
        orderFields.put('Status',          'Draft');

        // Without a currency the order takes the default one of the user, and the platform then
        // refuses the price book entries of an agreement in another currency.
        if (String.isNotBlank(req.currencyIsoCode)) {
            orderFields.put('CurrencyIsoCode', req.currencyIsoCode);
        }
        if (ctrId != null) {
            orderFields.put('ContractId', ctrId);
        }
        if (contactId != null) {
            orderFields.put('BillToContactId', contactId);
        }
        if (acct != null) {
            if (acct.BillingStreet     != null) orderFields.put('BillingStreet',     acct.BillingStreet);
            if (acct.BillingCity       != null) orderFields.put('BillingCity',       acct.BillingCity);
            if (acct.BillingState      != null) orderFields.put('BillingState',      acct.BillingState);
            if (acct.BillingPostalCode != null) orderFields.put('BillingPostalCode', acct.BillingPostalCode);
            if (acct.BillingCountry    != null) orderFields.put('BillingCountry',    acct.BillingCountry);
            if (acct.ShippingStreet    != null) orderFields.put('ShippingStreet',    acct.ShippingStreet);
            if (acct.ShippingCity      != null) orderFields.put('ShippingCity',      acct.ShippingCity);
            if (acct.ShippingState     != null) orderFields.put('ShippingState',     acct.ShippingState);
            if (acct.ShippingPostalCode!= null) orderFields.put('ShippingPostalCode',acct.ShippingPostalCode);
            if (acct.ShippingCountry   != null) orderFields.put('ShippingCountry',   acct.ShippingCountry);
        }

        orderRecord.fieldValues = orderFields;
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords =
            new List<RevSalesTrxn.RecordWithReferenceRequest>{
                new RevSalesTrxn.RecordWithReferenceRequest('refOrder', orderRecord)
            };

        // ── AppUsageAssignment — marks this order as Revenue Cloud managed ────────
        RevSalesTrxn.RecordResource auaRecord =
            new RevSalesTrxn.RecordResource(AppUsageAssignment.getSobjectType(), 'POST');
        auaRecord.fieldValues = new Map<String, Object>{
            'AppUsageType' => 'RevenueLifecycleManagement',
            'RecordId'     => '@{refOrder.id}'
        };
        listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refAppUsage', auaRecord));

        // ── One OrderItem per selected product schedule ───────────────────────────
        Map<Id, ProductSellingModel> models = periodModelsByEntry(schedules);
        Integer counter = 0;
        for (SalesAgreementProductSchedule schedule : schedules) {
            counter++;
            RevSalesTrxn.RecordResource oiRecord =
                new RevSalesTrxn.RecordResource(OrderItem.getSobjectType(), 'POST');
            Map<String, Object> oiFields = new Map<String, Object>();
            oiFields.put('OrderId',          '@{refOrder.id}');
            oiFields.put('Product2Id',       schedule.RLM_MFG_Product2Id__c);
            oiFields.put('PricebookEntryId', schedule.RLM_MFG_PricebookEntryId__c);
            oiFields.put('Quantity',         schedule.PlannedQuantity);
            oiFields.put('UnitPrice',        schedule.SalesPrice);
            if (schedule.RLM_MFG_PricebookEntryId__c != null) {
                oiFields.putAll(periodFields(
                    models.get(schedule.RLM_MFG_PricebookEntryId__c), orderDateStr, req.numberOfTerms));
            }
            oiRecord.fieldValues = oiFields;
            listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(
                'refOrderItem_' + counter, oiRecord));
        }

        return listOfRecords;
    }

    // The selling model of each entry that is sold for a term or billed until it is cancelled.
    private static Map<Id, ProductSellingModel> periodModelsByEntry(List<SalesAgreementProductSchedule> schedules) {
        Set<Id> entryIds = new Set<Id>();
        for (SalesAgreementProductSchedule schedule : schedules) {
            entryIds.add(schedule.RLM_MFG_PricebookEntryId__c);
        }
        Map<Id, ProductSellingModel> modelByEntry = new Map<Id, ProductSellingModel>();
        for (PricebookEntry entry : [
            SELECT ProductSellingModel.SellingModelType, ProductSellingModel.PricingTerm,
                   ProductSellingModel.PricingTermUnit
            FROM PricebookEntry
            WHERE Id IN :entryIds AND ProductSellingModel.SellingModelType IN ('TermDefined', 'Evergreen')
            WITH USER_MODE
        ]) {
            modelByEntry.put(entry.Id, entry.ProductSellingModel);
        }
        return modelByEntry;
    }

    // A term line starts on the order date and runs for the given number of pricing terms of its own
    // selling model: the agreed price is the price of one. An evergreen line starts on that date too, but
    // has no term. The platform refuses both without a start date and a billing frequency, and would cut a
    // fraction off a number of terms without an error. A one-time line has no period.
    @TestVisible
    private static Map<String, Object> periodFields(
            ProductSellingModel model, String orderDate, Decimal numberOfTerms) {
        Map<String, Object> fields = new Map<String, Object>();
        if (model == null) {
            return fields;
        }
        String unit = model.PricingTermUnit;
        fields.put('ServiceDate',       orderDate);
        fields.put('PeriodBoundary',    'Anniversary');
        fields.put('BillingFrequency2', unit == 'Months' ? 'Monthly' : unit);
        if (model.SellingModelType == 'TermDefined') {
            if (!RLM_MFG_QuoteLineGraph.isNumberOfTerms(numberOfTerms)) {
                throw new RLM_MFG_SalesAgreementOrderException(
                    'The number of terms must be a whole number from 1 to '
                    + RLM_MFG_QuoteLineGraph.MAX_NUMBER_OF_TERMS.format()
                    + ', because the order has a product that is sold for a term.');
            }
            Integer pricingTerm = model.PricingTerm == null ? 1 : Integer.valueOf(model.PricingTerm);
            fields.put('SubscriptionTerm', numberOfTerms.intValue() * pricingTerm);
        }
        return fields;
    }

    public class saProductListEntries {
        @InvocableVariable(required=true)
        public List<sObject> salesagreementProductSchedules;

        @InvocableVariable(required=true)
        public String priceBookId;

        @InvocableVariable(required=true)
        public String salesAgreementId;

        @InvocableVariable(required=true)
        public String customerAcctId;

        @InvocableVariable(required=true)
        public Date orderDate;

        @InvocableVariable(required=false)
        public String contractId;

        // The currency of the sales agreement. Leave it empty in an org with a single currency.
        @InvocableVariable(required=false)
        public String currencyIsoCode;

        // How many pricing terms of its own selling model each product that is sold for a term gets.
        // Required when there is one, and at most RLM_MFG_QuoteLineGraph.MAX_NUMBER_OF_TERMS.
        @InvocableVariable(required=false)
        public Decimal numberOfTerms;
    }

    // Validates a String invocable input as an Id, converting a malformed value into a
    // friendly, catchable error instead of a raw System.StringException on the cast.
    private static Id toId(String value, String label) {
        try {
            return Id.valueOf(value);
        } catch (Exception e) {
            throw new RLM_MFG_SalesAgreementOrderException('Invalid ' + label + ': ' + value);
        }
    }

    public class RLM_MFG_SalesAgreementOrderException extends Exception {}
}
