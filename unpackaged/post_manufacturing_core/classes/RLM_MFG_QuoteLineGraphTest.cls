@isTest
private class RLM_MFG_QuoteLineGraphTest {

    private static final String START = '2027-01-31';

    private static ProductSellingModel sellingModel(String name, String type, Integer term, String unit) {
        ProductSellingModel model = new ProductSellingModel(
            Name = name, SellingModelType = type, PricingTerm = term, PricingTermUnit = unit, Status = 'Active');
        insert model;
        return model;
    }

    // Products whose default selling model is `model`. With an entry, in the standard price book.
    private static List<Product2> productsOn(ProductSellingModel model, Integer count, Boolean withEntry) {
        List<Product2> products = new List<Product2>();
        for (Integer i = 0; i < count; i++) {
            products.add(new Product2(Name = model.Name + ' ' + i, IsActive = true));
        }
        insert products;
        List<ProductSellingModelOption> options = new List<ProductSellingModelOption>();
        List<PricebookEntry> entries = new List<PricebookEntry>();
        for (Product2 product : products) {
            options.add(new ProductSellingModelOption(
                Product2Id = product.Id, ProductSellingModelId = model.Id, IsDefault = true));
            entries.add(new PricebookEntry(
                Pricebook2Id = Test.getStandardPricebookId(), Product2Id = product.Id,
                ProductSellingModelId = model.Id, UnitPrice = 100, IsActive = true));
        }
        insert options;
        if (withEntry) {
            insert entries;
        }
        return products;
    }

    private static Quote newQuote(Id priceBookId) {
        return newQuote(priceBookId, null);
    }

    // A quote must have the currency of its opportunity, and an automation of this repository sets that
    // one from the account. So all three get `currencyCode` when it is given.
    private static Quote newQuote(Id priceBookId, String currencyCode) {
        Account account = new Account(Name = 'Graph Test Account');
        if (currencyCode != null) {
            account.put('CurrencyIsoCode', currencyCode);
        }
        insert account;
        Opportunity opportunity = new Opportunity(
            Name = 'Graph Test Opportunity', StageName = 'Prospecting', AccountId = account.Id,
            CloseDate = Date.today().addDays(30), Pricebook2Id = Test.getStandardPricebookId());
        if (currencyCode != null) {
            opportunity.put('CurrencyIsoCode', currencyCode);
        }
        insert opportunity;
        Quote quote = new Quote(
            Name = 'Graph Test Quote', OpportunityId = opportunity.Id, Pricebook2Id = priceBookId);
        if (currencyCode != null) {
            quote.put('CurrencyIsoCode', currencyCode);
        }
        insert quote;
        return quote;
    }

    private static RLM_MFG_QuoteLineGraph.Request request(Id quoteId, List<Product2> products) {
        RLM_MFG_QuoteLineGraph.Request req = new RLM_MFG_QuoteLineGraph.Request();
        req.quoteId = quoteId;
        req.startDate = START;
        req.productIds = new List<String>();
        for (Product2 product : products) {
            req.productIds.add(product.Id);
        }
        return req;
    }

    private static RLM_MFG_QuoteLineGraph.Result build(RLM_MFG_QuoteLineGraph.Request req) {
        return RLM_MFG_QuoteLineGraph.build(new List<RLM_MFG_QuoteLineGraph.Request>{ req })[0];
    }

    private static String buildError(List<RLM_MFG_QuoteLineGraph.Request> requests) {
        try {
            RLM_MFG_QuoteLineGraph.build(requests);
        } catch (RLM_MFG_QuoteLineGraph.RLM_MFG_QuoteLineGraphException e) {
            return e.getMessage();
        }
        return null;
    }

    private static Map<String, String> fieldsOf(RevSalesTrxn.RecordReference reference) {
        return toMap(reference.record.fieldValues);
    }

    private static Map<String, String> toMap(List<RevSalesTrxn.RecordMapWrapper> wrappers) {
        Map<String, String> fields = new Map<String, String>();
        for (RevSalesTrxn.RecordMapWrapper wrapper : wrappers) {
            fields.put(wrapper.key, wrapper.obj);
        }
        return fields;
    }

