// ============================================================================
// activateRatingRecords.apex
// ============================================================================
// Activates rating-related records in the correct dependency order for API 260.
// Called by the activate_rating_records task in the prepare_rating CCI flow.
//
// Usage:
//   cci task run activate_rating_records --org <alias>
//   sf apex run --target-org <alias> --file scripts/apex/activateRatingRecords.apex
//
// param1 (optional): "strict" fails when a PUR or PUG is still Draft at the end, and undoes the whole run.
// Without it the script logs how many are left and ends normally, with what it did activate kept.
// prepare_rating passes strict with refresh off, and not on a refresh, which loads no rating data: a Draft
// record there is the org's own.
//
// Activation order:
//   1. UnitOfMeasureClass > Active  (qb-rating loads it as Draft and never sends Status again)
//   2. UsageResource > Active       (same)
//   2.5. Remove duplicate PURs that overlap another Draft or Active PUR by effective period
//        (safety net: the rating plans no longer create duplicates, since qb/q3 rating and
//        rating-entitlements match existing rows and delete nothing (todos 298, 319); kept for
//        hand-made copies):
//        2.5a. Delete the Draft PUGs and all PURPs of the duplicate Draft PURs (they block PUR deletion).
//        2.5b. Delete the now-childless duplicate Draft PURs (survivor: Active > has-children > lower Id).
//   3. Pre-populate TokenResourceId on Draft non-Token PURs that are missing it
//   4. Token PUR > Active           (must precede Step 5; products with Token PURs
//                                    require them Active before usage PURs can activate)
//   5. ALL non-Token PUR > clear+activate (TokenResourceId=null + Status='Active'); a PUR whose
//      token its UsageResource doesn't carry keeps it (q3's DS PURs, todo 319)
//   6. ProductUsageGrant > Active
//   7. Count the PURs and PUGs still Draft: with param1 strict, fail and undo the whole run; else log them
//
// API 260 Platform Behaviors:
//   - Auto-population: The platform auto-populates TokenResourceId on non-Token
//     PURs during DML (insert or update) when their UsageResource has a Token
//     association (UsageResource.TokenResourceId is set). This is independent
//     of QB-TOKEN's Status — it's based on the UsageResource relationship.
//
//   - Activation conflict: Auto-population fires during the same DML that sets
//     Status='Active', then fails because TokenResourceId "can't be edited
//     when the PUR is Active".
//
//   - Clear+activate workaround: Setting TokenResourceId=null AND Status='Active'
//     in a single DML prevents auto-population — BUT only when TokenResourceId
//     was non-null before the update. A null>null "clear" does NOT prevent
//     auto-population.
//
//   - Pre-populate + clear+activate: For PURs where TokenResourceId was not set
//     at insert time (QB-DB;UR-*, QB-QTY-CMT;UR-*), we first SET it to the
//     correct value (from UsageResource.TokenResourceId) while the PUR is Draft,
//     then use clear+activate. The non-null>null change prevents auto-population.
//
//   - CommitmentSpend + Usage PURs: QB-MTY-CMT reuses the ANCHOR's plain
//     UR-CPUTIME / UR-DATASTORAGE (a commitment can only discount resources its
//     anchor actually consumes). Those carry no token association, so they need
//     no TokenResourceId handling at all -- same path as QB-QTY-CMT. The former
//     dedicated UR-CPUTIME-MTY / UR-DATASTORAGE-MTY resources are retired.
//
// Idempotency:
//   Step 2.5 queries ALL PURs (including Active) so the overlap-detection logic can
//   correctly prefer Active over Draft when both exist for the same Product+UsageResource.
//   purIdsWithChildren is built before the overlap scan so child-bearing status informs
//   survivor selection (Active > has-children > lower Id). Only duplicate Draft PURs are
//   deleted, after 2.5a deletes their Draft PUGs and all their PURPs; Active PURs, Active PUGs
//   and non-duplicate PURs are never touched.
//   All other steps filter on Status != 'Active' and are safe no-ops when records are
//   already Active.
// ============================================================================

String mode = '%%%PARAM_1%%%'.trim().toLowerCase();
Boolean strict = mode == 'strict';
// Not passing param1 leaves the token unsubstituted rather than empty.
if (!strict && mode != '' && mode != '%%%' + 'param_1' + '%%%') {
    throw new IllegalArgumentException('param1 must be "strict" (or left out), not: ' + mode);
}

