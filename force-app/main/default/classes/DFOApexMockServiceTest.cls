/**
 * The mock must answer inside the org. The tests call executeCallout without an HTTP provider, so a send
 * through the framework's provider throws, and with a recorder set by Test.setMock, so a send through
 * System.Http is counted.
 */
@IsTest
private class DFOApexMockServiceTest {

    @IsTest
    static void providerDeclaresTheNamedCredentialAndTheFailureToggle() {
        List<industriesintegrationfwk.ApexProviderAttr> attrs = DFOApexMockService.getProviderAttributes();

        Assert.areEqual(2, attrs.size(), 'The named credential and the failure toggle are declared');
        industriesintegrationfwk.ApexProviderAttr cred = attrs[0];
        Assert.areEqual('Named_Credential', cred.getDeveloperName(), 'The first attribute is the named credential');
        Assert.areEqual('BillingSystemNC', cred.getDefaultValue(), 'It defaults to the billing named credential');
        Assert.isTrue(cred.getIsRequired(), 'The named credential is required');
        industriesintegrationfwk.ApexProviderAttr toggle = attrs[1];
        Assert.areEqual('Simulate_Failure', toggle.getDeveloperName(), 'The second attribute is the failure toggle');
        Assert.areEqual('false', toggle.getDefaultValue(), 'The toggle\'s declared default is false');
        Assert.areEqual('String', toggle.getDataType(), 'The toggle is a String attribute');
        Assert.isFalse(toggle.getIsRequired(), 'The toggle is optional');
    }

    // Counts the requests that code under test sends through System.Http.
    private class SendRecorder implements HttpCalloutMock {
        private Integer sends = 0;

        public HttpResponse respond(HttpRequest request) {
            sends++;
            HttpResponse response = new HttpResponse();
            response.setStatusCode(200);
            return response;
        }
    }

    // Runs the provider the way DRO does and fails if it sends anything.
    private static industriesintegrationfwk.IntegrationCalloutResponse executeWithoutSending(Map<String, Object> attributes) {
        SendRecorder recorder = new SendRecorder();
        Test.setMock(HttpCalloutMock.class, recorder);

        Test.startTest();
        industriesintegrationfwk.IntegrationCalloutResponse response =
            DFOApexMockService.executeCallout('guid-1', 'record-1', 'payload-1', attributes, null);
        Integer callouts = Limits.getCallouts();
        Test.stopTest();

        Assert.areEqual(0, recorder.sends, 'The mock sends no request');
        Assert.areEqual(0, callouts, 'The mock makes no callout');
        return response;
    }

    @IsTest
    static void executeCallout_succeedsWithoutSending() {
        industriesintegrationfwk.IntegrationCalloutResponse response =
            executeWithoutSending(new Map<String, Object>{ 'Simulate_Failure' => 'false' });

        Assert.isTrue(response.isSuccess(), 'The step succeeds');
        Assert.areEqual(200, response.getResponseCode(), 'Success carries response code 200');
        Assert.isNull(response.getErrorMessage(), 'Success carries no error message');
    }

    @IsTest
    static void executeCallout_simulatesAFailureWithoutSending() {
        industriesintegrationfwk.IntegrationCalloutResponse response =
            executeWithoutSending(new Map<String, Object>{ 'Simulate_Failure' => 'true' });

        Assert.isFalse(response.isSuccess(), 'The step fails when the toggle is on');
        Assert.areEqual(500, response.getResponseCode(), 'Failure carries response code 500');
        Assert.areEqual('Internal Error - 500.', response.getErrorMessage(), 'Failure carries the error message');
    }

    @IsTest
    static void buildResponse_succeedsByDefault() {
        for (Map<String, Object> attributes : new List<Map<String, Object>>{
            null,
            new Map<String, Object>(),
            new Map<String, Object>{ 'Named_Credential' => 'BillingSystemNC' },
            new Map<String, Object>{ 'Simulate_Failure' => 'false' }
        }) {
            industriesintegrationfwk.IntegrationCalloutResponse response = DFOApexMockService.buildResponse(attributes);
            Assert.isTrue(response.isSuccess(), 'The step succeeds for ' + attributes);
            Assert.areEqual(200, response.getResponseCode(), 'Success carries response code 200 for ' + attributes);
            Assert.isNull(response.getErrorMessage(), 'Success carries no error message for ' + attributes);
        }
    }

    @IsTest
    static void buildResponse_failsWhenSimulateFailureIsTrue() {
        for (Object value : new List<Object>{ 'true', ' TRUE ', true }) {
            industriesintegrationfwk.IntegrationCalloutResponse response = DFOApexMockService.buildResponse(
                new Map<String, Object>{ 'Simulate_Failure' => value });

            Assert.isFalse(response.isSuccess(), 'The step fails when the toggle is on: ' + value);
            Assert.areEqual(500, response.getResponseCode(), 'Failure carries response code 500: ' + value);
            Assert.areEqual('Internal Error - 500.', response.getErrorMessage(), 'Failure carries the error message: ' + value);
        }
    }

    @IsTest
    static void simulateFailure_readsTrueInAnyCaseOrAsABoolean() {
        for (Object value : new List<Object>{ 'true', 'TRUE', ' True ', true }) {
            Assert.isTrue(DFOApexMockService.simulateFailure(new Map<String, Object>{ 'Simulate_Failure' => value }),
                'Read as on: ' + value);
        }
        for (Object value : new List<Object>{ 'false', 'untrue', 't', 'trueish', 'on', 'yes', '1', '', null, false, 1 }) {
            Assert.isFalse(DFOApexMockService.simulateFailure(new Map<String, Object>{ 'Simulate_Failure' => value }),
                'Read as off: ' + value);
        }
    }
}
