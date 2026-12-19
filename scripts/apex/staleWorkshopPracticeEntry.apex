// Make the Lab 5 ticket T1 fixture: change the workshop practice price book entry without refreshing
// the pricing decision tables, so Price_Book_Entry_Decision_Table_v2 reads Stale and a quote line on
// Workshop Practice Item (WS-T1-PRACTICE) prices from the old row.
//
// Each run moves the entry between 100.00 and 101.00 (100 becomes 101, anything else becomes 100), so
// every run is a real change to the entry, and the table is stale again even after an attendee's
// refresh. It prints the price before and after: the quote line keeps the old one until the table is
// refreshed. Run it after Lab 4 and shortly before Lab 5 on each attendee org (Block 0 and a spun
// org's post-spin refresh both bring the table up to date), exactly once after the last refresh: a
// second run moves the entry back to the price the table was refreshed with, so the table still
// reads Stale but its row and the entry agree and T1 has no mismatch to find; a third run makes the
// change again. The entry moved 100 to 101, then back to 100 with the table still Stale, then to
// 101 again [Measured: 2026-12-19, 264, scratch, one org]. Needs seedWorkshopPracticeEntry.apex first.
// Changes only this one entry, which no other lab uses.

final String PRACTICE_SKU = 'WS-T1-PRACTICE';
final Decimal BASE_PRICE = 100.00;

Boolean multiCurrency = Schema.SObjectType.PricebookEntry.fields.getMap().containsKey('currencyisocode');
String soql = 'SELECT Id, UnitPrice FROM PricebookEntry WHERE Product2.StockKeepingUnit = :PRACTICE_SKU'
    + ' AND Pricebook2.IsStandard = true' + (multiCurrency ? ' AND CurrencyIsoCode = \'USD\'' : '');
List<PricebookEntry> entries = Database.query(soql);
if (entries.size() != 1) {
    throw new IllegalArgumentException('Expected one Standard Price Book entry for ' + PRACTICE_SKU
        + ', found ' + entries.size() + '. Run seed_workshop_practice_entry first.');
}
PricebookEntry entry = entries[0];
Decimal before = entry.UnitPrice;
entry.UnitPrice = (before == BASE_PRICE) ? BASE_PRICE + 1 : BASE_PRICE;
update entry;

System.debug('Workshop practice entry ' + entry.Id + ' moved from ' + before + ' to ' + entry.UnitPrice
    + '. Do not refresh the pricing decision tables: Lab 5 T1 starts from this stale state.');
