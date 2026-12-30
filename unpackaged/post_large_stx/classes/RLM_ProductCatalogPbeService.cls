/**
 * Resolves Product2 identifiers (ProductCode or Name) to active PricebookEntry rows for a price book.
 * Used by RLM_SetUpQuoteInvocable (CSV / tree / hierarchy) and RLM_DemoProductCodes.
 */
public with sharing class RLM_ProductCatalogPbeService {
    public class ProductCatalogPbeException extends Exception {}

    /**
     * Standard Price Book Id. In tests uses Test.getStandardPricebookId(); otherwise queries IsStandard = true.
     * @throws ProductCatalogPbeException when no standard price book exists (non-test).
     */
    public static Id resolveStandardPricebook2Id() {
        if (Test.isRunningTest()) {
            return Test.getStandardPricebookId();
        }
        List<Pricebook2> pbs = [SELECT Id FROM Pricebook2 WHERE IsStandard = true WITH USER_MODE LIMIT 1];
        if (pbs.isEmpty()) {
            throw new ProductCatalogPbeException('Standard Price Book not found.');
        }
        return pbs[0].Id;
    }

    /** Resolve product identifier (code or name) to a PricebookEntry for the given price book. Tries ProductCode first, then Name. PBE order: OneTime → Evergreen → TermDefined. If the identifier names no active product in any case and contains a comma, retries with the part before the last comma. */
    public static PricebookEntry resolveProductToPBE(String productIdentifier, Id pricebook2Id) {
        if (String.isBlank(productIdentifier) || pricebook2Id == null) {
            return null;
        }
        return resolveIdentifiers(new List<String>{ productIdentifier }, pricebook2Id).get(productIdentifier.trim());
    }

    private static final Integer EXPANDED_LOOKUP_MAX_ROWS = 1000;

    /**
     * The product each identifier names, read as the expanded CSV import reads it: the whole
     * identifier, in any case, ProductCode before Name, and only when exactly one active product
     * matches. An identifier that matches none or several is absent from the map. Keys are the
     * lower-case identifiers. One query of at most EXPANDED_LOOKUP_MAX_ROWS rows, fewer when the
     * transaction has fewer left; throws when it fills that ceiling, since a cut-short read could
     * miss a product.
     */
    public static Map<String, Id> resolveExpandedProductIds(Set<String> identifiers) {
        Map<String, Id> result = new Map<String, Id>();
        Set<String> wanted = new Set<String>();
        for (String identifier : identifiers == null ? new Set<String>() : identifiers) {
            if (String.isNotBlank(identifier)) {
                wanted.add(identifier.trim());
            }
        }
        if (wanted.isEmpty()) {
            return result;
        }
        // The query matches without regard to case, so the lookups below do too.
        Map<String, Set<Id>> byCode = new Map<String, Set<Id>>();
        Map<String, Set<Id>> byName = new Map<String, Set<Id>>();
        Integer ceiling = Math.min(EXPANDED_LOOKUP_MAX_ROWS, Limits.getLimitQueryRows() - Limits.getQueryRows());
        if (ceiling <= 0) {
            throw new ProductCatalogPbeException('Too many products match the identifiers to read them all.');
        }
        List<Product2> rows = [
            SELECT Id, ProductCode, Name FROM Product2
            WHERE (ProductCode IN :wanted OR Name IN :wanted) AND IsActive = true
            WITH USER_MODE
            LIMIT :ceiling
        ];
        if (rows.size() >= ceiling) {
            throw new ProductCatalogPbeException('Too many products match the identifiers to read them all.');
        }
        for (Product2 product : rows) {
            addCandidate(byCode, product.ProductCode, product.Id);
            addCandidate(byName, product.Name, product.Id);
        }
        for (String identifier : wanted) {
            String lowered = identifier.toLowerCase();
            Set<Id> hits = byCode.containsKey(lowered) ? byCode.get(lowered) : byName.get(lowered);
            if (hits != null && hits.size() == 1) {
                result.put(lowered, new List<Id>(hits)[0]);
            }
        }
        return result;
    }

    private static void addCandidate(Map<String, Set<Id>> byKey, String key, Id productId) {
        if (String.isBlank(key)) return;
        String lowered = key.toLowerCase();
        if (!byKey.containsKey(lowered)) byKey.put(lowered, new Set<Id>());
        byKey.get(lowered).add(productId);
    }

    /** Bulk resolve: run SOQL once per batch. Returns map identifier -> PBE (ProductCode wins over Name; PBE order OneTime → Evergreen → TermDefined). */
    public static Map<String, PricebookEntry> resolveProductsToPBEMap(List<String> identifiers, Id pricebook2Id) {
        return lookup(identifiers, pricebook2Id, true).entryByIdentifier;
    }

    /**
     * Each requested identifier (trimmed) mapped to its entry, by the same rules, with the comma
     * fallback applied: an identifier that names no active product by code or name and contains a
     * comma takes the entry of the part before the last comma. An identifier matches with its exact
     * case, but one that names an active product in any case, or names one with no active entry,
     * takes no fallback and gets none, so another product is never put in its place.
     */
    public static Map<String, PricebookEntry> resolveIdentifiers(List<String> identifiers, Id pricebook2Id) {
        return withFallback(identifiers, lookup(identifiers, pricebook2Id, true));
    }

    /**
     * The requested identifiers (trimmed) that resolve, by the rules of resolveIdentifiers, to a
     * product with an active entry. It reads each product once, not each of its entries.
     */
    public static Set<String> identifiersWithEntry(List<String> identifiers, Id pricebook2Id) {
        return productIdsByIdentifierWithEntry(identifiers, pricebook2Id).keySet();
    }

    /**
     * The same identifiers, each mapped to a stand-in entry that holds only the Id of the product it
     * resolves to. It reads each product once, not each of its entries.
     */
    public static Map<String, PricebookEntry> productIdsByIdentifierWithEntry(List<String> identifiers, Id pricebook2Id) {
        return withFallback(identifiers, lookup(identifiers, pricebook2Id, false));
    }

    /** Active products, by Id, mapped to their entry in the price book (same order of preference). */
    public static Map<Id, PricebookEntry> resolveProductIdsToPBEMap(Set<Id> product2Ids, Id pricebook2Id) {
        Map<Id, PricebookEntry> result = new Map<Id, PricebookEntry>();
        if (product2Ids == null || product2Ids.isEmpty() || pricebook2Id == null) {
            return result;
        }
        Map<Id, List<PricebookEntry>> byProduct = entriesByProduct(product2Ids, pricebook2Id, true);
        for (Id product2Id : byProduct.keySet()) {
            result.put(product2Id, preferred(byProduct.get(product2Id)));
        }
        return result;
    }

    /** The active products, of those given, that have an active entry in the price book. Reads each product once. */
    public static Set<Id> productIdsWithEntry(Set<Id> product2Ids, Id pricebook2Id) {
        if (product2Ids == null || product2Ids.isEmpty() || pricebook2Id == null) {
            return new Set<Id>();
        }
        return entriesByProduct(product2Ids, pricebook2Id, false).keySet();
    }

    private class Lookup {
        Map<String, PricebookEntry> entryByIdentifier = new Map<String, PricebookEntry>();
        /**
         * The codes and names, in lower case, of the active products the queries returned. The
         * queries match without regard to case, so an identifier in this set names an active
         * product in some case, with or without an entry.
         */
        Set<String> namedInAnyCase = new Set<String>();
    }

    private static Map<String, PricebookEntry> withFallback(List<String> identifiers, Lookup found) {
        Map<String, PricebookEntry> result = new Map<String, PricebookEntry>();
        if (identifiers == null) {
            return result;
        }
        for (String raw : identifiers) {
            if (String.isBlank(raw)) {
                continue;
            }
            String trimmed = raw.trim();
            PricebookEntry pbe = found.entryByIdentifier.get(trimmed);
            if (pbe == null && !found.namedInAnyCase.contains(trimmed.toLowerCase()) && trimmed.contains(',')) {
                String prefix = trimmed.substring(0, trimmed.lastIndexOf(',')).trim();
                if (String.isNotBlank(prefix)) {
                    pbe = found.entryByIdentifier.get(prefix);
                }
            }
            if (pbe != null) {
                result.put(trimmed, pbe);
            }
        }
        return result;
    }

    /**
     * Products by code, then name, for the identifiers and the part of each before its last comma.
     * With withEntries false the map holds a stand-in entry (Product2Id only) for each product that
     * has one, read without reading the entries themselves.
     */
    private static Lookup lookup(List<String> identifiers, Id pricebook2Id, Boolean withEntries) {
        Lookup out = new Lookup();
        if (identifiers == null || identifiers.isEmpty() || pricebook2Id == null) {
            return out;
        }
        Set<String> idSet = new Set<String>();
        for (String s : identifiers) {
            if (String.isNotBlank(s)) {
                idSet.add(s.trim());
                if (s.contains(',')) {
                    String prefix = s.substring(0, s.lastIndexOf(',')).trim();
                    if (String.isNotBlank(prefix)) {
                        idSet.add(prefix);
                    }
                }
            }
        }
        if (idSet.isEmpty()) {
            return out;
        }
        List<String> idList = new List<String>(idSet);
        // Lookup maps keyed by identifier (ProductCode / Name) so each requested
        // identifier resolves in O(1) below instead of re-scanning the result lists.
        Map<String, Id> productIdByCode = new Map<String, Id>();
        Map<String, Id> productIdByName = new Map<String, Id>();
        // Ordered so that, of two active products with the same code or name, the same one wins on
        // every call (the oldest).
        for (Product2 p : [
            SELECT Id, ProductCode, Name FROM Product2 WHERE ProductCode IN :idList AND IsActive = true
            WITH USER_MODE ORDER BY CreatedDate, Id
        ]) {
            if (String.isNotBlank(p.ProductCode)) {
                out.namedInAnyCase.add(p.ProductCode.toLowerCase());
                if (!productIdByCode.containsKey(p.ProductCode)) {
                    productIdByCode.put(p.ProductCode, p.Id);
                }
            }
        }
        for (Product2 p : [
            SELECT Id, ProductCode, Name FROM Product2 WHERE Name IN :idList AND IsActive = true
            WITH USER_MODE ORDER BY CreatedDate, Id
        ]) {
            if (String.isNotBlank(p.Name)) {
                out.namedInAnyCase.add(p.Name.toLowerCase());
                if (!productIdByName.containsKey(p.Name)) {
                    productIdByName.put(p.Name, p.Id);
                }
            }
        }
        Set<Id> product2Ids = new Set<Id>();
        product2Ids.addAll(productIdByCode.values());
        product2Ids.addAll(productIdByName.values());
        if (product2Ids.isEmpty()) {
            return out;
        }
        Map<Id, List<PricebookEntry>> pbeByProduct = entriesByProduct(product2Ids, pricebook2Id, withEntries);
        for (String iden : idList) {
            // ProductCode wins over Name, matching the prior resolution order.
            Id product2Id = productIdByCode.containsKey(iden)
                ? productIdByCode.get(iden)
                : productIdByName.get(iden);
            if (product2Id == null) {
                continue;
            }
            List<PricebookEntry> listPbe = pbeByProduct.get(product2Id);
            if (listPbe == null || listPbe.isEmpty()) {
                continue;
            }
            out.entryByIdentifier.put(iden, preferred(listPbe));
        }
        return out;
    }

    /**
     * Active entries in the price book by active product. Without withEntries, one stand-in entry
     * (Product2Id only) per product that has any, read through the products, not the entries.
     */
    private static Map<Id, List<PricebookEntry>> entriesByProduct(Set<Id> product2Ids, Id pricebook2Id, Boolean withEntries) {
        Map<Id, List<PricebookEntry>> pbeByProduct = new Map<Id, List<PricebookEntry>>();
        if (!withEntries) {
            for (Product2 p : [
                SELECT Id FROM Product2
                WHERE Id IN :product2Ids AND IsActive = true
                    AND Id IN (SELECT Product2Id FROM PricebookEntry WHERE Pricebook2Id = :pricebook2Id AND IsActive = true)
                WITH USER_MODE
            ]) {
                pbeByProduct.put(p.Id, new List<PricebookEntry>{ new PricebookEntry(Product2Id = p.Id) });
            }
            return pbeByProduct;
        }
        for (PricebookEntry pe : [
            SELECT Id, Product2Id, UnitPrice, ProductSellingModel.SellingModelType, ProductSellingModel.PricingTermUnit
            FROM PricebookEntry
            WHERE Product2Id IN :product2Ids AND Pricebook2Id = :pricebook2Id AND IsActive = true AND Product2.IsActive = true
            WITH USER_MODE
        ]) {
            if (!pbeByProduct.containsKey(pe.Product2Id)) {
                pbeByProduct.put(pe.Product2Id, new List<PricebookEntry>());
            }
            pbeByProduct.get(pe.Product2Id).add(pe);
        }
        return pbeByProduct;
    }

    /** The entry to use of a product's entries: OneTime, then Evergreen, then TermDefined, then any other. */
    private static PricebookEntry preferred(List<PricebookEntry> listPbe) {
        Map<String, Integer> orderMap = new Map<String, Integer>{
            'OneTime' => 1,
            'Evergreen' => 2,
            'TermDefined' => 3
        };
        PricebookEntry chosen = listPbe[0];
        Integer chosenOrder = orderOf(chosen, orderMap);
        for (Integer i = 1; i < listPbe.size(); i++) {
            Integer o = orderOf(listPbe[i], orderMap);
            if (o < chosenOrder) {
                chosen = listPbe[i];
                chosenOrder = o;
            }
        }
        return chosen;
    }

    private static Integer orderOf(PricebookEntry pe, Map<String, Integer> orderMap) {
        String st = pe.ProductSellingModel != null ? String.valueOf(pe.ProductSellingModel.SellingModelType) : null;
        return orderMap.containsKey(st) ? orderMap.get(st) : 99;
    }
}
