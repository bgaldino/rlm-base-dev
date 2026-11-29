---
page_id: apex-interface-industries-clm-openinterface
title: OpenInterface Interface
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/apex-interface-industries-clm-openinterface.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: apex-namespace-industries-clm
legacy_page_id: apex_interface_industries_clm_OpenInterface.htm
fetched_at: 2026-11-29
---

# OpenInterface Interface

The `OpenInterface` provides user the capability to provide custom logic for task permitted by Salesforce.

## Namespace

[industries_clm](./apex-namespace-industries-clm.md)

- 

**[OpenInterface Methods](#openinterface-methods)**

- 

**[OpenInterface Example Implementation](#openinterface-example-implementation)**

## OpenInterface Methods

The following are methods for `OpenInterface`.

- 

**[invokeMethod(var1, var2, var3)](#invokemethodvar1-var2-var3)**

Invokes method based on the use-case.

### invokeMethod(var1, var2, var3)

Invokes method based on the use-case.

#### Signature

`public Boolean invokeMethod(String var1, Map<String,Object> var2, Map<String,Object> var3)`

#### Parameters

***var1***

Type: String

Contains the name of the method that is supposed to be implemented from invoke method.

***var2***

Type: Map<String,ANY>

Contains the inputs as per the use-case.

***var3***

Type: Map<String,ANY>

Returns the output as per the use-case.

#### Return Value

Type: Boolean

true or false

## OpenInterface Example Implementation

This is an example implementation of the `industries_clm.OpenInterface` interface.

```
global class TestTF implements industries_clm.OpenInterface {
public Boolean invokeMethod(String methodName, Map<String, Object> request, Map<String, Object> outMap) {
Boolean success = true;
if (methodName == 'getDocumentTemplateList') {
getTemplateList(request, outMap);
}
return success;
} 
 
private void getTemplateList(Map < String, Object > inputMap, Map < String, Object > outMap) {
String contractId = (String) inputMap.get('contractId');
String usageType = (String) inputMap.get('usageType');
String billingCountry;
List<Contract> contractList = [SELECT BillingCountry, Id FROM Contract where Id = :contractId];
if(!contractList.isEmpty()) {
Contract contract = contractList.get(0);
billingCountry = contract.BillingCountry != null ? contract.BillingCountry : '';
}
List<DocumentTemplate> templist;
String objName = 'DocumentTemplate';
try {
if(billingCountry.equalsIgnoreCase('India')) {
templist = [select id, isActive, name, type, versionNumber from DocumentTemplate where IsActive=true and Type = 'MicrosoftWord' and Name like '%APAC%'
order by Name];
} else {
templist = [select id, isActive, name, type, versionNumber from DocumentTemplate where IsActive=true and Type = 'MicrosoftWord' order by Name];
}
} catch (Exception e) {
throw e;
}
if (tempList != null && tempList.size() > 0) {
outMap.put('documentTemplateList', tempList);
}
}
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/apex-interface-industries-clm-openinterface.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
