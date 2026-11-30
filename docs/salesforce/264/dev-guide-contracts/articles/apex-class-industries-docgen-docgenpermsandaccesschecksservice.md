---
page_id: apex-class-industries-docgen-docgenpermsandaccesschecksservice
title: DocGenPermsAndAccessChecksService Class
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/apex-class-industries-docgen-docgenpermsandaccesschecksservice.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: apex-namespace-industries-docgen
legacy_page_id: apex_class_industries_docgen_DocGenPermsAndAccessChecksService.htm
fetched_at: 2026-11-29
---

# DocGenPermsAndAccessChecksService Class

The `DocGenPermsAndAccessChecksService` class contains methods to check permissions and settings related to document generation and integration features.

## Namespace

[industries_docgen](./apex-namespace-industries-docgen.md)

## Example

```
industries_docgen.DocGenPermsAndAccessChecksService.isDesigner(UserInfo.getOrganizationId(), userInfo.getUserId(), 'DocGenDesigner');
industries_docgen.DocGenPermsAndAccessChecksService.isRuntimeUser(UserInfo.getOrganizationId(), userInfo.getUserId(), 'DocGenRuntimeUser');
industries_docgen.DocGenPermsAndAccessChecksService.isRuntimeCCUser(UserInfo.getOrganizationId(), userInfo.getUserId(),'DocGenRuntimeCCUser');
```

This Apex code sample checks whether a user has specific docgen permissions.

- **[DocGenPermsAndAccessChecksService Methods](#docgenpermsandaccesschecksservice-methods)**

## DocGenPermsAndAccessChecksService Methods

The following are methods for `DocGenPermsAndAccessChecksService`.

- 

**[hasDocGenMetadataSetting(orgId, orgPreference)](#hasdocgenmetadatasettingorgid-orgpreference)**

Checks whether the DocGen metadata setting is enabled for the org (`true`) or not (`false`).

- 

**[hasDocGenOrgPerm(orgId, orgPermission)](#hasdocgenorgpermorgid-orgpermission)**

Checks whether the org has the DocGen permission (`true`) or not (`false`).

- 

**[hasMS365IntegrationSettingOrgPerm(orgId, orgPermission)](#hasms365integrationsettingorgpermorgid-orgpermission)**

Checks whether the org has a Microsoft 365 integration setting permission enabled (`true`) or not (`false`).

- 

**[hasOmnistudioOrgPerm(orgId, orgPermission)](#hasomnistudioorgpermorgid-orgpermission)**

Checks whether the org has Omnistudio permission enabled (`true`) or not (`false`).

- 

**[isDesigner(orgId, userId, userPerm)](#isdesignerorgid-userid-userperm)**

Checks whether the user has designer permissions enabled (`true`) or not (`false`).

- 

**[isRuntimeCCUser(orgId, userId, userPerm)](#isruntimeccuserorgid-userid-userperm)**

Checks whether the user has runtime customer community user permissions (`true`) or not (`false`).

- 

**[isRuntimeUser(orgId, userId, userPerm)](#isruntimeuserorgid-userid-userperm)**

Checks whether the user has runtime user permissions (`true`) or not (`false`).

### hasDocGenMetadataSetting(orgId, orgPreference)

Checks whether the DocGen metadata setting is enabled for the org (`true`) or not (`false`).

#### Signature

`public static Boolean hasDocGenMetadataSetting(String orgId, String orgPreference)`

#### Parameters

- ***orgId***: Type: String ID of the org.

- ***orgPreference***: Type: String Name of the DocGen metadata setting.

#### Return Value

Type: Boolean

### hasDocGenOrgPerm(orgId, orgPermission)

Checks whether the org has the DocGen permission (`true`) or not (`false`).

#### Signature

`public static Boolean hasDocGenOrgPerm(String orgId, String orgPermission)`

#### Parameters

- ***orgId***: Type: String ID of the org.

- ***orgPermission***: Type: String Name of the permission.

#### Return Value

Type: Boolean

### hasMS365IntegrationSettingOrgPerm(orgId, orgPermission)

Checks whether the org has a Microsoft 365 integration setting permission enabled (`true`) or not (`false`).

#### Signature

`public static Boolean hasMS365InetgrationSettingOrgPerm(String orgId, String orgPermission)`

#### Parameters

- ***orgId***: Type: String ID of the org.

- ***orgPermission***: Type: String Name of the permission.

#### Return Value

Type: Boolean

### hasOmnistudioOrgPerm(orgId, orgPermission)

Checks whether the org has Omnistudio permission enabled (`true`) or not (`false`).

#### Signature

`public static Boolean hasOmnistudioOrgPerm(String orgId, String orgPermission)`

#### Parameters

- ***orgId***: Type: String ID of the org.

- ***orgPermission***: Type: String Name of the Omnistudio permission.

#### Return Value

Type: Boolean

### isDesigner(orgId, userId, userPerm)

Checks whether the user has designer permissions enabled (`true`) or not (`false`).

#### Signature

`public static Boolean isDesigner(String orgId, String userId, String userPerm)`

#### Parameters

- ***orgId***: Type: String ID of the org.

- ***userId***: Type: String ID of the user.

- ***userPerm***: Type: String Name of the user permission to check for designer status.

#### Return Value

Type: Boolean

### isRuntimeCCUser(orgId, userId, userPerm)

Checks whether the user has runtime customer community user permissions (`true`) or not (`false`).

#### Signature

`public static Boolean isRuntimeCCUser(String orgId, String userId, String userPerm)`

#### Parameters

- ***orgId***: Type: String ID of the org.

- ***userId***: Type: String ID of the user.

- ***userPerm***: Type: String Name of the user permission to check for runtime customer community user status.

#### Return Value

Type: Boolean

### isRuntimeUser(orgId, userId, userPerm)

Checks whether the user has runtime user permissions (`true`) or not (`false`).

#### Signature

`public static Boolean isRuntimeUser(String orgId, String userId, String userPerm)`

#### Parameters

- ***orgId***: Type: String ID of the org.

- ***userId***: Type: String ID of the user.

- ***userPerm***: Type: String Name of the user permission to check for runtime user status.

#### Return Value

Type: Boolean

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/apex-class-industries-docgen-docgenpermsandaccesschecksservice.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
