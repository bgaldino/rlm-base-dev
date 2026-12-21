/**
 * DocGen Context Service transform plug-in: formats chosen token values as currency text.
 *
 * Contract (Help: ind.sf_docgen_transform_plugin_req_parameters): DocGen calls
 * invokeMethod('transformTokenData') with the token JSON as a STRING under 'TokenData' and
 * expects valid JSON as a STRING under the same key. The class runs after any DPE transform.
 *
 * Unlike the Help sample, this returns the WHOLE tree with only the named keys rewritten
 * (the sample returned only the formatted keys), recurses through nested maps and lists, and
 * accepts any JSON number type.
 */
global with sharing class RLM_DocGenCurrencyTransform implements ind_docgen_api.OpenInterface {

    // Token names (JSON keys) to format. Matched case-sensitively at any depth.
    @TestVisible private static final Set<String> CURRENCY_KEYS = new Set<String>{
        'TargetAmount', 'Amount', 'AnnualRevenue', 'GrandTotal', 'NetTotalPrice'
    };

    private static String symbol;

    @TestVisible
    private static void useSymbolForTest(String s) {
        symbol = s;
    }

    global Boolean invokeMethod(String methodName, Map<String, Object> inputMap, Map<String, Object> outMap) {
        if (methodName != 'transformTokenData' || inputMap == null || !(inputMap.get('TokenData') instanceof String)) {
            return false;
        }
        try {
            Object tree = JSON.deserializeUntyped((String) inputMap.get('TokenData'));
            outMap.put('TokenData', JSON.serialize(walk(tree)));
            return true;
        } catch (Exception e) {
            System.debug(LoggingLevel.ERROR, 'RLM_DocGenCurrencyTransform failed: ' + e.getMessage());
            return false;
        }
    }

    private static Object walk(Object node) {
        if (node instanceof Map<String, Object>) {
            Map<String, Object> m = (Map<String, Object>) node;
            for (String k : new List<String>(m.keySet())) {
                Object v = m.get(k);
                if (CURRENCY_KEYS.contains(k) && (v instanceof Decimal || v instanceof Integer
                        || v instanceof Long || v instanceof Double)) {
                    m.put(k, formatAsCurrency(Decimal.valueOf(String.valueOf(v))));
                } else {
                    m.put(k, walk(v));
                }
            }
        } else if (node instanceof List<Object>) {
            List<Object> l = (List<Object>) node;
            for (Integer i = 0; i < l.size(); i++) {
                l[i] = walk(l[i]);
            }
        }
        return node;
    }

    @TestVisible
    private static String formatAsCurrency(Decimal value) {
        if (value == null) {
            return '';
        }
        if (symbol == null) {
            try {
                symbol = ConnectApi.Organization.getSettings().userSettings.currencySymbol;
            } catch (Exception e) {
                // ConnectApi is unavailable in some contexts (e.g. tests); fall back to the ISO code.
                symbol = UserInfo.getDefaultCurrency() + ' ';
            }
            // currencySymbol is null for some orgs/users; never print "null".
            if (String.isBlank(symbol)) {
                symbol = UserInfo.getDefaultCurrency() + ' ';
            }
        }
        String text = value.setScale(2, RoundingMode.HALF_UP).format();
        String sep = Decimal.valueOf('1.1').format().substring(1, 2);
        Integer at = text.lastIndexOf(sep);
        if (at < 0) {
            text += sep + '00';
        } else if (text.length() - at - 1 == 1) {
            text += '0';
        }
        return symbol + text;
    }
}
