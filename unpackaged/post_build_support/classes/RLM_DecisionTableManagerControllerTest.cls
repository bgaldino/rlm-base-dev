/**
 * RLM_DecisionTableManagerControllerTest
 *
 * Covers the part of the controller that can be got wrong quietly: deciding whether
 * a decision table's source criteria can be reproduced, and what the freshness query
 * becomes when they can.
 *
 * The tests assert the REFUSALS as hard as the successes. A refused table reports
 * "Not comparable", which is honest; a wrongly accepted one reports a computed
 * verdict that is wrong, which is the failure this class exists to prevent.
 *
 * ⚠ DecisionTable and DecisionTableSourceCriteria are setup objects whose fields are
 * not writeable in Apex — `new DecisionTableSourceCriteria(SourceFieldName = ...)`
 * fails to COMPILE with "Field is not writeable". JSON.deserialize builds them
 * instead. Nothing here is inserted; they are in-memory fixtures only.
 */
@isTest
private with sharing class RLM_DecisionTableManagerControllerTest {

    // A real, populated object with a plain text field to filter on, so the probe is
    // exercised against rows rather than against an empty table (where a filtered and
    // an unfiltered query both return null and prove nothing).
    private static final String TEST_CODE_MATCH = 'ZZ-DTM-MATCH';
    private static final String TEST_CODE_OTHER = 'ZZ-DTM-OTHER';

    @TestSetup
    static void makeData() {
        List<Product2> products = new List<Product2>();
        for (Integer i = 0; i < 3; i++) {
            products.add(new Product2(Name = 'DTM Match ' + i, ProductCode = TEST_CODE_MATCH, IsActive = true));
        }
        products.add(new Product2(Name = 'DTM Other', ProductCode = TEST_CODE_OTHER, IsActive = true));
        insert products;
    }

    private static DecisionTable table(String sourceObject, String conditionLogic) {
        return (DecisionTable) JSON.deserialize(
            JSON.serialize(new Map<String, Object>{
                'DeveloperName' => 'DTM_Test',
                'SetupName' => 'DTM Test',
                'SourceObject' => sourceObject,
                'DataSourceType' => 'SingleSobject',
                'SourceConditionLogic' => conditionLogic
            }),
            DecisionTable.class
        );
    }

    private static DecisionTableSourceCriteria criterion(
        String fieldName, String operator, String value, String valueType
    ) {
        return (DecisionTableSourceCriteria) JSON.deserialize(
            JSON.serialize(new Map<String, Object>{
                'SourceFieldName' => fieldName,
                'Operator' => operator,
                'Value' => value,
                'ValueType' => valueType
            }),
            DecisionTableSourceCriteria.class
        );
    }

    private static RLM_DecisionTableManagerController.SourcePlan plan(
        DecisionTable dt, List<DecisionTableSourceCriteria> criteria
    ) {
        // No joined objects: the overload under test here is the single-source path.
        return RLM_DecisionTableManagerController.planSource(
            dt, criteria, Schema.getGlobalDescribe(), null);
    }

    /** A table that also reads columns off a related object, as MultipleSobjects do. */
    private static RLM_DecisionTableManagerController.SourcePlan planWithJoins(
        DecisionTable dt, List<DecisionTableSourceCriteria> criteria, Set<String> joined
    ) {
        RLM_DecisionTableManagerController.Contributors contributors =
            new RLM_DecisionTableManagerController.Contributors();
        contributors.objects = joined == null ? new Set<String>() : joined;
        return RLM_DecisionTableManagerController.planSource(
            dt, criteria, Schema.getGlobalDescribe(), contributors);
    }

    /** A table whose contributing objects could not be worked out at all. */
    private static RLM_DecisionTableManagerController.SourcePlan planWithUnknownContributors(
        DecisionTable dt, Set<String> foundBeforeTheFailure
    ) {
        RLM_DecisionTableManagerController.Contributors contributors =
            new RLM_DecisionTableManagerController.Contributors();
        contributors.objects = foundBeforeTheFailure;
        contributors.unenumerable = true;
        return RLM_DecisionTableManagerController.planSource(
            dt, new List<DecisionTableSourceCriteria>(), Schema.getGlobalDescribe(), contributors);
    }

    // ---- criteria that CAN be reproduced ------------------------------------

    @isTest
    static void directFieldCriterionBecomesABoundWhereClause() {
        RLM_DecisionTableManagerController.SourcePlan result = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal')
            }
        );

        Assert.isNotNull(result.probe, 'A direct-field criterion should be reproducible: ' + result.reason);
        Assert.isTrue(result.filtered, 'The plan must record that the filter was applied.');
        Assert.areEqual('ProductCode = :dtCriterion0', result.probe.whereClause,
            'The clause must use the platform field name and a generated bind.');
        Assert.areEqual(TEST_CODE_MATCH, result.probe.binds.get('dtCriterion0'),
            'The literal value must be bound, never concatenated into the query.');
    }

    @isTest
    static void aFilteredProbeMeasuresOnlyTheMatchingRows() {
        // The point of the whole feature: a filtered probe must return the newest
        // change among MATCHING rows. Proven by a filter that matches nothing
        // returning null while the same object unfiltered returns a timestamp — if
        // the WHERE clause were dropped, both would be identical.
        RLM_DecisionTableManagerController.SourcePlan matching = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal')
            }
        );
        RLM_DecisionTableManagerController.SourcePlan noMatch = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'Equals', 'ZZ-DTM-NOTHING-MATCHES-THIS', 'Literal')
            }
        );
        RLM_DecisionTableManagerController.SourcePlan unfiltered =
            plan(table('Product2', null), new List<DecisionTableSourceCriteria>());

        Map<String, RLM_DecisionTableManagerController.SourceProbe> probes =
            new Map<String, RLM_DecisionTableManagerController.SourceProbe>{
                matching.probe.key() => matching.probe,
                noMatch.probe.key() => noMatch.probe,
                unfiltered.probe.key() => unfiltered.probe
            };
        Assert.areEqual(3, probes.size(), 'Three different queries must not collapse to one key.');

        Test.startTest();
        Map<String, RLM_DecisionTableManagerController.ProbeResult> results =
            RLM_DecisionTableManagerController.runProbes(probes);
        Test.stopTest();

        RLM_DecisionTableManagerController.ProbeResult matched = results.get(matching.probe.key());
        RLM_DecisionTableManagerController.ProbeResult empty = results.get(noMatch.probe.key());
        RLM_DecisionTableManagerController.ProbeResult all = results.get(unfiltered.probe.key());

        Assert.isTrue(matched.ran, 'The filtered probe should have run: ' + matched.failureReason);
        Assert.isNotNull(matched.newest, 'Rows match the filter, so there is a newest change.');
        Assert.isTrue(empty.ran, 'The non-matching probe should still have run.');
        Assert.isNull(empty.newest, 'No rows match, so there is no newest change to report.');
        Assert.isNotNull(all.newest, 'The unfiltered probe should see the rows.');
    }

    @isTest
    static void noCriteriaProducesAnUnfilteredProbe() {
        RLM_DecisionTableManagerController.SourcePlan result =
            plan(table('Product2', null), new List<DecisionTableSourceCriteria>());

        Assert.isNotNull(result.probe, 'A table with no criteria is always comparable.');
        Assert.isFalse(result.filtered, 'Nothing was filtered, so the plan must not claim it was.');
        Assert.areEqual('', result.probe.whereClause, 'An unfiltered probe carries no WHERE clause.');
    }

    // ---- criteria that must be REFUSED --------------------------------------

    @isTest
    static void criterionOnARelatedRecordIsWatchedNotReproduced() {
        // Editing the parent moves rows into and out of the filter without touching any
        // source row, so reproducing the filter and comparing source timestamps would
        // read Fresh exactly when the table went stale. The filter is therefore NOT
        // reproduced — but the object it reaches across IS probed, so the change stays
        // visible. Dropping an AND-ed conjunct only widens the row set.
        RLM_DecisionTableManagerController.SourcePlan result = plan(
            table('PricebookEntry', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('Product2Id.ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal')
            }
        );

        Assert.isNotNull(result.probe, 'The table is measurable now: ' + result.reason);
        // THE safety property, unchanged: a criterion that cannot be faithfully
        // translated never reaches SOQL.
        Assert.areEqual('', result.probe.whereClause,
            'The traversing criterion must not appear in the query.');
        Assert.isTrue(result.contributingObjects.contains('Product2'),
            'The traversed object must be watched instead: ' + result.contributingObjects);
        Assert.areEqual(1, result.unreproducedCriteria.size(),
            'And the table must record that its comparison is broader than its rows.');
    }

    @isTest
    static void aTraversalThatCannotBeResolvedIsStillRefused() {
        // Watching is only sound when the object can be NAMED. A polymorphic lookup
        // points at several objects, so there is nothing single to watch, and dropping
        // the criterion would leave the change genuinely invisible.
        RLM_DecisionTableManagerController.SourcePlan polymorphic = plan(
            table('Task', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('WhatId.Name', 'Equals', 'anything', 'Literal')
            }
        );
        Assert.isNull(polymorphic.probe, 'A polymorphic traversal has no single object to watch.');
        Assert.areEqual('Not comparable', polymorphic.verdict, 'So it must still be refused.');

        RLM_DecisionTableManagerController.SourcePlan unknownHop = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('NoSuchLookup__x.Name', 'Equals', 'anything', 'Literal')
            }
        );
        Assert.isNull(unknownHop.probe, 'An unresolvable hop cannot be watched either.');

        // And the resolver itself: every hop is returned, not just the last.
        Assert.areEqual(
            new List<String>{ 'Product2' },
            RLM_DecisionTableManagerController.traversedObjects(
                'Product2Id.ProductCode', PricebookEntry.SObjectType.getDescribe().fields.getMap()),
            'A one-hop path names the object it reaches.');
        // ⚠ Two hops, asserted for real: the INTERMEDIATE object is the one a one-hop
        // test cannot distinguish from the final one, and it is exactly what gets
        // dropped when a path is resolved by naming only where the field lives.
        Assert.areEqual(
            new List<String>{ 'Account', 'User' },
            RLM_DecisionTableManagerController.traversedObjects(
                'AccountId.OwnerId.Name', Contact.SObjectType.getDescribe().fields.getMap()),
            'Both hops must come back, in order — the intermediate is a dependency too.');
        Assert.isNull(
            RLM_DecisionTableManagerController.traversedObjects(
                'WhatId.Name', Task.SObjectType.getDescribe().fields.getMap()),
            'A polymorphic hop resolves to nothing.');

        // ⚠ Degenerate paths must REFUSE, not throw. Apex drops trailing empties, so
        // "." splits to an EMPTY list — a resolver that reads the last segment without
        // checking would take the whole page down with an index-out-of-bounds instead of
        // declining one table. Regression-pinned because a refactor did exactly that.
        Map<String, Schema.SObjectField> productFields =
            Product2.SObjectType.getDescribe().fields.getMap();
        for (String degenerate : new List<String>{ '.', 'A.', '..', '.Name' }) {
            Assert.isNull(
                RLM_DecisionTableManagerController.traversedObjects(degenerate, productFields),
                'A path that names no resolvable hop must refuse, not throw: ' + degenerate);
        }
    }

    @isTest
    static void aTableReadingColumnsOffARelatedObjectProbesThatObjectToo() {
        // Measured on a stock build: all 12 MultipleSobjects tables pull columns across
        // a lookup (e.g. RateCardEntryId.RateUnitOfMeasureName) while still declaring a
        // single dataset link — so the source object alone looks sufficient and is not.
        // Editing the joined record changes what the table holds without touching a
        // primary row, so the joined object is probed alongside the primary and the
        // verdict compares against the newest change across both.
        RLM_DecisionTableManagerController.SourcePlan result = planWithJoins(
            table('Product2', null),
            new List<DecisionTableSourceCriteria>(),
            new Set<String>{ 'Contact' }
        );

        Assert.isNotNull(result.probe, 'The primary is still probed: ' + result.reason);
        Assert.areEqual(1, result.joinedProbes.size(), 'The contributing object must be probed too.');
        Assert.areEqual('Contact', result.joinedProbes[0].objectName, 'And probed by name.');
        Assert.areEqual('', result.joinedProbes[0].whereClause,
            'A contributing object is probed whole — the table may read any of its rows.');
        Assert.isTrue(result.contributingObjects.contains('Contact'),
            'The object must be reported so the pane can name what else this table depends on.');

        // A contributing object the caller cannot query is recorded, not ignored: the
        // verdict uses it to decline an all-clear it has no basis for. Asserted all the
        // way through to the verdict, because "no probe was created" is exactly what a
        // silent drop looks like too — the two are indistinguishable at the probe list.
        DecisionTable unresolvableDt = joinedTable(Datetime.newInstance(2026, 9, 1, 0, 0, 0));
        RLM_DecisionTableManagerController.SourcePlan unreadable = planWithJoins(
            unresolvableDt,
            new List<DecisionTableSourceCriteria>(),
            new Set<String>{ 'ZZ_No_Such_Object__c' }
        );
        Assert.areEqual(0, unreadable.joinedProbes.size(), 'An unresolvable object cannot be probed.');
        Assert.isTrue(unreadable.unreadableContributors.contains('ZZ_No_Such_Object__c'),
            'An object that cannot be resolved must be RECORDED, not dropped — otherwise ' +
            '"cannot check this" is quieter than "checked it": ' + unreadable.unreadableContributors);

        RLM_DecisionTableManagerController.DecisionTableInfo unreadableInfo =
            new RLM_DecisionTableManagerController.DecisionTableInfo(unresolvableDt);
        RLM_DecisionTableManagerController.applySourceVerdict(unreadableInfo, unresolvableDt, unreadable,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                unreadable.probe.key() => probeResult(Datetime.newInstance(2026, 1, 1, 0, 0, 0), 5)
            });
        Assert.areEqual('Not comparable', unreadableInfo.staleness,
            'A sync later than every probe must NOT read Fresh while a named dependency ' +
            'went unchecked: ' + unreadableInfo.stalenessReason);

        // No contributing objects means the ordinary single-source path is unchanged.
        RLM_DecisionTableManagerController.SourcePlan plain = planWithJoins(
            table('Product2', null), new List<DecisionTableSourceCriteria>(), new Set<String>());
        Assert.isNotNull(plain.probe, 'A single-source table still plans normally.');
        Assert.areEqual(0, plain.joinedProbes.size(), 'And probes nothing extra.');
        Assert.isTrue(plain.contributingObjects.isEmpty(), 'And reports no extra dependency.');
    }

    /** A probe result with a chosen timestamp, so driver selection is deterministic. */
    private static RLM_DecisionTableManagerController.ProbeResult probeResult(Datetime newest, Integer rows) {
        RLM_DecisionTableManagerController.ProbeResult result =
            new RLM_DecisionTableManagerController.ProbeResult();
        result.ran = true;
        result.newest = newest;
        result.rowCount = rows;
        return result;
    }

    private static DecisionTable joinedTable(Datetime lastSync) {
        return joinedTable(lastSync, null);
    }

    private static DecisionTable joinedTable(Datetime lastSync, Datetime lastIncrementalSync) {
        return (DecisionTable) JSON.deserialize(
            JSON.serialize(new Map<String, Object>{
                'DeveloperName' => 'DTM_Joined', 'SetupName' => 'DTM Joined',
                'SourceObject' => 'Product2', 'DataSourceType' => 'MultipleSobjects',
                'LastSyncDate' => lastSync,
                'LastIncrementalSyncDate' => lastIncrementalSync
            }),
            DecisionTable.class
        );
    }

    @isTest
    static void aLaterIncrementalSyncMakesTheTableFresh() {
        // ⚠ Issue #587. Release 264 can run a full request as incremental, which moves only
        // LastIncrementalSyncDate. Judging by LastSyncDate alone reported such a table
        // stale right after it was refreshed.
        Datetime fullSync = Datetime.newInstance(2026, 1, 1, 0, 0, 0);
        Datetime changed = Datetime.newInstance(2026, 3, 1, 0, 0, 0);
        Datetime incrementalSync = Datetime.newInstance(2026, 6, 1, 0, 0, 0);
        DecisionTable dt = joinedTable(fullSync, incrementalSync);

        RLM_DecisionTableManagerController.SourcePlan plan = planWithJoins(
            dt, new List<DecisionTableSourceCriteria>(), new Set<String>{ 'Contact' });
        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(info, dt, plan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                plan.probe.key() => probeResult(changed, 5),
                plan.joinedProbes[0].key() => probeResult(changed, 3)
            });
        Assert.areEqual('Fresh', info.staleness,
            'An incremental sync after the newest change is a sync: ' + info.stalenessReason);
        Assert.isTrue(info.stalenessReason.contains('last incremental sync'),
            'The reason must say which sync it rests on: ' + info.stalenessReason);
    }

    /** A PricebookEntry table filtered on a Product2 field: the criterion is watched, not reproduced. */
    private static DecisionTable criterionWatchedTable(Datetime lastSync, Datetime lastIncrementalSync) {
        return (DecisionTable) JSON.deserialize(
            JSON.serialize(new Map<String, Object>{
                'DeveloperName' => 'DTM_Watched', 'SetupName' => 'DTM Watched',
                'SourceObject' => 'PricebookEntry', 'DataSourceType' => 'MultipleSobjects',
                'SourceConditionLogic' => '1',
                'LastSyncDate' => lastSync,
                'LastIncrementalSyncDate' => lastIncrementalSync
            }),
            DecisionTable.class
        );
    }

    private static RLM_DecisionTableManagerController.DecisionTableInfo criterionWatchedVerdict(
        Datetime fullSync, Datetime incrementalSync, Datetime sourceChanged, Datetime parentChanged
    ) {
        DecisionTable dt = criterionWatchedTable(fullSync, incrementalSync);
        RLM_DecisionTableManagerController.SourcePlan plan = plan(dt, new List<DecisionTableSourceCriteria>{
            criterion('Product2Id.ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal')
        });
        Assert.areEqual(1, plan.criterionProbes.size(),
            'The object the dropped criterion reads must be marked as criterion-watched.');
        Assert.areEqual('Product2', plan.criterionProbes[0].objectName);
        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(info, dt, plan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                plan.probe.key() => probeResult(sourceChanged, 5),
                plan.criterionProbes[0].key() => probeResult(parentChanged, 3)
            });
        return info;
    }

    @isTest
    static void anIncrementalSyncDoesNotClearACriterionParentChange() {
        // Todo 579: the parent a traversing criterion reads changed after the last FULL
        // sync; an incremental ran later and moved only its own stamp. The rows the change
        // moved are still wrong, so the table must not read Fresh.
        Datetime fullSync = Datetime.newInstance(2026, 1, 1, 0, 0, 0);
        Datetime changed = Datetime.newInstance(2026, 3, 1, 0, 0, 0);
        Datetime incrementalSync = Datetime.newInstance(2026, 6, 1, 0, 0, 0);
        RLM_DecisionTableManagerController.DecisionTableInfo info =
            criterionWatchedVerdict(fullSync, incrementalSync, fullSync.addDays(-1), changed);
        Assert.areEqual('Stale', info.staleness, info.stalenessReason);
        Assert.isTrue(info.needsFullRefresh, 'The verdict must say that only a full refresh clears it.');
        Assert.isTrue(info.stalenessReason.contains('FULL refresh'), info.stalenessReason);
        // The Setup switch is an override: it is off by default, and on is what stops the platform choosing.
        Assert.isTrue(info.stalenessReason.contains('turn on Refresh Type Auto-Selection Override'), info.stalenessReason);
        Assert.isTrue(info.stalenessReason.contains('after the last full sync'), info.stalenessReason);
    }

    @isTest
    static void aCriterionParentChangeAfterBothSyncsSaysAFullRefreshIsNeeded() {
        // Stale either way; the reason must warn that the refresh has to be a full one.
        Datetime fullSync = Datetime.newInstance(2026, 1, 1, 0, 0, 0);
        Datetime incrementalSync = Datetime.newInstance(2026, 3, 1, 0, 0, 0);
        Datetime changed = Datetime.newInstance(2026, 6, 1, 0, 0, 0);
        for (Datetime incremental : new List<Datetime>{ null, incrementalSync }) {
            RLM_DecisionTableManagerController.DecisionTableInfo info =
                criterionWatchedVerdict(fullSync, incremental, fullSync.addDays(-1), changed);
            Assert.areEqual('Stale', info.staleness, info.stalenessReason);
            Assert.isTrue(info.needsFullRefresh, info.stalenessReason);
            Assert.isTrue(info.stalenessReason.contains('FULL refresh'), info.stalenessReason);
        }
        // A source-row change alone carries no such warning.
        RLM_DecisionTableManagerController.DecisionTableInfo sourceOnly =
            criterionWatchedVerdict(fullSync, incrementalSync, changed, fullSync.addDays(-1));
        Assert.areEqual('Stale', sourceOnly.staleness, sourceOnly.stalenessReason);
        Assert.isFalse(sourceOnly.needsFullRefresh, sourceOnly.stalenessReason);
    }

    @isTest
    static void aFullSyncAfterACriterionParentChangeIsFresh() {
        Datetime changed = Datetime.newInstance(2026, 3, 1, 0, 0, 0);
        Datetime fullSync = Datetime.newInstance(2026, 4, 1, 0, 0, 0);
        // With and without a later incremental: the full sync already applied the change.
        for (Datetime incrementalSync : new List<Datetime>{ null, Datetime.newInstance(2026, 6, 1, 0, 0, 0) }) {
            RLM_DecisionTableManagerController.DecisionTableInfo info =
                criterionWatchedVerdict(fullSync, incrementalSync, changed, changed);
            Assert.areEqual('Fresh', info.staleness, info.stalenessReason);
            Assert.isFalse(info.needsFullRefresh);
        }
    }

    @isTest
    static void aSourceRowChangeBeforeAnIncrementalStaysFreshForACriterionWatchedTable() {
        // Only the criterion's parent is held to the full sync. A source row edited after
        // the full sync and before the incremental is what an incremental does apply.
        Datetime fullSync = Datetime.newInstance(2026, 1, 1, 0, 0, 0);
        Datetime sourceChanged = Datetime.newInstance(2026, 3, 1, 0, 0, 0);
        Datetime incrementalSync = Datetime.newInstance(2026, 6, 1, 0, 0, 0);
        RLM_DecisionTableManagerController.DecisionTableInfo info =
            criterionWatchedVerdict(fullSync, incrementalSync, sourceChanged, fullSync.addDays(-1));
        Assert.areEqual('Fresh', info.staleness, info.stalenessReason);
        Assert.isFalse(info.needsFullRefresh);
    }

    @isTest
    static void aCriterionParentChangeAtTheFullSyncInstantNeedsAFullRefresh() {
        Datetime fullSync = Datetime.newInstance(2026, 1, 1, 0, 0, 0);
        Datetime incrementalSync = Datetime.newInstance(2026, 6, 1, 0, 0, 0);
        RLM_DecisionTableManagerController.DecisionTableInfo info =
            criterionWatchedVerdict(fullSync, incrementalSync, fullSync.addDays(-1), fullSync);
        Assert.areEqual('Stale', info.staleness, 'A tie is not an established ordering: ' + info.stalenessReason);
        Assert.isTrue(info.needsFullRefresh);
    }

    @isTest
    static void aColumnContributorIsNotHeldToTheFullSync() {
        // A joined object the table only reads columns from is not criterion-watched, so
        // the existing rule (issue #587) still holds for it.
        Datetime fullSync = Datetime.newInstance(2026, 1, 1, 0, 0, 0);
        Datetime changed = Datetime.newInstance(2026, 3, 1, 0, 0, 0);
        DecisionTable dt = joinedTable(fullSync, Datetime.newInstance(2026, 6, 1, 0, 0, 0));
        RLM_DecisionTableManagerController.SourcePlan plan = planWithJoins(
            dt, new List<DecisionTableSourceCriteria>(), new Set<String>{ 'Contact' });
        Assert.areEqual(0, plan.criterionProbes.size());
        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(info, dt, plan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                plan.probe.key() => probeResult(changed, 5),
                plan.joinedProbes[0].key() => probeResult(changed, 3)
            });
        Assert.areEqual('Fresh', info.staleness, info.stalenessReason);
    }

    @isTest
    static void aChangeAfterBothSyncsIsStaleAndNamesTheLaterOne() {
        Datetime fullSync = Datetime.newInstance(2026, 1, 1, 0, 0, 0);
        Datetime incrementalSync = Datetime.newInstance(2026, 3, 1, 0, 0, 0);
        Datetime changed = Datetime.newInstance(2026, 6, 1, 0, 0, 0);
        DecisionTable dt = joinedTable(fullSync, incrementalSync);

        RLM_DecisionTableManagerController.SourcePlan plan = planWithJoins(
            dt, new List<DecisionTableSourceCriteria>(), new Set<String>{ 'Contact' });
        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(info, dt, plan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                plan.probe.key() => probeResult(changed, 5),
                plan.joinedProbes[0].key() => probeResult(changed, 3)
            });
        Assert.areEqual('Stale', info.staleness, info.stalenessReason);
        Assert.isTrue(info.stalenessReason.contains('after the last incremental sync'),
            'Stale is measured against the later sync, and says so: ' + info.stalenessReason);
    }

    @isTest
    static void latestSyncIsTheLaterStampAndANullIncrementalFallsBackToFull() {
        Datetime earlier = Datetime.newInstance(2026, 1, 1, 0, 0, 0);
        Datetime later = Datetime.newInstance(2026, 6, 1, 0, 0, 0);
        Assert.areEqual(later, RLM_DecisionTableManagerController.latestSync(joinedTable(earlier, later)));
        Assert.areEqual(later, RLM_DecisionTableManagerController.latestSync(joinedTable(later, earlier)));
        Assert.areEqual(earlier, RLM_DecisionTableManagerController.latestSync(joinedTable(earlier, null)));
        // A tie names the full sync: both stamps moved at once, so nothing was incremental-only.
        Assert.areEqual('last full sync',
            RLM_DecisionTableManagerController.latestSyncLabel(joinedTable(later, later)));
        Assert.areEqual('last incremental sync',
            RLM_DecisionTableManagerController.latestSyncLabel(joinedTable(earlier, later)));

        // The wrapper carries the same number the verdict used, so the component can
        // show it instead of a full-sync date older than the change a Fresh row covers.
        RLM_DecisionTableManagerController.DecisionTableInfo incr =
            new RLM_DecisionTableManagerController.DecisionTableInfo(joinedTable(earlier, later));
        Assert.areEqual(later, incr.latestSyncDate);
        Assert.areEqual('Incremental', incr.latestSyncKind);
        RLM_DecisionTableManagerController.DecisionTableInfo full =
            new RLM_DecisionTableManagerController.DecisionTableInfo(joinedTable(later, earlier));
        Assert.areEqual('Full', full.latestSyncKind);
        RLM_DecisionTableManagerController.DecisionTableInfo never =
            new RLM_DecisionTableManagerController.DecisionTableInfo(joinedTable(null, null));
        Assert.isNull(never.latestSyncDate);
        Assert.isNull(never.latestSyncKind);
    }

    @isTest
    static void aChangeInAContributingObjectMakesTheTableStale() {
        // The point of probing contributors: a joined-object edit moves no primary row,
        // so the primary timestamp cannot see it. Timestamps are supplied rather than
        // created, because rows inserted in one transaction share a LastModifiedDate
        // and could not establish which object drove the verdict.
        Datetime primaryChanged = Datetime.newInstance(2026, 1, 1, 0, 0, 0);
        Datetime joinedChanged = Datetime.newInstance(2026, 6, 1, 0, 0, 0);
        DecisionTable dt = joinedTable(Datetime.newInstance(2026, 3, 1, 0, 0, 0)); // between them

        RLM_DecisionTableManagerController.SourcePlan plan = planWithJoins(
            dt, new List<DecisionTableSourceCriteria>(), new Set<String>{ 'Contact' });

        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(info, dt, plan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                plan.probe.key() => probeResult(primaryChanged, 5),
                plan.joinedProbes[0].key() => probeResult(joinedChanged, 3)
            });

        Assert.areEqual('Stale', info.staleness,
            'The primary alone would have read Fresh — the contributor is what makes it stale: ' +
            info.stalenessReason);
        Assert.isTrue(info.stalenessReason.startsWith('Contact'),
            'The reason must name the object that drove it, not the primary: ' + info.stalenessReason);
        Assert.areEqual(joinedChanged, info.sourceNewestChange,
            'The reported newest change must be the max across every contributing object.');
    }

    @isTest
    static void aSyncLaterThanEveryContributorIsFresh() {
        Datetime dt1 = Datetime.newInstance(2026, 1, 1, 0, 0, 0);
        Datetime dt2 = Datetime.newInstance(2026, 6, 1, 0, 0, 0);
        DecisionTable dt = joinedTable(Datetime.newInstance(2026, 9, 1, 0, 0, 0)); // after both

        RLM_DecisionTableManagerController.SourcePlan plan = planWithJoins(
            dt, new List<DecisionTableSourceCriteria>(), new Set<String>{ 'Contact' });

        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(info, dt, plan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                plan.probe.key() => probeResult(dt1, 5),
                plan.joinedProbes[0].key() => probeResult(dt2, 3)
            });

        Assert.areEqual('Fresh', info.staleness, info.stalenessReason);
        Assert.isTrue(info.stalenessReason.contains('every object this table reads'),
            'Fresh here is the stronger claim and must say so: ' + info.stalenessReason);
        // ⚠ And it must NOT overclaim. Probes run USER_MODE, so this compared the sync
        // against the newest change the CALLER can see; without "visible" the sentence
        // asserts org-wide quiet on one user's evidence. That matters now the personas
        // build assigns this to a restricted user — and Fresh is the verdict people act
        // on by NOT refreshing, so it is the one that must not overstate its scope.
        Assert.isTrue(info.stalenessReason.contains('visible'),
            'Fresh must say whose view produced it: ' + info.stalenessReason);
        Assert.isTrue(info.contributingObjects.contains('Contact'),
            'The pane needs to know what else this table depends on.');
    }

    @isTest
    static void aSyncAtTheSAMEInstantAsTheNewestChangeIsStaleNotFresh() {
        // ⚠ The boundary, where one character decides the verdict. LastSyncDate stamps
        // the sync and WITNESS_FIELD stamps the row; at an exact tie nothing in either
        // says whether the sync's read snapshot included that write. Fresh would be a
        // confident guess in the one direction this class refuses to guess, so a tie
        // resolves to Stale.
        Datetime tie = Datetime.newInstance(2026, 6, 1, 0, 0, 0);
        Datetime older = Datetime.newInstance(2026, 1, 1, 0, 0, 0);

        DecisionTable tied = joinedTable(tie);
        RLM_DecisionTableManagerController.SourcePlan tiedPlan = planWithJoins(
            tied, new List<DecisionTableSourceCriteria>(), new Set<String>{ 'Contact' });
        RLM_DecisionTableManagerController.DecisionTableInfo tiedInfo =
            new RLM_DecisionTableManagerController.DecisionTableInfo(tied);
        RLM_DecisionTableManagerController.applySourceVerdict(tiedInfo, tied, tiedPlan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                tiedPlan.probe.key() => probeResult(tie, 5),
                tiedPlan.joinedProbes[0].key() => probeResult(older, 3)
            });
        Assert.areEqual('Stale', tiedInfo.staleness,
            'A sync at the same instant as the newest change establishes no ordering, ' +
            'so it may not read Fresh: ' + tiedInfo.stalenessReason);
        // ⚠ The REASON must not claim the ordering the verdict declined to claim. A
        // conservative verdict paired with a factually wrong explanation is the exact
        // pairing this class exists to avoid — and "after the last full sync" is what
        // this branch said before the tie got its own sentence.
        Assert.isFalse(tiedInfo.stalenessReason.contains('after the last full sync'),
            'At a tie nothing happened "after" anything: ' + tiedInfo.stalenessReason);
        Assert.isTrue(tiedInfo.stalenessReason.contains('same instant'),
            'The tie must be named, not glossed: ' + tiedInfo.stalenessReason);

        // ⚠ The control, and it earns its place: without it this test would also pass
        // if the fixture were stale for some unrelated reason. ONE MILLISECOND of
        // daylight — the smallest gap the platform can represent — must be enough to
        // restore Fresh, which pins the assertion above to the tie and nothing else.
        DecisionTable later = joinedTable(Datetime.newInstance(tie.getTime() + 1));
        RLM_DecisionTableManagerController.SourcePlan laterPlan = planWithJoins(
            later, new List<DecisionTableSourceCriteria>(), new Set<String>{ 'Contact' });
        RLM_DecisionTableManagerController.DecisionTableInfo laterInfo =
            new RLM_DecisionTableManagerController.DecisionTableInfo(later);
        RLM_DecisionTableManagerController.applySourceVerdict(laterInfo, later, laterPlan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                laterPlan.probe.key() => probeResult(tie, 5),
                laterPlan.joinedProbes[0].key() => probeResult(older, 3)
            });
        Assert.areEqual('Fresh', laterInfo.staleness,
            'A sync strictly later than every change is still Fresh: ' + laterInfo.stalenessReason);
    }

    @isTest
    static void anUnreadableOrgCreationDateWithdrawsFreshButNotStale() {
        // ⚠ The spin check needs the org's creation date, and orgCreatedDate() catches
        // its own read failure and returns null. A null SKIPS the comparison rather
        // than failing it, so a sync inherited from a template — the one thing that
        // check exists to catch — reaches a source comparison that can report Fresh.
        DecisionTable dt = joinedTable(Datetime.newInstance(2026, 9, 1, 0, 0, 0));

        RLM_DecisionTableManagerController.DecisionTableInfo fresh =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        fresh.staleness = 'Fresh';
        fresh.stalenessReason = 'The last full sync is later than the newest visible change.';
        RLM_DecisionTableManagerController.withdrawFreshWhenOrgAgeUnknown(fresh, null);
        Assert.areEqual('Not comparable', fresh.staleness,
            'Fresh cannot stand when the check that catches an inherited sync never ran: ' +
            fresh.stalenessReason);
        Assert.isTrue(fresh.stalenessReason.contains('creation date could not be read'),
            'And the reason must name the gap so someone can close it: ' + fresh.stalenessReason);

        // ⚠ Stale is NOT withdrawn. A sync predating the org could only have made it
        // more stale, so discarding a correct Stale to express doubt about Fresh would
        // trade a useful signal for nothing.
        RLM_DecisionTableManagerController.DecisionTableInfo stale =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        stale.staleness = 'Stale';
        stale.stalenessReason = 'Contact was changed after the last full sync.';
        RLM_DecisionTableManagerController.withdrawFreshWhenOrgAgeUnknown(stale, null);
        Assert.areEqual('Stale', stale.staleness, 'Stale survives an unknown org age.');

        // The control: with the org date KNOWN, Fresh is untouched — so the withdrawal
        // is scoped to the missing date and not to Fresh generally.
        RLM_DecisionTableManagerController.DecisionTableInfo known =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        known.staleness = 'Fresh';
        known.stalenessReason = 'The last full sync is later than the newest visible change.';
        RLM_DecisionTableManagerController.withdrawFreshWhenOrgAgeUnknown(
            known, Datetime.newInstance(2026, 1, 1, 0, 0, 0));
        Assert.areEqual('Fresh', known.staleness,
            'A readable org date leaves Fresh alone: ' + known.stalenessReason);
    }

    @isTest
    static void everyHopOfAColumnPathCountsAsADependency() {
        // ⚠ The live bug this pins: DomainObject names only the object owning the FINAL
        // field, so a two-hop column path leaves the INTERMEDIATE object unlisted.
        // Re-pointing that intermediate's lookup changes what a refresh materialises
        // while moving only the intermediate's LastModifiedDate — primary and final
        // both untouched, every probe reads Fresh. Measured on a stock build: 5 tables
        // depended on an intermediate (AssetRateCardEntry, BindingObjectRateCardEntry,
        // AssetAction) that DomainObject never mentioned.
        //
        // Contact.AccountId.OwnerId.Name stands in for that shape: Account is the
        // intermediate, User owns the field, and only User would be named.
        RLM_DecisionTableManagerController.Contributors twoHop =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            twoHop, 'Contact', 'User', 'AccountId.OwnerId.Name', Schema.getGlobalDescribe());
        Assert.isTrue(twoHop.objects.contains('User'), 'The named object is still a dependency.');
        Assert.isTrue(twoHop.objects.contains('Account'),
            'And so is the intermediate the path passes through: ' + twoHop.objects);
        Assert.isTrue(twoHop.unresolvedPaths.isEmpty(), 'A resolvable path is not a gap.');

        // The 'null' sentinel and a same-object column add nothing, and a path with no
        // hops has nothing to walk.
        RLM_DecisionTableManagerController.Contributors ownColumn =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            ownColumn, 'Contact', 'null', 'LastName', Schema.getGlobalDescribe());
        RLM_DecisionTableManagerController.recordContributor(
            ownColumn, 'Contact', 'Contact', 'FirstName', Schema.getGlobalDescribe());
        Assert.isTrue(ownColumn.objects.isEmpty(),
            'The literal string "null" and the table\'s own object are not dependencies: ' +
            ownColumn.objects);

        // An unwalkable path is recorded rather than dropped — the dependency is real
        // even though it cannot be named.
        RLM_DecisionTableManagerController.Contributors unresolvable =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            unresolvable, 'Contact', null, 'NoSuchLookup__x.Name', Schema.getGlobalDescribe());
        Assert.isTrue(unresolvable.objects.isEmpty(), 'Nothing resolved, so nothing is watched.');
        Assert.areEqual(new Set<String>{ 'NoSuchLookup__x.Name' }, unresolvable.unresolvedPaths,
            'But the gap is kept, so the verdict can decline an all-clear.');

        // A polymorphic hop is a gap for the same reason: several possible objects and
        // no basis for picking one.
        RLM_DecisionTableManagerController.Contributors polymorphic =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            polymorphic, 'Task', null, 'WhatId.Name', Schema.getGlobalDescribe());
        Assert.areEqual(new Set<String>{ 'WhatId.Name' }, polymorphic.unresolvedPaths,
            'A polymorphic lookup has no single object to watch.');

        // ⚠ Hops that all resolve, landing on a field that does not exist. This walked
        // "successfully" — objects = [Account], terminal = null — and both callers then
        // classify that null terminal with movesWithoutARecordEdit, which answers false
        // ("nothing moves without an edit") for a field it never saw. The path was
        // therefore watched as if fully understood, and could carry a table to Fresh on
        // a dependency nothing ever classified. A resolved path must be resolved END TO
        // END.
        //
        // DomainObject is deliberately null here: a non-null one is added to objects
        // BEFORE the path is walked, which would mask the walk's own result and leave
        // this asserting nothing. With it null, the walk is the only thing that can
        // put an object in the set.
        RLM_DecisionTableManagerController.Contributors missingTerminal =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            missingTerminal, 'Contact', null, 'AccountId.NoSuchField', Schema.getGlobalDescribe());
        Assert.isTrue(missingTerminal.objects.isEmpty(),
            'A path whose final field does not exist must not be watched as understood: ' +
            missingTerminal.objects);
        Assert.areEqual(new Set<String>{ 'AccountId.NoSuchField' }, missingTerminal.unresolvedPaths,
            'It is recorded as a gap instead, so the verdict declines an all-clear.');

        // ⚠ The SAME-OBJECT arm of that if, which the missing-terminal fix did not
        // reach: a direct path naming a field the primary does not have. No dots, so
        // resolvePath is never called; sourceFields.get returns null and
        // movesWithoutARecordEdit answers false — "nothing moves without an edit" —
        // for a field it never saw, and the column was silently treated as fully
        // covered by the primary probe.
        RLM_DecisionTableManagerController.Contributors noSuchOwnField =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            noSuchOwnField, 'Contact', null, 'NoSuchFieldOnContact', Schema.getGlobalDescribe());
        Assert.areEqual(1, noSuchOwnField.unresolvedPaths.size(),
            'A direct path naming no real field must be recorded, not passed over: ' +
            noSuchOwnField.unresolvedPaths);

        // A column with no FieldPath and no FieldName resolves to no field and must not pass.
        RLM_DecisionTableManagerController.Contributors blankPath =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            blankPath, 'Contact', null, '', Schema.getGlobalDescribe());
        Assert.areEqual(1, blankPath.unresolvedPaths.size(),
            'A blank field path is a gap, not a covered column: ' + blankPath.unresolvedPaths);

        // The control: a REAL direct field on the primary is still silently covered by
        // the primary probe, so the guard is scoped to absent fields rather than to
        // same-object columns generally.
        RLM_DecisionTableManagerController.Contributors realOwnField =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            realOwnField, 'Contact', null, 'LastName', Schema.getGlobalDescribe());
        Assert.isTrue(realOwnField.unresolvedPaths.isEmpty(),
            'A real own-object field needs no gap — the primary probe covers it: ' +
            realOwnField.unresolvedPaths);
    }

    @isTest
    static void aCriterionEndingOnAFieldThatDoesNotExistIsRefused() {
        // The sibling half of the missing-terminal gap: the same walk feeds criterion
        // translation, where treating it as resolved dropped the criterion and watched
        // Account — sound ONLY if the terminal is known not to move on its own, which
        // is exactly what could not be determined here.
        RLM_DecisionTableManagerController.SourcePlan missingTerminal = plan(
            table('Contact', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('AccountId.NoSuchField', 'Equals', 'anything', 'Literal')
            }
        );
        Assert.isNull(missingTerminal.probe,
            'A criterion whose final field cannot be found may not be translated or dropped.');
        Assert.areEqual('Not comparable', missingTerminal.verdict,
            'It must refuse: ' + missingTerminal.reason);

        // And the resolver itself, so the contract is pinned at the source rather than
        // only through its two callers.
        Assert.isNull(
            RLM_DecisionTableManagerController.traversedObjects(
                'AccountId.NoSuchField', Contact.SObjectType.getDescribe().fields.getMap()),
            'Hops that resolve do not make a path resolved when the field does not exist.');
        // The control: the same hop with a REAL terminal still resolves, so the
        // assertion above is about the missing field and not about AccountId.
        Assert.areEqual(
            new List<String>{ 'Account' },
            RLM_DecisionTableManagerController.traversedObjects(
                'AccountId.Name', Contact.SObjectType.getDescribe().fields.getMap()),
            'A path that resolves end to end is unaffected.');
    }

    @isTest
    static void aFormulaFieldIsAGapBecauseItsInputsCannotBeSeen() {
        // ⚠ A formula is evaluated when it is READ, so a table materialising one stores
        // a value whose inputs are invisible here: a cross-object formula moves when the
        // OTHER record changes, TODAY() moves with nothing changing at all, and neither
        // touches the owning record's LastModifiedDate. Apex cannot see what a formula
        // reads — DescribeFieldResult exposes no body, and the REST describe returns
        // calculatedFormula = null for the standard formula fields this actually hits.
        // So it is recorded as a gap rather than guessed at. Measured on a stock build:
        // 4 parameters across 3 tables materialise a formula.
        // Asserted, not skipped: a test that quietly passes when it found nothing to
        // test is indistinguishable from one that verified something. (Contact was the
        // first choice and has NO isCalculated() field — Name is compound, not a
        // formula — which this assertion is what caught.)
        List<String> target = findCalculatedField();
        Assert.isNotNull(target,
            'No formula field found on any candidate object, so this test pins nothing.');
        String objectName = target[0];
        Schema.DescribeFieldResult formula = Schema.getGlobalDescribe().get(objectName)
            .getDescribe().fields.getMap().get(target[1]).getDescribe();
        RLM_DecisionTableManagerController.Contributors found =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            found, objectName, null, formula.getName(), Schema.getGlobalDescribe());
        Assert.areEqual(1, found.unresolvedPaths.size(),
            'A materialised formula must be recorded as an unwatchable dependency: ' +
            found.unresolvedPaths);
        // Asserts the actionable property — the gap NAMES the field, so a user can go
        // and compare it by hand — not the wording. Pinning the phrase "formula" here
        // was wrong the moment the same gap started catching platform-maintained fields
        // too, which is a message this check has no business asserting.
        Assert.isTrue(new List<String>(found.unresolvedPaths)[0].contains(formula.getName()),
            'The gap must name the field, since the fix is to compare it by hand: ' +
            found.unresolvedPaths);

        // A criterion on the same field is REFUSED, not skipped: skipping is sound only
        // while membership is a function of record state.
        RLM_DecisionTableManagerController.SourcePlan result = plan(
            table(objectName, '1'),
            new List<DecisionTableSourceCriteria>{
                criterion(formula.getName(), 'Equals', 'x', 'Literal')
            }
        );
        Assert.isNull(result.probe, 'A formula criterion cannot be widened around.');
        Assert.areEqual('Not comparable', result.verdict, result.reason);

        // Including under IsNull, which consumes no value but still reads the field.
        RLM_DecisionTableManagerController.SourcePlan isNull = plan(
            table(objectName, '1'),
            new List<DecisionTableSourceCriteria>{
                criterion(formula.getName(), 'IsNull', null, 'Literal')
            }
        );
        Assert.isNull(isNull.probe,
            'The operator consuming no value does not stop the FIELD moving underneath it.');

        // ⚠ The control must prove a stored field still TRANSLATES, which means
        // asserting the whereClause — not just that a probe exists. An earlier version
        // asked for 'LastName' on the discovered object; the discovered object is
        // AssetRateCardEntry, which has no LastName, and an unknown field is SKIPPED —
        // which still leaves a non-null probe. It would have passed with every stored
        // field wrongly refused. So the control field is discovered too.
        String storedField = findStoredFilterableField(objectName);
        Assert.isNotNull(storedField, objectName + ' must expose one ordinary stored field.');
        RLM_DecisionTableManagerController.SourcePlan stored = plan(
            table(objectName, '1'),
            new List<DecisionTableSourceCriteria>{
                criterion(storedField, 'Equals', 'x', 'Literal')
            }
        );
        Assert.isNotNull(stored.probe, 'A stored field still translates: ' + stored.reason);
        Assert.isTrue(stored.probe.whereClause.startsWith(storedField),
            'And actually reaches the query rather than being skipped: "' +
            stored.probe.whereClause + '"');
    }

    /** A plain stored field: not calculated, not platform-maintained, filterable, STRING. */
    private static String findStoredFilterableField(String objectName) {
        for (Schema.SObjectField f :
                Schema.getGlobalDescribe().get(objectName).getDescribe().fields.getMap().values()) {
            Schema.DescribeFieldResult fdr = f.getDescribe();
            if (!fdr.isCalculated() && fdr.isFilterable() && fdr.isAccessible()
                    && fdr.getType() == Schema.DisplayType.STRING
                    && !RLM_DecisionTableManagerController.PLATFORM_MAINTAINED_FIELDS
                        .contains(fdr.getName().toLowerCase())) {
                return fdr.getName();
            }
        }
        return null;
    }

    @isTest
    static void aPlatformMaintainedFieldIsAGapEvenThoughItIsNotAFormula() {
        // ⚠ isCalculated() is FALSE for these, so the formula check alone let them
        // through. Measured on Account/Opportunity/Contact/Product2. LastActivityDate is
        // the sharpest: DATE-typed and filterable, so it also clears the ordering gate
        // and a criterion on it would be FULLY TRANSLATED — the only case found where
        // translation itself is unsound, rather than a skip or a coercion. A row crosses
        // its boundary when a Task is logged, moving no LastModifiedDate anywhere.
        Map<String, Schema.SObjectField> accountFields =
            Account.SObjectType.getDescribe().fields.getMap();
        Assert.isFalse(accountFields.get('lastvieweddate').getDescribe().isCalculated(),
            'If this ever becomes true the deny-set is redundant — but it is false today, ' +
            'which is exactly why the deny-set exists.');

        // ⚠ LastActivityDate was in this set and is NOT any more. Measured live:
        // inserting a Task moved LastActivityDate AND SystemModstamp while
        // LastModifiedDate stayed put, so the witness sees it and denying it was pure
        // over-refusal. Pinned as a usable field so a well-meaning re-add fails here.
        RLM_DecisionTableManagerController.SourcePlan activity = plan(
            table('Account', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('LastActivityDate', 'Equals', '2026-01-01', 'Literal')
            }
        );
        Assert.areEqual('LastActivityDate = :dtCriterion0', activity.probe.whereClause,
            'SystemModstamp moves when LastActivityDate does, so it is measurable: ' +
            activity.reason);

        for (String fieldName : new List<String>{ 'LastViewedDate', 'LastReferencedDate' }) {
            RLM_DecisionTableManagerController.SourcePlan result = plan(
                table('Account', '1'),
                new List<DecisionTableSourceCriteria>{
                    criterion(fieldName, 'Equals', '2026-01-01', 'Literal')
                }
            );
            Assert.isNull(result.probe,
                fieldName + ' moves without a record edit, so it must not be measured against.');
            Assert.areEqual('Not comparable', result.verdict, result.reason);

            RLM_DecisionTableManagerController.Contributors found =
                new RLM_DecisionTableManagerController.Contributors();
            RLM_DecisionTableManagerController.recordContributor(
                found, 'Account', null, fieldName, Schema.getGlobalDescribe());
            Assert.areEqual(1, found.unresolvedPaths.size(),
                'And materialising it must be recorded as a gap: ' + fieldName);
        }

        // LastModifiedDate is deliberately NOT in the set: it moving IS a record edit,
        // which is the very thing every probe watches.
        //
        // ⚠ The value must be one Datetime.valueOf can actually parse ('yyyy-MM-dd
        // HH:mm:ss'). An earlier version passed ISO-8601 with a Z, which coerces to
        // null — so the criterion took the SKIP path, and asserting a non-null verdict
        // proved only "not refused" while claiming to prove "usable". The same vacuous
        // shape this very commit fixed twenty lines up.
        // ⚠ It is SKIPPED, not refused — and the distinction is the whole point. A
        // datetime is skipped because the engine's parse zone is unestablished, which
        // widens the comparison and stays sound. Being in the deny-set would REFUSE the
        // table instead. Asserting the reason distinguishes the two; asserting a
        // non-null probe would not, since both leave one.
        RLM_DecisionTableManagerController.SourcePlan lmd = plan(
            table('Account', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('LastModifiedDate', 'Equals', '2026-01-01 00:00:00', 'Literal')
            }
        );
        Assert.areNotEqual('Not comparable', lmd.verdict,
            'LastModifiedDate moving IS a record edit, so it must never be refused: ' + lmd.reason);
        Assert.areEqual(1, lmd.unreproducedCriteria.size(), 'It is skipped, not translated.');
        Assert.isTrue(lmd.unreproducedCriteria[0].contains('not '),
            'And skipped for the unestablished-comparison reason, not as an unwatchable ' +
            'field: ' + lmd.unreproducedCriteria[0]);

        // ⚠ CURRENCY gets the same treatment as DATETIME, and for a parallel reason:
        // isOrderedType already excludes it because ordering is ambiguous in a
        // multicurrency org, and equality is ambiguous for exactly the same reason —
        // stored amount, corporate-currency amount and converted amount are three
        // different numbers. Refusing only ordering was an inconsistency; this was
        // caught one review round AFTER the identical DATETIME fix, which is what
        // sweeping the class rather than the cited line is supposed to prevent.
        Assert.areEqual(Schema.DisplayType.CURRENCY,
            PricebookEntry.UnitPrice.getDescribe().getType(),
            'UnitPrice must still be the CURRENCY field this pins.');
        RLM_DecisionTableManagerController.SourcePlan money = plan(
            table('PricebookEntry', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('UnitPrice', 'Equals', '10', 'Literal')
            }
        );
        Assert.areEqual('', money.probe.whereClause,
            'A currency comparison must not reach the query: ' + money.reason);
        Assert.areEqual(1, money.unreproducedCriteria.size(),
            'It is skipped and the comparison widened, which stays sound.');

        // Control: an ordinary number on the same object still translates, so the guard
        // is scoped to CURRENCY rather than to numbers generally.
        RLM_DecisionTableManagerController.SourcePlan plainNumber = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal')
            }
        );
        Assert.areEqual('ProductCode = :dtCriterion0', plainNumber.probe.whereClause,
            'Non-currency comparisons are unaffected: ' + plainNumber.reason);

        // A DATE field still translates — only DATETIME carries the zone ambiguity.
        RLM_DecisionTableManagerController.SourcePlan dateField = plan(
            table('Contact', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('Birthdate', 'Equals', '1990-01-01', 'Literal')
            }
        );
        Assert.areEqual('Birthdate = :dtCriterion0', dateField.probe.whereClause,
            'Date.valueOf carries no timezone, so a DATE boundary is unambiguous: ' +
            dateField.reason);
    }

    @isTest
    static void everyProbeWatchesSystemModstampNotLastModifiedDate() {
        // ⚠ LastModifiedDate records what a USER changed. SystemModstamp also advances
        // for internal processes that leave LastModifiedDate alone — Email Bounce
        // Management, picklist maintenance, roll-up recalculation, and an open-ended set
        // Salesforce does not enumerate. Watching the narrower stamp meant any of those
        // could change what a refresh materialises while every probe stayed older than
        // the sync: a confident false Fresh that no deny-list could have covered.
        //
        // Salesforce's own replication API (getUpdated) keys on SystemModstamp for the
        // same reason — "what changed since T" is exactly this question.
        // ⚠ Asserts the GENERATED QUERY, because nothing else can tell the two stamps
        // apart here: fixture rows have identical SystemModstamp and LastModifiedDate,
        // so a probe that silently reverted to the narrower stamp returns the same value
        // and passes every timestamp assertion. The first version of this test did
        // exactly that — it passed under the regression its own name claims to prevent.
        RLM_DecisionTableManagerController.SourcePlan plain =
            plan(table('Product2', null), new List<DecisionTableSourceCriteria>());
        Assert.areEqual(
            'SELECT COUNT(Id) srcCount, MAX(SystemModstamp) newest FROM Product2',
            RLM_DecisionTableManagerController.probeSoql(plain.probe),
            'The probe must measure SystemModstamp, not LastModifiedDate.');

        RLM_DecisionTableManagerController.SourcePlan filtered = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal')
            }
        );
        Assert.isTrue(
            RLM_DecisionTableManagerController.probeSoql(filtered.probe)
                .startsWith('SELECT COUNT(Id) srcCount, MAX(SystemModstamp) newest FROM Product2 WHERE '),
            'And keep measuring it once a filter is attached.');

        Assert.areEqual('SystemModstamp', RLM_DecisionTableManagerController.WITNESS_FIELD,
            'The witness must be the broader stamp.');

        RLM_DecisionTableManagerController.SourcePlan result =
            plan(table('Product2', null), new List<DecisionTableSourceCriteria>());
        Map<String, RLM_DecisionTableManagerController.ProbeResult> results =
            RLM_DecisionTableManagerController.runProbes(
                new Map<String, RLM_DecisionTableManagerController.SourceProbe>{
                    result.probe.key() => result.probe
                });
        RLM_DecisionTableManagerController.ProbeResult probed = results.get(result.probe.key());
        Assert.isTrue(probed.ran, 'The probe must run against the witness: ' + probed.failureReason);

        // And it really is the newest SystemModstamp — asserted against the org rather
        // than against the string, so a query that silently changed field would fail.
        AggregateResult expected = [SELECT MAX(SystemModstamp) newest FROM Product2];
        Assert.areEqual((Datetime) expected.get('newest'), probed.newest,
            'The probe must report MAX(SystemModstamp).');

        // An object with no witness cannot be measured at all, rather than measured
        // against something else.
        Assert.isTrue(Product2.SObjectType.getDescribe().fields.getMap()
                .containsKey(RLM_DecisionTableManagerController.WITNESS_FIELD.toLowerCase()),
            'The existence guard keys on the same field the query selects.');
    }

    /**
     * The first readable formula field on a candidate object, as {object, field}.
     *
     * Discovered rather than hardcoded to one field, so the test pins the BEHAVIOUR and
     * not one org's schema. The candidates are the objects measured to carry formula
     * fields that decision tables actually materialise on a stock build —
     * AssetRateCardEntry.BindingObjectFormula and TaxRate.State/Country — with ordinary
     * standard objects behind them.
     */
    private static List<String> findCalculatedField() {
        Map<String, Schema.SObjectType> globalDescribe = Schema.getGlobalDescribe();
        for (String objectName : new List<String>{
                'AssetRateCardEntry', 'TaxRate', 'Opportunity', 'Case', 'Account', 'Product2' }) {
            Schema.SObjectType sot = globalDescribe.get(objectName);
            if (sot == null) {
                continue;
            }
            for (Schema.SObjectField f : sot.getDescribe().fields.getMap().values()) {
                Schema.DescribeFieldResult fdr = f.getDescribe();
                // ⚠ Skip formulas the platform documents as own-record: those are
                // deliberately NOT gaps, so selecting one would make this test assert
                // the opposite of the behaviour it names.
                if (fdr.isCalculated() && fdr.isAccessible()
                        && !RLM_DecisionTableManagerController.OWN_RECORD_FORMULAS.contains(
                               objectName.toLowerCase() + '.' + fdr.getName().toLowerCase())) {
                    return new List<String>{ objectName, fdr.getName().toLowerCase() };
                }
            }
        }
        return null;
    }

    @isTest
    static void aSelfReferentialColumnIsKeptWhenThePrimaryProbeIsFiltered() {
        // ⚠ A hop back to the table's OWN object is not redundant when the primary probe
        // is FILTERED: the probe then measures only the rows the table holds, while the
        // column materialises a field from a row that may sit OUTSIDE that filter. Same
        // object, different row set — and dropping it as "already probed" was a real
        // false-Fresh path.
        RLM_DecisionTableManagerController.Contributors found =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            found, 'Contact', null, 'ReportsToId.LastName', Schema.getGlobalDescribe());
        Assert.isTrue(found.objects.contains('Contact'),
            'The hop back to the primary object must survive: ' + found.objects);

        // Filtered: the self-reference earns its own UNFILTERED probe.
        RLM_DecisionTableManagerController.SourcePlan filtered = planWithJoins(
            table('Contact', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('LastName', 'Equals', 'DTM Match 0', 'Literal')
            },
            new Set<String>{ 'Contact' }
        );
        Assert.areEqual(1, filtered.joinedProbes.size(),
            'A filtered primary cannot see an out-of-filter row of its own object.');
        Assert.areEqual('', filtered.joinedProbes[0].whereClause,
            'And the probe that covers it must be unfiltered.');
        Assert.areNotEqual(filtered.probe.key(), filtered.joinedProbes[0].key(),
            'So it is a genuinely different query, not a duplicate.');

        // Unfiltered: it IS redundant, and is dropped rather than listed as extra.
        RLM_DecisionTableManagerController.SourcePlan unfiltered = planWithJoins(
            table('Contact', null), new List<DecisionTableSourceCriteria>(),
            new Set<String>{ 'Contact' });
        Assert.areEqual(0, unfiltered.joinedProbes.size(),
            'An unfiltered primary probe already covers every row of its own object.');
        Assert.isTrue(unfiltered.contributingObjects.isEmpty(),
            'And the pane must not claim the table "also reads" itself.');
    }

    @isTest
    static void contributorsThatCouldNotBeListedBlockAnAllClear() {
        // ⚠ The failure this pins is a fix that stops the damage without propagating
        // the signal. If the parameter scan throws — a user without read access to
        // DecisionTableParameter is enough — every table silently reverts to the
        // primary-only comparison this whole mechanism replaced, and reports a
        // confident Fresh with its contributors switched off. Not knowing what a table
        // reads has to read the same as not being able to check it.
        //
        // This asserts PROPAGATION of the flag, not the loader's scoping — the catch
        // path cannot be provoked from a test. The scoping is instead correct by
        // construction: the catch flags every table unconditionally, so there is no
        // scope left to get wrong. It once excluded SingleSobject on a measurement the
        // v67 reference disproves; a conditional there is what needed the test.
        DecisionTable dt = joinedTable(Datetime.newInstance(2026, 9, 1, 0, 0, 0));
        RLM_DecisionTableManagerController.SourcePlan plan =
            planWithUnknownContributors(dt, new Set<String>());

        Assert.isNotNull(plan.probe, 'The primary is still probed: ' + plan.reason);
        Assert.isTrue(plan.contributorsUnenumerable,
            'The plan must carry the fact that the dependency list could not be built.');

        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(info, dt, plan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                plan.probe.key() => probeResult(Datetime.newInstance(2026, 1, 1, 0, 0, 0), 5)
            });

        Assert.areEqual('Not comparable', info.staleness,
            'A sync later than the primary must not read Fresh when the contributors are ' +
            'unknown: ' + info.stalenessReason);
        Assert.isTrue(info.stalenessReason.contains('could not be listed'),
            'And the reason must say the list could not be built, since the fix differs ' +
            'from an unreadable object: ' + info.stalenessReason);

        // Stale still stands — an unseen contributor could only add evidence.
        RLM_DecisionTableManagerController.DecisionTableInfo stale =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(stale, dt, plan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                plan.probe.key() => probeResult(Datetime.newInstance(2026, 12, 1, 0, 0, 0), 5)
            });
        Assert.areEqual('Stale', stale.staleness,
            'An unknown contributor cannot rescue a table the primary already condemns: ' +
            stale.stalenessReason);
    }

    @isTest
    static void aContributorPathThatCannotBeResolvedBlocksAnAllClear() {
        // A multi-hop FieldPath whose hops do not resolve names a dependency that
        // exists and cannot be watched. Recorded rather than dropped, for the same
        // reason an unresolvable DomainObject is.
        DecisionTable dt = joinedTable(Datetime.newInstance(2026, 9, 1, 0, 0, 0));
        RLM_DecisionTableManagerController.Contributors contributors =
            new RLM_DecisionTableManagerController.Contributors();
        contributors.unresolvedPaths.add('NoSuchLookup__x.SomethingId.Name');

        RLM_DecisionTableManagerController.SourcePlan plan =
            RLM_DecisionTableManagerController.planSource(
                dt, new List<DecisionTableSourceCriteria>(), Schema.getGlobalDescribe(), contributors);

        Assert.isTrue(plan.unreadableContributors.contains('NoSuchLookup__x.SomethingId.Name'),
            'An unresolvable column path must survive into the plan: ' + plan.unreadableContributors);

        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(info, dt, plan,
            new Map<String, RLM_DecisionTableManagerController.ProbeResult>{
                plan.probe.key() => probeResult(Datetime.newInstance(2026, 1, 1, 0, 0, 0), 5)
            });
        Assert.areEqual('Not comparable', info.staleness,
            'And must block the all-clear: ' + info.stalenessReason);
    }

    @isTest
    static void anUncheckableContributorBlocksAnAllClear() {
        // Fresh must not survive an unread contributor: something that could have
        // changed was never looked at, so there is no basis for an all-clear. Stale
        // would still stand, because an unseen change could only add to it.
        DecisionTable dt = (DecisionTable) JSON.deserialize(
            JSON.serialize(new Map<String, Object>{
                'DeveloperName' => 'DTM_Unread', 'SetupName' => 'DTM Unread',
                'SourceObject' => 'Product2', 'DataSourceType' => 'MultipleSobjects',
                'LastSyncDate' => Datetime.now().addYears(1)
            }),
            DecisionTable.class
        );
        RLM_DecisionTableManagerController.SourcePlan plan = planWithJoins(
            dt, new List<DecisionTableSourceCriteria>(), new Set<String>{ 'Contact' });

        // Only the primary result is supplied — the contributor's probe "did not run".
        Map<String, RLM_DecisionTableManagerController.SourceProbe> primaryOnly =
            new Map<String, RLM_DecisionTableManagerController.SourceProbe>{
                plan.probe.key() => plan.probe
            };
        Map<String, RLM_DecisionTableManagerController.ProbeResult> results =
            RLM_DecisionTableManagerController.runProbes(primaryOnly);

        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(info, dt, plan, results);

        Assert.areNotEqual('Fresh', info.staleness,
            'An all-clear must not be issued while a contributing object went unchecked.');
        Assert.areEqual('Not comparable', info.staleness, info.stalenessReason);
        Assert.isTrue(info.stalenessReason.contains('Contact'),
            'The reason must name what could not be checked: ' + info.stalenessReason);
    }

    @isTest
    static void aPicklistLabelBoundInsteadOfItsApiNameIsRefused() {
        // The mechanism the empty-source guard structurally cannot catch: under Equals
        // it under-matches to zero, but under NotEquals it matches EVERYTHING and
        // produces a confident wrong verdict no later guard can see. Caught at
        // translation time instead, where the class does its refusing.
        Schema.DescribeFieldResult family = Product2.Family.getDescribe();
        String label;
        String apiValue;
        for (Schema.PicklistEntry entry : family.getPicklistValues()) {
            if (entry.isActive()) {
                apiValue = entry.getValue();
                label = entry.getLabel();
                break;
            }
        }
        Assert.isNotNull(apiValue, 'Product2.Family must expose an active picklist value to test with.');

        Assert.isNull(RLM_DecisionTableManagerController.picklistValueProblem(family, apiValue),
            'A real API value must pass: ' + apiValue);

        String bogus = 'ZZ Not A Family Value';
        String problem = RLM_DecisionTableManagerController.picklistValueProblem(family, bogus);
        if (family.isRestrictedPicklist()) {
            Assert.isNotNull(problem, 'A restricted picklist must reject a value it cannot hold.');
        } else {
            // Unrestricted: data may legitimately sit outside the defined list, so a
            // non-matching value is not by itself evidence of a mistranslation.
            Assert.isNull(problem, 'An unrestricted picklist must not refuse unlisted data.');
        }

        // Non-picklist fields are unaffected.
        Assert.isNull(
            RLM_DecisionTableManagerController.picklistValueProblem(
                Product2.ProductCode.getDescribe(), 'anything'),
            'The check must only apply to picklists.');
    }

    @isTest
    static void nonLiteralValueTypeIsRefused() {
        // ⚠ This is the one skip class where widening is NOT sound, so it is refused
        // rather than watched. Dropping an AND-ed conjunct proves nothing changed only
        // while the conjunct itself is fixed: a Parameter/Formula/Lookup value resolves
        // when the table is refreshed, so the boundary can move with no record edited
        // and no LastModifiedDate anywhere to witness it. A Formula meaning
        // "StartDate <= TODAY" starts admitting a row at midnight while every probe
        // still reads Fresh. Nothing to watch means nothing to skip toward.
        for (String valueType : new List<String>{ 'Parameter', 'Formula', 'Lookup', 'Picklist' }) {
            RLM_DecisionTableManagerController.SourcePlan result = plan(
                table('Product2', '1'),
                new List<DecisionTableSourceCriteria>{
                    criterion('ProductCode', 'Equals', TEST_CODE_MATCH, valueType)
                }
            );
            Assert.isNull(result.probe,
                valueType + ' resolves at refresh time, so the table must get no verdict.');
            Assert.areEqual('Not comparable', result.verdict,
                'And be reported as uncomparable rather than measured: ' + result.reason);
        }

        // A traversal is refused for the same reason, even though its objects COULD be
        // watched — watching them does not cover the boundary moving. The ValueType
        // gate therefore has to run before the traversal branch, not after it.
        RLM_DecisionTableManagerController.SourcePlan traversing = plan(
            table('PricebookEntry', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('Product2Id.ProductCode', 'Equals', 'x', 'Formula')
            }
        );
        Assert.isNull(traversing.probe,
            'Watching the traversed object does not make a moving boundary visible.');

        // IsNull compares against no value at all, so whatever ValueType is stamped on
        // it, its membership stays a function of record state — still skippable.
        RLM_DecisionTableManagerController.SourcePlan isNull = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'IsNull', null, 'Formula')
            }
        );
        Assert.isNotNull(isNull.probe,
            'A null check has no boundary to move: ' + isNull.reason);
        Assert.areEqual('ProductCode = null', isNull.probe.whereClause,
            'And it is reproduced exactly, not skipped.');
    }

    @isTest
    static void aCriterionWithNoFieldNameIsRefusedRatherThanSkipped() {
        // Skipping needs something to watch instead, and an unnamed field resolves to
        // no object at all.
        RLM_DecisionTableManagerController.SourcePlan result = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('   ', 'Equals', 'x', 'Literal')
            }
        );
        Assert.isNull(result.probe, 'An unnamed field cannot be watched, so it must not be dropped.');
        Assert.areEqual('Not comparable', result.verdict, result.reason);
    }

    @isTest
    static void operatorWithoutAnUnambiguousSoqlMeaningIsSkippedAndWidened() {
        for (String operator : new List<String>{ 'Contains', 'Matches', 'ExistsIn', 'DoesNotExistIn', 'DoesNotMatch' }) {
            RLM_DecisionTableManagerController.SourcePlan result = plan(
                table('Product2', '1'),
                new List<DecisionTableSourceCriteria>{
                    criterion('ProductCode', operator, TEST_CODE_MATCH, 'Literal')
                }
            );
            Assert.areEqual('', result.probe.whereClause,
                operator + ' has no established SOQL equivalent, so it must not reach the query.');
            Assert.areEqual(1, result.unreproducedCriteria.size(),
                'It must be recorded as unreproduced: ' + result.unreproducedCriteria);
            Assert.isTrue(result.unreproducedCriteria[0].contains(operator),
                'And name the operator: ' + result.unreproducedCriteria[0]);
        }
    }

    @isTest
    static void orderingOperatorsAreSkippedOnTypesWithNoAgreedOrdering() {
        // SOQL will compare text lexicographically, but the decision-table engine's
        // GreaterThan on a picklist plausibly means declaration order, and on an Id or
        // email it means nothing anyone intended. Two orderings that silently disagree
        // is the same hazard that keeps MULTIPICKLIST and Contains out.
        for (String operator : new List<String>{ 'GreaterThan', 'GreaterOrEqual', 'LessThan', 'LessOrEqual' }) {
            RLM_DecisionTableManagerController.SourcePlan textResult = plan(
                table('Product2', '1'),
                new List<DecisionTableSourceCriteria>{
                    criterion('ProductCode', operator, 'M', 'Literal')
                }
            );
            Assert.areEqual('', textResult.probe.whereClause,
                operator + ' on text has no agreed ordering, so it must not reach the query.');
            Assert.isTrue(textResult.unreproducedCriteria[0].contains('compares order'),
                'The skip must name the reason: ' + textResult.unreproducedCriteria[0]);
        }

        // Equality on TEXT is unaffected by this gate, which refuses ordering only.
        // ⚠ Not a general rule, and stating it as one is how the isOrderedType doc went
        // stale: DATETIME and CURRENCY are refused for EVERY operator by a separate
        // guard, equality included, because it is their bound VALUE that cannot be
        // pinned down. Their equality refusal is pinned in
        // aPlatformMaintainedFieldIsAGapEvenThoughItIsNotAFormula — LastModifiedDate
        // Equals and UnitPrice Equals — not here.
        RLM_DecisionTableManagerController.SourcePlan equality = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal')
            }
        );
        Assert.isNotNull(equality.probe, 'Equality on text stays usable: ' + equality.reason);

        // And an ordering operator still builds a clause where the ordering IS agreed.
        // Asserted end-to-end, not just through isOrderedType, so the ACCEPT direction
        // is pinned by a real clause and not only the refuse direction.
        RLM_DecisionTableManagerController.SourcePlan ordered = plan(
            table('Contact', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('Birthdate', 'GreaterThan', '1990-01-01', 'Literal')
            }
        );
        Assert.isNotNull(ordered.probe, 'A date field has one ordering: ' + ordered.reason);
        Assert.areEqual('Birthdate > :dtCriterion0', ordered.probe.whereClause,
            'The ordering operator must reach SOQL as a bound comparison.');
        Assert.areEqual(Date.newInstance(1990, 1, 1), ordered.probe.binds.get('dtCriterion0'),
            'The boundary must be bound as a Date, not as text.');

        Assert.isTrue(RLM_DecisionTableManagerController.isOrderedType(Schema.DisplayType.DOUBLE),
            'Numbers have one ordering.');
        Assert.isTrue(RLM_DecisionTableManagerController.isOrderedType(Schema.DisplayType.DATE),
            'Dates have one ordering — Date.valueOf carries no timezone.');
        Assert.isFalse(RLM_DecisionTableManagerController.isOrderedType(Schema.DisplayType.PICKLIST),
            'A picklist has two candidate orderings, which is the problem.');
        Assert.isFalse(RLM_DecisionTableManagerController.isOrderedType(Schema.DisplayType.DATETIME),
            'A datetime ordering is obvious but its bound boundary is not — parse zone unestablished.');
        Assert.isFalse(RLM_DecisionTableManagerController.isOrderedType(Schema.DisplayType.CURRENCY),
            'Currency ordering is ambiguous in a multicurrency org.');
    }

    @isTest
    static void unknownFieldIsSkippedRatherThanQueried() {
        RLM_DecisionTableManagerController.SourcePlan result = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('NoSuchField__x', 'Equals', 'x', 'Literal')
            }
        );
        Assert.areEqual('', result.probe.whereClause,
            'A field that does not exist must not be filtered on.');
        Assert.areEqual(1, result.unreproducedCriteria.size(),
            'It is skipped and the comparison widened, never guessed at.');
    }

    @isTest
    static void aPartlyReproducibleFilterIsAppliedInPartAndWidened() {
        // Applying only the reproducible half is SOUND here precisely because the
        // criteria are ANDed: the probe then covers a superset of the table's rows, so
        // a newest change predating the sync still proves the real set did not change.
        // The error can only be an over-report of Stale.
        RLM_DecisionTableManagerController.SourcePlan result = plan(
            table('PricebookEntry', '1 AND 2'),
            new List<DecisionTableSourceCriteria>{
                criterion('IsActive', 'Equals', 'true', 'Literal'),
                criterion('Product2Id.ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal')
            }
        );
        Assert.isNotNull(result.probe, 'The reproducible half still buys precision: ' + result.reason);
        Assert.areEqual('IsActive = :dtCriterion0', result.probe.whereClause,
            'Only the reproducible criterion may appear, and the other must not be guessed.');
        Assert.isTrue(result.contributingObjects.contains('Product2'),
            'The unreproduced half is watched.');
        Assert.areEqual(1, result.unreproducedCriteria.size(), 'And recorded as unreproduced.');
    }

    @isTest
    static void unreadableSourceObjectIsUnknownNotFresh() {
        RLM_DecisionTableManagerController.SourcePlan result =
            plan(table('NoSuchObject__x', null), new List<DecisionTableSourceCriteria>());

        Assert.isNull(result.probe, 'A source object that does not exist cannot be probed.');
        Assert.areEqual('Unknown', result.verdict,
            'A source that cannot be read is Unknown — never Fresh, which is what swallowing the failure would produce.');
    }

    // ---- condition logic ------------------------------------------------------

    @isTest
    static void plainConjunctionsAreAcceptedAndEverythingElseIsRefused() {
        // Blank and the platform's own default ("1", "1 AND 2") mean plain AND.
        Assert.isTrue(RLM_DecisionTableManagerController.isPlainConjunction(null, 0), 'null logic is a plain AND.');
        Assert.isTrue(RLM_DecisionTableManagerController.isPlainConjunction('', 0), 'blank logic is a plain AND.');
        Assert.isTrue(RLM_DecisionTableManagerController.isPlainConjunction('1', 1), '"1" is a plain AND.');
        Assert.isTrue(RLM_DecisionTableManagerController.isPlainConjunction('1 AND 2', 2), '"1 AND 2" is a plain AND.');
        Assert.isTrue(RLM_DecisionTableManagerController.isPlainConjunction('2 AND 1', 2), 'AND commutes, so order is irrelevant.');
        Assert.isTrue(RLM_DecisionTableManagerController.isPlainConjunction(' 1 and 2 ', 2), 'Case and padding are irrelevant.');

        Assert.isFalse(RLM_DecisionTableManagerController.isPlainConjunction('1 OR 2', 2), 'OR is not a conjunction.');
        Assert.isFalse(RLM_DecisionTableManagerController.isPlainConjunction('1 AND (2 OR 3)', 3), 'Grouped logic is not reproduced.');
        Assert.isFalse(RLM_DecisionTableManagerController.isPlainConjunction('NOT 1', 1), 'Negation is not reproduced.');
        Assert.isFalse(RLM_DecisionTableManagerController.isPlainConjunction('1OR2', 2), 'A missing separator must not slip through.');
        Assert.isFalse(RLM_DecisionTableManagerController.isPlainConjunction('x AND 2', 2), 'A non-numeric token is not a criterion reference.');
        // Coverage matters as much as shape: accepting this would silently drop criterion 3.
        Assert.isFalse(RLM_DecisionTableManagerController.isPlainConjunction('1 AND 2', 3), 'Every criterion must be referenced.');
        Assert.isFalse(RLM_DecisionTableManagerController.isPlainConjunction('1 AND 1', 2), 'A repeated reference does not cover both criteria.');
    }

    @isTest
    static void customConditionLogicRefusesTheTable() {
        RLM_DecisionTableManagerController.SourcePlan result = plan(
            table('Product2', '1 OR 2'),
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal'),
                criterion('IsActive', 'Equals', 'true', 'Literal')
            }
        );
        Assert.isNull(result.probe, 'OR logic is not reproduced, so the table cannot be measured.');
        Assert.areEqual('Not comparable', result.verdict, 'Unreproduced logic is not a verdict.');
        Assert.isTrue(result.reason.contains('1 OR 2'), 'The reason must quote the logic: ' + result.reason);
    }

    // ---- a filtered probe that finds nothing -----------------------------------

    /** Runs a table's plan and returns the verdict, the way getDecisionTables does. */
    private static RLM_DecisionTableManagerController.DecisionTableInfo verdictFor(
        DecisionTable dt, List<DecisionTableSourceCriteria> criteria
    ) {
        RLM_DecisionTableManagerController.SourcePlan plan = plan(dt, criteria);
        Map<String, RLM_DecisionTableManagerController.SourceProbe> probes =
            new Map<String, RLM_DecisionTableManagerController.SourceProbe>();
        if (plan.probe != null) {
            probes.put(plan.probe.key(), plan.probe);
        }
        if (plan.unfilteredProbe != null) {
            probes.put(plan.unfilteredProbe.key(), plan.unfilteredProbe);
        }
        Map<String, RLM_DecisionTableManagerController.ProbeResult> results =
            RLM_DecisionTableManagerController.runProbes(probes);

        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);
        RLM_DecisionTableManagerController.applySourceVerdict(info, dt, plan, results);
        return info;
    }

    @isTest
    static void aFilterMatchingNothingOverAPOPULATEDObjectGetsNoVerdict() {
        // The dangerous case. "No rows matched" has two causes that look identical from
        // the result: the filter genuinely matches nothing, or the translation
        // over-restricted (a picklist label bound where SOQL wants the API name, a
        // datetime parsed in the wrong zone). Product2 HAS rows here, so the zero came
        // from the filter — and which of the two it was cannot be known.
        Test.startTest();
        RLM_DecisionTableManagerController.DecisionTableInfo info = verdictFor(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'Equals', 'ZZ-DTM-NOTHING-MATCHES-THIS', 'Literal')
            }
        );
        Test.stopTest();

        Assert.areNotEqual('Fresh', info.staleness,
            'A filter matching nothing over an object that HAS rows must not be called Fresh — ' +
            'that is exactly the false all-clear every refusal in this class exists to prevent.');
        Assert.areEqual('Not comparable', info.staleness,
            'It should be reported as not comparable: ' + info.stalenessReason);
        Assert.isTrue(info.stalenessReason.contains('does hold visible rows'),
            'The reason must say why the zero is untrustworthy: ' + info.stalenessReason);
        // ⚠ And "visible" must survive here too. A zero row count means three different
        // things — an empty source, a filter translated too narrowly, or rows the CALLER
        // cannot see — and the probe is USER_MODE, so no count in this class can rule the
        // third one out. Every sentence built from a count says so.
        Assert.isTrue(info.stalenessReason.contains('visible'),
            'A count-derived reason must stay scoped to the caller: ' + info.stalenessReason);
    }

    @isTest
    static void aFilterOverAnEMPTYObjectIsStillFresh() {
        // The benign twin: no Contacts exist, so there is nothing for a filter to
        // over-restrict and the zero is trustworthy. Refusing here would throw away a
        // correct verdict — the disambiguation exists to keep this case usable.
        Test.startTest();
        RLM_DecisionTableManagerController.DecisionTableInfo info = verdictFor(
            table('Contact', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('LastName', 'Equals', 'ZZDtmNoSuchLastName', 'Literal')
            }
        );
        Test.stopTest();

        Assert.areEqual('Fresh', info.staleness,
            'An empty source object leaves no room for a mistranslated filter: ' + info.stalenessReason);
        // Asserted on the claim, not the sentence: what must survive rewording is that
        // the reason says the criteria excluded nothing, which is what separates this
        // from a filter that matched none of a populated object.
        Assert.isTrue(info.stalenessReason.contains('excluded nothing'),
            'The reason must distinguish this from a filter that excluded rows: ' + info.stalenessReason);
    }

    @isTest
    static void criteriaAppliedIsNotClaimedWhenNoProbeResultWasRead() {
        // An empty result map is what a probe skipped by the query cap looks like.
        // Claiming criteriaApplied there would caption an Unknown with "the verdict
        // above covers only these rows" — a verdict that does not exist.
        DecisionTable dt = table('Product2', '1');
        RLM_DecisionTableManagerController.SourcePlan plan = plan(
            dt,
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal')
            }
        );
        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(dt);

        RLM_DecisionTableManagerController.applySourceVerdict(
            info, dt, plan, new Map<String, RLM_DecisionTableManagerController.ProbeResult>());

        Assert.areEqual('Unknown', info.staleness, 'No probe result means no verdict.');
        Assert.isFalse(info.criteriaApplied,
            'criteriaApplied must not be claimed when nothing was measured.');
    }

    // ---- the post-spin check --------------------------------------------------

    @isTest
    static void aSyncOlderThanTheOrgMeansTheTableWasBuiltSomewhereElse() {
        // The Trialforce case: a new org inherits the template's decision tables
        // INCLUDING their LastSyncDate, so every table arrives looking synced while
        // holding rows computed in a different org. The timestamp is real, it is just
        // not from here, so no source comparison can catch it.
        Datetime orgCreated = Datetime.newInstance(2026, 7, 23, 15, 9, 59);

        String inherited = RLM_DecisionTableManagerController.neverBuiltInThisOrgReason(
            orgCreated.addDays(-30), orgCreated);
        Assert.isNotNull(inherited, 'A sync predating the org must be reported.');
        Assert.isTrue(inherited.contains('predates this org'),
            'The reason must explain that the sync happened elsewhere: ' + inherited);

        Assert.isNull(
            RLM_DecisionTableManagerController.neverBuiltInThisOrgReason(orgCreated.addDays(1), orgCreated),
            'A sync after the org was created was performed in this org.');

        String never = RLM_DecisionTableManagerController.neverBuiltInThisOrgReason(null, orgCreated);
        Assert.isNotNull(never, 'A table that was never refreshed must be reported.');
        Assert.isTrue(never.contains('Never'), 'The reason must say it was never refreshed: ' + never);

        // If the org create date cannot be read the check is skipped rather than
        // measuring every table against an invented date.
        Assert.isNull(
            RLM_DecisionTableManagerController.neverBuiltInThisOrgReason(orgCreated.addDays(-30), null),
            'Without an org create date the spin check must not fire.');
        Assert.isNotNull(RLM_DecisionTableManagerController.neverBuiltInThisOrgReason(null, null),
            'A null sync is still "never refreshed" even with no org date to compare.');
    }

    @isTest
    static void aProbeReportsHowManyRowsFeedTheTable() {
        // Setup creates 3 matching + 1 other Product2.
        RLM_DecisionTableManagerController.SourcePlan matching = plan(
            table('Product2', '1'),
            new List<DecisionTableSourceCriteria>{
                criterion('ProductCode', 'Equals', TEST_CODE_MATCH, 'Literal')
            }
        );
        Map<String, RLM_DecisionTableManagerController.SourceProbe> probes =
            new Map<String, RLM_DecisionTableManagerController.SourceProbe>{
                matching.probe.key() => matching.probe
            };

        Test.startTest();
        Map<String, RLM_DecisionTableManagerController.ProbeResult> results =
            RLM_DecisionTableManagerController.runProbes(probes);
        Test.stopTest();

        RLM_DecisionTableManagerController.ProbeResult probed = results.get(matching.probe.key());
        Assert.areEqual(3, probed.rowCount,
            'The count must cover the filtered rows only — an unfiltered count would be 4.');
    }

    // ---- sources that are not sObjects at all ---------------------------------

    @isTest
    static void sourcesWithNoSobjectExplainThemselves() {
        // A stock build has no CsvUpload or ContextDefinition table, so this wording
        // and its UploadStatus fallback are never exercised by the public method.
        String uploaded = RLM_DecisionTableManagerController.nonSobjectSourceReason('CsvUpload', 'Completed');
        Assert.isTrue(uploaded.contains('Completed'), 'A known upload status must be reported: ' + uploaded);

        String noStatus = RLM_DecisionTableManagerController.nonSobjectSourceReason('CsvUpload', null);
        Assert.isTrue(noStatus.contains('none recorded'),
            'A missing upload status must say so rather than render blank: ' + noStatus);

        String context = RLM_DecisionTableManagerController.nonSobjectSourceReason('ContextDefinition', null);
        Assert.isTrue(context.contains('Context Definition'),
            'A Context Definition source must be named as such: ' + context);
        Assert.isFalse(context.contains('Upload status'),
            'A Context Definition has no upload status to report.');
    }

    @isTest
    static void lookupTypeIsReadableAndNeverInvented() {
        Assert.areEqual('Decision Table',
            RLM_DecisionTableManagerController.readableLookupType('DecisionTable'),
            'The stored value is not what a reader should see.');
        Assert.areEqual('Decision Matrix',
            RLM_DecisionTableManagerController.readableLookupType('DecisionMatrix'),
            'Matrices must be named as matrices.');
        // A value the platform adds later is shown as-is rather than dropped or
        // relabelled into one of the two known kinds.
        Assert.areEqual('SomethingNew',
            RLM_DecisionTableManagerController.readableLookupType('SomethingNew'),
            'An unrecognised type must pass through, not be forced into a known one.');
        Assert.areEqual(null, RLM_DecisionTableManagerController.readableLookupType(null),
            'Nothing known means nothing shown.');
    }

    // ---- the public surface ---------------------------------------------------

    @isTest
    static void everyReturnedTableCarriesAVerdictAndAReason() {
        Test.startTest();
        List<RLM_DecisionTableManagerController.DecisionTableInfo> infos =
            RLM_DecisionTableManagerController.getDecisionTables();
        Test.stopTest();

        // Assert there is something to check BEFORE checking it. DecisionTable is a
        // setup object read from the org rather than created here, so an empty list
        // would make every assertion below pass without examining anything.
        Assert.isTrue(!infos.isEmpty(),
            'No decision tables were returned, so this test verified nothing.');

        Set<String> allowed = new Set<String>{ 'Fresh', 'Stale', 'Not comparable', 'Unknown' };
        for (RLM_DecisionTableManagerController.DecisionTableInfo info : infos) {
            Assert.isTrue(allowed.contains(info.staleness),
                info.apiName + ' returned an unrecognised verdict: ' + info.staleness);
            Assert.isNotNull(info.stalenessReason, info.apiName + ' has a verdict with no reason.');
            Assert.isNotNull(info.label, info.apiName + ' must always have a display label.');
            // criteriaApplied means "a probe ran and the verdict below was computed
            // over the filtered rows". It does NOT imply a positive Fresh/Stale: a
            // filtered probe that legitimately cannot be interpreted reports
            // "Not comparable" and still had its criteria applied. What it must never
            // coexist with is Unknown, which means no probe result was available at all.
            if (info.criteriaApplied) {
                Assert.areNotEqual('Unknown', info.staleness,
                    info.apiName + ' claims its criteria were applied, but no probe result was read.');
            }
        }
    }

    @isTest
    static void anIncrementalRequestIsNotRefusedOnIncrementalSyncDisabled() {
        // ⚠ Issue #587. This used to refuse an incremental request on a table with
        // IsIncrementalSyncEnabled = false. Release 264 does not consult the flag, so the
        // refusal only blocked valid requests. This proves the gate is gone — the request
        // is not rejected with the old message and no table is reported failed by it —
        // not that the flow queued anything, which a test context cannot show.
        //
        // ⚠ The fixture must exist, or the test must FAIL — a skip that passes is a test
        // that cannot fail (issue #326). The flag filter is kept because the flag-false
        // case is the one the old gate refused; every table this repo ships has it false.
        List<DecisionTable> existing = [
            SELECT DeveloperName FROM DecisionTable
            WHERE IsIncrementalSyncEnabled = false AND Status = 'Active' LIMIT 1
        ];
        if (existing.isEmpty()) {
            Assert.fail('Fixture missing: no Active decision table with IsIncrementalSyncEnabled = ' +
                'false in this org, so the refusal-removal path cannot be exercised. Every ' +
                'table this repo ships qualifies; check the build deployed them.');
        }
        RLM_DecisionTableManagerController.RefreshResult result =
            RLM_DecisionTableManagerController.refreshTables(
                new List<String>{ existing[0].DeveloperName }, true);
        Assert.isTrue(result.errorMessage == null || !result.errorMessage.contains('Incremental sync is not enabled'),
            'An incremental request must not be refused on IsIncrementalSyncEnabled: ' + result.errorMessage);
        Assert.isTrue(result.unknownApiNames.isEmpty(), 'The table exists: ' + result.unknownApiNames);
        Assert.isTrue(result.incremental, 'The request is reported as incremental.');
    }

    @isTest
    static void refreshRejectsAnEmptySelectionWithoutStartingAnything() {
        RLM_DecisionTableManagerController.RefreshResult empty =
            RLM_DecisionTableManagerController.refreshTables(new List<String>(), false);
        Assert.areEqual(0, empty.queuedCount, 'Nothing was selected, so nothing may be queued.');
        Assert.isNotNull(empty.errorMessage, 'An empty selection must say why nothing happened.');

        RLM_DecisionTableManagerController.RefreshResult nullNames =
            RLM_DecisionTableManagerController.refreshTables(null, false);
        Assert.isNotNull(nullNames.errorMessage, 'A null selection must be reported, not ignored.');
    }

    @isTest
    static void refreshIsRefusedWithTheReasonForAUserWithoutAdminPermissions() {
        // The refresh action's gate is Modify All Data AND Customize Application. A user
        // without them must get the permission named, not the flow's per-table
        // "Unsupported action type", and nothing may be started on their behalf.
        List<DecisionTable> existing = [SELECT DeveloperName FROM DecisionTable WHERE Status = 'Active' LIMIT 1];
        if (existing.isEmpty()) {
            Assert.fail('Fixture missing: no Active decision table in this org.');
        }
        User u = newLeastPrivilegedUser('rlmdtm');

        System.runAs(u) {
            Assert.isFalse(RLM_DecisionTableManagerController.canRefreshTables(),
                'A least-privileged user has neither Modify All Data nor Customize Application.');
            RLM_DecisionTableManagerController.RefreshResult result =
                RLM_DecisionTableManagerController.refreshTables(
                    new List<String>{ existing[0].DeveloperName }, false);
            Assert.areEqual(RLM_DecisionTableManagerController.REFRESH_ACCESS_MESSAGE, result.errorMessage,
                'The refusal must name the permissions, not report the table as missing.');
            Assert.areEqual(0, result.queuedCount, 'Nothing may be queued for a user who cannot refresh.');
            Assert.areEqual(0, result.failedCount, 'The flow must not have been started.');
        }
    }

    @isTest
    static void onePermissionOfTheTwoIsNotEnough() {
        // The platform requires BOTH. Customize Application alone must still read as
        // cannot-refresh, or the Manager enables a Refresh every table then fails to queue.
        User u = newLeastPrivilegedUser('rlmdtc');
        PermissionSet customizeOnly = new PermissionSet(
            Name = 'RLM_DTM_Test_CustomizeOnly', Label = 'RLM DTM Test Customize Only',
            // Customize Application and the permissions the platform requires with it.
            PermissionsCustomizeApplication = true, PermissionsManageCustomPermissions = true,
            PermissionsViewSetup = true, PermissionsViewRoles = true
        );
        insert customizeOnly;
        insert new PermissionSetAssignment(AssigneeId = u.Id, PermissionSetId = customizeOnly.Id);

        System.runAs(u) {
            UserPermissionAccess access = [
                SELECT PermissionsModifyAllData, PermissionsCustomizeApplication
                FROM UserPermissionAccess LIMIT 1
            ];
            Assert.isTrue(access.PermissionsCustomizeApplication, 'Fixture: the user has Customize Application.');
            Assert.isFalse(access.PermissionsModifyAllData, 'Fixture: the user lacks Modify All Data.');
            Assert.isFalse(RLM_DecisionTableManagerController.canRefreshTables(),
                'Customize Application without Modify All Data cannot refresh.');
        }
    }

    private static User newLeastPrivilegedUser(String alias) {
        Profile leastPrivileged = [
            SELECT Id FROM Profile
            WHERE Name IN ('Minimum Access - Salesforce', 'Standard User')
            ORDER BY Name ASC LIMIT 1
        ];
        User u = new User(
            ProfileId = leastPrivileged.Id,
            LastName = 'DtmRefresh',
            Email = alias + '@example.com',
            Username = alias + '.' + Datetime.now().getTime() + '@example.com',
            Alias = alias,
            TimeZoneSidKey = 'America/Los_Angeles',
            LocaleSidKey = 'en_US',
            EmailEncodingKey = 'UTF-8',
            LanguageLocaleKey = 'en_US'
        );
        insert u;
        return u;
    }

    @isTest
    static void anAdminCanRefresh() {
        // Tests run as the deploying user, a System Administrator here, so the gate must be
        // open: otherwise every existing refresh test passes on the refusal alone.
        Assert.isTrue(RLM_DecisionTableManagerController.canRefreshTables(),
            'The deploying admin has Modify All Data and Customize Application.');
    }

    @isTest
    static void hidingReasonFollowsTheSharingModelAndItsMasters() {
        Map<String, String> modelOf = new Map<String, String>{
            'PrivateObj' => 'Private', 'ReadObj' => 'Read', 'NoAccessObj' => 'None',
            'ChildOfPrivate' => 'ControlledByParent', 'ChildOfRead' => 'ControlledByParent',
            'Grandchild' => 'ControlledByParent', 'Orphan' => 'ControlledByParent',
            'ChildOfUnreadable' => 'ControlledByParent'
        };
        Map<String, List<String>> mastersOf = new Map<String, List<String>>{
            'ChildOfPrivate' => new List<String>{ 'PrivateObj' },
            'ChildOfRead' => new List<String>{ 'ReadObj' },
            'Grandchild' => new List<String>{ 'ChildOfPrivate' },
            'Orphan' => new List<String>(),
            'ChildOfUnreadable' => new List<String>{ 'Unlisted' }
        };
        Set<String> none = new Set<String>();

        Assert.areEqual('Private sharing',
            RLM_DecisionTableManagerController.hidingReason('PrivateObj', modelOf, mastersOf, none, 0));
        Assert.isNull(RLM_DecisionTableManagerController.hidingReason('ReadObj', modelOf, mastersOf, none, 0),
            'Read sharing hides nothing.');
        Assert.areEqual('No Access sharing',
            RLM_DecisionTableManagerController.hidingReason('NoAccessObj', modelOf, mastersOf, none, 0),
            'A model outside the see-all set hides rows, shown by its Setup label.');
        Assert.areEqual('controlled by PrivateObj: Private sharing',
            RLM_DecisionTableManagerController.hidingReason('ChildOfPrivate', modelOf, mastersOf, none, 0));
        Assert.isNull(RLM_DecisionTableManagerController.hidingReason('ChildOfRead', modelOf, mastersOf, none, 0),
            'A child of a Read master is as visible as the master.');
        Assert.areEqual('controlled by ChildOfPrivate: controlled by PrivateObj: Private sharing',
            RLM_DecisionTableManagerController.hidingReason('Grandchild', modelOf, mastersOf, none, 0),
            'The chain is followed past one level.');
        Assert.areEqual('controlled by a parent that could not be resolved',
            RLM_DecisionTableManagerController.hidingReason('Orphan', modelOf, mastersOf, none, 0));
        Assert.areEqual('sharing model unreadable',
            RLM_DecisionTableManagerController.hidingReason('Unlisted', modelOf, mastersOf, none, 0),
            'An unreadable model must not read as see-all.');
        Assert.areEqual('controlled by Unlisted: sharing model unreadable',
            RLM_DecisionTableManagerController.hidingReason('ChildOfUnreadable', modelOf, mastersOf, none, 0));
        Assert.isNull(RLM_DecisionTableManagerController.hidingReason('PrivateObj', modelOf, mastersOf,
            new Set<String>{ 'PrivateObj' }, 0), 'View All on the object sees every row.');
    }

    @isTest
    static void freshIsWithdrawnOnlyWhenATableReadsAHiddenObject() {
        Map<String, String> hidden = new Map<String, String>{
            'IndexRate' => 'Private sharing', 'Contract' => 'Private sharing'
        };

        RLM_DecisionTableManagerController.DecisionTableInfo fresh = infoWithVerdict(
            RLM_DecisionTableManagerController.STALENESS_FRESH, new List<String>{ 'IndexRate' });
        RLM_DecisionTableManagerController.withdrawFreshWhenRowsMayBeHidden(fresh, hidden);
        Assert.areEqual(RLM_DecisionTableManagerController.STALENESS_UNCOMPUTED, fresh.staleness,
            'A Fresh verdict over a hidden object is not established.');
        Assert.isTrue(fresh.stalenessReason.contains('IndexRate (Private sharing)'), fresh.stalenessReason);

        // An object only a source criterion traverses is probed too (Contract_Pricing_*
        // filters through ContractItemPriceId.ContractId), so it counts.
        RLM_DecisionTableManagerController.DecisionTableInfo traversed = infoWithVerdict(
            RLM_DecisionTableManagerController.STALENESS_FRESH, new List<String>{ 'ContractItemPrice' });
        traversed.contributingObjects = new List<String>{ 'Contract' };
        RLM_DecisionTableManagerController.withdrawFreshWhenRowsMayBeHidden(traversed, hidden);
        Assert.areEqual(RLM_DecisionTableManagerController.STALENESS_UNCOMPUTED, traversed.staleness,
            'A hidden object reached through a criterion withdraws Fresh too.');
        Assert.isTrue(traversed.stalenessReason.contains('Contract (Private sharing)'), traversed.stalenessReason);

        RLM_DecisionTableManagerController.DecisionTableInfo stale = infoWithVerdict(
            RLM_DecisionTableManagerController.STALENESS_STALE, new List<String>{ 'IndexRate' });
        RLM_DecisionTableManagerController.withdrawFreshWhenRowsMayBeHidden(stale, hidden);
        Assert.areEqual(RLM_DecisionTableManagerController.STALENESS_STALE, stale.staleness,
            'A visible change stands.');

        RLM_DecisionTableManagerController.DecisionTableInfo other = infoWithVerdict(
            RLM_DecisionTableManagerController.STALENESS_FRESH, new List<String>{ 'Product2' });
        RLM_DecisionTableManagerController.withdrawFreshWhenRowsMayBeHidden(other, hidden);
        Assert.areEqual(RLM_DecisionTableManagerController.STALENESS_FRESH, other.staleness,
            'A table that reads nothing hidden keeps its verdict.');
    }

    @isTest
    static void privateObjectRowsAreHiddenFromALeastPrivilegedUserButNotFromAnAdmin() {
        // Opportunity, not a pricing object: IndexRate (Private on 264, measured hiding a
        // stale row from the salesrep) needs a Revenue Cloud license a test user cannot get,
        // and EntityDefinition returns no row for an object the user cannot access.
        Map<String, String> models = new Map<String, String>();
        for (EntityDefinition e : [
            SELECT QualifiedApiName, InternalSharingModel FROM EntityDefinition
            WHERE QualifiedApiName IN ('Opportunity', 'Quote', 'Product2')
        ]) {
            models.put(e.QualifiedApiName, e.InternalSharingModel);
        }
        // Quote is always controlled by its Opportunity. The other two are whatever this org's
        // admin set, so the expectations below follow them; the fixed-model cases are covered
        // by hidingReasonFollowsTheSharingModelAndItsMasters. Where Opportunity hides rows this
        // checks the hiding direction: the labels, View All through ObjectPermissions, and Fresh
        // being withdrawn. Elsewhere it checks the see-all direction: the EntityDefinition read
        // and the master walk must still resolve Quote to a visible Opportunity, and a visible
        // Fresh must be kept.
        if (models.get('Quote') != 'ControlledByParent' || !models.containsKey('Opportunity')
                || !models.containsKey('Product2')) {
            Assert.fail('Fixture: expected Opportunity, Product2 and a ControlledByParent Quote; got ' + models);
        }
        // Deliberately a copy of the controller's SEE_ALL_SHARING_MODELS, not a reference to
        // it: referencing it would make these expectations agree with any bug in the set.
        Set<String> seeAll = new Set<String>{ 'Read', 'ReadWrite', 'ReadWriteTransfer', 'FullAccess', 'ReadSelect' };
        Boolean opportunityHides = !seeAll.contains(models.get('Opportunity'));
        Boolean productHides = !seeAll.contains(models.get('Product2'));
        Set<String> objects = new Set<String>{ 'Opportunity', 'Quote', 'Product2' };
        Map<String, SObjectType> gd = Schema.getGlobalDescribe();

        Assert.isTrue(RLM_DecisionTableManagerController.rowsMayBeHiddenFrom(objects, gd).isEmpty(),
            'The deploying admin has View All Data, so nothing is hidden.');

        // Like the salesrep persona: View Setup and read on the objects.
        User u = newLeastPrivilegedUser('rlmdth');
        assign(u, readerSet('RLM_DTM_Test_Reader', true, false));
        // The same, plus View All on Opportunity: the real ObjectPermissions read must see it.
        User viewAll = newLeastPrivilegedUser('rlmdtv');
        assign(viewAll, readerSet('RLM_DTM_Test_ViewAll', true, true));
        // Read on the objects but no View Setup.
        User bare = newLeastPrivilegedUser('rlmdtb');
        assign(bare, readerSet('RLM_DTM_Test_NoSetup', false, false));

        System.runAs(u) {
            Map<String, String> hidden = RLM_DecisionTableManagerController.rowsMayBeHiddenFrom(objects, gd);
            Assert.areEqual(opportunityHides, hidden.containsKey('Opportunity'),
                'Opportunity is ' + models.get('Opportunity') + ': ' + hidden);
            if (models.get('Opportunity') == 'Private') {
                Assert.areEqual('Private sharing', hidden.get('Opportunity'), String.valueOf(hidden));
            }
            // A child is hidden exactly when its master is.
            Assert.areEqual(opportunityHides, hidden.containsKey('Quote'), 'Quote follows Opportunity: ' + hidden);
            if (opportunityHides) {
                Assert.isTrue(hidden.get('Quote').startsWith('controlled by Opportunity: '), hidden.get('Quote'));
            }
            Assert.areEqual(productHides, hidden.containsKey('Product2'),
                'Product2 is ' + models.get('Product2') + ': ' + hidden);

            // The wiring getDecisionTables uses: a Fresh verdict over Quote is withdrawn
            // exactly when Quote's rows can be hidden. This only catches a broken withdraw where
            // Opportunity hides rows (Private on a stock build, e.g. pk049-r1); no standard
            // object is hiding on every org.
            RLM_DecisionTableManagerController.DecisionTableInfo info = infoWithVerdict(
                RLM_DecisionTableManagerController.STALENESS_FRESH, new List<String>{ 'Quote' });
            RLM_DecisionTableManagerController.applySharingScope(
                new List<RLM_DecisionTableManagerController.DecisionTableInfo>{ info }, gd);
            Assert.areEqual(opportunityHides
                    ? RLM_DecisionTableManagerController.STALENESS_UNCOMPUTED
                    : RLM_DecisionTableManagerController.STALENESS_FRESH,
                info.staleness, info.stalenessReason);
        }
        System.runAs(viewAll) {
            Map<String, String> hidden = RLM_DecisionTableManagerController.rowsMayBeHiddenFrom(objects, gd);
            Assert.isFalse(hidden.containsKey('Opportunity'), 'View All on Opportunity sees every row: ' + hidden);
            Assert.isFalse(hidden.containsKey('Quote'), 'And so every Quote under it: ' + hidden);
        }
        System.runAs(bare) {
            // Where the model hides rows, it hides them either way: by the model, or because
            // the model cannot be read.
            Map<String, String> hidden = RLM_DecisionTableManagerController.rowsMayBeHiddenFrom(objects, gd);
            if (opportunityHides) {
                Assert.isTrue(hidden.containsKey('Opportunity'), 'Must not read as visible: ' + hidden);
            }
        }
    }

    private static PermissionSet readerSet(String name, Boolean viewSetup, Boolean viewAllOpportunity) {
        PermissionSet ps = new PermissionSet(Name = name, Label = name.replace('_', ' '),
            PermissionsViewSetup = viewSetup, PermissionsViewRoles = viewSetup);
        insert ps;
        insert new List<ObjectPermissions>{
            new ObjectPermissions(ParentId = ps.Id, SobjectType = 'Opportunity', PermissionsRead = true,
                PermissionsViewAllRecords = viewAllOpportunity),
            new ObjectPermissions(ParentId = ps.Id, SobjectType = 'Quote', PermissionsRead = true),
            new ObjectPermissions(ParentId = ps.Id, SobjectType = 'Product2', PermissionsRead = true)
        };
        return ps;
    }

    private static void assign(User u, PermissionSet ps) {
        insert new PermissionSetAssignment(AssigneeId = u.Id, PermissionSetId = ps.Id);
    }

    private static RLM_DecisionTableManagerController.DecisionTableInfo infoWithVerdict(
        String verdict, List<String> reads
    ) {
        RLM_DecisionTableManagerController.DecisionTableInfo info =
            new RLM_DecisionTableManagerController.DecisionTableInfo(
                new DecisionTable(DeveloperName = 'Test_Table', SourceObject = reads[0]));
        info.staleness = verdict;
        info.stalenessReason = 'computed';
        info.readsObjects = reads;
        return info;
    }

    @isTest
    static void unknownTableNamesAreReportedRatherThanDropped() {
        RLM_DecisionTableManagerController.RefreshResult result =
            RLM_DecisionTableManagerController.refreshTables(
                new List<String>{ 'ZZ_No_Such_Decision_Table' }, false);

        Assert.areEqual(1, result.unknownApiNames.size(),
            'A caller must be able to see which requested tables were not found.');
        Assert.areEqual('ZZ_No_Such_Decision_Table', result.unknownApiNames[0], 'The missing name must be named.');
        Assert.areEqual(0, result.queuedCount, 'Nothing real was requested, so nothing may be queued.');
    }

    @isTest
    static void flowCountsSurviveTheDecimalRoundTrip() {
        // The bulk flow returns its counts as Decimals (queuedCount comes back as
        // 2.0). Reporting that verbatim would show "2.0 queued", and a null — which
        // is what an absent output variable looks like — must read as 0, not blow up.
        Assert.areEqual(2, RLM_DecisionTableManagerController.toInteger(2.0),
            'A Decimal flow output must become a whole count.');
        Assert.areEqual(7, RLM_DecisionTableManagerController.toInteger(7),
            'An Integer output passes through unchanged.');
        Assert.areEqual(0, RLM_DecisionTableManagerController.toInteger(null),
            'A missing output counts as zero, not null.');
        Assert.areEqual(0, RLM_DecisionTableManagerController.toInteger('unexpected'),
            'An unexpected type counts as zero rather than throwing mid-refresh.');
    }

    @isTest
    static void refreshStatusOfNothingIsAnEmptyListNotAnError() {
        Assert.areEqual(0, RLM_DecisionTableManagerController.getRefreshStatus(null).size(),
            'Polling nothing returns nothing.');
        Assert.areEqual(0, RLM_DecisionTableManagerController.getRefreshStatus(new List<String>()).size(),
            'Polling an empty list returns nothing.');
    }

    @isTest
    static void refreshStatusOfARealTableCarriesItsCurrentState() {
        // The normal path the component's poll loop takes on every refresh (issue #326):
        // a known API name maps into DecisionTableInfo with the record's own state.
        //
        // ⚠ A SYNCED table, not just any Active one: on a never-synced row every stamp is
        // null and the field checks below would compare null to null. Not mid-refresh
        // either, so a platform job finishing between the two reads cannot move them.
        List<DecisionTable> existing = [
            SELECT DeveloperName, RefreshStatus, LastSyncDate, LastIncrementalSyncDate
            FROM DecisionTable
            WHERE Status = 'Active' AND LastSyncDate != null
                AND RefreshStatus NOT IN ('Initiated', 'In Progress')
            ORDER BY DeveloperName
            LIMIT 1
        ];
        if (existing.isEmpty()) {
            Assert.fail('Fixture missing: no Active, synced, idle decision table in this org to poll.');
        }
        DecisionTable dt = existing[0];

        List<RLM_DecisionTableManagerController.DecisionTableInfo> polled =
            RLM_DecisionTableManagerController.getRefreshStatus(
                new List<String>{ dt.DeveloperName, 'ZZ_No_Such_Decision_Table' });

        Assert.areEqual(1, polled.size(), 'Only the real table is returned: ' + polled);
        RLM_DecisionTableManagerController.DecisionTableInfo info = polled[0];
        Assert.areEqual(dt.DeveloperName, info.apiName, 'apiName');
        Assert.areEqual(dt.RefreshStatus, info.refreshStatus, 'refreshStatus');
        Assert.areEqual(dt.LastSyncDate, info.lastSyncDate, 'lastSyncDate');
        Assert.areEqual(dt.LastIncrementalSyncDate, info.lastIncrementalSyncDate, 'lastIncrementalSyncDate');
        Assert.isNotNull(info.latestSyncDate, 'A synced table has a latest sync.');
        Boolean incrementalIsLater = dt.LastIncrementalSyncDate != null &&
            dt.LastIncrementalSyncDate > dt.LastSyncDate;
        Assert.areEqual(incrementalIsLater ? dt.LastIncrementalSyncDate : dt.LastSyncDate,
            info.latestSyncDate, 'The poll carries the later of the two stamps.');
        Assert.areEqual(incrementalIsLater ? 'Incremental' : 'Full', info.latestSyncKind,
            'And says which kind it was.');
    }

    // The Manager's "Reads object" filter: source plus every object the parameters reach,
    // canonical where the org resolves the name, kept raw where it does not.
    @isTest
    static void readsObjectsListsSourceAndContributorsByCanonicalName() {
        RLM_DecisionTableManagerController.Contributors contributors =
            new RLM_DecisionTableManagerController.Contributors();
        contributors.objects.add('contact');
        contributors.objects.add('Account');
        contributors.objects.add('No_Such_Object_XYZ__c');

        List<String> reads = RLM_DecisionTableManagerController.readsObjectsOf(
            'account', contributors, Schema.getGlobalDescribe());

        Assert.areEqual(new List<String>{ 'Account', 'Contact', 'No_Such_Object_XYZ__c' }, reads,
            'Sorted, deduplicated, canonical names; an unresolvable one is kept as named.');
        Assert.areEqual(new List<String>{ 'Account' },
            RLM_DecisionTableManagerController.readsObjectsOf('Account', null, Schema.getGlobalDescribe()),
            'No contributors: the source alone.');
    }

    // Filled for every sObject-sourced table whatever its verdict, unlike contributingObjects,
    // which needs a probe to have run. Checked against the org's own tables.
    @isTest
    static void everySObjectTableReportsWhatItReads() {
        List<RLM_DecisionTableManagerController.DecisionTableInfo> infos =
            RLM_DecisionTableManagerController.getDecisionTables();
        Map<String, SObjectType> gd = Schema.getGlobalDescribe();
        Integer checked = 0;
        List<String> missing = new List<String>();
        for (RLM_DecisionTableManagerController.DecisionTableInfo info : infos) {
            if (String.isBlank(info.sourceObject)
                    || RLM_DecisionTableManagerController.NON_SOBJECT_SOURCE_TYPES.contains(info.dataSourceType)
                    || gd.get(info.sourceObject) == null) {
                continue;
            }
            checked++;
            String source = gd.get(info.sourceObject).getDescribe().getName();
            if (!info.readsObjects.contains(source)) {
                missing.add(info.apiName + ' (' + source + ')');
            }
        }
        if (checked == 0) {
            Assert.fail('Fixture missing: no decision table with an sObject source in this org.');
        }
        Assert.isTrue(missing.isEmpty(), 'readsObjects lacks the source for: ' + String.join(missing, ', '));
    }

    // A column whose FieldPath is a lookup's RELATIONSHIP name (FalloutQueue for the
    // field FalloutQueueId) is a same-object column, not a gap; a name that is neither a
    // field nor a relationship is still refused.
    @isTest
    static void aRelationshipNameResolvesToItsLookupField() {
        Map<String, SObjectType> allTypes = Schema.getGlobalDescribe();

        // The fallback returns the lookup field the relationship belongs to, not just any field.
        Map<String, SObjectField> contactFields = Contact.SObjectType.getDescribe().fields.getMap();
        Assert.areEqual(Contact.AccountId,
            RLM_DecisionTableManagerController.fieldByNameOrRelationship(contactFields, 'Account'),
            'Contact.Account resolves to Contact.AccountId.');
        Assert.areEqual(Contact.AccountId,
            RLM_DecisionTableManagerController.fieldByNameOrRelationship(contactFields, 'AccountId'),
            'The field name resolves directly.');
        Assert.isNull(
            RLM_DecisionTableManagerController.fieldByNameOrRelationship(contactFields, 'NoSuchRelationship'),
            'A name that is neither a field nor a relationship resolves to nothing.');

        RLM_DecisionTableManagerController.Contributors lookupColumn =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            lookupColumn, 'Contact', 'null', 'Account', allTypes);
        Assert.isTrue(lookupColumn.unresolvedPaths.isEmpty(),
            'Contact.Account is the relationship of AccountId: ' + lookupColumn.unresolvedPaths);
        Assert.isTrue(lookupColumn.objects.isEmpty(), 'A same-object column adds no dependency.');

        // A relationship name works as a hop. DomainObject is 'null' so the only way
        // Account reaches the objects is the walk itself.
        RLM_DecisionTableManagerController.Contributors hop =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            hop, 'Contact', 'null', 'Account.Name', allTypes);
        Assert.isTrue(hop.unresolvedPaths.isEmpty(), 'Relationship hop: ' + hop.unresolvedPaths);
        Assert.isTrue(hop.objects.contains('Account'), 'The hop is a dependency: ' + hop.objects);

        // And as the terminal of a dotted path: Owner is the relationship of
        // Account.OwnerId. The walk returns null when the terminal does not resolve.
        Assert.areEqual(new List<String>{ 'Account' },
            RLM_DecisionTableManagerController.traversedObjects('AccountId.Owner', contactFields),
            'A relationship-name terminal resolves.');
        RLM_DecisionTableManagerController.Contributors terminal =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            terminal, 'Contact', 'null', 'Account.Owner', allTypes);
        Assert.isTrue(terminal.unresolvedPaths.isEmpty(),
            'Relationship terminal: ' + terminal.unresolvedPaths);
        Assert.isTrue(terminal.objects.contains('Account'),
            'The hop before the terminal is a dependency: ' + terminal.objects);

        // The field name still wins, and a missing name is still a gap.
        RLM_DecisionTableManagerController.Contributors byField =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            byField, 'Contact', 'null', 'AccountId', allTypes);
        Assert.isTrue(byField.unresolvedPaths.isEmpty(), 'Field name: ' + byField.unresolvedPaths);

        RLM_DecisionTableManagerController.Contributors missing =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            missing, 'Contact', 'null', 'NoSuchRelationship', allTypes);
        Assert.areEqual(1, missing.unresolvedPaths.size(),
            'A name that is neither a field nor a relationship is still refused.');

        // Two hops, both relationship names, from Contact: Account (AccountId) then Owner
        // (OwnerId), then the Name terminal. Each hop must resolve through the fallback
        // and add its target object, in order. [Measured: 2026-12-24, 264 scratch org;
        // this test passes there. The live refresh round trip covered the same-object column only.]
        Assert.areEqual(new List<String>{ 'Account', 'User' },
            RLM_DecisionTableManagerController.traversedObjects('Account.Owner.Name', contactFields),
            'A two-hop relationship-name path resolves both objects.');
        RLM_DecisionTableManagerController.Contributors twoHop =
            new RLM_DecisionTableManagerController.Contributors();
        RLM_DecisionTableManagerController.recordContributor(
            twoHop, 'Contact', 'null', 'Account.Owner.Name', allTypes);
        Assert.isTrue(twoHop.unresolvedPaths.isEmpty(), 'Two-hop path: ' + twoHop.unresolvedPaths);
        Assert.isTrue(twoHop.objects.contains('Account') && twoHop.objects.contains('User'),
            'Both hops are dependencies: ' + twoHop.objects);
    }
}