// Step 1: Activate UnitOfMeasureClass (safety net)
List<UnitOfMeasureClass> uomcs = [SELECT Id, Status FROM UnitOfMeasureClass WHERE Status != 'Active'];
if (!uomcs.isEmpty()) {
    for (UnitOfMeasureClass uomc : uomcs) { uomc.Status = 'Active'; }
    update uomcs;
    System.debug('Activated ' + uomcs.size() + ' UnitOfMeasureClass record(s).');
} else {
    System.debug('All UnitOfMeasureClass records are already Active.');
}

// Step 2: Activate UsageResource (safety net)
List<UsageResource> urs = [SELECT Id, Status FROM UsageResource WHERE Status != 'Active'];
if (!urs.isEmpty()) {
    for (UsageResource ur : urs) { ur.Status = 'Active'; }
    update urs;
    System.debug('Activated ' + urs.size() + ' UsageResource record(s).');
} else {
    System.debug('All UsageResource records are already Active.');
}

// Step 2.5: Remove duplicate Draft PURs (safety net; the current rating plans match existing rows
// and do not create them). A duplicate (same Product+UsageResource, overlapping period) blocks
// activation with "effective period overlaps". 2.5a deletes each duplicate Draft PUR's Draft PUGs
// and all its PURPs; 2.5b then deletes the duplicate Draft PURs left with no children.
// Query Draft and Active PURs ordered by (ProductId, UsageResourceId, EffectiveStartDate) so
// overlapping duplicates within each Product+UsageResource group are adjacent — enables O(n)
// linear scan rather than O(n^2) nested loop. Both statuses are included because the survivor
// selection rule (Active > has-children > lower Id) requires seeing both in the same group.
// Inactive PURs are excluded: they only exist transiently during the delete-then-reinsert
// cleanup cycle and cannot participate in the activation-blocking overlap scenario.
//
// Preflight: aggregate by (ProductId, UsageResourceId) to find only groups with more than
// one Draft/Active PUR. Composite pair keys (productId:usageResourceId) are tracked so the
// candidate scope is precise — using independent Id sets would form a cross-product and fetch
// non-candidate pairs. All three SOQL queries below (PUG, PURP, PUR) are scoped to the
// candidate pairs, bounding SOQL row count and Apex heap on large orgs.
//
// purIdsWithChildren is built BEFORE the scan so child-bearing status can be used as a
// survivor-selection criterion — ensuring the record we intend to keep is always the one
// that survives and that the deletion filter and the scan agree on the same record.
Set<String> candidatePairKeys    = new Set<String>();
Set<Id>     candidateProductIds  = new Set<Id>();
Set<Id>     candidateResourceIds = new Set<Id>();
for (AggregateResult ar : [
    SELECT ProductId, UsageResourceId, COUNT(Id) cnt
    FROM ProductUsageResource
    WHERE Status IN ('Draft', 'Active')
    GROUP BY ProductId, UsageResourceId
    HAVING COUNT(Id) > 1
]) {
    Id pid = (Id) ar.get('ProductId');
    Id rid = (Id) ar.get('UsageResourceId');
    candidatePairKeys.add(pid + ':' + rid);
    candidateProductIds.add(pid);
    candidateResourceIds.add(rid);
}
if (candidatePairKeys.isEmpty()) {
    System.debug('Step 2.5: no (Product, UsageResource) group has more than one Draft/Active PUR — nothing to deduplicate.');
} else {
    Set<Id> purIdsWithChildren = new Set<Id>();
    for (AggregateResult ar : [
        SELECT ProductUsageResourceId purId
        FROM ProductUsageGrant
        WHERE ProductUsageResource.ProductId IN :candidateProductIds
        AND ProductUsageResource.UsageResourceId IN :candidateResourceIds
        GROUP BY ProductUsageResourceId
    ]) {
        purIdsWithChildren.add((Id)ar.get('purId'));
    }
    for (AggregateResult ar : [
        SELECT ProductUsageResourceId purId
        FROM ProductUsageResourcePolicy
        WHERE ProductUsageResource.ProductId IN :candidateProductIds
        AND ProductUsageResource.UsageResourceId IN :candidateResourceIds
        GROUP BY ProductUsageResourceId
    ]) {
        purIdsWithChildren.add((Id)ar.get('purId'));
    }
    // Broad SOQL filter (ProductId IN + UsageResourceId IN) bounds the row count to the
    // candidate scope. Apex post-filter on the exact composite pair key removes any
    // cross-product non-candidate records while preserving ORDER BY sort for the scan.
    List<ProductUsageResource> allPurs = new List<ProductUsageResource>();
    for (ProductUsageResource pur : [
        SELECT Id, ProductId, UsageResourceId, EffectiveStartDate, EffectiveEndDate, Status
        FROM ProductUsageResource
        WHERE Status IN ('Draft', 'Active')
        AND ProductId IN :candidateProductIds
        AND UsageResourceId IN :candidateResourceIds
        ORDER BY ProductId, UsageResourceId, EffectiveStartDate ASC NULLS FIRST, EffectiveEndDate ASC NULLS LAST
    ]) {
        if (candidatePairKeys.contains(pur.ProductId + ':' + pur.UsageResourceId)) {
            allPurs.add(pur);
        }
    }
    Set<Id> duplicatePurIds = new Set<Id>();
    ProductUsageResource currentPur = null;
    Datetime currentStart = null;
    Datetime currentEnd = null;
    for (ProductUsageResource pur : allPurs) {
        // Start a new (ProductId, UsageResourceId) group, or initialise on the first record.
        if (currentPur == null ||
            currentPur.ProductId != pur.ProductId ||
            currentPur.UsageResourceId != pur.UsageResourceId) {
            currentPur   = pur;
            currentStart = pur.EffectiveStartDate != null ? (Datetime)pur.EffectiveStartDate : Datetime.newInstance(1900, 1, 1, 0, 0, 0);
            currentEnd   = pur.EffectiveEndDate   != null ? (Datetime)pur.EffectiveEndDate   : Datetime.newInstance(4000, 12, 31, 23, 59, 59);
            continue;
        }
        // Skip records already identified as duplicates.
        if (duplicatePurIds.contains(pur.Id)) continue;
        Datetime purStart = pur.EffectiveStartDate != null ? (Datetime)pur.EffectiveStartDate : Datetime.newInstance(1900, 1, 1, 0, 0, 0);
        Datetime purEnd   = pur.EffectiveEndDate   != null ? (Datetime)pur.EffectiveEndDate   : Datetime.newInstance(4000, 12, 31, 23, 59, 59);
        Boolean overlaps = (currentStart <= purEnd) && (currentEnd >= purStart);
        if (!overlaps) {
            // No overlap — this PUR starts a new non-overlapping period; it becomes the reference.
            currentPur   = pur;
            currentStart = purStart;
            currentEnd   = purEnd;
            continue;
        }
        // Overlapping PURs in the same group: decide which is the duplicate.
        // Priority: (1) Active wins over Draft; (2) child-bearing (PUG/PURP) wins; (3) lower Id.
        // currentEnd normally tracks the survivor's range. Exception: when the LOSER is
        // non-deletable (Active or Draft-with-children), it stays in the org after cleanup,
        // so its effective period must be included in the tracking window. Without this,
        // a transitive overlap (A-B overlap, B-C overlap, A not directly overlapping C)
        // could go undetected when B is the non-deletable loser — C would escape detection
        // because it is compared only to A's (narrower) range.
        if (currentPur.Status == 'Active' && pur.Status != 'Active') {
            duplicatePurIds.add(pur.Id);
            // Loser is pur (Draft). If it has children it stays in the org: widen window.
            if (purIdsWithChildren.contains(pur.Id) && purEnd > currentEnd) currentEnd = purEnd;
        } else if (pur.Status == 'Active' && currentPur.Status != 'Active') {
            Datetime loserEnd        = currentEnd;
            Boolean  loserHasChildren = purIdsWithChildren.contains(currentPur.Id);
            duplicatePurIds.add(currentPur.Id);
            currentPur   = pur;
            currentStart = purStart;
            currentEnd   = purEnd;
            // Loser is old currentPur (Draft). If it has children it stays: widen window.
            if (loserHasChildren && loserEnd > currentEnd) currentEnd = loserEnd;
        } else if (purIdsWithChildren.contains(currentPur.Id) && !purIdsWithChildren.contains(pur.Id)) {
            duplicatePurIds.add(pur.Id);
            // Loser is pur (Draft, no children) — always deletable; no window expansion needed.
        } else if (purIdsWithChildren.contains(pur.Id) && !purIdsWithChildren.contains(currentPur.Id)) {
            Datetime loserEnd = currentEnd;
            duplicatePurIds.add(currentPur.Id);
            currentPur   = pur;
            currentStart = purStart;
            currentEnd   = purEnd;
            // Loser is old currentPur (Draft, no children) — always deletable; no window expansion.
        } else if (String.valueOf(currentPur.Id).compareTo(String.valueOf(pur.Id)) < 0) {
            // Lower Id wins — compare as strings for deterministic, universally safe ordering.
            // Both have the same status and child-bearing; loser is non-deletable iff Active or has children.
            duplicatePurIds.add(pur.Id);
            Boolean loserNonDeletable = (pur.Status == 'Active') || purIdsWithChildren.contains(pur.Id);
            if (loserNonDeletable && purEnd > currentEnd) currentEnd = purEnd;
        } else {
            Datetime loserEnd         = currentEnd;
            Boolean  loserNonDeletable = (currentPur.Status == 'Active') || purIdsWithChildren.contains(currentPur.Id);
            duplicatePurIds.add(currentPur.Id);
            currentPur   = pur;
            currentStart = purStart;
            currentEnd   = purEnd;
            // Widen window if old survivor (loser) is non-deletable and had a wider range.
            if (loserNonDeletable && loserEnd > currentEnd) currentEnd = loserEnd;
        }
    }
    if (!duplicatePurIds.isEmpty()) {
        // Sub-step 2.5a: Delete the Draft PUGs and all PURPs of the duplicate Draft PURs so the
        // loop below (which skips PURs with children) can delete those PURs.
        // A load that re-inserts instead of matching (an older plan revision, or Insert+deleteOldData,
        // which can't delete Active records) leaves fresh Draft children on the duplicate Draft
        // PURs, blocking deletion. We delete those Draft children first, then re-query to refresh
        // purIdsWithChildren.
        Set<Id> draftDuplicatePurIds = new Set<Id>();
        for (ProductUsageResource pur : allPurs) {
            if (duplicatePurIds.contains(pur.Id) && pur.Status == 'Draft') {
                draftDuplicatePurIds.add(pur.Id);
            }
        }
        if (!draftDuplicatePurIds.isEmpty()) {
            List<SObject> childrenToDelete = new List<SObject>();
            childrenToDelete.addAll([SELECT Id FROM ProductUsageGrant         WHERE ProductUsageResourceId IN :draftDuplicatePurIds AND Status = 'Draft']);
            childrenToDelete.addAll([SELECT Id FROM ProductUsageResourcePolicy WHERE ProductUsageResourceId IN :draftDuplicatePurIds]);
            if (!childrenToDelete.isEmpty()) {
                Database.DeleteResult[] childResults = Database.delete(childrenToDelete, false);
                Integer childDeleted = 0;
                for (Database.DeleteResult r : childResults) { if (r.isSuccess()) childDeleted++; }
                System.debug('Step 2.5a: cleared ' + childDeleted + '/' + childrenToDelete.size() +
                    ' Draft child record(s) (PUG/PURP) of duplicate Draft PUR(s).');
                // Refresh purIdsWithChildren for the affected PURs after child deletion
                purIdsWithChildren.removeAll(draftDuplicatePurIds);
                for (AggregateResult ar : [
                    SELECT ProductUsageResourceId purId FROM ProductUsageGrant
                    WHERE ProductUsageResourceId IN :draftDuplicatePurIds GROUP BY ProductUsageResourceId
                ]) { purIdsWithChildren.add((Id)ar.get('purId')); }
                for (AggregateResult ar : [
                    SELECT ProductUsageResourceId purId FROM ProductUsageResourcePolicy
                    WHERE ProductUsageResourceId IN :draftDuplicatePurIds GROUP BY ProductUsageResourceId
                ]) { purIdsWithChildren.add((Id)ar.get('purId')); }
            }
        }

        List<ProductUsageResource> purToDelete = new List<ProductUsageResource>();
        for (ProductUsageResource pur : allPurs) {
            if (duplicatePurIds.contains(pur.Id) && pur.Status == 'Draft' && !purIdsWithChildren.contains(pur.Id)) {
                purToDelete.add(pur);
            }
        }
        if (!purToDelete.isEmpty()) {
            Database.DeleteResult[] deleteResults = Database.delete(purToDelete, false);
            Integer deletedCount = 0;
            for (Integer i = 0; i < deleteResults.size(); i++) {
                if (deleteResults[i].isSuccess()) {
                    deletedCount++;
                } else {
                    for (Database.Error err : deleteResults[i].getErrors()) {
                        System.debug(LoggingLevel.ERROR,
                            'Step 2.5: failed to delete duplicate Draft PUR ' +
                            purToDelete[i].Id + ' (Status=' + purToDelete[i].Status + '): ' +
                            err.getMessage()
                        );
                    }
                }
            }
            System.debug('Deleted ' + deletedCount + '/' + purToDelete.size() +
                ' duplicate Draft PUR(s) with no PUG/PURP children (effective period overlap).');
            // Warn when cleanup is incomplete: some detected overlaps are non-deletable
            // (Active or Draft-with-children) or some delete attempts failed.
            // Activation may still fail with "effective period overlaps" until resolved manually.
            Integer nonDeletableCount = duplicatePurIds.size() - purToDelete.size();
            Boolean someDeletesFailed = (deletedCount < purToDelete.size());
            if (nonDeletableCount > 0 || someDeletesFailed) {
                System.debug(
                    LoggingLevel.WARN,
                    'Step 2.5: cleanup incomplete — ' +
                    (nonDeletableCount > 0 ? nonDeletableCount + ' overlapping PUR(s) could not be attempted ' +
                        '(Active or Draft with PUG/PURP children); ' : '') +
                    (someDeletesFailed ? (purToDelete.size() - deletedCount) + ' delete attempt(s) failed (see ERROR logs); ' : '') +
                    'manual review required — activation may still fail with "effective period overlaps".'
                );
            }
        } else {
            // Overlapping PURs were detected but none could be auto-deleted: either the
            // overlap involves Active PURs or Draft PURs that have PUG/PURP children.
            // Activation will likely fail with an "effective period overlaps" platform error
            // until these are resolved manually (deactivate or delete the overlapping PURs).
            System.debug(
                LoggingLevel.WARN,
                'Step 2.5: detected ' + duplicatePurIds.size() + ' overlapping PUR(s) by effective period ' +
                'but none were auto-deleted (overlapping record(s) are Active, or Draft with PUG/PURP children). ' +
                'Manual review required — activation may fail with "effective period overlaps".'
            );
        }
    }
}

