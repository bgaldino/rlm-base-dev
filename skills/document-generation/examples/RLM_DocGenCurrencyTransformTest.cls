@IsTest
private class RLM_DocGenCurrencyTransformTest {
    @IsTest
    static void formatsNamedKeysAtAnyDepthAndKeepsTheRest() {
        RLM_DocGenCurrencyTransform.useSymbolForTest('$');
        String payload = '{"QuoteName":"Sample Quote","ListTotalAmount":1250000,"relatedRecords":[{"Amount":1234.5,"ProductType":"Recurring"},{"Amount":10}]}';
        Map<String, Object> out = new Map<String, Object>();
        Boolean ok = new RLM_DocGenCurrencyTransform().invokeMethod('transformTokenData',
            new Map<String, Object>{ 'TokenData' => payload }, out);
        System.assert(ok);
        Map<String, Object> tree = (Map<String, Object>) JSON.deserializeUntyped((String) out.get('TokenData'));
        System.assertEquals('Sample Quote', tree.get('QuoteName'));
        System.assert(((String) tree.get('ListTotalAmount')).endsWith('1,250,000.00'), 'got ' + tree.get('ListTotalAmount'));
        List<Object> rows = (List<Object>) tree.get('relatedRecords');
        System.assert(((String) ((Map<String, Object>) rows[0]).get('Amount')).endsWith('1,234.50'));
        System.assertEquals('Recurring', ((Map<String, Object>) rows[0]).get('ProductType'));
        System.assert(((String) ((Map<String, Object>) rows[1]).get('Amount')).endsWith('10.00'));
    }

    @IsTest
    static void rejectsUnknownMethodAndBadInput() {
        Map<String, Object> out = new Map<String, Object>();
        RLM_DocGenCurrencyTransform t = new RLM_DocGenCurrencyTransform();
        System.assertEquals(false, t.invokeMethod('other', new Map<String, Object>{ 'TokenData' => '{}' }, out));
        System.assertEquals(false, t.invokeMethod('transformTokenData', new Map<String, Object>(), out));
        System.assertEquals(false, t.invokeMethod('transformTokenData', new Map<String, Object>{ 'TokenData' => '{bad' }, out));
    }
}