    @isTest
    static void oneLineForEachProduct_withTheFieldsOfItsSellingModel() {
        Product2 oneTime = productsOn(sellingModel('Graph One Time', 'OneTime', null, null), 1, true)[0];
        Product2 evergreen = productsOn(sellingModel('Graph Evergreen', 'Evergreen', 1, 'Months'), 1, true)[0];
        Product2 term = productsOn(sellingModel('Graph Term', 'TermDefined', 1, 'Annual'), 1, true)[0];
        Quote quote = newQuote(Test.getStandardPricebookId());

        RLM_MFG_QuoteLineGraph.Request req =
            request(quote.Id, new List<Product2>{ oneTime, evergreen, term });
        req.quantity = 3;
        RLM_MFG_QuoteLineGraph.Result result = build(req);

        Assert.areEqual(3, result.lineCount, 'One line for each product.');
        Assert.areEqual(4, result.graph.records.size(), 'The quote and its three lines.');
        RevSalesTrxn.RecordReference quoteReference = result.graph.records[0];
        Assert.areEqual('Quote', quoteReference.record.type);
        Assert.areEqual('PATCH', quoteReference.record.method);
        Assert.areEqual(String.valueOf(Test.getStandardPricebookId()), fieldsOf(quoteReference).get('Pricebook2Id'));

        Map<Id, Id> entryByProduct = new Map<Id, Id>();
        for (PricebookEntry entry : [SELECT Id, Product2Id FROM PricebookEntry
                                     WHERE Product2Id IN :new List<Id>{ oneTime.Id, evergreen.Id, term.Id }]) {
            entryByProduct.put(entry.Product2Id, entry.Id);
        }
        Set<String> referenceIds = new Set<String>();
        List<Map<String, String>> lines = new List<Map<String, String>>();
        for (Integer i = 1; i < 4; i++) {
            RevSalesTrxn.RecordReference line = result.graph.records[i];
            Assert.areEqual('QuoteLineItem', line.record.type);
            Assert.areEqual('POST', line.record.method);
            referenceIds.add(line.referenceId);
            Map<String, String> fields = fieldsOf(line);
            Assert.areEqual(String.valueOf(quote.Id), fields.get('QuoteId'));
            Assert.areEqual(3, Decimal.valueOf(fields.get('Quantity')));
            Assert.areEqual(String.valueOf(entryByProduct.get(Id.valueOf(fields.get('Product2Id')))),
                fields.get('PricebookEntryId'));
            lines.add(fields);
        }
        Assert.areEqual(3, referenceIds.size(), 'Each line has its own reference id.');

        Assert.areEqual(String.valueOf(oneTime.Id), lines[0].get('Product2Id'), 'The order of the products is kept.');
        Assert.isFalse(lines[0].containsKey('StartDate'), 'A one-time line has no dates.');
        Assert.isFalse(lines[0].containsKey('PeriodBoundary'));
        Assert.isFalse(lines[0].containsKey('BillingFrequency'));
        Assert.areEqual(START, lines[1].get('StartDate'));
        Assert.areEqual('Anniversary', lines[1].get('PeriodBoundary'));
        Assert.isFalse(lines[1].containsKey('EndDate'), 'An evergreen line has no end date.');
        Assert.areEqual(START, lines[2].get('StartDate'));
        Assert.areEqual('Anniversary', lines[2].get('PeriodBoundary'));
        Assert.areEqual('2028-01-30', lines[2].get('EndDate'), 'One pricing term, the last day included.');
    }

    @isTest
    static void termEndDate_isOnePricingTermForEveryUnit() {
        Map<String, String> endDateByTerm = new Map<String, String>{
            '1;Months' => '2027-02-14', '12;Months' => '2028-01-14', '1;Quarterly' => '2027-04-14',
            '1;Semi-Annual' => '2027-07-14', '1;Annual' => '2028-01-14', '2;Annual' => '2029-01-14',
            '2;Weekly' => '2027-01-28'
        };
        for (String term : endDateByTerm.keySet()) {
            List<String> parts = term.split(';');
            Map<String, String> fields = toMap(RLM_MFG_QuoteLineGraph.periodFields(
                new ProductSellingModel(SellingModelType = 'TermDefined',
                    PricingTerm = Integer.valueOf(parts[0]), PricingTermUnit = parts[1]),
                '2027-01-15'));
            Assert.areEqual(endDateByTerm.get(term), fields.get('EndDate'), 'End date for a term of ' + term);
            Assert.areEqual(parts[1] == 'Months' ? 'Monthly' : parts[1], fields.get('BillingFrequency'),
                'Billed once in each pricing term unit.');
        }
    }

