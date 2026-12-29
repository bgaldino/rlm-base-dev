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

    /** Resolve product identifier (code or name) to a PricebookEntry for the given price book. Tries ProductCode first, then Name. PBE order: OneTime → Evergreen → TermDefined. If not found and identifier contains a comma, retries with the part before the last comma. */
    public static PricebookEntry resolveProductToPBE(String productIdentifier, Id pricebook2Id) {
        if (String.isBlank(productIdentifier) || pricebook2Id == null) {
            return null;
        }
        List<String> ids = new List<String>{ productIdentifier.trim() };
        Map<String, PricebookEntry> m = resolveProductsToPBEMap(ids, pricebook2Id);
        String trimmed = productIdentifier.trim();
        PricebookEntry pbe = m.get(trimmed);
        if (pbe != null) {
            return pbe;
        }
        if (trimmed.contains(',')) {
            String prefix = trimmed.substring(0, trimmed.lastIndexOf(',')).trim();
            if (String.isNotBlank(prefix)) {
                pbe = m.get(prefix);
            }
        }
        return pbe;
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
        Map<String, PricebookEntry> result = new Map<String, PricebookEntry>();
        if (identifiers == null || identifiers.isEmpty() || pricebook2Id == null) {
            return result;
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
            return result;
        }
        List<String> idList = new List<String>(idSet);
        // Lookup maps keyed by identifier (ProductCode / Name) so each requested
        // identifier resolves in O(1) below instead of re-scanning the result lists.
        Map<String, Id> productIdByCode = new Map<String, Id>();
        Map<String, Id> productIdByName = new Map<String, Id>();
        for (Product2 p : [SELECT Id, ProductCode, Name FROM Product2 WHERE ProductCode IN :idList AND IsActive = true WITH USER_MODE]) {
            if (String.isNotBlank(p.ProductCode) && !productIdByCode.containsKey(p.ProductCode)) {
                productIdByCode.put(p.ProductCode, p.Id);
            }
        }
        for (Product2 p : [SELECT Id, ProductCode, Name FROM Product2 WHERE Name IN :idList AND IsActive = true WITH USER_MODE]) {
            if (String.isNotBlank(p.Name) && !productIdByName.containsKey(p.Name)) {
                productIdByName.put(p.Name, p.Id);
            }
        }
        Set<Id> product2Ids = new Set<Id>();
        product2Ids.addAll(productIdByCode.values());
        product2Ids.addAll(productIdByName.values());
        if (product2Ids.isEmpty()) {
            return result;
        }
        List<PricebookEntry> pbes = [
            SELECT Id, Product2Id, UnitPrice, ProductSellingModel.SellingModelType, ProductSellingModel.PricingTermUnit
            FROM PricebookEntry
            WHERE Product2Id IN :product2Ids AND Pricebook2Id = :pricebook2Id AND IsActive = true
            WITH USER_MODE
        ];
        Map<Id, List<PricebookEntry>> pbeByProduct = new Map<Id, List<PricebookEntry>>();
        Map<String, Integer> orderMap = new Map<String, Integer>{
            'OneTime' => 1,
            'Evergreen' => 2,
            'TermDefined' => 3
        };
        for (PricebookEntry pe : pbes) {
            if (!pbeByProduct.containsKey(pe.Product2Id)) {
                pbeByProduct.put(pe.Product2Id, new List<PricebookEntry>());
            }
            pbeByProduct.get(pe.Product2Id).add(pe);
        }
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
            PricebookEntry chosen = listPbe[0];
            Integer chosenOrder = orderMap.containsKey(
                    String.valueOf(chosen.ProductSellingModel != null ? chosen.ProductSellingModel.SellingModelType : null))
                ? orderMap.get(String.valueOf(chosen.ProductSellingModel.SellingModelType))
                : 99;
            for (Integer i = 1; i < listPbe.size(); i++) {
                String st = listPbe[i].ProductSellingModel != null
                    ? String.valueOf(listPbe[i].ProductSellingModel.SellingModelType)
                    : null;
                Integer o = orderMap.containsKey(st) ? orderMap.get(st) : 99;
                if (o < chosenOrder) {
                    chosen = listPbe[i];
                    chosenOrder = o;
                }
            }
            result.put(iden, chosen);
        }
        return result;
    }
}