// Step 3: Pre-populate TokenResourceId on Draft non-Token PURs where it's null.
// Some PURs (QB-DB;UR-*, QB-QTY-CMT;UR-*) don't get TokenResourceId auto-populated
// at SFDMU insert time. For clear+activate to work in Step 5, TokenResourceId must
// be non-null so the null assignment is a REAL change (not null>null no-op).
// We set it to the UsageResource's TokenResourceId value while the PUR is Draft.
List<ProductUsageResource> needsTokenRes = [
    SELECT Id, TokenResourceId, UsageResource.TokenResourceId
    FROM ProductUsageResource
    WHERE Status != 'Active'
    AND TokenResourceId = null
    AND UsageResource.Category != 'Token'
    AND UsageResource.TokenResourceId != null
];
if (!needsTokenRes.isEmpty()) {
    for (ProductUsageResource pur : needsTokenRes) {
        pur.TokenResourceId = pur.UsageResource.TokenResourceId;
    }
    List<Database.SaveResult> results = Database.update(needsTokenRes, false);
    Integer successCount = 0;
    for (Integer i = 0; i < results.size(); i++) {
        if (results[i].isSuccess()) {
            successCount++;
        } else {
            for (Database.Error err : results[i].getErrors()) {
                System.debug(LoggingLevel.ERROR, 'Failed to pre-populate TokenResourceId on PUR ' +
                    needsTokenRes[i].Id + ': ' + err.getMessage());
            }
        }
    }
    System.debug('Pre-populated TokenResourceId on ' + successCount + '/' + needsTokenRes.size() + ' Draft PUR(s).');
} else {
    System.debug('All non-Token PURs already have TokenResourceId set (or no Token association).');
}