    // A flow turns a Date into display text when it passes it to a Text variable.
    @isTest
    static void startDate_isReadOnlyForALineThatNeedsOne() {
        ProductSellingModel oneTime = new ProductSellingModel(SellingModelType = 'OneTime');
        ProductSellingModel evergreen = new ProductSellingModel(
            SellingModelType = 'Evergreen', PricingTerm = 1, PricingTermUnit = 'Months');
        Assert.areEqual(0, RLM_MFG_QuoteLineGraph.periodFields(oneTime, 'January 5, 2027').size());
        Assert.areEqual('2027-01-05',
            toMap(RLM_MFG_QuoteLineGraph.periodFields(evergreen, '2027-1-5')).get('StartDate'),
            'The start date that the flow fills by default has no leading zeros.');
        Assert.areEqual(String.valueOf(Date.today()),
            toMap(RLM_MFG_QuoteLineGraph.periodFields(evergreen, null)).get('StartDate'));
    }

    // A query for each product fails near twenty items: 100 queries for one transaction.
    @isTest
    static void queriesDoNotGrowWithTheNumberOfProducts() {
        List<Product2> products = productsOn(sellingModel('Graph Bulk', 'OneTime', null, null), 60, true);
        Quote quote = newQuote(Test.getStandardPricebookId());
        RLM_MFG_QuoteLineGraph.Request one = request(quote.Id, new List<Product2>{ products[0] });
        RLM_MFG_QuoteLineGraph.Request many = request(quote.Id, products);

        Test.startTest();
        Integer before = Limits.getQueries();
        build(one);
        Integer queriesForOne = Limits.getQueries() - before;
        before = Limits.getQueries();
        RLM_MFG_QuoteLineGraph.Result result = build(many);
        Integer queriesForMany = Limits.getQueries() - before;
        Test.stopTest();

        Assert.areEqual(60, result.lineCount);
        Assert.areEqual(queriesForOne, queriesForMany, 'Sixty products take as many queries as one.');
    }

    @isTest
    static void sameProductTwice_getsTwoLines_andProductIdWorksAlone() {
        Product2 product = productsOn(sellingModel('Graph Twice', 'OneTime', null, null), 1, true)[0];
        Quote quote = newQuote(Test.getStandardPricebookId());
        Assert.areEqual(2, build(request(quote.Id, new List<Product2>{ product, product })).lineCount);

        RLM_MFG_QuoteLineGraph.Request single = new RLM_MFG_QuoteLineGraph.Request();
        single.quoteId = quote.Id;
        single.productId = product.Id;
        RLM_MFG_QuoteLineGraph.Result result = build(single);
        Assert.areEqual(1, result.lineCount);
        Assert.areEqual(1, Decimal.valueOf(fieldsOf(result.graph.records[1]).get('Quantity')), 'The default quantity is 1.');
    }

    @isTest
    static void quoteWithoutPriceBook_takesTheOneOfItsOpportunity() {
        Product2 product = productsOn(sellingModel('Graph Opportunity', 'OneTime', null, null), 1, true)[0];
        Pricebook2 custom = new Pricebook2(Name = 'Graph Test Price Book', IsActive = true);
        insert custom;
        insert new PricebookEntry(Pricebook2Id = custom.Id, Product2Id = product.Id, UnitPrice = 90, IsActive = true,
            ProductSellingModelId = [SELECT ProductSellingModelId FROM ProductSellingModelOption WHERE Product2Id = :product.Id].ProductSellingModelId);
        Quote quote = newQuote(null);
        update new Quote(Id = quote.Id, Pricebook2Id = null);
        update new Opportunity(Id = quote.OpportunityId, Pricebook2Id = custom.Id);
        RLM_MFG_QuoteLineGraph.Result result = build(request(quote.Id, new List<Product2>{ product }));
        Assert.areEqual(String.valueOf(custom.Id),
            fieldsOf(result.graph.records[0]).get('Pricebook2Id'));
    }

    @isTest
    static void productsWithoutAPrice_areAllNamed() {
        Product2 priced = productsOn(sellingModel('Graph Priced', 'OneTime', null, null), 1, true)[0];
        List<Product2> unpriced = productsOn(sellingModel('Graph Unpriced', 'Evergreen', 1, 'Months'), 2, false);
        Quote quote = newQuote(Test.getStandardPricebookId());
        String message = buildError(new List<RLM_MFG_QuoteLineGraph.Request>{
            request(quote.Id, new List<Product2>{ unpriced[0], priced, unpriced[1] }) });
        Assert.isNotNull(message, 'A product without a price is refused.');
        Assert.isTrue(message.contains('Graph Unpriced 0, Graph Unpriced 1.'), message);
        Assert.isFalse(message.contains('Graph Priced'), message);
    }

