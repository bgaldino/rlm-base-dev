// Creates the mock tax engine provider and its tax engine, or only the engine when the provider is there.
// With both there it changes nothing: they count by name and by their links (class, provider), and their other
// values are left as they are, because an org may have edited them. Any failure ends in an uncaught error,
// which fails the CumulusCI step. The provider is created by a request, which the platform commits at once: if the
// engine insert then fails, the step fails and the provider stays, and the next run creates only the engine.

// Define the variables for the endpoint
String baseUrl = URL.getOrgDomainUrl().toExternalForm();
String apiVersion = 'v68.0'; // Update to the correct API version as needed

// Query for the ApexClass with the name 'RLM_MockTaxAdapter' (no row is an uncaught error)
ApexClass mockTaxAdapterClass = [SELECT Id, Name FROM ApexClass WHERE Name = 'RLM_MockTaxAdapter' LIMIT 1];

// Query for the NamedCredential with the name 'RLM_MockTax' (no row is an uncaught error)
NamedCredential namedCredential = [SELECT Id, DeveloperName FROM NamedCredential WHERE DeveloperName = 'RLM_MockTax' LIMIT 1];

// What an earlier run left
List<TaxEngineProvider> providers = [SELECT Id, ApexAdapterId FROM TaxEngineProvider WHERE DeveloperName = :mockTaxAdapterClass.Name];
List<TaxEngine> engines = [SELECT Id, TaxEngineProviderId FROM TaxEngine WHERE TaxEngineName = :mockTaxAdapterClass.Name];
String taxEngineProviderId = providers.isEmpty() ? null : providers[0].Id;
if (!providers.isEmpty() && providers[0].ApexAdapterId != mockTaxAdapterClass.Id) {
    throw new IllegalArgumentException('The TaxEngineProvider RLM_MockTaxAdapter does not use the Apex class RLM_MockTaxAdapter.');
}
for (TaxEngine engine : engines) {
    if (providers.isEmpty() || engine.TaxEngineProviderId != providers[0].Id) {
        throw new IllegalArgumentException('The TaxEngine RLM_MockTaxAdapter does not use the TaxEngineProvider RLM_MockTaxAdapter.');
    }
}

if (providers.isEmpty()) {
    // Prepare the JSON payload for the TaxEngineProvider
    String taxEngineProviderPayload = JSON.serialize(new Map<String, Object>{
        'DeveloperName' => mockTaxAdapterClass.Name,
        'MasterLabel' => mockTaxAdapterClass.Name,
        'ApexAdapterId' => mockTaxAdapterClass.Id
    });
    
    // Create an HTTP request to create the TaxEngineProvider
    HttpRequest req = new HttpRequest();
    req.setEndpoint(baseUrl + '/services/data/' + apiVersion + '/sobjects/TaxEngineProvider/');
    req.setMethod('POST');
    req.setHeader('Authorization', 'Bearer ' + UserInfo.getSessionId());
    req.setHeader('Content-Type', 'application/json');
    req.setBody(taxEngineProviderPayload);
    
    // Send the request
    Http http = new Http();
    HttpResponse res = http.send(req);

    if (res.getStatusCode() != 201) {
        throw new CalloutException('Failed to create TaxEngineProvider: ' + res.getBody());
    }
    // Successfully created the TaxEngineProvider
    Map<String, Object> responseBody = (Map<String, Object>)JSON.deserializeUntyped(res.getBody());
    taxEngineProviderId = (String)responseBody.get('id');
    System.debug('Created TaxEngineProvider record with ID: ' + taxEngineProviderId);
}

if (engines.isEmpty()) {
    // Prepare the TaxEngine payload
    TaxEngine taxEngine = new TaxEngine();
    taxEngine.TaxEngineName = mockTaxAdapterClass.Name;
    taxEngine.MerchantCredentialId = namedCredential.Id;
    taxEngine.TaxEngineProviderId = taxEngineProviderId;
    taxEngine.SellerCode = 'Billing2';
    taxEngine.TaxEngineCity = 'San Francisco';
    taxEngine.TaxEngineCountry = 'United States';
    taxEngine.TaxEnginePostalCode = '94105';
    taxEngine.TaxEngineState = 'California';
    taxEngine.Status = 'Active';

    // Insert the TaxEngine record
    insert taxEngine;
    System.debug('Created TaxEngine record with ID: ' + taxEngine.Id);
}

if (!providers.isEmpty() && !engines.isEmpty()) {
    System.debug('The TaxEngineProvider and the TaxEngine are already there: nothing to do.');
}
