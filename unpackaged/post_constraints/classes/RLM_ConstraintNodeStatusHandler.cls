/**
 * Carries the Constraint Rules Engine node status from an order to its assets, and from an asset to
 * the next quote or order line that changes it, so the customer's saved answers hold. When a line's
 * quantity or an answer changes with configuration rules on and the line has no status, every answer
 * the request does not send goes back to its CML default.
 *
 * Called before insert by RLM_QuoteItemTrigger and RLM_OrderItemTrigger (new amendment, renewal and
 * cancellation lines) and by RLM_AssetActionSourceTrigger (the asset's history at activation).
 *
 * Which status a line gets: the asset's newest action source whose status lists attributes. An order
 * whose line started blank and was edited with rules off leaves "Changed" with an empty list on the
 * newest source, and one amended before RLM_OrderItemTrigger existed leaves a blank; neither protects
 * the answers. When no source lists attributes (a product that has none), the newest status is used.
 *
 * System mode on purpose, and stated on every query, because at API 68 a query in a class that names
 * no mode runs as the user. This is trigger work on a platform-owned field, not an entry point a user
 * calls: the person amending may not have access to the asset's action history, and the answers must
 * hold for them too. Nothing read here is returned to the user except the status on their own line.
 */
public without sharing class RLM_ConstraintNodeStatusHandler {

    private static final String STATUS_FIELD = 'RLM_ConstraintEngineNodeStatus__c';

    /** Stands in for the asset history in tests: some orgs do not let Apex insert it. */
    @TestVisible
    private static List<AssetActionSource> testHistory;

    public static void stampQuoteLines(List<QuoteLineItem> lines) {
        Set<Id> actionIds = actionsOfBlankLines(lines, QuoteLineItem.QuoteActionId);
        if (actionIds.isEmpty()) {
            return;
        }
        Map<Id, Id> assetByAction = new Map<Id, Id>();
        for (QuoteAction action : [
            SELECT Id, SourceAssetId
            FROM QuoteAction
            WHERE Id IN :actionIds AND SourceAssetId != null
            WITH SYSTEM_MODE
        ]) {
            assetByAction.put(action.Id, action.SourceAssetId);
        }
        stamp(lines, QuoteLineItem.QuoteActionId, assetByAction);
    }

    public static void stampOrderLines(List<OrderItem> lines) {
        Set<Id> actionIds = actionsOfBlankLines(lines, OrderItem.OrderActionId);
        if (actionIds.isEmpty()) {
            return;
        }
        Map<Id, Id> assetByAction = new Map<Id, Id>();
        for (OrderAction action : [
            SELECT Id, SourceAssetId
            FROM OrderAction
            WHERE Id IN :actionIds AND SourceAssetId != null
            WITH SYSTEM_MODE
        ]) {
            assetByAction.put(action.Id, action.SourceAssetId);
        }
        stamp(lines, OrderItem.OrderActionId, assetByAction);
    }

    /** Fills a blank source from the order product that produced it, directly or through its detail row. */
    public static void stampSources(List<AssetActionSource> sources) {
        Set<Id> orderItemIds = new Set<Id>();
        Set<Id> detailIds = new Set<Id>();
        for (AssetActionSource source : sources) {
            if (isBlankWithReference(source)) {
                Schema.SObjectType referenceType = source.ReferenceEntityItemId.getSObjectType();
                if (referenceType == OrderItem.SObjectType) {
                    orderItemIds.add(source.ReferenceEntityItemId);
                } else if (referenceType == OrderItemDetail.SObjectType) {
                    detailIds.add(source.ReferenceEntityItemId);
                }
            }
        }
        if (orderItemIds.isEmpty() && detailIds.isEmpty()) {
            return;
        }

        Map<Id, Id> orderItemByDetail = new Map<Id, Id>();
        if (!detailIds.isEmpty()) {
            for (OrderItemDetail detail : [
                SELECT Id, OrderItemId FROM OrderItemDetail WHERE Id IN :detailIds WITH SYSTEM_MODE
            ]) {
                orderItemByDetail.put(detail.Id, detail.OrderItemId);
                orderItemIds.add(detail.OrderItemId);
            }
        }
        Map<Id, OrderItem> orderItems = new Map<Id, OrderItem>([
            SELECT Id, RLM_ConstraintEngineNodeStatus__c FROM OrderItem WHERE Id IN :orderItemIds WITH SYSTEM_MODE
        ]);
        for (AssetActionSource source : sources) {
            if (isBlankWithReference(source)) {
                Id referenceId = source.ReferenceEntityItemId;
                OrderItem item = orderItems.get(
                    orderItemByDetail.containsKey(referenceId) ? orderItemByDetail.get(referenceId) : referenceId
                );
                if (item != null && String.isNotBlank(item.RLM_ConstraintEngineNodeStatus__c)) {
                    source.RLM_ConstraintEngineNodeStatus__c = item.RLM_ConstraintEngineNodeStatus__c;
                }
            }
        }
    }

    private static Boolean isBlankWithReference(AssetActionSource source) {
        return String.isBlank(source.RLM_ConstraintEngineNodeStatus__c) && source.ReferenceEntityItemId != null;
    }

    /** The actions of the lines that have no status yet; a status already on a line is kept. */
    private static Set<Id> actionsOfBlankLines(List<SObject> lines, SObjectField actionField) {
        Set<Id> actionIds = new Set<Id>();
        for (SObject line : lines) {
            Id actionId = (Id) line.get(actionField);
            if (actionId != null && String.isBlank((String) line.get(STATUS_FIELD))) {
                actionIds.add(actionId);
            }
        }
        return actionIds;
    }

    private static void stamp(List<SObject> lines, SObjectField actionField, Map<Id, Id> assetByAction) {
        if (assetByAction.isEmpty()) {
            return;
        }
        Map<Id, String> statusByAsset = statusByAsset(new Set<Id>(assetByAction.values()));
        for (SObject line : lines) {
            if (String.isBlank((String) line.get(STATUS_FIELD))) {
                String status = statusByAsset.get(assetByAction.get((Id) line.get(actionField)));
                if (status != null) {
                    line.put(STATUS_FIELD, status);
                }
            }
        }
    }

    @TestVisible
    private static Map<Id, String> statusByAsset(Set<Id> assetIds) {
        Map<Id, String> withAttributes = new Map<Id, String>();
        Map<Id, String> newest = new Map<Id, String>();
        if (testHistory != null) {
            collect(testHistory, withAttributes, newest);
        } else {
            // In chunks of 200 rows, so a long history is not held in the heap at once. A status is usually
            // well under 1 KB; the field allows 131,072 characters and SOQL can't filter on it, so every
            // row is read when any of these assets has no status that lists attributes.
            for (List<AssetActionSource> sources : [
                SELECT AssetAction.AssetId, RLM_ConstraintEngineNodeStatus__c
                FROM AssetActionSource
                WHERE AssetAction.AssetId IN :assetIds
                WITH SYSTEM_MODE
                ORDER BY AssetAction.ActionDate DESC NULLS LAST, CreatedDate DESC, Id DESC
            ]) {
                collect(sources, withAttributes, newest);
                if (withAttributes.size() == assetIds.size()) {
                    break;
                }
            }
        }
        newest.putAll(withAttributes);
        return newest;
    }

    /** Takes sources newest first: each asset's first status, and its first one that lists attributes. */
    private static void collect(
        List<AssetActionSource> sources, Map<Id, String> withAttributes, Map<Id, String> newest
    ) {
        for (AssetActionSource source : sources) {
            Id assetId = source.AssetAction.AssetId;
            String status = source.RLM_ConstraintEngineNodeStatus__c;
            if (String.isBlank(status) || withAttributes.containsKey(assetId)) {
                continue;
            }
            if (!newest.containsKey(assetId)) {
                newest.put(assetId, status);
            }
            if (listsAttributes(status)) {
                withAttributes.put(assetId, status);
            }
        }
    }

    private static Boolean listsAttributes(String status) {
        Object parsed;
        try {
            parsed = JSON.deserializeUntyped(status);
        } catch (JSONException e) {
            // Not a status this class can read, so it is only used when the asset has nothing better.
            return false;
        }
        Object attributes = parsed instanceof Map<String, Object>
            ? ((Map<String, Object>) parsed).get('attributes')
            : null;
        return attributes instanceof List<Object> && !((List<Object>) attributes).isEmpty();
    }
}
