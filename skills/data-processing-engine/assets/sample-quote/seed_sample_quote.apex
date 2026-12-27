// Two quotes for the sample templates. A second run reuses what the first one made.
// Needs quotes without an opportunity (Setup > Quote Settings).
Id book = [SELECT Id FROM Pricebook2 WHERE IsStandard = true LIMIT 1].Id;
List<String> names = new List<String>{ 'Sample Product A', 'Sample Product B', 'Sample Product C' };
Map<String, Product2> products = new Map<String, Product2>();
for (Product2 p : [SELECT Id, Name FROM Product2 WHERE Name IN :names AND IsActive = true]) {
    products.put(p.Name, p);
}
List<Product2> newProducts = new List<Product2>();
for (String name : names) {
    if (!products.containsKey(name)) {
        products.put(name, new Product2(Name = name, IsActive = true));
        newProducts.add(products.get(name));
    }
}
insert newProducts;
Map<Id, Id> entries = new Map<Id, Id>();
for (PricebookEntry e : [SELECT Id, Product2Id FROM PricebookEntry
                         WHERE Pricebook2Id = :book AND Product2.Name IN :names AND IsActive = true]) {
    entries.put(e.Product2Id, e.Id);
}
List<PricebookEntry> newEntries = new List<PricebookEntry>();
for (Product2 p : products.values()) {
    if (!entries.containsKey(p.Id)) {
        newEntries.add(new PricebookEntry(Pricebook2Id = book, Product2Id = p.Id, UnitPrice = 100, IsActive = true));
    }
}
insert newEntries;
for (PricebookEntry e : newEntries) {
    entries.put(e.Product2Id, e.Id);
}
Map<String, Quote> quotes = new Map<String, Quote>();
for (Quote q : [SELECT Id, Name FROM Quote WHERE Name IN ('Sample Quote 01', 'Sample Quote 02')]) {
    quotes.put(q.Name, q);
}
// Quote 01 has two recurring lines and a one-time line; quote 02 has no recurring line.
List<List<Object>> rows = new List<List<Object>>{
    new List<Object>{ 'Sample Quote 01', 'Sample Product A', 100, 'Recurring' },
    new List<Object>{ 'Sample Quote 01', 'Sample Product B', 250, 'Recurring' },
    new List<Object>{ 'Sample Quote 01', 'Sample Product C', 75, 'OneTime' },
    new List<Object>{ 'Sample Quote 02', 'Sample Product C', 75, 'OneTime' }
};
Map<String, Quote> newQuotes = new Map<String, Quote>();
for (List<Object> row : rows) {
    if (!quotes.containsKey((String) row[0])) {
        newQuotes.put((String) row[0], new Quote(Name = (String) row[0], Pricebook2Id = book));
    }
}
insert newQuotes.values();
List<QuoteLineItem> lines = new List<QuoteLineItem>();
for (List<Object> row : rows) {
    if (newQuotes.containsKey((String) row[0])) {
        Id productId = products.get((String) row[1]).Id;
        lines.add(new QuoteLineItem(QuoteId = newQuotes.get((String) row[0]).Id, Product2Id = productId,
            PricebookEntryId = entries.get(productId), Quantity = 1, UnitPrice = (Integer) row[2],
            CustomProductName = (String) row[1], Description = (String) row[3]));
    }
}
insert lines;
