public with sharing class RLM_MFG_OrderToServiceContract {

    private static final String SERVICE_CONTRACT_TOKEN = 'Service Contract';
    private static final String MAINTENANCE_VISIT_TOKEN = 'Maintenance Visit';
    private static final Integer ENTITLEMENT_NAME_MAX = 80;

    @InvocableMethod(label='Create Service Contracts from Order' description='Creates one service contract with entitlements and a contract line item per covered-asset parent quote line on the related quote. Takes one order per call. Every service contract quote line needs a net unit price.' category='Service Contract')
    public static List<Result> createServiceContracts(List<Request> requests) {
        // One request per call, on purpose: the callers are screen flows, which send one.
        // A flow that runs for many records sends one request per record in a single call,
        // so refuse those instead of reading only the first request.
        if (requests != null && requests.size() > 1) {
            throw new RLM_MFG_OrderToServiceContractException(
                'Create Service Contracts from Order: only one request at a time is supported, but ' + requests.size()
                + ' were received. Nothing was created. Call this action from a screen flow, not from a'
                + ' flow that runs for many records at once.');
        }
        if (requests == null || requests.isEmpty() || requests[0].orderId == null) {
            throw new RLM_MFG_OrderToServiceContractException('No order id was provided.');
        }

        Request req = requests[0];
        Id orderId = toId(req.orderId, 'order id');

        Order ord = loadOrder(orderId);
        if (ord.QuoteId == null) {
            throw new RLM_MFG_OrderToServiceContractException('Order ' + orderId + ' has no related quote.');
        }

        List<QuoteLineItem> parentQLs = loadParentLines(ord.QuoteId);
        if (parentQLs.isEmpty()) {
            throw new RLM_MFG_OrderToServiceContractException(
                'No service contract quote lines found on quote ' + ord.QuoteId + '.');
        }
        return createFromLines(req, ord, parentQLs, childLinesByParent(ord.QuoteId, parentQLs));
    }

    // The order with its account address and its quote's contact. CurrencyIsoCode exists only in an
    // org with multiple currencies, so it is named only there.
    @TestVisible
    private static Order loadOrder(Id orderId) {
        List<Order> orders = Database.queryWithBinds(
            'SELECT Id, AccountId, QuoteId, Pricebook2Id, Quote.ContactId,'
                + ' Account.BillingStreet, Account.BillingCity, Account.BillingState,'
                + ' Account.BillingPostalCode, Account.BillingCountry,'
                + ' Account.ShippingStreet, Account.ShippingCity, Account.ShippingState,'
                + ' Account.ShippingPostalCode, Account.ShippingCountry'
                + (UserInfo.isMultiCurrencyOrganization() ? ', CurrencyIsoCode' : '')
                + ' FROM Order WHERE Id = :orderId LIMIT 1',
            new Map<String, Object>{ 'orderId' => orderId }, AccessLevel.USER_MODE);
        if (orders.isEmpty()) {
            throw new RLM_MFG_OrderToServiceContractException('Order not found: ' + orderId);
        }
        return orders[0];
    }

    // All covered-asset service contract parent lines of the quote.
    @TestVisible
    private static List<QuoteLineItem> loadParentLines(Id quoteId) {
        return [
            SELECT Id, QuoteId, Product2Id, ProductSellingModelId, StartDate, EndDate,
                   Quantity, ListPrice, NetUnitPrice,
                   RLM_MFG_Covered_Asset__c, RLM_MFG_Covered_Asset__r.Name,
                   RLM_MFG_Covered_Asset__r.Product2Id, RLM_MFG_Product_Name_formula__c
            FROM QuoteLineItem
            WHERE QuoteId = :quoteId
              AND RLM_MFG_Product_Name_formula__c LIKE :('%' + SERVICE_CONTRACT_TOKEN + '%')
            WITH USER_MODE
        ];
    }

    // Child entitlement quote lines, grouped by parent line.
    private static Map<Id, List<QuoteLineItem>> childLinesByParent(Id quoteId, List<QuoteLineItem> parentQLs) {
        Set<Id> parentIds = new Map<Id, QuoteLineItem>(parentQLs).keySet();
        Map<Id, List<QuoteLineItem>> childrenByParent = new Map<Id, List<QuoteLineItem>>();
        for (QuoteLineItem child : [
            SELECT Id, ParentQuoteLineItemId, Quantity, StartDate, EndDate,
                   RLM_MFG_Product_Name_formula__c
            FROM QuoteLineItem
            WHERE QuoteId = :quoteId AND ParentQuoteLineItemId IN :parentIds
            WITH USER_MODE
        ]) {
            if (!childrenByParent.containsKey(child.ParentQuoteLineItemId)) {
                childrenByParent.put(child.ParentQuoteLineItemId, new List<QuoteLineItem>());
            }
            childrenByParent.get(child.ParentQuoteLineItemId).add(child);
        }
        return childrenByParent;
    }

    // Checks the lines, then creates the records. Separate from the queries because Apex cannot
    // write NetUnitPrice or ParentQuoteLineItemId: a test passes lines that carry them in memory.
    @TestVisible
    private static List<Result> createFromLines(Request req, Order ord, List<QuoteLineItem> parentQLs,
            Map<Id, List<QuoteLineItem>> childrenByParent) {
        // The contract line item takes its required UnitPrice from NetUnitPrice. That is empty on
        // a line that has not been priced, and can be empty on a line that changes an existing
        // asset (a renewal, for example), where the platform can keep the price on
        // QuoteLineDetail instead. Check every line before anything is inserted, and do not fall
        // back to UnitPrice: that would put a price on the contract that pricing never confirmed.
        // Zero is a valid net price; only a missing one is refused.
        List<String> linesWithoutPrice = new List<String>();
        for (QuoteLineItem p : parentQLs) {
            if (p.NetUnitPrice == null) {
                linesWithoutPrice.add(p.RLM_MFG_Product_Name_formula__c + ' (' + p.Id + ')');
            }
        }
        if (!linesWithoutPrice.isEmpty()) {
            throw new RLM_MFG_OrderToServiceContractException(
                'Service contract quote lines without a net unit price: ' + String.join(linesWithoutPrice, ', ')
                + '. Nothing was created. If this is a new sale, price the quote and try again. If a line renews'
                + ' or changes an existing asset, its price may be on the quote line details, which this action'
                + ' does not read; do not reprice that quote after its order is activated.');
        }

        Set<Id> parentProductIds = new Set<Id>();
        for (QuoteLineItem p : parentQLs) {
            if (p.Product2Id != null) parentProductIds.add(p.Product2Id);
        }

        // ── Pricebook entries for the parent products (for the contract line item) ─
        // A product can have multiple PricebookEntries in one pricebook, one per selling
        // model and currency, so read only the currency of the order and key by Product2Id +
        // ProductSellingModelId to select the entry that matches the quote line's selling model
        // rather than letting an arbitrary row win.
        Map<String, Id> pbeByProductAndModel = new Map<String, Id>();
        if (ord.Pricebook2Id != null && !parentProductIds.isEmpty()) {
            String entrySoql = 'SELECT Id, Product2Id, ProductSellingModelId FROM PricebookEntry'
                + ' WHERE Pricebook2Id = :priceBookId AND Product2Id IN :productIds AND IsActive = TRUE';
            Map<String, Object> entryBinds = new Map<String, Object>{
                'priceBookId' => ord.Pricebook2Id, 'productIds' => parentProductIds
            };
            if (UserInfo.isMultiCurrencyOrganization()) {
                entrySoql += ' AND CurrencyIsoCode = :currencyCode';
                entryBinds.put('currencyCode', ord.get('CurrencyIsoCode'));
            }
            List<PricebookEntry> entries = Database.queryWithBinds(entrySoql, entryBinds, AccessLevel.USER_MODE);
            for (PricebookEntry pbe : entries) {
                pbeByProductAndModel.put(pbeKey(pbe.Product2Id, pbe.ProductSellingModelId), pbe.Id);
            }
        }

        // PricebookEntryId is required on ContractLineItem; Product2Id and ListPrice are then derived
        // from it by the platform. Check every line before anything is inserted, so a missing or inactive
        // entry gives a friendly error rather than a raw REQUIRED_FIELD_MISSING after the contracts exist.
        List<String> linesWithoutEntry = new List<String>();
        for (QuoteLineItem p : parentQLs) {
            if (!pbeByProductAndModel.containsKey(pbeKey(p.Product2Id, p.ProductSellingModelId))) {
                linesWithoutEntry.add(p.RLM_MFG_Product_Name_formula__c + ' (' + p.Id + ')');
            }
        }
        if (!linesWithoutEntry.isEmpty()) {
            throw new RLM_MFG_OrderToServiceContractException(
                'Service contract quote lines without an active price book entry in the order\'s price book: '
                + String.join(linesWithoutEntry, ', ') + '. Nothing was created. The order needs a price book'
                + ' that has an active entry for each of these products, with the selling model on the quote line and'
                + ' in the currency of the order.');
        }

        Boolean single = parentQLs.size() == 1;
        Id effAccountId = req.accountId != null ? toId(req.accountId, 'account id') : ord.AccountId;
        Id effContactId = req.contactId != null ? toId(req.contactId, 'contact id') : ord.Quote.ContactId;

        // ── Build service contracts (one per parent line) ─────────────────────────
        List<ServiceContract> contracts = new List<ServiceContract>();
        for (QuoteLineItem p : parentQLs) {
            String assetName = (p.RLM_MFG_Covered_Asset__r != null && p.RLM_MFG_Covered_Asset__r.Name != null)
                ? p.RLM_MFG_Covered_Asset__r.Name : '';
            String autoName = (assetName + ' Service Contract').trim();

            ServiceContract sc = new ServiceContract();
            sc.Name = (single && String.isNotBlank(req.serviceContractName)) ? req.serviceContractName : autoName;
            sc.AccountId = effAccountId;
            sc.ContactId = effContactId;
            sc.Pricebook2Id = ord.Pricebook2Id;
            sc.RLM_MFG_Quote__c = ord.QuoteId;
            sc.Description = req.description;
            // Use today as the start date so Status auto-calculates to Active immediately.
            // The screen override is still honoured for single-asset cases.
            Date effStart = (single && req.startDateOverride != null) ? req.startDateOverride : Date.today();
            Date effEnd   = (single && req.endDateOverride != null)   ? req.endDateOverride
                          : (p.EndDate != null ? p.EndDate : Date.today().addYears(1));
            sc.StartDate = effStart;
            sc.EndDate   = effEnd;

            if (ord.Account != null) {
                sc.BillingStreet     = ord.Account.BillingStreet;
                sc.BillingCity       = ord.Account.BillingCity;
                sc.BillingState      = ord.Account.BillingState;
                sc.BillingPostalCode = ord.Account.BillingPostalCode;
                sc.BillingCountry    = ord.Account.BillingCountry;
                sc.ShippingStreet     = ord.Account.ShippingStreet;
                sc.ShippingCity       = ord.Account.ShippingCity;
                sc.ShippingState      = ord.Account.ShippingState;
                sc.ShippingPostalCode = ord.Account.ShippingPostalCode;
                sc.ShippingCountry    = ord.Account.ShippingCountry;
            }
            // Without it the contract takes the default currency of the user, and the platform
            // refuses a contract line whose price book entry is in another one.
            if (UserInfo.isMultiCurrencyOrganization()) {
                sc.put('CurrencyIsoCode', ord.get('CurrencyIsoCode'));
            }
            contracts.add(sc);
        }

        // All or nothing: an Apex caller that catches the error must not keep a contract without its
        // entitlements or its line.
        Savepoint beforeInserts = Database.setSavepoint();
        try {
            insertContracts(contracts, parentQLs, childrenByParent, pbeByProductAndModel);
        } catch (Exception e) {
            Database.rollback(beforeInserts);
            throw e;
        }

        List<Result> results = new List<Result>();
        Result r = new Result();
        r.serviceContractIds = new List<String>();
        for (ServiceContract sc : contracts) {
            r.serviceContractIds.add(sc.Id);
        }
        r.primaryServiceContractId = contracts[0].Id;
        results.add(r);
        return results;
    }

    // Inserts the contracts, the entitlements of their child lines and one contract line item each.
    // `contracts` has one contract for each parent line, in the same order.
    private static void insertContracts(List<ServiceContract> contracts, List<QuoteLineItem> parentQLs,
            Map<Id, List<QuoteLineItem>> childrenByParent, Map<String, Id> pbeByProductAndModel) {
        insert as user contracts;

        // ── Build entitlements (per child line; maintenance lines expand by qty) ──
        List<Entitlement> entitlements = new List<Entitlement>();
        for (Integer i = 0; i < parentQLs.size(); i++) {
            List<QuoteLineItem> kids = childrenByParent.get(parentQLs[i].Id);
            if (kids == null) continue;

            for (QuoteLineItem child : kids) {
                // Counter starts fresh for every child line (fixes never-reset bug)
                Integer copies = copiesForChild(child);
                for (Integer c = 0; c < copies; c++) {
                    entitlements.add(buildEntitlement(child, contracts[i].Id, contracts[i].AccountId));
                }
            }
        }
        if (!entitlements.isEmpty()) {
            insert as user entitlements;
        }

        // ── Build one contract line item per parent line ──────────────────────────
        List<ContractLineItem> contractLines = new List<ContractLineItem>();
        for (Integer i = 0; i < parentQLs.size(); i++) {
            QuoteLineItem p = parentQLs[i];
            ContractLineItem cli = new ContractLineItem();
            cli.ServiceContractId = contracts[i].Id;
            // Inherit the parent service contract's effective dates so the line item
            // cannot diverge from its contract (e.g. an overridden/future contract).
            cli.StartDate = contracts[i].StartDate;
            cli.EndDate   = contracts[i].EndDate;
            cli.AssetId = p.RLM_MFG_Covered_Asset__c;
            cli.Quantity = p.Quantity;
            cli.UnitPrice = p.NetUnitPrice;
            cli.PricebookEntryId = pbeByProductAndModel.get(pbeKey(p.Product2Id, p.ProductSellingModelId));
            contractLines.add(cli);
        }
        if (!contractLines.isEmpty()) {
            insert as user contractLines;
        }
    }

    // Composite key for the PricebookEntry lookup: a product may have one entry per
    // selling model in the same pricebook, so both parts identify the correct entry.
    private static String pbeKey(Id productId, Id sellingModelId) {
        return String.valueOf(productId) + ';' + String.valueOf(sellingModelId);
    }

    // Validates a String invocable input as an Id, converting a malformed value into a
    // friendly, catchable error instead of a raw System.StringException on the cast.
    private static Id toId(String value, String label) {
        try {
            return Id.valueOf(value);
        } catch (Exception e) {
            throw new RLM_MFG_OrderToServiceContractException('Invalid ' + label + ': ' + value);
        }
    }

    // Maintenance-visit lines expand into one entitlement per unit of quantity;
    // every other line yields exactly one. Counter is implicit (per call), so it
    // can never leak across child lines.
    @TestVisible
    private static Integer copiesForChild(QuoteLineItem child) {
        String name = child.RLM_MFG_Product_Name_formula__c;
        Boolean isMaintenance = name != null && name.contains(MAINTENANCE_VISIT_TOKEN);
        if (!isMaintenance) {
            return 1;
        }
        Integer qty = (child.Quantity != null) ? child.Quantity.intValue() : 1;
        return Math.max(qty, 1);
    }

    private static Entitlement buildEntitlement(QuoteLineItem child, Id contractId, Id accountId) {
        // Entitlement.Status is a platform-calculated field (derived from Start/End dates)
        Entitlement e = new Entitlement();
        e.AccountId = accountId;
        e.ServiceContractId = contractId;
        // Honour the quoted entitlement dates; fall back to today / +1yr only when null.
        e.StartDate = (child.StartDate != null ? child.StartDate : Date.today());
        e.EndDate   = (child.EndDate != null ? child.EndDate : Date.today().addYears(1));
        String name = child.RLM_MFG_Product_Name_formula__c;
        if (name != null && name.length() > ENTITLEMENT_NAME_MAX) {
            name = name.substring(0, ENTITLEMENT_NAME_MAX);
        }
        e.Name = name;
        return e;
    }

    public class Request {
        @InvocableVariable(required=true label='Order Id')
        public String orderId;

        @InvocableVariable(label='Service Contract Name (single-asset override)')
        public String serviceContractName;

        @InvocableVariable(label='Description')
        public String description;

        @InvocableVariable(label='Start Date (single-asset override)')
        public Date startDateOverride;

        @InvocableVariable(label='End Date (single-asset override)')
        public Date endDateOverride;

        @InvocableVariable(label='Account Id')
        public String accountId;

        @InvocableVariable(label='Contact Id')
        public String contactId;
    }

    public class Result {
        @InvocableVariable(label='Created Service Contract Ids')
        public List<String> serviceContractIds;

        @InvocableVariable(label='Primary Service Contract Id')
        public String primaryServiceContractId;
    }

    public class RLM_MFG_OrderToServiceContractException extends Exception {}
}
