/**
 * Builds the Place Sales Transaction graph that adds products to a quote, one line for each product
 * id, on the product's default selling model and in the quote's own currency. It saves nothing: the
 * flow passes the graph to the standard Place Sales Transaction action. The number of queries does
 * not depend on the number of products, so a contract with many items can be quoted in one call.
 */
public with sharing class RLM_MFG_QuoteLineGraph {

    // The most pricing terms a line can get, here and in RLM_MFG_SalesAgreementRLMOrder. The two screens
    // that ask for the number refuse more too. 1,200 is 100 years of terms of one month, and
    // 1,200 terms of one year still end before the last date of the platform. A much larger number
    // times the pricing term would wrap round to a small one without an error.
    public static final Integer MAX_NUMBER_OF_TERMS = 1200;

    @InvocableMethod(label='Build Quote Line Graph' description='Builds the Place Sales Transaction graph that adds one line for each product to a quote, on its default selling model and in the currency of the quote. Saves nothing. Takes one request per call.' category='Quote')
    public static List<Result> build(List<Request> requests) {
        // One request per call, on purpose: the caller is a flow that adds all its products at once.
        if (requests != null && requests.size() > 1) {
            throw new RLM_MFG_QuoteLineGraphException(
                'Build Quote Line Graph: only one request at a time is supported, but ' + requests.size()
                + ' were received. Pass all the products of one quote in one request.');
        }
        if (requests == null || requests.isEmpty() || requests[0].quoteId == null) {
            throw new RLM_MFG_QuoteLineGraphException('No quote id was provided.');
        }
        Request req = requests[0];
        List<Id> productIds = requestedProducts(req);
        if (productIds.isEmpty()) {
            throw new RLM_MFG_QuoteLineGraphException('No product id was provided.');
        }
        Quote quote = loadQuote(toId(req.quoteId, 'quote id'));
        Id priceBookId = priceBookOf(quote);

        Map<Id, ProductSellingModelOption> defaultOptions = new Map<Id, ProductSellingModelOption>();
        for (ProductSellingModelOption option : [
            SELECT Product2Id, ProductSellingModelId, ProductSellingModel.SellingModelType,
                   ProductSellingModel.PricingTerm, ProductSellingModel.PricingTermUnit
            FROM ProductSellingModelOption
            WHERE Product2Id IN :productIds AND IsDefault = TRUE
            WITH USER_MODE
        ]) {
            defaultOptions.put(option.Product2Id, option);
        }
        Map<String, PricebookEntry> entries = loadEntries(productIds, priceBookId, quote);

        RevSalesTrxn.RecordReference quoteReference = reference(quote.Id, 'Quote', 'PATCH');
        quoteReference.record.id = quote.Id;
        quoteReference.record.fieldValues = new List<RevSalesTrxn.RecordMapWrapper>{
            field('Pricebook2Id', priceBookId)
        };
        List<RevSalesTrxn.RecordReference> records = new List<RevSalesTrxn.RecordReference>{ quoteReference };

        Set<Id> productsWithoutEntry = new Set<Id>();
        Set<String> productNames = new Set<String>();
        for (Id productId : productIds) {
            ProductSellingModelOption option = defaultOptions.get(productId);
            PricebookEntry entry = entries.get(entryKey(productId, option?.ProductSellingModelId));
            if (entry == null) {
                productsWithoutEntry.add(productId);
                continue;
            }
            productNames.add(entry.Product2.Name);
            RevSalesTrxn.RecordReference line = reference('line' + records.size(), 'QuoteLineItem', 'POST');
            line.record.fieldValues = new List<RevSalesTrxn.RecordMapWrapper>{
                field('QuoteId', quote.Id),
                field('PricebookEntryId', entry.Id),
                field('Product2Id', productId),
                field('Quantity', String.valueOf(req.quantity == null ? 1 : req.quantity))
            };
            line.record.fieldValues.addAll(periodFields(
                option?.ProductSellingModel, req.startDate, req.numberOfTerms));
            records.add(line);
        }
        if (!productsWithoutEntry.isEmpty()) {
            throw new RLM_MFG_QuoteLineGraphException(missingEntryMessage(productsWithoutEntry, quote));
        }

        Result result = new Result();
        result.graph = new RevSalesTrxn.Graph();
        result.graph.graphId = 'quoteLines';
        result.graph.records = records;
        result.lineCount = records.size() - 1;
        result.productNames = String.join(productNames, ', ');
        return new List<Result>{ result };
    }

    // A term line runs for the given number of pricing terms of its own selling model: the price book
    // price is the price of one. The platform works out the end date. It would cut a fraction off a
    // number of terms without an error, so that is refused here. An evergreen line has only a start
    // date. Both are billed once in each pricing term unit: the platform refuses them without a billing
    // frequency, and one that differs from the unit needs a billing treatment. A one-time line has none
    // of these, so the start date and the number of terms are read only when a line needs them.
    @TestVisible
    private static List<RevSalesTrxn.RecordMapWrapper> periodFields(
            ProductSellingModel model, String startDateText, Decimal numberOfTerms) {
        List<RevSalesTrxn.RecordMapWrapper> fields = new List<RevSalesTrxn.RecordMapWrapper>();
        if (model == null || model.SellingModelType == 'OneTime') {
            return fields;
        }
        Boolean isTerm = model.SellingModelType == 'TermDefined';
        if (isTerm && String.isBlank(startDateText)) {
            throw new RLM_MFG_QuoteLineGraphException(
                'A start date is needed, because the quote gets a product that is sold for a term.');
        }
        if (isTerm && !isNumberOfTerms(numberOfTerms)) {
            throw new RLM_MFG_QuoteLineGraphException(
                'The number of terms must be a whole number from 1 to ' + MAX_NUMBER_OF_TERMS.format()
                + ', because the quote gets a product that is sold for a term.');
        }
        Date startDate = toDate(startDateText);
        fields.add(field('StartDate', String.valueOf(startDate)));
        fields.add(field('PeriodBoundary', 'Anniversary'));
        String unit = model.PricingTermUnit;
        fields.add(field('BillingFrequency', unit == 'Months' ? 'Monthly' : unit));
        if (isTerm) {
            Integer pricingTerm = model.PricingTerm == null ? 1 : Integer.valueOf(model.PricingTerm);
            fields.add(field('SubscriptionTerm', String.valueOf(numberOfTerms.intValue() * pricingTerm)));
        }
        return fields;
    }

    public static Boolean isNumberOfTerms(Decimal value) {
        return value != null && value >= 1 && value <= MAX_NUMBER_OF_TERMS && value == value.intValue();
    }

    private static List<Id> requestedProducts(Request req) {
        List<Id> productIds = new List<Id>();
        if (String.isNotBlank(req.productId)) {
            productIds.add(toId(req.productId, 'product id'));
        }
        if (req.productIds != null) {
            for (String productId : req.productIds) {
                if (String.isNotBlank(productId)) {
                    productIds.add(toId(productId, 'product id'));
                }
            }
        }
        return productIds;
    }

    // CurrencyIsoCode exists only in an org with multiple currencies, so it is named only there.
    private static Quote loadQuote(Id quoteId) {
        List<Quote> quotes = Database.queryWithBinds(
            'SELECT Id, Pricebook2Id, Opportunity.Pricebook2Id' + (UserInfo.isMultiCurrencyOrganization() ? ', CurrencyIsoCode' : '')
                + ' FROM Quote WHERE Id = :quoteId',
            new Map<String, Object>{ 'quoteId' => quoteId }, AccessLevel.USER_MODE);
        if (quotes.isEmpty()) {
            throw new RLM_MFG_QuoteLineGraphException('Quote not found: ' + quoteId);
        }
        return quotes[0];
    }

    // The price book of the quote, else of its opportunity, else the standard one.
    private static Id priceBookOf(Quote quote) {
        if (quote.Pricebook2Id != null) {
            return quote.Pricebook2Id;
        }
        if (quote.Opportunity?.Pricebook2Id != null) {
            return quote.Opportunity.Pricebook2Id;
        }
        return [SELECT Id FROM Pricebook2 WHERE IsStandard = TRUE WITH USER_MODE LIMIT 1].Id;
    }

    // A price book can hold one entry for each product, selling model and currency.
    private static Map<String, PricebookEntry> loadEntries(List<Id> productIds, Id priceBookId, Quote quote) {
        String soql = 'SELECT Id, Product2Id, Product2.Name, ProductSellingModelId FROM PricebookEntry'
            + ' WHERE Pricebook2Id = :priceBookId AND Product2Id IN :productIds AND IsActive = TRUE';
        Map<String, Object> binds = new Map<String, Object>{
            'priceBookId' => priceBookId, 'productIds' => productIds
        };
        if (UserInfo.isMultiCurrencyOrganization()) {
            soql += ' AND CurrencyIsoCode = :currencyCode';
            binds.put('currencyCode', quote.get('CurrencyIsoCode'));
        }
        Map<String, PricebookEntry> entries = new Map<String, PricebookEntry>();
        List<PricebookEntry> rows = Database.queryWithBinds(soql, binds, AccessLevel.USER_MODE);
        for (PricebookEntry entry : rows) {
            entries.put(entryKey(entry.Product2Id, entry.ProductSellingModelId), entry);
        }
        return entries;
    }

    private static String missingEntryMessage(Set<Id> productIds, Quote quote) {
        List<String> names = new List<String>();
        Set<Id> unknownIds = productIds.clone();
        for (Product2 product : [SELECT Name FROM Product2 WHERE Id IN :productIds WITH USER_MODE ORDER BY Name]) {
            names.add(product.Name);
            unknownIds.remove(product.Id);
        }
        if (!unknownIds.isEmpty()) {
            return 'These products do not exist, or you do not have access to them: '
                + String.join(unknownIds, ', ') + '.';
        }
        return 'No active price was found for: ' + String.join(names, ', ') + '. The price book of the quote needs an'
            + ' active entry' + (UserInfo.isMultiCurrencyOrganization() ? ' in ' + quote.get('CurrencyIsoCode') : '')
            + ' for the default selling model of each product, and a product with selling models needs a default one.';
    }

    private static String entryKey(Id productId, Id sellingModelId) {
        return String.valueOf(productId) + ';' + String.valueOf(sellingModelId);
    }

    private static RevSalesTrxn.RecordReference reference(String referenceId, String type, String method) {
        RevSalesTrxn.RecordReference recordReference = new RevSalesTrxn.RecordReference();
        recordReference.referenceId = referenceId;
        recordReference.record = new RevSalesTrxn.Record();
        recordReference.record.type = type;
        recordReference.record.method = method;
        return recordReference;
    }

    private static RevSalesTrxn.RecordMapWrapper field(String name, String value) {
        RevSalesTrxn.RecordMapWrapper wrapper = new RevSalesTrxn.RecordMapWrapper();
        wrapper.key = name;
        wrapper.obj = value;
        return wrapper;
    }

    private static Id toId(String value, String label) {
        try {
            return Id.valueOf(value);
        } catch (Exception e) {
            throw new RLM_MFG_QuoteLineGraphException('Invalid ' + label + ': ' + value);
        }
    }

    private static Date toDate(String value) {
        if (String.isBlank(value)) {
            return Date.today();
        }
        try {
            return Date.valueOf(value);
        } catch (Exception e) {
            throw new RLM_MFG_QuoteLineGraphException('Invalid start date: ' + value);
        }
    }

    public class Request {
        @InvocableVariable(required=true label='Quote Id')
        public String quoteId;

        @InvocableVariable(label='Product Ids' description='One line is added for each id. An id that is given twice gets two lines.')
        public List<String> productIds;

        @InvocableVariable(label='Product Id' description='A single product, instead of or before Product Ids.')
        public String productId;

        @InvocableVariable(label='Quantity' description='The quantity of every line. 1 when empty.')
        public Decimal quantity;

        @InvocableVariable(label='Start Date' description='Start of the evergreen and term lines, as yyyy-mm-dd. Required for a product that is sold for a term. For an evergreen one, today when empty.')
        public String startDate;

        @InvocableVariable(label='Number of Terms' description='How many pricing terms of its own selling model each term line gets: 1 is one year for a yearly product and one month for a monthly one. At most 1,200. Required for a product that is sold for a term, not used for the others.')
        public Decimal numberOfTerms;
    }

    public class Result {
        @InvocableVariable(label='Graph')
        public RevSalesTrxn.Graph graph;

        @InvocableVariable(label='Line Count' description='The number of lines in the graph.')
        public Integer lineCount;

        @InvocableVariable(label='Product Names' description='The names of the products in the graph, for a message.')
        public String productNames;
    }

    public class RLM_MFG_QuoteLineGraphException extends Exception {}
}
