@isTest
private class RLM_DocGenCurrencyTransformTest {
    @isTest
    static void formatsNamedKeysAtAnyDepthAndKeepsTheRest() {
        RLM_DocGenCurrencyTransform.useSymbolForTest('$');
        String payload = '{"QuoteName":"Sample Quote","ListTotal":1250000,"relatedRecords":[{"Amount":1234.5,"ProductType":"Recurring"},{"Amount":10}]}';
        Map<String, Object> out = new Map<String, Object>();
        Boolean ok = new RLM_DocGenCurrencyTransform().invokeMethod('transformTokenData',
            new Map<String, Object>{ 'TokenData' => payload }, out);
        Assert.isTrue(ok);
        Map<String, Object> tree = (Map<String, Object>) JSON.deserializeUntyped((String) out.get('TokenData'));
        Assert.areEqual('Sample Quote', tree.get('QuoteName'));
        Assert.isTrue(((String) tree.get('ListTotal')).endsWith('1,250,000.00'), 'got ' + tree.get('ListTotal'));
        List<Object> rows = (List<Object>) tree.get('relatedRecords');
        Assert.isTrue(((String) ((Map<String, Object>) rows[0]).get('Amount')).endsWith('1,234.50'));
        Assert.areEqual('Recurring', ((Map<String, Object>) rows[0]).get('ProductType'));
        Assert.isTrue(((String) ((Map<String, Object>) rows[1]).get('Amount')).endsWith('10.00'));
    }

    @isTest
    static void rejectsUnknownMethodAndBadInput() {
        Map<String, Object> out = new Map<String, Object>();
        RLM_DocGenCurrencyTransform t = new RLM_DocGenCurrencyTransform();
        Assert.areEqual(false, t.invokeMethod('other', new Map<String, Object>{ 'TokenData' => '{}' }, out));
        Assert.areEqual(false, t.invokeMethod('transformTokenData', new Map<String, Object>(), out));
        Assert.areEqual(false, t.invokeMethod('transformTokenData', new Map<String, Object>{ 'TokenData' => '{bad' }, out));
    }
}
