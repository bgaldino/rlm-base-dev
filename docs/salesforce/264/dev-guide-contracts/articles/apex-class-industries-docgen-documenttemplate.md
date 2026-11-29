---
page_id: apex-class-industries-docgen-documenttemplate
title: DocumentTemplate Class
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/apex-class-industries-docgen-documenttemplate.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: apex-namespace-industries-docgen
legacy_page_id: apex_class_industries_docgen_DocumentTemplate.htm
fetched_at: 2026-11-29
---

# DocumentTemplate Class

The `DocumentTemplate` class provides methods to manage document generation templates.

## Namespace

[industries_docgen](./apex-namespace-industries-docgen.md)

## Example

```
System.Callable connect = (System.Callable) type.newInstance();
Map<String, Object> inputMap = new Map<String, Object>();
inputMap.put('documentTemplateId', templateId);
docTemplate = SObjectProxy.of(DocGenObjectMappings.getSObjectType(DocGenObjectMappings.DOCUMENT_TEMPLATE_STR).newSObject());
Map<String, Object> mapData = (Map<String, Object>)connect.Call('getNamespaceByDocumentTemplateId', inputMap);
```

This GET request retrieves the Namespace field from the DocumentTemplate entity, using the documentTemplate ID as input.

- **[DocumentTemplate Methods](#documenttemplate-methods)**

## DocumentTemplate Methods

The following are methods for `DocumentTemplate`.

- 

**[Call(methodName, inputMap)](#callmethodname-inputmap)**

Invokes a method with input parameters to manage document templates.

### Call(methodName, inputMap)

Invokes a method with input parameters to manage document templates.

#### Signature

`public Object Call(String methodName, Map<String,ANY> inputMap)`

#### Parameters

- ***methodName***: Type: String Name of the method to be called.

- ***inputMap***: Type: `Map<String,ANY>` Map that contains input parameters for the method that is called.

#### Return Value

Type: `Object`

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/apex-class-industries-docgen-documenttemplate.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
