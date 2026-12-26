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
            Name = 'Graph Test Quote', OpportunityId = opportunity.Id, Pricebook2Id = priceBookId, Status = 'Draft');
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
        req.numberOfTerms = 1;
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
    static void productOnTwoSellingModels_takesTheDefaultOne() {
        ProductSellingModel annual = sellingModel('Graph Term Annual', 'TermDefined', 1, 'Annual');
        ProductSellingModel monthly = sellingModel('Graph Term Monthly', 'TermDefined', 1, 'Months');
        // One product defaults to the model that was made first, the other to the one made last.
        Product2 yearlyProduct = productsOn(annual, 1, true)[0];
        Product2 monthlyProduct = productsOn(monthly, 1, true)[0];
        Id standardPriceBookId = Test.getStandardPricebookId();
        insert new List<ProductSellingModelOption>{
            new ProductSellingModelOption(
                Product2Id = yearlyProduct.Id, ProductSellingModelId = monthly.Id, IsDefault = false),
            new ProductSellingModelOption(
                Product2Id = monthlyProduct.Id, ProductSellingModelId = annual.Id, IsDefault = false)
        };
        insert new List<PricebookEntry>{
            new PricebookEntry(Pricebook2Id = standardPriceBookId, Product2Id = yearlyProduct.Id,
                ProductSellingModelId = monthly.Id, UnitPrice = 10, IsActive = true),
            new PricebookEntry(Pricebook2Id = standardPriceBookId, Product2Id = monthlyProduct.Id,
                ProductSellingModelId = annual.Id, UnitPrice = 1000, IsActive = true)
        };
        Map<Id, Id> defaultEntries = new Map<Id, Id>();
        for (PricebookEntry entry : [SELECT Id, Product2Id FROM PricebookEntry
                                     WHERE Product2Id IN (:yearlyProduct.Id, :monthlyProduct.Id) AND UnitPrice = 100]) {
            defaultEntries.put(entry.Product2Id, entry.Id);
        }

        RLM_MFG_QuoteLineGraph.Result result = build(request(newQuote(standardPriceBookId).Id,
            new List<Product2>{ yearlyProduct, monthlyProduct }));

        Map<String, String> yearly = fieldsOf(result.graph.records[1]);
        Map<String, String> perMonth = fieldsOf(result.graph.records[2]);
        Assert.areEqual(String.valueOf(defaultEntries.get(yearlyProduct.Id)), yearly.get('PricebookEntryId'),
            'The price of the default selling model, not of the other one.');
        Assert.areEqual('Annual', yearly.get('BillingFrequency'), 'The default selling model is yearly.');
        Assert.areEqual(String.valueOf(defaultEntries.get(monthlyProduct.Id)), perMonth.get('PricebookEntryId'),
            'The same for a product whose default is the other selling model.');
        Assert.areEqual('Monthly', perMonth.get('BillingFrequency'), 'The default selling model is monthly.');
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
        req.numberOfTerms = 2;
        RLM_MFG_QuoteLineGraph.Result result = build(req);

        Assert.areEqual(3, result.lineCount, 'One line for each product.');
        Assert.areEqual('Graph One Time 0, Graph Evergreen 0, Graph Term 0', result.productNames,
            'The names of the products, for a message.');
        Assert.areEqual(4, result.graph.records.size(), 'The quote and its three lines.');
        RevSalesTrxn.RecordReference quoteReference = result.graph.records[0];
        Assert.areEqual('Quote', quoteReference.record.type, 'The first record is the quote.');
        Assert.areEqual('PATCH', quoteReference.record.method, 'The quote exists already.');
        Assert.areEqual(String.valueOf(Test.getStandardPricebookId()), fieldsOf(quoteReference).get('Pricebook2Id'),
            'The price book of the quote.');

        Map<Id, Id> entryByProduct = new Map<Id, Id>();
        for (PricebookEntry entry : [SELECT Id, Product2Id FROM PricebookEntry
                                     WHERE Product2Id IN :new List<Id>{ oneTime.Id, evergreen.Id, term.Id }]) {
            entryByProduct.put(entry.Product2Id, entry.Id);
        }
        Set<String> referenceIds = new Set<String>();
        List<Map<String, String>> lines = new List<Map<String, String>>();
        for (Integer i = 1; i < 4; i++) {
            RevSalesTrxn.RecordReference line = result.graph.records[i];
            Assert.areEqual('QuoteLineItem', line.record.type, 'The other records are lines.');
            Assert.areEqual('POST', line.record.method, 'A line is new.');
            referenceIds.add(line.referenceId);
            Map<String, String> fields = fieldsOf(line);
            Assert.areEqual(String.valueOf(quote.Id), fields.get('QuoteId'), 'The line is on the quote.');
            Assert.areEqual(3, Decimal.valueOf(fields.get('Quantity')), 'The quantity of the request.');
            Assert.areEqual(String.valueOf(entryByProduct.get(Id.valueOf(fields.get('Product2Id')))),
                fields.get('PricebookEntryId'), 'The entry of the product.');
            lines.add(fields);
        }
        Assert.areEqual(3, referenceIds.size(), 'Each line has its own reference id.');

        Assert.areEqual(String.valueOf(oneTime.Id), lines[0].get('Product2Id'), 'The order of the products is kept.');
        Assert.isFalse(lines[0].containsKey('StartDate'), 'A one-time line has no dates.');
        Assert.isFalse(lines[0].containsKey('PeriodBoundary'), 'A one-time line has no period.');
        Assert.isFalse(lines[0].containsKey('BillingFrequency'), 'A one-time line is billed once.');
        Assert.isFalse(lines[0].containsKey('SubscriptionTerm'), 'A one-time line has no term.');
        Assert.areEqual(START, lines[1].get('StartDate'), 'The evergreen line starts on the given date.');
        Assert.areEqual('Anniversary', lines[1].get('PeriodBoundary'), 'The evergreen line counts from its start.');
        Assert.areEqual('Monthly', lines[1].get('BillingFrequency'), 'The evergreen line is billed by its model.');
        Assert.isFalse(lines[1].containsKey('SubscriptionTerm'), 'An evergreen line has no term.');
        Assert.areEqual(START, lines[2].get('StartDate'), 'The term line starts on the given date.');
        Assert.areEqual('Anniversary', lines[2].get('PeriodBoundary'), 'The term line counts from its start.');
        Assert.areEqual('2', lines[2].get('SubscriptionTerm'), 'The term line gets the number of terms.');
        Assert.isFalse(lines[2].containsKey('EndDate'), 'An end date would win over the term.');
    }

    // The terms of one line, as the class writes them.
    private static Map<String, String> period(ProductSellingModel model, String startDate, Decimal numberOfTerms) {
        return toMap(RLM_MFG_QuoteLineGraph.periodFields(model, startDate, numberOfTerms));
    }

    private static String periodError(ProductSellingModel model, String startDate, Decimal numberOfTerms) {
        try {
            period(model, startDate, numberOfTerms);
        } catch (RLM_MFG_QuoteLineGraph.RLM_MFG_QuoteLineGraphException e) {
            return e.getMessage();
        }
        return null;
    }

    @isTest
    static void term_countsPricingTermsOfTheSellingModel() {
        Map<String, String> termByModel = new Map<String, String>{
            '1;Months' => '3', '12;Months' => '36', '1;Quarterly' => '3', '1;Semi-Annual' => '3',
            '1;Annual' => '3', '2;Annual' => '6', '2;Weekly' => '6'
        };
        for (String key : termByModel.keySet()) {
            List<String> parts = key.split(';');
            Map<String, String> fields = period(new ProductSellingModel(SellingModelType = 'TermDefined',
                PricingTerm = Integer.valueOf(parts[0]), PricingTermUnit = parts[1]), '2027-01-15', 3);
            Assert.areEqual(termByModel.get(key), fields.get('SubscriptionTerm'), 'Three pricing terms of ' + key);
            Assert.areEqual('2027-01-15', fields.get('StartDate'), 'The given start date');
            Assert.areEqual(parts[1] == 'Months' ? 'Monthly' : parts[1], fields.get('BillingFrequency'),
                'Billed once in each pricing term unit.');
        }
    }

    // Nothing is assumed for a term product: a caller that gives no start date or no term is told so.
    @isTest
    static void termProduct_needsAStartDateAndAWholeNumberOfTerms() {
        ProductSellingModel term = new ProductSellingModel(
            SellingModelType = 'TermDefined', PricingTerm = 1, PricingTermUnit = 'Annual');
        for (String blank : new List<String>{ null, '' }) {
            String message = periodError(term, blank, 1);
            Assert.isTrue(message != null && message.contains('start date is needed'), 'No start date: ' + message);
        }
        for (Decimal wrong : new List<Decimal>{ null, 0, -1, 0.5, 1.5, 1201, 357913942 }) {
            String message = periodError(term, START, wrong);
            Assert.isTrue(message != null && message.contains('whole number from 1 to 1'), wrong + ' terms: ' + message);
        }
        Assert.areEqual('1200', period(term, START, 1200).get('SubscriptionTerm'), 'The most terms');
    }

    // A flow turns a Date into display text when it passes it to a Text variable.
    @isTest
    static void startDateAndTerms_areReadOnlyForALineThatNeedsThem() {
        ProductSellingModel oneTime = new ProductSellingModel(SellingModelType = 'OneTime');
        ProductSellingModel evergreen = new ProductSellingModel(
            SellingModelType = 'Evergreen', PricingTerm = 1, PricingTermUnit = 'Months');
        Assert.areEqual(new Map<String, String>(), period(oneTime, 'January 5, 2027', 0), 'A one-time line has no period.');
        Assert.areEqual('2027-01-05', period(evergreen, '2027-1-5', 0).get('StartDate'),
            'A date without leading zeros is a date too.');
        Assert.areEqual(String.valueOf(Date.today()), period(evergreen, null, null).get('StartDate'),
            'An evergreen line starts today when no date is given.');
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

        Assert.areEqual(60, result.lineCount, 'One line for each product.');
        Assert.areEqual(queriesForOne, queriesForMany, 'Sixty products take as many queries as one.');
    }

    @isTest
    static void sameProductTwice_getsTwoLines_andProductIdWorksAlone() {
        Product2 product = productsOn(sellingModel('Graph Twice', 'OneTime', null, null), 1, true)[0];
        Quote quote = newQuote(Test.getStandardPricebookId());
        RLM_MFG_QuoteLineGraph.Result twice = build(request(quote.Id, new List<Product2>{ product, product }));
        Assert.areEqual(2, twice.lineCount, 'An id that is given twice gets two lines.');
        Assert.areEqual('Graph Twice 0', twice.productNames, 'A message names the product once.');

        RLM_MFG_QuoteLineGraph.Request single = new RLM_MFG_QuoteLineGraph.Request();
        single.quoteId = quote.Id;
        single.productId = product.Id;
        RLM_MFG_QuoteLineGraph.Result result = build(single);
        Assert.areEqual(1, result.lineCount, 'One line for the single product.');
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
            fieldsOf(result.graph.records[0]).get('Pricebook2Id'), 'The price book of the opportunity.');
    }

    @isTest
    static void quoteWithoutAnyPriceBook_takesTheStandardOne() {
        Product2 product = productsOn(sellingModel('Graph Standard', 'OneTime', null, null), 1, true)[0];
        // A test finds the standard price book in a query only after it has saved it.
        update new Pricebook2(Id = Test.getStandardPricebookId(), IsActive = true);
        Quote quote = newQuote(null);
        update new Quote(Id = quote.Id, Pricebook2Id = null);
        update new Opportunity(Id = quote.OpportunityId, Pricebook2Id = null);
        RLM_MFG_QuoteLineGraph.Result result = build(request(quote.Id, new List<Product2>{ product }));
        Assert.areEqual(String.valueOf(Test.getStandardPricebookId()),
            fieldsOf(result.graph.records[0]).get('Pricebook2Id'), 'The standard price book.');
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
    static void unknownProduct_getsItsOwnMessage() {
        List<Product2> products = productsOn(sellingModel('Graph Gone', 'OneTime', null, null), 2, true);
        Id goneId = products[1].Id;
        delete [SELECT Id FROM PricebookEntry WHERE Product2Id = :goneId];
        delete products[1];
        Quote quote = newQuote(Test.getStandardPricebookId());
        String message = buildError(new List<RLM_MFG_QuoteLineGraph.Request>{
            request(quote.Id, new List<Product2>{ products[0], new Product2(Id = goneId) }) });
        Assert.areEqual('These products do not exist, or you do not have access to them: ' + goneId + '.', message,
            'The message names the id, as there is no name to give.');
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

    // A quote in another currency must take the entry in that currency, never the corporate one. Only an
    // org with a second active currency can show it. Elsewhere this test shows only that the one entry
    // there is gets taken.
    @isTest
    static void entryIsTakenInTheCurrencyOfTheQuote() {
        String other;
        if (UserInfo.isMultiCurrencyOrganization()) {
            for (SObject row : Database.query(
                    'SELECT IsoCode FROM CurrencyType WHERE IsActive = TRUE AND IsCorporate = FALSE LIMIT 1')) {
                other = (String) row.get('IsoCode');
            }
        }
        ProductSellingModel model = sellingModel('Graph Currency', 'OneTime', null, null);
        Product2 product = productsOn(model, 1, other == null)[0];
        if (other == null) {
            Quote only = newQuote(Test.getStandardPricebookId());
            Assert.areEqual(String.valueOf([SELECT Id FROM PricebookEntry WHERE Product2Id = :product.Id].Id),
                fieldsOf(build(request(only.Id, new List<Product2>{ product })).graph.records[1]).get('PricebookEntryId'),
                'The entry in the only currency.');
            return;
        }
        SObject corporate = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(), Product2Id = product.Id,
            ProductSellingModelId = model.Id, UnitPrice = 100, IsActive = true);
        corporate.put('CurrencyIsoCode', corporateCurrency());
        insert corporate;
        Quote quote = newQuote(Test.getStandardPricebookId(), other);

        RLM_MFG_QuoteLineGraph.Request req = request(quote.Id, new List<Product2>{ product });
        String message = buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ req });
        Assert.isNotNull(message, 'There is no entry in the currency of the quote yet.');
        Assert.isTrue(message.contains('an active entry in ' + other + ' for'), message);

        SObject entry = new PricebookEntry(
            Pricebook2Id = Test.getStandardPricebookId(), Product2Id = product.Id,
            ProductSellingModelId = model.Id, UnitPrice = 90, IsActive = true);
        entry.put('CurrencyIsoCode', other);
        insert entry;
        Assert.areEqual(String.valueOf(entry.Id),
            fieldsOf(build(req).graph.records[1]).get('PricebookEntryId'), 'The entry in the currency of the quote.');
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

        Assert.areEqual('No quote id was provided.', buildError(new List<RLM_MFG_QuoteLineGraph.Request>()),
            'An empty list is refused.');
        Assert.areEqual('No product id was provided.',
            buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ noProduct }), 'A request without products is refused.');
        Assert.areEqual('Invalid product id: not an id',
            buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ badProduct }), 'A malformed id is refused.');
        Assert.areEqual('Invalid start date: tomorrow',
            buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ badDate }), 'A malformed date is refused.');
        Assert.isTrue(buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ badQuote }).startsWith('Quote not found'),
            'A quote that is gone is refused.');
        Assert.isTrue(buildError(new List<RLM_MFG_QuoteLineGraph.Request>{ noProduct, badDate })
            .contains('only one request at a time'), 'Two requests are refused.');
    }
}
