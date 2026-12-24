# Headless Org Operations — snippets

Detail for [SKILL.md](../SKILL.md). Every block is a complete anonymous-Apex run and uses only standard objects,
setup objects, and the repo's `RLM_DecisionTableManagerController` and `RLM_Refresh_Decision_Tables_Bulk`
flow (which a repo-built org carries). Anonymous Apex cannot declare methods, so the snippets are straight
line. Run each on one org, read the `ERROR`-level lines, then fan out. Output lines start with a fixed
prefix so a fleet report can be filtered with `grep`.

Tags: [Repo: path] a file in this repo; [Help: article] and [Dev guide: page] a documentation source;
[Measured: date, release, org shape] a live measurement with its release; [inferred] reasoned or recorded
without a release, not run; [Open: check] unsettled.

## Contents

- [Discovery snippet](#discovery-snippet)
- [1. Refresh all Active sObject-backed decision tables](#1-refresh-all-active-sobject-backed-decision-tables)
- [2. Set the System Administrator default app](#2-set-the-system-administrator-default-app)
- [3. Enable Einstein and Agentforce platform; assign the scriptable Coworker permissions](#3-enable-einstein-and-agentforce-platform-assign-the-scriptable-coworker-permissions)
- [Through a Salesforce MCP Server connector](#through-a-salesforce-mcp-server-connector)

## Discovery snippet

Prints what the org has, so the operation can be chosen and the snapshot in SKILL.md checked.

```apex
List<String> dtNames = new List<String>();
for (DecisionTable dt : [
    SELECT DeveloperName FROM DecisionTable
    WHERE Status = 'Active' AND DataSourceType IN ('SingleSobject', 'MultipleSobjects')
    WITH USER_MODE
]) {
    dtNames.add(dt.DeveloperName);
}
System.debug(LoggingLevel.ERROR, 'DISCOVER decisionTables=' + dtNames.size());

List<String> apps = new List<String>();
for (AppDefinition ad : [
    SELECT DeveloperName, DurableId FROM AppDefinition
    WHERE DeveloperName = 'RLM_Revenue_Cloud' OR DeveloperName LIKE '%QBranch%'
]) {
    apps.add(ad.DeveloperName + '=' + ad.DurableId);
}
System.debug(LoggingLevel.ERROR, 'DISCOVER apps=' + String.join(apps, ','));

List<String> psls = new List<String>();
for (PermissionSetLicense p : [
    SELECT DeveloperName, TotalLicenses, UsedLicenses FROM PermissionSetLicense
    WHERE DeveloperName LIKE 'AISearch%' OR DeveloperName LIKE 'Einstein%'
]) {
    psls.add(p.DeveloperName + ':' + p.UsedLicenses + '/' + p.TotalLicenses);
}
System.debug(LoggingLevel.ERROR, 'DISCOVER psl=' + String.join(psls, ','));

List<String> perms = new List<String>();
for (PermissionSet ps : [
    SELECT Name FROM PermissionSet WHERE Name LIKE 'AISearch%' OR Name = 'Access_Ai_Search'
]) {
    perms.add(ps.Name);
}
for (PermissionSetGroup g : [
    SELECT DeveloperName, Status FROM PermissionSetGroup WHERE DeveloperName = 'Access_Ai_Search'
]) {
    perms.add('PSG:' + g.DeveloperName + ':' + g.Status);
}
System.debug(LoggingLevel.ERROR, 'DISCOVER perms=' + String.join(perms, ','));
```

The `LIKE '%QBranch%'` filter is [inferred]: it looks for a legacy app by name pattern so the output shows it,
and an org without one just prints nothing for it.

Equivalent from a CLI runner:
`sf data query -q "SELECT DeveloperName, DurableId FROM AppDefinition"
--target-org <sf_alias_or_username>`; add `--use-tooling-api` when a setup object answers only on Tooling
[Repo: skills/decision-tables/references/discovery.md].

## 1. Refresh all Active sObject-backed decision tables

Mechanism and rules: [decision-tables](../../decision-tables/SKILL.md). Apex cannot call the refresh action, so
the snippet starts the controller, which starts `RLM_Refresh_Decision_Tables_Bulk`
[Repo: unpackaged/post_build_support/classes/RLM_DecisionTableManagerController.cls]. Only `SingleSobject` and
`MultipleSobjects` tables are chosen; CSV tables have no source rows to resync. Incremental is passed `false`:
the flag `IsIncrementalSyncEnabled` is not consulted on Release 264 and the platform may choose the refresh
type itself [Repo: skills/decision-tables/references/lifecycle-and-refresh.md].

Read the dry-run output (`DTREFRESH dryRun`) on one org first, then set `dryRun` to false. `maxTables` caps one
run so it stays inside the hourly pool; the rest are logged, not requested. To work through more tables than the
cap, set `since` to the operation's start and keep that value for every run: tables refreshed since then are
skipped, so each run takes the next batch. Run the verify below between runs and wait for `notYet` to stop
shrinking; a table still queued from the last run is otherwise requested again.

```apex
Boolean dryRun = true;     // true: log names and count only; set false after reading the output
Integer maxTables = 40;    // cap per run; lower it (for example 5) for the first live run
Datetime since = null;     // null requests from the first table; else the operation start, same every run,
                           // e.g. Datetime.newInstanceGmt(2026, 12, 8, 17, 0, 0), in GMT; never Datetime.now()
Integer skipped = 0;
List<String> names = new List<String>();
for (DecisionTable dt : [
    SELECT DeveloperName, LastSyncDate, LastIncrementalSyncDate FROM DecisionTable
    WHERE Status = 'Active' AND DataSourceType IN ('SingleSobject', 'MultipleSobjects')
    WITH USER_MODE ORDER BY DeveloperName
]) {
    Datetime latest = dt.LastSyncDate;
    if (dt.LastIncrementalSyncDate != null && (latest == null || dt.LastIncrementalSyncDate > latest)) {
        latest = dt.LastIncrementalSyncDate;
    }
    if (since != null && latest != null && latest >= since) {
        skipped++;         // already refreshed in this operation
    } else if (names.size() < maxTables) {
        names.add(dt.DeveloperName);
    } else {
        System.debug(LoggingLevel.ERROR, 'DTREFRESH over cap, not requested: ' + dt.DeveloperName);
    }
}
if (dryRun) {
    System.debug(LoggingLevel.ERROR, 'DTREFRESH dryRun count=' + names.size() + ' skipped=' + skipped
        + ' names=' + String.join(names, ','));
} else if (names.isEmpty()) {
    System.debug(LoggingLevel.ERROR, 'DTREFRESH nothing to request; skipped=' + skipped);
} else {
    RLM_DecisionTableManagerController.RefreshResult r =
        RLM_DecisionTableManagerController.refreshTables(names, false);
    System.debug(LoggingLevel.ERROR, 'DTREFRESH requested=' + names.size()
        + ' queued=' + r.queuedCount + ' failed=' + r.failedCount
        + ' unknown=' + r.unknownApiNames.size()
        + (r.errorMessage == null ? '' : ' error=' + r.errorMessage));
    if (!r.failedApiNames.isEmpty()) {
        System.debug(LoggingLevel.ERROR, 'DTREFRESH failedNames=' + String.join(r.failedApiNames, ','));
    }
}
```

If the class is absent the whole snippet fails to compile on that org: treat a compile error naming
`RLM_DecisionTableManagerController` as "not a repo-built org", not as a refresh failure.

**Queued is not completed.** `queuedCount` is acceptance. Wait, then verify; freshness is the later of
`LastSyncDate` and `LastIncrementalSyncDate`, because a full request can run as incremental and move only the
second [Repo: skills/decision-tables/references/lifecycle-and-refresh.md]. Set `since` to the same operation start
as the refresh snippet, in GMT; write that start down at the first run, even when the refresh snippet used
`null`.

```apex
Datetime since = null;     // required: the operation start (GMT) used by the refresh snippet
if (since == null) {
    System.debug(LoggingLevel.ERROR, 'DTVERIFY stopped: set since to the operation start');
    return;
}
Integer total = 0;
Integer fresh = 0;
List<String> notYet = new List<String>();
List<String> failed = new List<String>();   // RefreshStatus = 'Failed'
List<String> warned = new List<String>();   // RefreshStatus = 'CompletedWithWarnings'
for (DecisionTable dt : [
    SELECT DeveloperName, RefreshStatus, RefreshFailureReason, LastSyncDate, LastIncrementalSyncDate
    FROM DecisionTable
    WHERE Status = 'Active' AND DataSourceType IN ('SingleSobject', 'MultipleSobjects')
    WITH USER_MODE
]) {
    total++;
    Datetime latest = dt.LastSyncDate;
    if (dt.LastIncrementalSyncDate != null && (latest == null || dt.LastIncrementalSyncDate > latest)) {
        latest = dt.LastIncrementalSyncDate;
    }
    if (latest != null && latest >= since) {
        fresh++;
    } else {
        notYet.add(dt.DeveloperName);
    }
    if (dt.RefreshStatus == 'Failed') {
        failed.add(dt.DeveloperName);
    } else if (dt.RefreshStatus == 'CompletedWithWarnings') {
        warned.add(dt.DeveloperName);
    }
}
System.debug(LoggingLevel.ERROR, 'DTVERIFY total=' + total + ' refreshedSince=' + fresh
    + ' notYet=' + String.join(notYet, ',') + ' failed=' + String.join(failed, ',')
    + ' warned=' + String.join(warned, ','));
```

Re-run the verify until `notYet` is empty, for up to about 10 minutes after a run (between batched runs, `notYet` that stops shrinking is the cue for the next run); `failed` and `warned` list every Active table, including ones not requested yet that keep an earlier status, so read only the names this operation's `DTREFRESH` runs requested: a requested name in `failed` once it has left `notYet`, or still in `failed` at the limit, is a failure, and so is `notYet` still listing tables at the limit when all are requested. A requested name in `warned` finished but is not a pass: report its `RefreshFailureReason`. `RefreshStatus` and `RefreshFailureReason` only
speak for a table whose refresh was accepted, so a table that never queued shows only through `notYet` [Repo:
skills/decision-tables/references/build-refresh-tasks.md]. A table that stays in `notYet` after the hourly pool
resets, after a run that requested it, was probably rejected for the pool: see the pool note in SKILL.md.
Tables over the cap stay in `notYet` until a later run (same `since`) requests them. A table that stays in
`notYet` after it was requested also keeps a slot in every later batch, and the list is sorted by name, so a
few such tables can fill the cap and stall the run: fix them before going on. Raise `maxTables` only after a
capped run shows the pool accepts that many.
[Open: refresh past the pool; run with `maxTables` 5, then 20, read `DTVERIFY` and `failedNames` after each
wait, and note whether the extra tables are rejected, deferred or accepted]

## 2. Set the System Administrator default app

Two separate things, in this order:

1. **The profile default** is Metadata, not DML. The template ships it as `applicationVisibilities` with
   `default` and `visible` true for the Revenue Cloud app on Profile `Admin`
   [Repo: templates/profiles/base/Admin.profile-meta.xml]. A sparse SOAP `updateMetadata` should change only
   that entry [inferred, not run].
2. **The last-used app** of existing users is the `UserAppInfo` row, which overrides the profile default
   until it is updated or the user logs in again [inferred; recorded 2026-09-13 on an event org built by this
   repo, release not recorded]. Its `AppDefinitionId` takes
   `AppDefinition.DurableId`, never `AppMenuItem.ApplicationId`.

```apex
Boolean dryRun = true;  // true: log what would change, skip the profile write and the update
String appName = 'RLM_Revenue_Cloud';
List<AppDefinition> defs = [SELECT DurableId FROM AppDefinition WHERE DeveloperName = :appName LIMIT 1];
if (defs.isEmpty()) {
    System.debug(LoggingLevel.ERROR, 'DEFAULTAPP WARN app ' + appName + ' not found; nothing changed');
} else if (dryRun) {
    String appIdDry = defs[0].DurableId;
    Set<Id> adminIdsDry = new Map<Id, User>([
        SELECT Id FROM User
        WHERE IsActive = true AND Profile.PermissionsModifyAllData = true
        AND Profile.PermissionsCustomizeApplication = true
    ]).keySet();
    Integer toMove = [
        SELECT COUNT() FROM UserAppInfo WHERE UserId IN :adminIdsDry AND AppDefinitionId != :appIdDry
    ];
    System.debug(LoggingLevel.ERROR, 'DEFAULTAPP dryRun admins=' + adminIdsDry.size()
        + ' lastUsedRowsToMove=' + toMove + '; profile not written');
} else {
    String body =
        '<?xml version="1.0" encoding="UTF-8"?>'
        + '<env:Envelope xmlns:env="http://schemas.xmlsoap.org/soap/envelope/"'
        + ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
        + ' xmlns:m="http://soap.sforce.com/2006/04/metadata">'
        + '<env:Header><m:SessionHeader><m:sessionId>' + UserInfo.getSessionId()
        + '</m:sessionId></m:SessionHeader></env:Header>'
        + '<env:Body><m:updateMetadata><m:metadata xsi:type="m:Profile">'
        + '<m:fullName>Admin</m:fullName>'
        + '<m:applicationVisibilities><m:application>' + appName + '</m:application>'
        + '<m:default>true</m:default><m:visible>true</m:visible></m:applicationVisibilities>'
        + '</m:metadata></m:updateMetadata></env:Body></env:Envelope>';
    HttpRequest req = new HttpRequest();
    req.setEndpoint(URL.getOrgDomainUrl().toExternalForm() + '/services/Soap/m/68.0');
    req.setMethod('POST');
    req.setHeader('Content-Type', 'text/xml; charset=UTF-8');
    req.setHeader('SOAPAction', '""');
    req.setBody(body);
    req.setTimeout(60000);
    HttpResponse res = new Http().send(req);
    Boolean ok = res.getStatusCode() == 200 && res.getBody().contains('<success>true</success>');
    System.debug(LoggingLevel.ERROR, 'DEFAULTAPP profile ok=' + ok + ' http=' + res.getStatusCode());
    if (!ok) {
        System.debug(LoggingLevel.ERROR, 'DEFAULTAPP profileBody=' + res.getBody().left(500));
    }

    // Callout is done; DML only now. Move the last-used app of administrators who have a row.
    // Admin = a profile with Modify All Data and Customize Application (not the locale-dependent label).
    String appId = defs[0].DurableId;
    Set<Id> adminIds = new Map<Id, User>([
        SELECT Id FROM User
        WHERE IsActive = true AND Profile.PermissionsModifyAllData = true
        AND Profile.PermissionsCustomizeApplication = true
    ]).keySet();
    List<UserAppInfo> rows = [
        SELECT Id, AppDefinitionId FROM UserAppInfo
        WHERE UserId IN :adminIds AND AppDefinitionId != :appId
    ];
    for (UserAppInfo row : rows) {
        row.AppDefinitionId = appId;
    }
    List<Database.SaveResult> results = Database.update(rows, false);
    Integer bad = 0;
    for (Database.SaveResult sr : results) {
        if (!sr.isSuccess()) {
            bad++;
        }
    }
    System.debug(LoggingLevel.ERROR, 'DEFAULTAPP lastUsed rows=' + rows.size() + ' failed=' + bad);
}
```

Notes:

- The whole operation is idempotent: the profile write sets the same values, and the `UserAppInfo` query
  excludes rows already on the app.
- A user with no `UserAppInfo` row picks up the profile default at the next login, and a user already in a
  session keeps the app until then. [inferred]
- The snippet does not touch a legacy app. If a task needs another app made non-default, resolve it from
  `AppMenuItem` by label (never by a hardcoded API name) and send a second sparse `applicationVisibilities`
  entry with `default` false; skip it when the org has no such app.
- The Profile `fullName` of the System Administrator profile is `Admin`. The `User` filter matches on the
  Modify All Data and Customize Application permissions, since `Profile.Name` is a locale-dependent label;
  this also matches any custom profile holding both, so read the count first.
- The `UserAppInfo` query uses a `UserId IN :set` bind built from a prior query, not a semi-join, so the
  SOQL is valid without relying on a subquery over `UserAppInfo`.
- `sf` alternative: retrieve `Profile:Admin`, edit the `applicationVisibilities` entry, deploy it with the
  sparse manifest [Repo: templates/profiles/base/Admin.profile-meta.xml].
  [Open: before the profile write, retrieve `Profile:Admin` as the rollback copy, run the snippet on one org
  and read `DEFAULTAPP profile ok=` and the HTTP status (a Remote Site error blocks it);
  whether `UserAppInfo` rows exist for every Administrator on a fresh org, and a re-measure of the
  login behaviour on the active release]

## 3. Enable Einstein and Agentforce platform; assign the scriptable Coworker permissions

Split into what a script can do and what only the UI can.

**Scriptable, in this order** [Help: Metadata API, AgentPlatformSettings]: `EinsteinGptSettings`
(`enableEinsteinGptPlatform`), then `EinsteinCopilotSettings` (`enableEinsteinGptCopilot`), then
`AgentPlatformSettings` (`enableAgentPlatform`). `AgentPlatformSettings` requires the first flag. The repo
deploys the same three flags [Repo: unpackaged/post_agents/settings/EinsteinGpt.settings-meta.xml,
unpackaged/post_agents/settings/EinsteinCopilot.settings-meta.xml,
unpackaged/post_agents/settings/AgentPlatform.settings-meta.xml]. A Settings failure aborts the run, because
a later setting cannot apply without the earlier one.

**Scriptable, optional per org:** the Coworker licenses and permissions. Discover them first; assign only
what the org has, to active administrators who lack them; a missing object is a WARN
[inferred; recorded 2026-09-13 on orgs built by this repo and workshop clones, release not recorded:
Coworker objects were absent on a fresh build and present only where Coworker was on].

**UI only:** Setup, Get Started with Agentforce Coworker, Turn On, Confirm. It provisions search, the coworker
agent, the CRM connection and personalization, and needs Data Cloud (Data 360) **already activated**; Einstein
turns on as part of Confirm [Help: Agentforce Coworker, Turn On Infrastructure]. No snippet here replaces it;
`df-workshop-setup` treats it as an attendee step after the clone
[Repo: skills/df-workshop-setup/SKILL.md].

Both Settings and Profile SOAP snippets here are [inferred, not run]. Before the first live run, retrieve the
Settings members and `Profile:Admin` with `sf` as a rollback copy. Each snippet defaults to a dry run that
writes nothing (no Settings callout, profile write or DML): read its `dryRun` lines on one org before setting
`dryRun` to false. To limit the assignments to the running user, set `onlyMe = true`.

```apex
Boolean dryRun = true;   // true: no Settings callouts, log planned assignments and counts, skip both inserts
Boolean onlyMe = false;  // true: restrict to UserInfo.getUserId()
// Part 1: Settings, in order. Callouts only; a failure stops before any DML.
List<String> settingsXml = new List<String>{
    '<m:metadata xsi:type="m:EinsteinGptSettings"><m:fullName>EinsteinGpt</m:fullName>'
        + '<m:enableEinsteinGptPlatform>true</m:enableEinsteinGptPlatform></m:metadata>',
    '<m:metadata xsi:type="m:EinsteinCopilotSettings"><m:fullName>EinsteinCopilot</m:fullName>'
        + '<m:enableEinsteinGptCopilot>true</m:enableEinsteinGptCopilot></m:metadata>',
    '<m:metadata xsi:type="m:AgentPlatformSettings"><m:fullName>AgentPlatform</m:fullName>'
        + '<m:enableAgentPlatform>true</m:enableAgentPlatform></m:metadata>'
};
String endpoint = URL.getOrgDomainUrl().toExternalForm() + '/services/Soap/m/68.0';
String sessionId = UserInfo.getSessionId();
Boolean settingsOk = true;
if (dryRun) {
    System.debug(LoggingLevel.ERROR, 'EINSTEIN dryRun settings not written: ' + settingsXml.size());
}
for (String md : settingsXml) {
    if (dryRun || !settingsOk) {
        break;
    }
    HttpRequest req = new HttpRequest();
    req.setEndpoint(endpoint);
    req.setMethod('POST');
    req.setHeader('Content-Type', 'text/xml; charset=UTF-8');
    req.setHeader('SOAPAction', '""');
    req.setTimeout(60000);
    req.setBody('<?xml version="1.0" encoding="UTF-8"?>'
        + '<env:Envelope xmlns:env="http://schemas.xmlsoap.org/soap/envelope/"'
        + ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
        + ' xmlns:m="http://soap.sforce.com/2006/04/metadata">'
        + '<env:Header><m:SessionHeader><m:sessionId>' + sessionId + '</m:sessionId></m:SessionHeader>'
        + '</env:Header><env:Body><m:updateMetadata>' + md + '</m:updateMetadata></env:Body></env:Envelope>');
    HttpResponse res = new Http().send(req);
    settingsOk = res.getStatusCode() == 200 && res.getBody().contains('<success>true</success>');
    System.debug(LoggingLevel.ERROR, 'EINSTEIN settings ok=' + settingsOk + ' http=' + res.getStatusCode());
    if (!settingsOk) {
        System.debug(LoggingLevel.ERROR, 'EINSTEIN FAIL body=' + res.getBody().left(500));
    }
}
if (!settingsOk) {
    throw new IllegalArgumentException('EINSTEIN FAIL: a Settings update did not succeed');
}

// Part 2: Coworker licenses and permissions. Skip what the org does not have.
Set<String> wantedLicenses = new Set<String>{
    // AISearchUserPsl is licensed so the Access_Ai_Search group (which may include AISearchUser) can be
    // assigned; AISearchUser itself is not assigned directly. [inferred]
    'AISearchAdminPsl', 'AISearchUserPsl', 'EinsteinGPTCopilotPsl'
};
Map<String, PermissionSetLicense> licenses = new Map<String, PermissionSetLicense>();
for (PermissionSetLicense l : [
    SELECT Id, DeveloperName, TotalLicenses, UsedLicenses FROM PermissionSetLicense
    WHERE DeveloperName IN :wantedLicenses
]) {
    licenses.put(l.DeveloperName, l);
}
for (String w : wantedLicenses) {
    if (!licenses.containsKey(w)) {
        System.debug(LoggingLevel.ERROR, 'EINSTEIN WARN license ' + w + ' not in this org; skipped');
    }
}
Map<String, PermissionSet> perms = new Map<String, PermissionSet>();
for (PermissionSet p : [SELECT Id, Name FROM PermissionSet WHERE Name = 'AISearchAdmin']) {
    perms.put(p.Name, p);
}
if (!perms.containsKey('AISearchAdmin')) {
    System.debug(LoggingLevel.ERROR, 'EINSTEIN WARN permission set AISearchAdmin not in this org; skipped');
}
List<PermissionSetGroup> groups = [
    SELECT Id, Status FROM PermissionSetGroup WHERE DeveloperName = 'Access_Ai_Search' LIMIT 1
];
if (groups.isEmpty()) {
    System.debug(LoggingLevel.ERROR, 'EINSTEIN WARN group Access_Ai_Search not in this org; skipped');
} else if (groups[0].Status != 'Updated') {
    System.debug(LoggingLevel.ERROR, 'EINSTEIN WARN group status=' + groups[0].Status + '; skipped');
    groups.clear();
}

// Admin = Modify All Data and Customize Application (the profile label is locale-dependent).
Map<Id, User> admins = onlyMe
    ? new Map<Id, User>([SELECT Id FROM User WHERE Id = :UserInfo.getUserId()])
    : new Map<Id, User>([
        SELECT Id FROM User
        WHERE IsActive = true AND Profile.PermissionsModifyAllData = true
        AND Profile.PermissionsCustomizeApplication = true
    ]);

// Existing assignments, one query each.
Set<Id> licenseIds = new Set<Id>();
Map<Id, Integer> freeSeats = new Map<Id, Integer>();
for (PermissionSetLicense l : licenses.values()) {
    licenseIds.add(l.Id);
    freeSeats.put(l.Id, l.TotalLicenses - l.UsedLicenses);
}
Set<String> haveLicense = new Set<String>();
for (PermissionSetLicenseAssign a : [
    SELECT AssigneeId, PermissionSetLicenseId FROM PermissionSetLicenseAssign
    WHERE AssigneeId IN :admins.keySet() AND PermissionSetLicenseId IN :licenseIds
]) {
    haveLicense.add(a.AssigneeId + ':' + a.PermissionSetLicenseId);
}
Set<Id> permIds = new Set<Id>();
for (PermissionSet p : perms.values()) {
    permIds.add(p.Id);
}
Set<Id> groupIds = new Set<Id>();
for (PermissionSetGroup g : groups) {
    groupIds.add(g.Id);
}
Set<String> havePerm = new Set<String>();
for (PermissionSetAssignment a : [
    SELECT AssigneeId, PermissionSetId, PermissionSetGroupId FROM PermissionSetAssignment
    WHERE AssigneeId IN :admins.keySet()
    AND (PermissionSetId IN :permIds OR PermissionSetGroupId IN :groupIds)
]) {
    havePerm.add(a.AssigneeId + ':' + a.PermissionSetId);
    havePerm.add(a.AssigneeId + ':' + a.PermissionSetGroupId);
}

// Build the inserts. Licenses first: a permission set can depend on its license.
List<PermissionSetLicenseAssign> licenseInserts = new List<PermissionSetLicenseAssign>();
for (Id userId : admins.keySet()) {
    for (PermissionSetLicense l : licenses.values()) {
        if (!haveLicense.contains(userId + ':' + l.Id) && freeSeats.get(l.Id) > 0) {
            licenseInserts.add(new PermissionSetLicenseAssign(
                AssigneeId = userId, PermissionSetLicenseId = l.Id));
            freeSeats.put(l.Id, freeSeats.get(l.Id) - 1);
        }
    }
}
List<PermissionSetAssignment> permInserts = new List<PermissionSetAssignment>();
for (Id userId : admins.keySet()) {
    for (PermissionSet p : perms.values()) {
        if (!havePerm.contains(userId + ':' + p.Id)) {
            permInserts.add(new PermissionSetAssignment(AssigneeId = userId, PermissionSetId = p.Id));
        }
    }
    for (PermissionSetGroup g : groups) {
        if (!havePerm.contains(userId + ':' + g.Id)) {
            permInserts.add(new PermissionSetAssignment(AssigneeId = userId, PermissionSetGroupId = g.Id));
        }
    }
}

if (dryRun) {
    for (PermissionSetLicenseAssign a : licenseInserts) {
        System.debug(LoggingLevel.ERROR, 'EINSTEIN dryRun license user=' + a.AssigneeId
            + ' psl=' + a.PermissionSetLicenseId);
    }
    for (PermissionSetAssignment a : permInserts) {
        System.debug(LoggingLevel.ERROR, 'EINSTEIN dryRun perm user=' + a.AssigneeId
            + ' ps=' + a.PermissionSetId + ' psg=' + a.PermissionSetGroupId);
    }
    System.debug(LoggingLevel.ERROR, 'EINSTEIN dryRun admins=' + admins.size()
        + ' licensesPlanned=' + licenseInserts.size() + ' permsPlanned=' + permInserts.size()
        + '; nothing written');
} else {
    // One DML per object; failures are counted, not thrown.
    Integer licenseBad = 0;
    Integer permBad = 0;
    String firstError = null;
    for (Database.SaveResult sr : Database.insert(licenseInserts, false)) {
        if (!sr.isSuccess()) {
            licenseBad++;
            if (firstError == null) {
                firstError = 'license: ' + sr.getErrors()[0].getMessage();
            }
        }
    }
    for (Database.SaveResult sr : Database.insert(permInserts, false)) {
        if (!sr.isSuccess()) {
            permBad++;
            if (firstError == null) {
                firstError = 'perm: ' + sr.getErrors()[0].getMessage();
            }
        }
    }
    System.debug(LoggingLevel.ERROR, 'EINSTEIN coworker admins=' + admins.size()
        + ' licensesAssigned=' + (licenseInserts.size() - licenseBad) + ' licenseFailed=' + licenseBad
        + ' permsAssigned=' + (permInserts.size() - permBad) + ' permFailed=' + permBad
        + (firstError == null ? '' : ' firstError=' + firstError));
}
```

Notes:

- Group-derived access: the `PermissionSetAssignment` query selects `PermissionSetGroupId`, so a direct
  assignment of the group is seen. Access that arrives only because a user holds the group's member sets, or
  through another group, may not appear as a row for `AISearchAdmin`; the duplicate insert then fails and
  raises `permFailed`. Such failures are expected and harmless; `firstError` logs the first message once.
  [Open: on one org, check whether a user in `Access_Ai_Search` shows a `PermissionSetAssignment` row for
  each member set; if not, read `permFailed` with that in mind]
- An Administrator who already has a license or permission is skipped, so a second run assigns nothing.
  The seat count is read once, so a license with no free seat is skipped rather than failing the batch.
- `MySearchPsl` (Einstein Search) is deliberately absent: it was present on some orgs and not part of the
  Coworker admin assignment set seen on a Coworker-on org [inferred; recorded 2026-09-13 on a workshop clone
  with Coworker on, release not recorded]. Add it only if a task names it.
- The Agentforce Admin group (`CopilotSalesforceAdminPSG`) is the Default Agent, not Coworker; this snippet
  does not assign it.
- Assigning the Coworker permissions does not turn Coworker on. After the snippet, a person still runs Turn On
  and Confirm in Setup, with Data Cloud activated.
- The licenses and permissions are assigned in one transaction. If a permission set that needs its license
  fails in that run, re-run: the license is then committed. [inferred]
- `sf` alternative for the Settings part: deploy the three sparse Settings files with
  `sf project deploy start --metadata-dir <dir> --target-org <sf_alias_or_username>`; `<dir>` must be an
  mdapi-format directory with a `package.xml` and the `settings/*.settings` files, not a source-format
  project.
  [Open: confirm on one org that each Settings member updates by a sparse `updateMetadata` on the active
  release, since the 2026-09-13 record shows the members were listed, not that each update succeeded]

## Through a Salesforce MCP Server connector

An agent that has a Salesforce MCP Server connector on a prepared org (`mcp`) can reach that one org with
no runner and no `sf` CLI. "Prepared" means the org has the Headless Toolkit, a registered agent and the
server activated; the build's `mcp` feature flag does none of that. How to use it, and every measurement behind it, are in
[mcp-door.md](../../mcp-integration/references/mcp-door.md); setup is in
[salesforce-mcp-server.md](../../mcp-integration/references/salesforce-mcp-server.md). This skill links to them and
does not restate them. As far as `mcp-door.md` supports, on one scratch org with one client:

| Step | Through the connector | Source |
|------|-----------------------|--------|
| SOQL read (the **Discovery** queries in `SKILL.md` are of this kind) | Measured for three other queries (one count, and two from another skill's discovery section), which matched `sf`; none of this skill's queries was run this way | `mcp-door.md`, *Reads: SOQL on the REST query path* |
| Create one record | Measured once | `mcp-door.md`, *Writes* |
| Update or delete a record | Not measured | `mcp-door.md`, *Writes* |
| Anonymous Apex, the refresh controller, Profile or Settings metadata, permission and license assignment | Not measured; use a runner or `sf` | Not covered by `mcp-door.md` |

A connector talks to exactly one org, so it is not a fleet route. Before any write through it, follow
`mcp-door.md`, *Writes* and *Org read-back*; its preconditions are not repeated here. The setup this
skill's steps need is still the `sf` CLI or Python and the repository files a step names
(`workstation`); the skill is not labelled for the connector route (`mcp`).