// Step 4: Activate Token PURs (UsageResource.Category='Token').
// Token PURs must be activated BEFORE non-Token PURs because products with a
// Token PUR counterpart require it to be Active before their usage PURs can activate.
// Token PURs are not affected by TokenResourceId auto-population.
List<ProductUsageResource> tokenPurs = [
    SELECT Id, Status
    FROM ProductUsageResource
    WHERE Status != 'Active'
    AND UsageResource.Category = 'Token'
];
if (!tokenPurs.isEmpty()) {
    for (ProductUsageResource pur : tokenPurs) { pur.Status = 'Active'; }
    update tokenPurs;
    System.debug('Activated ' + tokenPurs.size() + ' Token PUR(s).');
} else {
    System.debug('All Token PURs are already Active.');
}

// Step 5: Activate ALL non-Token PURs using clear+activate approach.
// Now that all Token PURs are Active (Step 4) and all non-Token PURs have
// TokenResourceId set (from Step 3 or SFDMU insert), the clear+activate
// (non-null>null + Active) prevents auto-population during DML.
List<ProductUsageResource> nonTokenPurs = [
    SELECT Id, Status, TokenResourceId, UsageResource.TokenResourceId
    FROM ProductUsageResource
    WHERE Status != 'Active'
    AND UsageResource.Category != 'Token'
];
if (!nonTokenPurs.isEmpty()) {
    // A PUR that names a token its UsageResource doesn't carry (q3's DS PURs, token DSU) isn't
    // auto-populated, so its token is kept: clearing it fails ("This field can't be edited when the
    // Product Usage Resource record is Active"; measured on a fresh 264 q3 build, todo 319).
    // Every other PUR is cleared and activated as before.
    Integer keptToken = 0;
    for (ProductUsageResource pur : nonTokenPurs) {
        if (pur.TokenResourceId != null && pur.UsageResource.TokenResourceId == null) {
            keptToken++;
        } else {
            pur.TokenResourceId = null;
        }
        pur.Status = 'Active';
    }
    List<Database.SaveResult> results = Database.update(nonTokenPurs, false);
    Integer successCount = 0;
    for (Integer i = 0; i < results.size(); i++) {
        if (results[i].isSuccess()) {
            successCount++;
        } else {
            for (Database.Error err : results[i].getErrors()) {
                System.debug(LoggingLevel.ERROR, 'Failed to activate PUR ' +
                    nonTokenPurs[i].Id + ': ' + err.getMessage());
            }
        }
    }
    System.debug('Activated ' + successCount + '/' + nonTokenPurs.size() + ' non-Token PUR(s)'
        + (keptToken == 0 ? '.' : '; ' + keptToken + ' of them kept a token their usage resource lacks.'));
} else {
    System.debug('All non-Token PURs are already Active.');
}

