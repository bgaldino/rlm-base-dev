// Mock Apex provider for Dynamic Revenue Orchestrator callout steps. It answers inside the org: it makes no
// callout and sends nothing anywhere. It returns success (response code 200) unless the provider attribute
// Simulate_Failure is true, when it returns failure (response code 500). Simulate_Failure is set on the
// provider definition (shipped as false in post_integrations; a redeploy resets it), so it applies to every
// step that uses that definition.
global with sharing class DFOApexMockService implements industriesintegrationfwk.ProcessIntegrationProviderAdvanced {

    private static final String SIMULATE_FAILURE = 'Simulate_Failure';
    private static final String FAILURE_MESSAGE = 'Internal Error - 500.';

    // The mock does not use it. It stays declared so that a definition made earlier with this attribute still
    // matches its class.
    private static final industriesintegrationfwk.ApexProviderAttr NAMED_CRED_ATTR = new industriesintegrationfwk.ApexProviderAttr('Named Credential',
    'Named_Credential', 'BillingSystemNC', true, 'String');

    private static final industriesintegrationfwk.ApexProviderAttr SIMULATE_FAILURE_ATTR = new industriesintegrationfwk.ApexProviderAttr('Simulate Failure',
    SIMULATE_FAILURE, 'false', false, 'String');

    /**
     * @param requestGuid                 Request GUID provided by the client
     * @param inputRecordId               Input Record ID provided by the client
     * @param payload                     Payload to be passed to the Provider Class
     * @param attributes                  Map of config attributes, keyed by attribute developer name
     * @param httpProvider                The framework's HTTP provider; not used, because the mock sends nothing
     * @return IntegrationCalloutResponse Response sent to the client
    */
    global static industriesintegrationfwk.IntegrationCalloutResponse executeCallout(String requestGuid, String inputRecordId, String payload, Map<String, Object> attributes,
    industriesintegrationfwk.HttpBaseProvider httpProvider) {
        return buildResponse(attributes);
    }

    // The step's result: success with response code 200, or, when Simulate_Failure is true, failure
    // with response code 500 and an error message.
    @TestVisible
    private static industriesintegrationfwk.IntegrationCalloutResponse buildResponse(Map<String, Object> attributes) {
        industriesintegrationfwk.IntegrationCalloutResponse integrationCalloutResponse;
        if (simulateFailure(attributes)) {
            integrationCalloutResponse = new industriesintegrationfwk.IntegrationCalloutResponse(false);
            integrationCalloutResponse.setResponseCode(500);
            integrationCalloutResponse.setErrorMessage(FAILURE_MESSAGE);
        } else {
            integrationCalloutResponse = new industriesintegrationfwk.IntegrationCalloutResponse(true);
            integrationCalloutResponse.setResponseCode(200);
        }
        return integrationCalloutResponse;
    }

    // True only when Simulate_Failure reads "true" (any case, surrounding spaces ignored; a Boolean true
    // reads the same). Missing, blank or any other value means success.
    @TestVisible
    private static Boolean simulateFailure(Map<String, Object> attributes) {
        Object value = attributes == null ? null : attributes.get(SIMULATE_FAILURE);
        return value != null && String.valueOf(value).trim().equalsIgnoreCase('true');
    }

    global static List<industriesintegrationfwk.ApexProviderAttr> getProviderAttributes() {
        List<industriesintegrationfwk.ApexProviderAttr> defaults = new List<industriesintegrationfwk.ApexProviderAttr>();
        defaults.add(NAMED_CRED_ATTR);
        defaults.add(SIMULATE_FAILURE_ATTR);
        return defaults;
    }

}
