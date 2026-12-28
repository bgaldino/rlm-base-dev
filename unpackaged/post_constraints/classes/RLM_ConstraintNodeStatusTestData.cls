/** Asset history for the node status tests. */
@IsTest
public with sharing class RLM_ConstraintNodeStatusTestData {

    /**
     * Whether this org lets a test insert asset history. The object reference says AssetAction can't be
     * edited, and on every 264 scratch org checked that holds the manufacturing licenses it was read-only,
     * for an administrator too; on those without them it could be inserted. The tests that insert real
     * rows return at once where it can't; the tests that use historyOf run on every org. So on such an org
     * no test fires RLM_AssetActionSourceTrigger: check it there by activating an order.
     */
    public static Boolean canInsertHistory() {
        return Schema.SObjectType.AssetAction.isCreateable() && Schema.SObjectType.AssetActionSource.isCreateable();
    }

    /** A status that lists one attribute. */
    public static String listing(String attributeName) {
        return '{"cfgStatus":"User","attributes":[{"attributeName":"' + attributeName + '","cfgStatus":"User"}]}';
    }

    /** Unsaved sources of one asset, for RLM_ConstraintNodeStatusHandler.testHistory: newest first, as its query returns them. */
    public static List<AssetActionSource> historyOf(Id assetId, List<String> newestFirst) {
        List<Object> rows = new List<Object>();
        for (String status : newestFirst) {
            rows.add(new Map<String, Object>{
                'attributes' => new Map<String, Object>{ 'type' => 'AssetActionSource' },
                'AssetAction' => new Map<String, Object>{
                    'attributes' => new Map<String, Object>{ 'type' => 'AssetAction' }, 'AssetId' => assetId
                },
                'RLM_ConstraintEngineNodeStatus__c' => status
            });
        }
        return (List<AssetActionSource>) JSON.deserialize(JSON.serialize(rows), List<AssetActionSource>.class);
    }

    /** An unsaved source made from this order product or detail row. */
    public static AssetActionSource sourceFrom(Id referenceId, String status) {
        return (AssetActionSource) JSON.deserialize(JSON.serialize(new Map<String, Object>{
            'attributes' => new Map<String, Object>{ 'type' => 'AssetActionSource' },
            'ReferenceEntityItemId' => referenceId,
            'RLM_ConstraintEngineNodeStatus__c' => status
        }), AssetActionSource.class);
    }

    public static Asset newAsset(Id accountId, Id productId) {
        Asset a = new Asset(Name = 'RLM Node Status Asset', AccountId = accountId, Product2Id = productId);
        insert a;
        return a;
    }
}
