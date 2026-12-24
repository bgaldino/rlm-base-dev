Id pb = Test.isRunningTest() ? null : [SELECT Id FROM Pricebook2 WHERE IsStandard = true LIMIT 1].Id;
List<Product2> ps = new List<Product2>();
for (String n : new String[]{'Sample Product A','Sample Product B','Sample Product C'}) ps.add(new Product2(Name=n, IsActive=true));
insert ps;
List<PricebookEntry> pbes = new List<PricebookEntry>();
for (Product2 p : ps) pbes.add(new PricebookEntry(Pricebook2Id=pb, Product2Id=p.Id, UnitPrice=100, IsActive=true));
insert pbes;
Quote q = new Quote(Name='Sample Quote 01', Pricebook2Id=pb);
insert q;
Decimal[] price = new Decimal[]{100,250,75};
String[] typ = new String[]{'Recurring','Recurring','OneTime'};
List<QuoteLineItem> ls = new List<QuoteLineItem>();
for (Integer i=0;i<3;i++) ls.add(new QuoteLineItem(QuoteId=q.Id, PricebookEntryId=pbes[i].Id, Product2Id=ps[i].Id, Quantity=1, UnitPrice=price[i], CustomProductName=ps[i].Name, Description=typ[i]));
insert ls;
System.debug('QUOTEID=' + q.Id); // pass this Id to docgen_template_generate.py --record-id
