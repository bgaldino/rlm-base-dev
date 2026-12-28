/**
 * Says which products cannot be added to a quote without a choice: a product with an active
 * required attribute that has no default value. Such a line is saved with a validation
 * warning and an order cannot be made from it until the attribute is set.
 *
 * Only this shape counts. A bundle whose group minimum its defaults leave unmet is not
 * flagged, and neither are the attributes of a bundle's components.
 *
 * Which attributes a product has: its classification's active attributes (Product2.BasedOnId),
 * where a row on the product itself for the same attribute replaces the classification's row.
 * Rows that apply only inside a bundle (OverrideContextId set) are not read. A picklist
 * attribute counts as having a default when its list has an active default value.
 */
public with sharing class RLM_ProductConfigShape {
    private static final Integer NAMES_SHOWN = 5;

    /**
     * Flagged products among the given ones, each mapped to a label (name and code).
     * Reads as the running user, so a user without access to the attribute objects gets an
     * exception; a caller that only advises catches it.
     */
    public static Map<Id, String> needingAChoice(Set<Id> product2Ids) {
        Map<Id, String> flagged = new Map<Id, String>();
        if (product2Ids == null || product2Ids.isEmpty()) {
            return flagged;
        }
        Map<Id, Product2> products = new Map<Id, Product2>([
            SELECT Id, Name, ProductCode, BasedOnId
            FROM Product2
            WHERE Id IN :product2Ids
            WITH USER_MODE
        ]);
        Set<Id> classificationIds = new Set<Id>();
        for (Product2 p : products.values()) {
            if (p.BasedOnId != null) {
                classificationIds.add(p.BasedOnId);
            }
        }
        // Per product, per attribute: does it need a choice. A product row is written after the
        // classification's, so it replaces it.
        Map<Id, Map<Id, Boolean>> classNeeds = new Map<Id, Map<Id, Boolean>>();
        if (!classificationIds.isEmpty()) {
            for (ProductClassificationAttr row : [
                SELECT ProductClassificationId, AttributeDefinitionId, IsRequired, DefaultValue
                FROM ProductClassificationAttr
                WHERE ProductClassificationId IN :classificationIds AND Status = 'Active'
                WITH USER_MODE
            ]) {
                if (!classNeeds.containsKey(row.ProductClassificationId)) {
                    classNeeds.put(row.ProductClassificationId, new Map<Id, Boolean>());
                }
                classNeeds.get(row.ProductClassificationId).put(row.AttributeDefinitionId, needsChoice(row.IsRequired, row.DefaultValue));
            }
        }
        Map<Id, Map<Id, Boolean>> ownNeeds = new Map<Id, Map<Id, Boolean>>();
        for (ProductAttributeDefinition row : [
            SELECT Product2Id, AttributeDefinitionId, IsRequired, DefaultValue, Status
            FROM ProductAttributeDefinition
            WHERE Product2Id IN :product2Ids AND OverrideContextId = NULL
            WITH USER_MODE
        ]) {
            if (!ownNeeds.containsKey(row.Product2Id)) {
                ownNeeds.put(row.Product2Id, new Map<Id, Boolean>());
            }
            ownNeeds.get(row.Product2Id).put(row.AttributeDefinitionId, row.Status == 'Active' && needsChoice(row.IsRequired, row.DefaultValue));
        }
        // A picklist attribute whose list has an active default value has a default, whatever
        // DefaultValue says. Only attributes that would be flagged are looked up.
        Set<Id> candidateAttributes = new Set<Id>();
        for (Map<Id, Boolean> byAttr : classNeeds.values()) {
            addNeeding(byAttr, candidateAttributes);
        }
        for (Map<Id, Boolean> byAttr : ownNeeds.values()) {
            addNeeding(byAttr, candidateAttributes);
        }
        Set<Id> withPicklistDefault = attributesWithPicklistDefault(candidateAttributes);
        for (Product2 p : products.values()) {
            Map<Id, Boolean> byAttribute = new Map<Id, Boolean>();
            if (p.BasedOnId != null && classNeeds.containsKey(p.BasedOnId)) {
                byAttribute.putAll(classNeeds.get(p.BasedOnId));
            }
            if (ownNeeds.containsKey(p.Id)) {
                byAttribute.putAll(ownNeeds.get(p.Id));
            }
            for (Id attributeId : byAttribute.keySet()) {
                if (byAttribute.get(attributeId) == true && !withPicklistDefault.contains(attributeId)) {
                    flagged.put(p.Id, label(p));
                    break;
                }
            }
        }
        return flagged;
    }

    private static void addNeeding(Map<Id, Boolean> byAttribute, Set<Id> target) {
        for (Id attributeId : byAttribute.keySet()) {
            if (byAttribute.get(attributeId) == true) {
                target.add(attributeId);
            }
        }
    }

    /** Of the given attributes, those that are picklists with an active default value. */
    private static Set<Id> attributesWithPicklistDefault(Set<Id> attributeIds) {
        Set<Id> result = new Set<Id>();
        if (attributeIds.isEmpty()) {
            return result;
        }
        Map<Id, Set<Id>> attributesByPicklist = new Map<Id, Set<Id>>();
        for (AttributeDefinition definition : [
            SELECT Id, PicklistId FROM AttributeDefinition
            WHERE Id IN :attributeIds AND PicklistId != NULL
            WITH USER_MODE
        ]) {
            if (!attributesByPicklist.containsKey(definition.PicklistId)) {
                attributesByPicklist.put(definition.PicklistId, new Set<Id>());
            }
            attributesByPicklist.get(definition.PicklistId).add(definition.Id);
        }
        if (attributesByPicklist.isEmpty()) {
            return result;
        }
        for (AttributePicklistValue value : [
            SELECT PicklistId FROM AttributePicklistValue
            WHERE PicklistId IN :attributesByPicklist.keySet() AND IsDefault = true AND Status = 'Active'
            WITH USER_MODE
        ]) {
            result.addAll(attributesByPicklist.get(value.PicklistId));
        }
        return result;
    }

    /**
     * The warning for products a user named, or null when none needs a choice. It only
     * advises, so a read that fails (no access to the attribute objects) gives no warning.
     */
    public static String warningFor(Set<Id> product2Ids) {
        try {
            return warningText(needingAChoice(product2Ids).values());
        } catch (Exception e) {
            System.debug(LoggingLevel.WARN, 'Configuration check skipped: ' + e.getMessage());
            return null;
        }
    }

    public static String warningText(List<String> labels) {
        if (labels == null || labels.isEmpty()) {
            return null;
        }
        List<String> sorted = new List<String>(labels);
        sorted.sort();
        List<String> shown = new List<String>();
        for (Integer i = 0; i < sorted.size() && i < NAMES_SHOWN; i++) {
            shown.add(sorted[i]);
        }
        String more = sorted.size() > NAMES_SHOWN ? ' and ' + (sorted.size() - NAMES_SHOWN) + ' more' : '';
        return 'Needs a choice with no default: ' + String.join(shown, ', ') + more
            + '. These are still added as named. Their lines can carry a validation warning, and an order cannot be made from them until the attribute is set.';
    }

    private static Boolean needsChoice(Boolean isRequired, String defaultValue) {
        return isRequired == true && String.isBlank(defaultValue);
    }

    private static String label(Product2 p) {
        return String.isBlank(p.ProductCode) ? p.Name : p.Name + ' (' + p.ProductCode + ')';
    }
}