// Step 6: Activate ProductUsageGrant
List<ProductUsageGrant> pugs = [SELECT Id, Status FROM ProductUsageGrant WHERE Status != 'Active'];
if (!pugs.isEmpty()) {
    for (ProductUsageGrant pug : pugs) { pug.Status = 'Active'; }
    List<Database.SaveResult> results = Database.update(pugs, false);
    Integer successCount = 0;
    for (Integer i = 0; i < results.size(); i++) {
        if (results[i].isSuccess()) {
            successCount++;
        } else {
            for (Database.Error err : results[i].getErrors()) {
                System.debug(LoggingLevel.ERROR, 'Failed to activate PUG ' +
                    pugs[i].Id + ': ' + err.getMessage());
            }
        }
    }
    System.debug('Activated ' + successCount + '/' + pugs.size() + ' ProductUsageGrant record(s).');
} else {
    System.debug('All ProductUsageGrant records are already Active.');
}

// Step 7: Count the Draft records left. The updates above go on past a refused record, so that each error
// is logged; with strict, this uncaught error stops the CumulusCI step. A refused Inactive grant or
// non-token PUR is logged and not counted: someone retired it. A refused token PUR, Inactive or Draft, has already
// stopped the run in step 4.
Integer draftPurs = [SELECT COUNT() FROM ProductUsageResource WHERE Status = 'Draft'];
Integer draftPugs = [SELECT COUNT() FROM ProductUsageGrant WHERE Status = 'Draft'];
if (draftPurs + draftPugs > 0) {
    String left = draftPurs + ' ProductUsageResource and ' + draftPugs + ' ProductUsageGrant record(s) '
        + 'could not be activated; the errors are in the log above. ';
    if (strict) {
        throw new DmlException(left + 'This run changed nothing: fix the cause and run it again.');
    }
    System.debug(LoggingLevel.ERROR, left + 'They stay Draft, and what was activated stays Active. With param1 strict this fails.');
}