    @isTest
    static void inactiveEntry_isNotAPrice() {
        Product2 product = productsOn(sellingModel('Graph Inactive', 'OneTime', null, null), 1, true)[0];
        update new PricebookEntry(
            Id = [SELECT Id FROM PricebookEntry WHERE Product2Id = :product.Id].Id, IsActive = false);
        Quote quote = newQuote(Test.getStandardPricebookId());
        String message = buildError(new List<RLM_MFG_QuoteLineGraph.Request>{
            request(quote.Id, new List<Product2>{ product }) });
        Assert.isTrue(message != null && message.contains('Graph Inactive 0'), message);
    }

    // A quote in another currency must take the entry in that currency, never the corporate one.
    @isTest
    static void entryIsTakenInTheCurrencyOfTheQuote() {
        if (!UserInfo.isMultiCurrencyOrganization()) {
            return;
        }
        String other;
        for (SObject row : Database.query(
                'SELECT IsoCode FROM CurrencyType WHERE IsActive = TRUE AND IsCorporate = FALSE LIMIT 1')) {
            other = (String) row.get('IsoCode');
        }
        if (other == null) {
            return;
        }
        ProductSellingModel model = sellingModel('Graph Currency', 'OneTime', null, null);
        Product2 product = productsOn(model, 1, false)[0];
        SObject corporate = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(), Product2Id = product.Id,
            ProductSellingModelId = model.Id, UnitPrice = 100, IsActive = true);
        corporate.put('CurrencyIsoCode', corporateCurrency());
        insert corporate;
        Quote quote = newQuote(Test.getStandardPricebookId(), other);

        RLM_MFG_QuoteLineGraph.Request req = request(quote.Id, new List<Product2>{ product });
        String message = buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ req });
        Assert.isNotNull(message, 'There is no entry in the currency of the quote yet.');
        Assert.isTrue(message.endsWith('in ' + other + '.'), message);

        SObject entry = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(), Product2Id = product.Id,
            ProductSellingModelId = model.Id, UnitPrice = 90, IsActive = true);
        entry.put('CurrencyIsoCode', other);
        insert entry;
        Assert.areEqual(String.valueOf(entry.Id),
            fieldsOf(build(req).graph.records[1]).get('PricebookEntryId'));
    }

    private static String corporateCurrency() {
        List<SObject> rows = Database.query('SELECT IsoCode FROM CurrencyType WHERE IsCorporate = TRUE');
        return (String) rows[0].get('IsoCode');
    }

    @isTest
    static void badInput_isRefused() {
        Quote deleted = newQuote(Test.getStandardPricebookId());
        Id deletedQuoteId = deleted.Id;
        delete deleted;
        Quote quote = newQuote(Test.getStandardPricebookId());
        Product2 product = productsOn(sellingModel('Graph Input', 'Evergreen', 1, 'Months'), 1, true)[0];
        RLM_MFG_QuoteLineGraph.Request noProduct = request(quote.Id, new List<Product2>());
        RLM_MFG_QuoteLineGraph.Request badProduct = request(quote.Id, new List<Product2>());
        badProduct.productIds.add('not an id');
        RLM_MFG_QuoteLineGraph.Request badDate = request(quote.Id, new List<Product2>());
        badDate.productId = product.Id;
        badDate.startDate = 'tomorrow';
        RLM_MFG_QuoteLineGraph.Request badQuote = request(quote.Id, new List<Product2>());
        badQuote.quoteId = deletedQuoteId;
        badQuote.productId = product.Id;

        Assert.areEqual('No quote id was provided.', buildError(new List<RLM_MFG_QuoteLineGraph.Request>()));
        Assert.areEqual('No product id was provided.',
            buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ noProduct }));
        Assert.areEqual('Invalid product id: not an id',
            buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ badProduct }));
        Assert.areEqual('Invalid start date: tomorrow',
            buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ badDate }));
        Assert.isTrue(buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ badQuote }).startsWith('Quote not found'));
        Assert.isTrue(buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ noProduct, badDate })
            .contains('only one request at a time'));
    }
}
