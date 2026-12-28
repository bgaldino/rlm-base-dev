// Create the partner workshop's throwaway product and price book entry for Lab 5 ticket T1.
//
// T1 ("The price doesn't match the price book") starts from a stale Price_Book_Entry_Decision_Table_v2
// and, on its optional write path, has the attendee change a price book entry by +1 and price a
// quote line. The lab says to use only a facilitator-designated throwaway entry, never a shared lab
// entry (docs/guides/workshop/lab-5-fulfilment-and-troubleshooting.md, T1). The QB seed has no such
// entry, so this script makes one:
//   - Product2 'Workshop Practice Item' (SKU and ProductCode WS-T1-PRACTICE), a copy of the createable
//     fields of Professional Services Daily Rate (QB-SRV-OG-PSH), so it carries the same
//     classification, tax and billing setup as a seeded one-time product;
//   - the template's ProductSellingModelOption rows (One-Time) and catalog category rows, so the
//     item can be found under the same category and quoted;
//   - one active USD PricebookEntry on the Standard Price Book at 100.00 (One-Time).
// Find-or-create, each part on its own: a rerun inserts only what is missing and never changes an
// existing entry's price (staleWorkshopPracticeEntry.apex changes it on purpose).
//
// Run it BEFORE the org's decision table refresh (refresh_dt_default_pricing or
// refresh_all_decision_tables), so the new entry is in the table and prices at 100. Making the table
// stale for T1 is a separate, later step (stale_workshop_practice_entry). On a fresh Release 264
// Enterprise scratch org from the default build, the first run created the product, its One-Time
// selling model option, its category link and the entry, a second run created nothing, and after
// the refresh a quote line on the item priced at 100.00 [Measured: 2026-12-19, 264, scratch, one
// org]. In the UI the item shows in the QuantumBit Services catalog only; Browse Catalogs opens on
// QuantumBit Software, so switch catalogs to find it [Measured: 2026-12-27, 264, scratch, one org].

final String TEMPLATE_SKU = 'QB-SRV-OG-PSH';
final String PRACTICE_SKU = 'WS-T1-PRACTICE';
final String PRACTICE_NAME = 'Workshop Practice Item';
final Decimal BASE_PRICE = 100.00;
final String CURRENCY_CODE = 'USD';

Boolean multiCurrency = Schema.SObjectType.PricebookEntry.fields.getMap().containsKey('currencyisocode');

// Createable, non-unique fields of an object, for a field-for-field copy of a seeded record.
Map<String, Schema.SObjectField> productFields = Schema.SObjectType.Product2.fields.getMap();
List<String> copyFields = new List<String>();
for (String key : productFields.keySet()) {
    Schema.DescribeFieldResult d = productFields.get(key).getDescribe();
    if (d.isCreateable() && !d.isUnique() && !d.isExternalId()) copyFields.add(d.getName());
}
List<Product2> templates = Database.query(
    'SELECT ' + String.join(copyFields, ', ') + ' FROM Product2 WHERE StockKeepingUnit = :TEMPLATE_SKU LIMIT 1');
if (templates.isEmpty()) {
    throw new IllegalArgumentException('Template product ' + TEMPLATE_SKU + ' not found. Load the QB catalog first.');
}
Product2 template = templates[0];
Id templateId = [SELECT Id FROM Product2 WHERE StockKeepingUnit = :TEMPLATE_SKU LIMIT 1].Id;

// 1. Product.
List<Product2> existingProduct = [SELECT Id FROM Product2 WHERE StockKeepingUnit = :PRACTICE_SKU LIMIT 1];
Id practiceId;
Integer created = 0;
if (existingProduct.isEmpty()) {
    Product2 p = template.clone(false, true, false, false);
    p.Name = PRACTICE_NAME;
    p.ProductCode = PRACTICE_SKU;
    p.StockKeepingUnit = PRACTICE_SKU;
    p.Description = 'Partner workshop throwaway item for Lab 5 ticket T1. Safe to reprice; used by no other lab.';
    p.IsActive = true;
    insert p;
    practiceId = p.Id;
    created++;
} else {
    practiceId = existingProduct[0].Id;
}

