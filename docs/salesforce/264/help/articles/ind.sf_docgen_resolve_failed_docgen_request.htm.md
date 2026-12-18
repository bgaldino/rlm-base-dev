---
article_id: ind.sf_docgen_resolve_failed_docgen_request.htm
title: Resolve a Failed Document Generation Request
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_resolve_failed_docgen_request.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_troubleshooting_ref.htm
fetched_at: 2026-12-17
---

# Resolve a Failed Document Generation Request

When your document generation process (DGP) request fails, Salesforce doesn't retry it automatically. Create a new record or clone the failed DocumentGenerationProcess record to generate the document.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Enterprise, Unlimited, and Developer Editions
Recovery Options

When a DGP request fails, choose the approach that matches your situation:

Create a new record: If you need to change the input before retrying, use the same source that created the original request such as, a trigger, Integration Procedure, Omniscript, Screen flow, or Apex.
Clone the failed record: The clone retains input values and is processed as a new request. Use this when you want to repeat the request without changing input.
Clone a Failed DocumentGenerationProcess Record

The values you must query when you clone depend on how the original request provided its input. Choose the option that matches the failed request. In each sample, replace <failed_DGP_record_Id> with the ID of the failed record. Each cloning sample uses dgpRecord.clone(false, false, false, false). For details, see SObject Methods in the Apex Reference Guide. Salesforce processes the cloned record as a new request.

NOTE If the failed DocumentGenerationProcess record contains fields beyond those shown in these samples, such as TOC, localization support, or other configurations, include those fields in your SELECT query when cloning. Query all fields that were populated in the original record to preserve the original configuration.
CLONE METHOD PARAMETER	SET TO	REASON
preserveId	false	Generate a new ID instead of overwriting the original
isDeepClone	false	Shallow clone is sufficient; DGP records have no child records
preserveReadonlyTimestamps	false	Reset CreatedDate and LastModifiedDate to the current time
preserveAutonumber	false	Generate a new autonumber instead of copying the original
Option 1: Document Template Input

Use this sample if the original request provided a document template.

String DGP_Id = '<failed_DGP_record_Id>';

DocumentGenerationProcess dgpRecord = [
    SELECT Id, ReferenceObject, Type, RequestText, DocGenApiVersionType,
           DocumentInputType, DocumentTemplateId, DataRaptorInput,
           DocGenAdditionalInput, DocGenAdditionalInputType
    FROM DocumentGenerationProcess
    WHERE Id = :DGP_Id
];

DocumentGenerationProcess cloned = dgpRecord.clone(false, false, false, false);
insert cloned;
Option 2: Token Data Sent Directly

Use this sample if the original request provided token data directly as a parameter.

String DGP_Id = '<failed_DGP_record_Id>';

DocumentGenerationProcess dgpRecord = [
    SELECT Id, ReferenceObject, Type, RequestText, DocGenApiVersionType, TokenData
    FROM DocumentGenerationProcess
    WHERE Id = :DGP_Id
];

DocumentGenerationProcess cloned = dgpRecord.clone(false, false, false, false);
insert cloned;
Option 3: Token Data JSON File

Use this sample if the original request provided a token data JSON file (TokenDataContentDocumentId).

String DGP_Id = '<failed_DGP_record_Id>';

DocumentGenerationProcess dgpRecord = [
    SELECT Id, ReferenceObject, Type, RequestText, DocGenApiVersionType,
           TokenDataContentDocumentId
    FROM DocumentGenerationProcess
    WHERE Id = :DGP_Id
];

DocumentGenerationProcess cloned = dgpRecord.clone(false, false, false, false);
insert cloned;

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_resolve_failed_docgen_request.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