// 2. Selling model options, copied from the template.
Set<Id> haveModels = new Set<Id>();
for (ProductSellingModelOption o : [SELECT ProductSellingModelId FROM ProductSellingModelOption WHERE Product2Id = :practiceId]) {
    haveModels.add(o.ProductSellingModelId);
}
List<ProductSellingModelOption> newOptions = new List<ProductSellingModelOption>();
Id oneTimeModelId;
for (ProductSellingModelOption o : [SELECT ProductSellingModelId, IsDefault, ProrationPolicyId,
                                           ProductSellingModel.SellingModelType
                                    FROM ProductSellingModelOption WHERE Product2Id = :templateId]) {
    if (o.ProductSellingModel.SellingModelType == 'OneTime') oneTimeModelId = o.ProductSellingModelId;
    if (!haveModels.contains(o.ProductSellingModelId)) {
        newOptions.add(new ProductSellingModelOption(Product2Id = practiceId,
            ProductSellingModelId = o.ProductSellingModelId, IsDefault = o.IsDefault,
            ProrationPolicyId = o.ProrationPolicyId));
    }
}
if (oneTimeModelId == null) {
    throw new IllegalArgumentException(TEMPLATE_SKU + ' has no One-Time selling model option to copy.');
}
if (!newOptions.isEmpty()) insert newOptions;
created += newOptions.size();

// 3. Catalog categories, copied from the template.
Set<Id> haveCategories = new Set<Id>();
for (ProductCategoryProduct c : [SELECT ProductCategoryId FROM ProductCategoryProduct WHERE ProductId = :practiceId]) {
    haveCategories.add(c.ProductCategoryId);
}
List<ProductCategoryProduct> newCategories = new List<ProductCategoryProduct>();
for (ProductCategoryProduct c : [SELECT ProductCategoryId, IsPrimaryCategory FROM ProductCategoryProduct WHERE ProductId = :templateId]) {
    if (!haveCategories.contains(c.ProductCategoryId)) {
        newCategories.add(new ProductCategoryProduct(ProductId = practiceId,
            ProductCategoryId = c.ProductCategoryId, IsPrimaryCategory = c.IsPrimaryCategory));
    }
}
if (!newCategories.isEmpty()) insert newCategories;
created += newCategories.size();

// 4. Price book entry: Standard Price Book, USD, One-Time.
Id standardId = [SELECT Id FROM Pricebook2 WHERE IsStandard = true LIMIT 1].Id;
String pbeSoql = 'SELECT Id, UnitPrice FROM PricebookEntry WHERE Pricebook2Id = :standardId'
    + ' AND Product2Id = :practiceId AND ProductSellingModelId = :oneTimeModelId'
    + (multiCurrency ? ' AND CurrencyIsoCode = :CURRENCY_CODE' : '') + ' LIMIT 1';
List<PricebookEntry> entries = Database.query(pbeSoql);
PricebookEntry entry;
if (entries.isEmpty()) {
    entry = new PricebookEntry(Pricebook2Id = standardId, Product2Id = practiceId,
        ProductSellingModelId = oneTimeModelId, UnitPrice = BASE_PRICE, IsActive = true);
    if (multiCurrency) entry.put('CurrencyIsoCode', CURRENCY_CODE);
    insert entry;
    created++;
} else {
    entry = entries[0];
}

System.debug('Workshop practice item ' + PRACTICE_SKU + ' (' + practiceId + '): price book entry '
    + entry.Id + ' at ' + (entries.isEmpty() ? BASE_PRICE : entry.UnitPrice) + ' ' + CURRENCY_CODE
    + '; ' + created + ' record(s) created. Refresh the default pricing decision tables next.');
