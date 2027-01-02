@isTest
private class RLM_PreProcessOrderControllerTest {

    @isTest
    static void testIsValidationComplete() {
        System.assertEquals(true, RLM_PreProcessOrderController.isValidationComplete('CNNN'), 'C in bit 0 = complete');
        System.assertEquals(true, RLM_PreProcessOrderController.isValidationComplete('CCCC'), 'all complete');
        System.assertEquals(true, RLM_PreProcessOrderController.isValidationComplete('c'), 'case-insensitive');
        System.assertEquals(false, RLM_PreProcessOrderController.isValidationComplete('NNNN'), 'N in bit 0 = not complete');
        System.assertEquals(false, RLM_PreProcessOrderController.isValidationComplete('QNNN'), 'Q in bit 0 = queued');
        System.assertEquals(false, RLM_PreProcessOrderController.isValidationComplete(null), 'null = not complete');
        System.assertEquals(false, RLM_PreProcessOrderController.isValidationComplete(''), 'blank = not complete');
    }

    @isTest
    static void testStartPreprocess_BlankId() {
        String resp = RLM_PreProcessOrderController.startPreprocess('');
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(resp);
        System.assertEquals(false, m.get('success'), 'Blank id should fail gracefully');
    }

    @isTest
    static void testStartPreprocess_UnknownId_ReturnsError() {
        // An unknown / inaccessible order must fail fast (consistent with getOrderInfo /
        // getPricingStatus / enqueuePreprocess) rather than reporting a misleading
        // ready_to_enqueue success the UI would act on.
        String resp = RLM_PreProcessOrderController.startPreprocess('801000000000000AAA');
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(resp);
        System.assertEquals(false, m.get('success'), 'Unknown order id should not succeed');
        System.assertNotEquals(null, m.get('errorMessage'), 'An error message is returned for a missing order');
    }

    @isTest
    static void testStartPreprocess_StandardOrder_ReadyToEnqueue() {
        Order o = buildOrderWithItem(false);
        Test.startTest();
        String resp = RLM_PreProcessOrderController.startPreprocess(o.Id);
        Test.stopTest();
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(resp);
        System.assertEquals(true, m.get('success'), 'Standard order phase 1 succeeds (no reprice)');
        System.assertEquals('ready_to_enqueue', m.get('phase'), 'Standard order is ready to enqueue');
        System.assertEquals(false, m.get('isLargeDeal'), 'Standard order flagged not-large');
    }

    @isTest
    static void testGetPricingStatus_BlankId() {
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.getPricingStatus('')
        );
        System.assertEquals(false, m.get('success'), 'Blank id fails gracefully');
    }

    @isTest
    static void testGetPricingStatus_InvalidId() {
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.getPricingStatus('801000000000000AAA')
        );
        System.assertEquals(false, m.get('success'), 'No matching order returns structured error');
    }

    @isTest
    static void testGetPricingStatus_RealOrder() {
        Order o = buildLargeDealOrder();
        Test.startTest();
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.getPricingStatus(o.Id)
        );
        Test.stopTest();
        System.assertEquals(true, m.get('success'), 'Real order pricing status resolves');
        System.assertNotEquals(null, m.get('phase'), 'phase key present');
        System.assert(m.containsKey('calculationStatus'), 'calculationStatus key present');
        System.assert(m.containsKey('validationResult'), 'validationResult key present');
        System.assert(m.containsKey('pendingAsyncCount'), 'pendingAsyncCount key present');
    }

    @isTest
    static void testEnqueuePreprocess_BlankId() {
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.enqueuePreprocess('')
        );
        System.assertEquals(false, m.get('success'), 'Blank id fails gracefully');
    }

    @isTest
    static void testEnqueuePreprocess_StandardOrder_ReachesTheAction() {
        // A standard order skips the pricing gate, and with validation not done and no
        // preprocess tracker in flight the idempotency guard lets it through to the
        // preprocess action. Whether that action accepts the job in a test context is
        // the platform's; either way the answer is the action's, never a skip.
        Order o = buildOrderWithItem(false);
        Test.startTest();
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.enqueuePreprocess(o.Id)
        );
        Test.stopTest();
        System.assertNotEquals('pricing_not_committed', m.get('phase'), 'A standard order is not held for pricing');
        System.assertNotEquals(true, m.get('alreadyEnqueued'), 'Nothing is in flight, so nothing is skipped');
        if (m.get('success') == true) {
            System.assert(m.containsKey('requestId'), 'An accepted job returns its request id');
        } else {
            String err = String.valueOf(m.get('errorMessage'));
            System.assert(
                err.startsWith('Preprocess failed:') || err == 'Preprocess action returned no result.',
                'A refusal is the preprocess action\'s: ' + err
            );
        }
    }

    @isTest
    static void testIsPreprocessFailed_ValidationWins() {
        // A validated order is ready even when a later preprocess step failed.
        System.assertEquals(false, RLM_PreProcessOrderController.isPreprocessFailed('CompletedWithFailures', true));
        System.assertEquals(false, RLM_PreProcessOrderController.isPreprocessFailed('Failure', true));
        System.assertEquals(true, RLM_PreProcessOrderController.isPreprocessFailed('CompletedWithFailures', false));
        System.assertEquals(true, RLM_PreProcessOrderController.isPreprocessFailed('Failure', false));
        System.assertEquals(false, RLM_PreProcessOrderController.isPreprocessFailed('InProgress', false));
        System.assertEquals(false, RLM_PreProcessOrderController.isPreprocessFailed(null, false));
    }

    @isTest
    static void testEnqueuePreprocess_LargeDeal_NotCommitted() {
        // A fresh large-deal order has no committed pricing, so enqueue must refuse
        // and report the pricing_not_committed phase (never enqueues against unpriced lines).
        Order o = buildLargeDealOrder();
        Test.startTest();
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.enqueuePreprocess(o.Id)
        );
        Test.stopTest();
        System.assertEquals(false, m.get('success'), 'Uncommitted pricing blocks enqueue');
        System.assertEquals('pricing_not_committed', m.get('phase'), 'Reports pricing_not_committed');
    }

    @isTest
    static void testClassifyPricingPhase_Cases() {
        System.assertEquals('pricing_committed',
            RLM_PreProcessOrderController.classifyPricingPhase('CompletedWithPricing', null, 0),
            'Cleared ValidationResult + terminal success + no pending = committed');
        System.assertEquals('pricing_in_progress',
            RLM_PreProcessOrderController.classifyPricingPhase('CompletedWithPricing', 'TransactionIncomplete', 0),
            'Dirty ValidationResult is not committed even with terminal status');
        System.assertEquals('pricing_in_progress',
            RLM_PreProcessOrderController.classifyPricingPhase('CompletedWithPricing', null, 2),
            'Pending async work is not committed');
        System.assertEquals('pricing_in_progress',
            RLM_PreProcessOrderController.classifyPricingPhase('PriceCalculationInProgress', null, 0),
            'In-progress status waits');
        System.assertEquals('pricing_in_progress',
            RLM_PreProcessOrderController.classifyPricingPhase(null, null, 0),
            'Null status waits');
        System.assertEquals('pricing_failed',
            RLM_PreProcessOrderController.classifyPricingPhase('PstBaseStepFailed', null, 0),
            'PstBaseStepFailed = failed (retry)');
        System.assertEquals('pricing_failed',
            RLM_PreProcessOrderController.classifyPricingPhase('PriceCalculationFailed', null, 9),
            'Failure status overrides pending/validation');
        System.assertEquals('pricing_investigate',
            RLM_PreProcessOrderController.classifyPricingPhase('PartialSaveSuccess', null, 0),
            'Partial-save = investigate (no auto-retry)');
    }

    @isTest
    static void testClassifyPricingPhase_AllStatusesBucketed() {
        // Exhaustiveness guard over the full core OrderCalculationStatus picklist
        // (30 values at Release 264). Fails loudly if a value drifts into the wrong bucket.
        Map<String, String> expected = new Map<String, String>{
            'NotStarted' => 'pricing_in_progress',
            'ContextHydrationInProgress' => 'pricing_in_progress',
            'QueuedForConfiguration' => 'pricing_in_progress',
            'ConfigurationInProgress' => 'pricing_in_progress',
            'QueuedForPricing' => 'pricing_in_progress',
            'QueuedForPricingAndSaving' => 'pricing_in_progress',
            'PriceCalculationInProgress' => 'pricing_in_progress',
            'TaxCalculationWaiting' => 'pricing_in_progress',
            'QueuedForSaving' => 'pricing_in_progress',
            'Saving' => 'pricing_in_progress',
            'ReconciliationInProgress' => 'pricing_in_progress',
            'QueuedForARC' => 'pricing_in_progress',
            'ARCInProgress' => 'pricing_in_progress',
            'QueuedForClone' => 'pricing_in_progress',
            'CloneInProgress' => 'pricing_in_progress',
            'PstBaseStepFailed' => 'pricing_failed',
            'ConfigurationFailed' => 'pricing_failed',
            'GroupRampConfigurationFailed' => 'pricing_failed',
            'PriceCalculationFailed' => 'pricing_failed',
            'TaxCalculationFailed' => 'pricing_failed',
            'SaveFailedOrIncomplete' => 'pricing_failed',
            'ReconciliationFailed' => 'pricing_failed',
            'OrderRequestFailed' => 'pricing_failed',
            'OrderRequestPartiallySaved' => 'pricing_investigate',
            'ARCStepFailed' => 'pricing_investigate',
            'CloneFailed' => 'pricing_investigate',
            'PartialSaveSuccess' => 'pricing_investigate',
            'CompletedWithPricing' => 'pricing_committed',
            'CompletedWithTax' => 'pricing_committed',
            'CompletedWithoutPricing' => 'pricing_committed'
        };
        System.assertEquals(30, expected.size(), 'All 30 CalculationStatus values covered');
        for (String status : expected.keySet()) {
            // committed inputs (ValidationResult cleared, no pending) so terminal-success
            // values resolve to committed and the in-progress/failed buckets are isolated.
            System.assertEquals(
                expected.get(status),
                RLM_PreProcessOrderController.classifyPricingPhase(status, null, 0),
                'Status ' + status + ' classified into the wrong bucket'
            );
        }
    }

    @isTest
    static void testTrackerStatuses_AllValuesBucketed() {
        // AsyncOperationTracker.Status picklist (Submitted, InProgress, Completed,
        // CompletedWithFailures, Failure). The object is not creatable, so the sets are
        // checked directly: a job still running is not terminal; a job that ended with
        // failures is terminal and failed, so the screen stops waiting and says so.
        Map<String, List<Boolean>> expected = new Map<String, List<Boolean>>{
            'Submitted' => new List<Boolean>{ false, false },
            'InProgress' => new List<Boolean>{ false, false },
            'Completed' => new List<Boolean>{ true, false },
            'CompletedWithFailures' => new List<Boolean>{ true, true },
            'Failure' => new List<Boolean>{ true, true }
        };
        for (String status : expected.keySet()) {
            System.assertEquals(
                expected.get(status)[0],
                RLM_PreProcessOrderController.TRACKER_TERMINAL_STATUSES.contains(status),
                'Status ' + status + ': wrong terminal classification'
            );
            System.assertEquals(
                expected.get(status)[1],
                RLM_PreProcessOrderController.FAILED_STATUSES.contains(status),
                'Status ' + status + ': wrong failed classification'
            );
        }
        // Every failed status is also terminal, so no failed job counts as still running.
        System.assert(
            RLM_PreProcessOrderController.TRACKER_TERMINAL_STATUSES.containsAll(RLM_PreProcessOrderController.FAILED_STATUSES),
            'A failed status is missing from the terminal set'
        );
    }

    @isTest
    static void testActivateOrder_BlankId() {
        String resp = RLM_PreProcessOrderController.activateOrder('');
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(resp);
        System.assertEquals(false, m.get('success'), 'Blank id should fail gracefully');
    }

    @isTest
    static void testActivateOrder_InvalidId() {
        String resp = RLM_PreProcessOrderController.activateOrder('801000000000000AAA');
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(resp);
        System.assertEquals(false, m.get('success'), 'Bad id surfaces a structured error');
        System.assertNotEquals(null, m.get('errorMessage'), 'Error message present');
    }

    @isTest
    static void testGetOrderInfo_InvalidId() {
        String resp = RLM_PreProcessOrderController.getOrderInfo('801000000000000AAA');
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(resp);
        System.assertEquals(false, m.get('success'), 'No matching order returns structured error');
    }

    @isTest
    static void testGetStatus_InvalidId() {
        String resp = RLM_PreProcessOrderController.getStatus('801000000000000AAA', null);
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(resp);
        System.assertEquals(false, m.get('success'), 'No matching order returns structured error');
    }

    @isTest
    static void testGetStatus_RealOrder_NoTracker_FreshFlags() {
        // Success path for a freshly built large-deal order with no PreprocessOrder
        // AsyncOperationTracker and an unstamped (null) PreprocessingStatus. Every flag is
        // deterministic: requestId=null skips the scoped tracker query and the fallback finds
        // no rows, so trackerStatus stays null (=> failed/trackerDone false); PreprocessingStatus
        // is null so isValidationComplete is false (=> ready and done false); Status is 'Draft'
        // so activated is false.
        Order o = buildLargeDealOrder();
        Test.startTest();
        String resp = RLM_PreProcessOrderController.getStatus(o.Id, null);
        Test.stopTest();
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(resp);
        System.assertEquals(true, m.get('success'), 'Real order status resolves');
        System.assertEquals(null, m.get('trackerStatus'), 'No tracker for a fresh order (scoping falls through to none)');
        System.assertEquals(null, m.get('preprocessingStatus'), 'PreprocessingStatus unstamped on a fresh order');
        System.assertEquals('Draft', m.get('orderStatus'), 'Order status reflected from the order record');
        System.assertEquals(false, m.get('done'), 'No tracker-done and no validation-complete => not done');
        System.assertEquals(false, m.get('failed'), 'No tracker status => not failed');
        System.assertEquals(false, m.get('ready'), 'Null PreprocessingStatus => validation not complete => not ready');
        System.assertEquals(false, m.get('activated'), 'Draft order is not activated');
    }

    @isTest
    static void testGetOrderInfo_RealOrder() {
        Order o = buildLargeDealOrder();
        Test.startTest();
        String resp = RLM_PreProcessOrderController.getOrderInfo(o.Id);
        Test.stopTest();
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(resp);
        System.assertEquals(true, m.get('success'), 'Real order info resolves');
        System.assertEquals(true, m.get('isLargeDeal'), 'IsLargeDeal flag surfaced');
    }

    @isTest
    static void testResolveExcludeTreatment_AbsentReturnsNull() {
        // Fresh test org with no seed treatment → resolver returns null and
        // the reprice sends no treatment (preprocess proceeds unchanged).
        System.assertEquals(
            null,
            RLM_PreProcessOrderController.resolveLargeDealExcludeTreatmentId(),
            'Absent seed treatment resolves to null'
        );
    }

    @isTest
    static void testResolveExcludeTreatment_TwoPolicies_PicksSeedPolicy() {
        // Two policies each hold an Active exclude treatment of the seed's name; the one
        // under another policy is created first. The lookup, like the seed script, takes
        // the one under the Default-selection RLM Large Deal Policy, and the reprice
        // graph sends that one.
        Id otherId = seedTreatment('PreProc Second Large Deal Policy', RLM_PreProcessOrderController.LARGE_DEAL_EXCLUDE_TREATMENT);
        Id seedId = seedExcludeTreatment();
        Assert.areNotEqual(otherId, seedId, 'Two same-named treatments exist');
        Order o = buildOrderWithItems(true, 2);
        Test.startTest();
        Id resolved = RLM_PreProcessOrderController.resolveLargeDealExcludeTreatmentId();
        List<RevSalesTrxn.RecordWithReferenceRequest> nodes = RLM_PreProcessOrderController.repriceRecords(o.Id);
        Test.stopTest();
        Assert.areEqual(seedId, resolved, 'The treatment under the seed policy is picked');
        Assert.areEqual(3, nodes.size(), 'The header and one record per line');
        for (Integer i = 1; i < nodes.size(); i++) {
            Assert.areEqual(new Map<String, Object>{ 'BillingTreatmentId' => seedId },
                nodes[i].record.fieldValues, 'Each line is sent the seed policy treatment');
        }
    }

    @isTest
    static void testResolveExcludeTreatment_OtherPolicyOnly_ReturnsNull() {
        // A same-named exclude treatment under another policy is not the seed's: as in the
        // seed script it is left alone, and the reprice sends the header only.
        seedTreatment('PreProc Second Large Deal Policy', RLM_PreProcessOrderController.LARGE_DEAL_EXCLUDE_TREATMENT);
        Order o = buildOrderWithItem(true);
        Test.startTest();
        Id resolved = RLM_PreProcessOrderController.resolveLargeDealExcludeTreatmentId();
        List<RevSalesTrxn.RecordWithReferenceRequest> nodes = RLM_PreProcessOrderController.repriceRecords(o.Id);
        Test.stopTest();
        Assert.isNull(resolved, 'A treatment outside the seed policy is not picked');
        Assert.areEqual(1, nodes.size(), 'No seed treatment: the header alone');
    }

    @isTest
    static void testResolveExcludeTreatment_SeedNameNotDefaultSelection_ReturnsNull() {
        // The seed script keys its policy on the name AND Default selection; a same-named
        // policy with another selection is not the seed's policy.
        seedTreatment('RLM Large Deal Policy', RLM_PreProcessOrderController.LARGE_DEAL_EXCLUDE_TREATMENT, 'Yes', 'Manual');
        Test.startTest();
        Id resolved = RLM_PreProcessOrderController.resolveLargeDealExcludeTreatmentId();
        Test.stopTest();
        Assert.isNull(resolved, 'A same-named policy that is not Default selection is not the seed policy');
    }

    @isTest
    static void testResolveExcludeTreatment_TwoSeedNamedPolicies_HeaderOnlyWithNotice() {
        // Two active, Default-selection policies both named as the seed's, each with an
        // active exclude treatment: the lookup cannot tell which is the seed's, so no line
        // is sent a treatment and the start says why, as a success the action carries on from.
        Id firstId = seedExcludeTreatment();
        Id secondId = seedExcludeTreatment();
        Assert.areNotEqual(firstId, secondId, 'Two treatments match the seed keys');
        Order o = buildOrderWithItems(true, 2);
        CapturingPlacer c = capture();
        Test.startTest();
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.startPreprocess(o.Id));
        Id resolved = RLM_PreProcessOrderController.resolveLargeDealExcludeTreatmentId();
        Test.stopTest();
        Assert.isNull(resolved, 'An ambiguous match resolves to no treatment');
        Assert.areEqual(true, m.get('success'), 'The start succeeds: ' + m);
        Assert.areEqual('repricing', m.get('phase'), 'The order is still repriced: ' + m);
        Assert.areEqual(RLM_PreProcessOrderController.AMBIGUOUS_TREATMENT_NOTICE, m.get('notice'),
            'The start says why no line was sent: ' + m);
        Assert.areEqual(1, c.graphs.size(), 'One reprice is sent');
        Assert.areEqual(1, c.graphs[0].size(), 'The header alone');
        Assert.areEqual('refHeader', c.graphs[0][0].referenceId, 'The one record is the header');
        assertLinesUntreated(o.Id, 2);
    }

    @isTest
    static void testResolveExcludeTreatment_DraftSeedPolicy_ReturnsNull() {
        // The seed leaves its policy Active; a Draft policy of the seed's name and selection
        // is not the seed's, even with an active exclude treatment.
        seedTreatment('RLM Large Deal Policy', RLM_PreProcessOrderController.LARGE_DEAL_EXCLUDE_TREATMENT,
            'Yes', 'Default', false);
        Order o = buildOrderWithItem(true);
        Test.startTest();
        Id resolved = RLM_PreProcessOrderController.resolveLargeDealExcludeTreatmentId();
        List<RevSalesTrxn.RecordWithReferenceRequest> nodes = RLM_PreProcessOrderController.repriceRecords(o.Id);
        Test.stopTest();
        Assert.isNull(resolved, 'A treatment under a Draft policy is not picked');
        Assert.areEqual(1, nodes.size(), 'No seed treatment: the header alone');
        assertLinesUntreated(o.Id, 1);
    }

    // Re-reads the order's lines after the call: none was given a billing treatment.
    private static void assertLinesUntreated(Id orderId, Integer expected) {
        List<OrderItem> lines = [SELECT BillingTreatmentId FROM OrderItem WHERE OrderId = :orderId];
        Assert.areEqual(expected, lines.size(), 'The order keeps its lines');
        for (OrderItem oi : lines) {
            Assert.isNull(oi.BillingTreatmentId, 'No line was given a treatment');
        }
    }

    @isTest
    static void testRepriceRecords_LargeDeal_PatchPerLineWithoutTreatment() {
        // The reprice graph carries the header and one OrderItem PATCH per line with no
        // treatment, each setting only BillingTreatmentId to the exclude treatment.
        Id treatmentId = seedExcludeTreatment();
        Order o = buildOrderWithItems(true, 3);
        Map<Id, OrderItem> items = new Map<Id, OrderItem>([SELECT Id FROM OrderItem WHERE OrderId = :o.Id]);
        Test.startTest();
        List<RevSalesTrxn.RecordWithReferenceRequest> nodes = RLM_PreProcessOrderController.repriceRecords(o.Id);
        Test.stopTest();
        Assert.areEqual(4, nodes.size(), 'The header and one record per line');
        Assert.areEqual('refHeader', nodes[0].referenceId, 'The order header comes first');
        Assert.areEqual(String.valueOf(o.Id), String.valueOf(nodes[0].record.id), 'The header patches the order');
        Assert.areEqual('PATCH', nodes[0].record.method, 'The header is a PATCH');
        Assert.isTrue(nodes[0].record.fieldValues.isEmpty(), 'The header sends no fields');
        Set<Id> sent = new Set<Id>();
        Set<String> referenceIds = new Set<String>();
        for (Integer i = 1; i < nodes.size(); i++) {
            sent.add(Id.valueOf(String.valueOf(nodes[i].record.id)));
            referenceIds.add(nodes[i].referenceId);
            Assert.areEqual('PATCH', nodes[i].record.method, 'Each line is a PATCH');
            Assert.areEqual(
                new Map<String, Object>{ 'BillingTreatmentId' => treatmentId },
                nodes[i].record.fieldValues,
                'Each line sends only the exclude treatment'
            );
        }
        Assert.areEqual(items.keySet(), sent, 'Every line with no treatment is sent, once');
        Assert.areEqual(3, referenceIds.size(), 'Reference ids are unique');
        for (OrderItem oi : [SELECT BillingTreatmentId FROM OrderItem WHERE OrderId = :o.Id]) {
            Assert.isNull(oi.BillingTreatmentId, 'Building the graph writes nothing: the reprice save does');
        }
    }

    @isTest
    static void testRepriceRecords_LargeDeal_Bulk() {
        // 200 lines give 201 records with a fixed number of queries, so the build
        // runs no query per line.
        seedExcludeTreatment();
        Order o = buildOrderWithItems(true, 200);
        Test.startTest();
        Integer queriesBefore = Limits.getQueries();
        List<RevSalesTrxn.RecordWithReferenceRequest> nodes = RLM_PreProcessOrderController.repriceRecords(o.Id);
        Integer queriesUsed = Limits.getQueries() - queriesBefore;
        Test.stopTest();
        Assert.areEqual(201, nodes.size(), 'The header and 200 line records');
        Assert.areEqual(4, queriesUsed, 'Order, visible treatments, the seed-policy one, and lines');
    }

    @isTest
    static void testRepriceRecords_LargeDeal_MixedLines() {
        // A line that already has the exclude treatment is sent again (a retried reprice
        // would otherwise clear it); a line with another treatment is never sent.
        Id treatmentId = seedExcludeTreatment();
        Id otherId = seedOtherTreatment();
        Order o = buildOrderWithItems(true, 4);
        List<OrderItem> items = [SELECT Id FROM OrderItem WHERE OrderId = :o.Id ORDER BY Id];
        items[0].BillingTreatmentId = otherId;
        items[1].BillingTreatmentId = treatmentId;
        update new List<OrderItem>{ items[0], items[1] };
        Test.startTest();
        List<RevSalesTrxn.RecordWithReferenceRequest> nodes = RLM_PreProcessOrderController.repriceRecords(o.Id);
        Test.stopTest();
        Set<Id> sent = new Set<Id>();
        for (Integer i = 1; i < nodes.size(); i++) {
            sent.add(Id.valueOf(String.valueOf(nodes[i].record.id)));
        }
        Assert.areEqual(new Set<Id>{ items[1].Id, items[2].Id, items[3].Id }, sent,
            'Lines with no treatment or the exclude one are sent; the other treatment is kept');
    }

    @isTest
    static void testRepriceRecords_LargeDeal_NoLineWithoutTreatment_HeaderOnly() {
        seedExcludeTreatment();
        Id otherId = seedOtherTreatment();
        Order o = buildOrderWithItems(true, 2);
        List<OrderItem> items = [SELECT Id FROM OrderItem WHERE OrderId = :o.Id];
        for (OrderItem oi : items) {
            oi.BillingTreatmentId = otherId;
        }
        update items;
        Test.startTest();
        List<RevSalesTrxn.RecordWithReferenceRequest> nodes = RLM_PreProcessOrderController.repriceRecords(o.Id);
        Test.stopTest();
        Assert.areEqual(1, nodes.size(), 'No line needs the treatment: the header alone');
        Assert.areEqual('refHeader', nodes[0].referenceId, 'The one record is the header');
    }

    @isTest
    static void testRepriceRecords_NoSeedTreatment_HeaderOnly() {
        // Seed treatment absent (billing feature off): the reprice still runs, header only.
        Order o = buildOrderWithItem(true);
        Test.startTest();
        List<RevSalesTrxn.RecordWithReferenceRequest> nodes = RLM_PreProcessOrderController.repriceRecords(o.Id);
        Test.stopTest();
        Assert.areEqual(1, nodes.size(), 'No seed treatment: the header alone');
    }

    @isTest
    static void testRepriceRecords_StandardOrder_Empty() {
        // A standard order is not repriced, so no record (and no line PATCH) is built,
        // and Prepare for Activation leaves its lines as they were.
        seedExcludeTreatment();
        Order o = buildOrderWithItems(false, 2);
        Test.startTest();
        List<RevSalesTrxn.RecordWithReferenceRequest> nodes = RLM_PreProcessOrderController.repriceRecords(o.Id);
        String resp = RLM_PreProcessOrderController.startPreprocess(o.Id);
        Test.stopTest();
        Assert.areEqual(0, nodes.size(), 'A standard order gets no reprice graph');
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(resp);
        Assert.areEqual('ready_to_enqueue', m.get('phase'), 'A standard order goes straight to enqueue');
        for (OrderItem oi : [SELECT BillingTreatmentId FROM OrderItem WHERE OrderId = :o.Id]) {
            Assert.isNull(oi.BillingTreatmentId, 'A standard order is never given the exclude treatment');
        }
    }

    @isTest
    static void testRepriceRecords_UnknownId_Empty() {
        Assert.areEqual(0,
            RLM_PreProcessOrderController.repriceRecords(Id.valueOf('801000000000000AAA')).size(),
            'An unknown order id builds no graph');
    }

    @isTest
    static void testReprice_StandardOrder_NoOp() {
        // Standard orders gate out before the Place Sales Transaction executor runs
        // (the managed executor isn't invocable in test context). Assert the no-op
        // path leaves the order unchanged rather than asserting a tautology.
        Order o = buildOrderWithItem(false);
        Test.startTest();
        RLM_PreProcessOrderController.repriceLargeDealOrderIfNeeded(o.Id);
        Test.stopTest();
        Order after = [SELECT Id, IsLargeDeal, Status FROM Order WHERE Id = :o.Id];
        System.assertEquals(false, after.IsLargeDeal, 'Standard order remains non-large-deal');
        System.assertEquals('Draft', after.Status, 'Standard order status unchanged by no-op reprice');
    }

    @isTest
    static void testReprice_InvalidId_NoOp() {
        // No matching order → returns before touching the executor (must not throw).
        Boolean threw = false;
        Test.startTest();
        try {
            RLM_PreProcessOrderController.repriceLargeDealOrderIfNeeded(Id.valueOf('801000000000000AAA'));
        } catch (Exception e) {
            threw = true;
        }
        Test.stopTest();
        System.assertEquals(false, threw, 'Unknown order id reprice is a safe no-op (does not throw)');
    }

    /** Records each reprice graph the controller sends; returns the queued results (null = success). */
    private class CapturingPlacer extends RLM_PreProcessOrderController.RepricePlacer {
        List<String> graphIds = new List<String>();
        List<List<RevSalesTrxn.RecordWithReferenceRequest>> graphs =
            new List<List<RevSalesTrxn.RecordWithReferenceRequest>>();
        List<String> results = new List<String>();
        override public String place(String graphId, List<RevSalesTrxn.RecordWithReferenceRequest> records) {
            graphIds.add(graphId);
            graphs.add(records);
            return results.isEmpty() ? null : results.remove(0);
        }
    }

    private static CapturingPlacer capture() {
        CapturingPlacer c = new CapturingPlacer();
        RLM_PreProcessOrderController.placer = c;
        return c;
    }

    /** Line Ids the graph PATCHes, asserting each is a PATCH of only the exclude treatment. */
    private static Set<Id> linePatches(List<RevSalesTrxn.RecordWithReferenceRequest> graph, Id orderId, Id treatmentId) {
        Assert.areEqual('refHeader', graph[0].referenceId, 'The order header comes first');
        Assert.areEqual(String.valueOf(orderId), String.valueOf(graph[0].record.id), 'The header patches the order');
        Set<Id> sent = new Set<Id>();
        for (Integer i = 1; i < graph.size(); i++) {
            Assert.areEqual('PATCH', graph[i].record.method, 'Each line is a PATCH');
            Assert.areEqual(new Map<String, Object>{ 'BillingTreatmentId' => treatmentId },
                graph[i].record.fieldValues, 'Each line sends only the exclude treatment');
            sent.add(Id.valueOf(String.valueOf(graph[i].record.id)));
        }
        Assert.areEqual(graph.size() - 1, sent.size(), 'Each line is sent once');
        return sent;
    }

    private static Map<Id, Id> storedTreatments(Id orderId) {
        Map<Id, Id> m = new Map<Id, Id>();
        for (OrderItem oi : [SELECT Id, BillingTreatmentId FROM OrderItem WHERE OrderId = :orderId]) {
            m.put(oi.Id, oi.BillingTreatmentId);
        }
        return m;
    }

    @isTest
    static void testStartPreprocess_LargeDeal_SendsLinePatchesToExecutor() {
        // The graph handed to the executor carries the header and one line PATCH per
        // untreated line; the controller itself writes no line.
        Id treatmentId = seedExcludeTreatment();
        Order o = buildOrderWithItems(true, 3);
        Map<Id, Id> before = storedTreatments(o.Id);
        CapturingPlacer c = capture();
        Test.startTest();
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.startPreprocess(o.Id));
        Test.stopTest();
        Assert.areEqual(true, m.get('success'), 'Start succeeds: ' + m);
        Assert.areEqual('repricing', m.get('phase'), 'A large order reprices');
        Assert.isFalse(m.containsKey('notice'), 'One matching treatment: no notice: ' + m);
        Assert.areEqual(1, c.graphs.size(), 'One reprice is sent');
        Assert.areEqual('PrepareForActivationReprice', c.graphIds[0], 'The reprice graph id');
        Assert.areEqual(before.keySet(), linePatches(c.graphs[0], o.Id, treatmentId),
            'Every untreated line rides the graph sent to the executor');
        Assert.areEqual(before, storedTreatments(o.Id), 'No line is written outside the graph');
    }

    @isTest
    static void testStartPreprocess_LargeDeal_BillableLineNotSent() {
        // A line with a billable treatment is not sent, so the reprice is not asked to
        // overwrite it; untreated and exclude lines are sent. Whether the real save keeps
        // the billable treatment is not something this fake can show.
        Id treatmentId = seedExcludeTreatment();
        Id billableId = seedTreatment('PreProc Billable Policy', 'PreProc Billable Treatment', 'No');
        Order o = buildOrderWithItems(true, 3);
        List<OrderItem> items = [SELECT Id FROM OrderItem WHERE OrderId = :o.Id ORDER BY Id];
        items[0].BillingTreatmentId = billableId;
        items[2].BillingTreatmentId = treatmentId;
        update new List<OrderItem>{ items[0], items[2] };
        Map<Id, Id> before = storedTreatments(o.Id);
        CapturingPlacer c = capture();
        Test.startTest();
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.startPreprocess(o.Id));
        Test.stopTest();
        Assert.areEqual(true, m.get('success'), 'Start succeeds: ' + m);
        Assert.areEqual(1, c.graphs.size(), 'One reprice is sent');
        Assert.areEqual(new Set<Id>{ items[1].Id, items[2].Id }, linePatches(c.graphs[0], o.Id, treatmentId),
            'The billable line is not sent');
        Assert.areEqual(before, storedTreatments(o.Id), 'The billable line keeps its treatment; nothing else is written');
    }

    @isTest
    static void testStartPreprocess_LargeDeal_ErrorSurfacedRetryResendsLines() {
        // A graph error is surfaced and the controller writes nothing of its own; a retry
        // after a stand-in partial save resends the lines it treated and those it did not.
        Id treatmentId = seedExcludeTreatment();
        Order o = buildOrderWithItems(true, 4);
        CapturingPlacer c = capture();
        c.results.add('[partial save: 2 of 4 lines]');
        Test.startTest();
        Map<String, Object> first = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.startPreprocess(o.Id));
        Assert.areEqual(false, first.get('success'), 'A failed graph result fails the start');
        Assert.isTrue(String.valueOf(first.get('errorMessage')).contains('Reprice failed: [partial save'),
            'The graph error is surfaced: ' + first);
        Map<Id, Id> afterFirst = storedTreatments(o.Id);
        for (Id t : afterFirst.values()) {
            Assert.isNull(t, 'A failed reprice leaves no line written by the controller');
        }
        // Stand in for the partial save: two lines carry the exclude treatment.
        List<OrderItem> items = [SELECT Id FROM OrderItem WHERE OrderId = :o.Id ORDER BY Id];
        items[0].BillingTreatmentId = treatmentId;
        items[1].BillingTreatmentId = treatmentId;
        update new List<OrderItem>{ items[0], items[1] };
        Map<Id, Id> before = storedTreatments(o.Id);
        Map<String, Object> retry = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.startPreprocess(o.Id));
        Test.stopTest();
        Assert.areEqual(true, retry.get('success'), 'The retry succeeds: ' + retry);
        Assert.areEqual(2, c.graphs.size(), 'Each start sends one graph');
        Assert.areEqual(before.keySet(), linePatches(c.graphs[0], o.Id, treatmentId), 'The first graph sends every line');
        Assert.areEqual(before.keySet(), linePatches(c.graphs[1], o.Id, treatmentId),
            'The retry resends treated and untreated lines');
        Assert.areEqual(before, storedTreatments(o.Id), 'The retry writes no line outside the graph');
    }

    @isTest
    static void testStartPreprocess_LargeDeal_ReadOnlyUserRefused() {
        // The reprice save runs with full access, so a user who can read but not edit the
        // order is refused before anything is sent, and the lines stay as they were.
        seedExcludeTreatment();
        Order o = buildOrderWithItems(true, 2);
        Map<Id, Id> before = storedTreatments(o.Id);
        User reader = orderUser(false);
        CapturingPlacer c = capture();
        Map<String, Object> m;
        Test.startTest();
        System.runAs(reader) {
            Assert.areEqual(1, [SELECT COUNT() FROM Order WHERE Id = :o.Id WITH USER_MODE], 'The user can read the order');
            Assert.isFalse([SELECT RecordId, HasEditAccess FROM UserRecordAccess
                WHERE UserId = :reader.Id AND RecordId = :o.Id].HasEditAccess, 'The user cannot edit the order');
            m = (Map<String, Object>) JSON.deserializeUntyped(RLM_PreProcessOrderController.startPreprocess(o.Id));
        }
        Test.stopTest();
        Assert.areEqual(false, m.get('success'), 'A read-only user is refused: ' + m);
        Assert.areEqual('Preprocess error: ' + RLM_PreProcessOrderController.NO_ORDER_EDIT_MESSAGE,
            m.get('errorMessage'), 'The refusal names the missing edit access');
        Assert.areEqual(0, c.graphs.size(), 'Nothing is sent to the executor');
        Assert.areEqual(before, storedTreatments(o.Id), 'The stored lines are unchanged');
    }

    @isTest
    static void testStartPreprocess_LargeDeal_TreatmentReadOnlyUserRefused() {
        // A user who can edit the order but not OrderItem.BillingTreatmentId is refused
        // before the graph with line PATCHes is sent, and the lines stay as they were.
        seedExcludeTreatment();
        Order o = buildOrderWithItems(true, 2);
        Map<Id, Id> before = storedTreatments(o.Id);
        User editor = orderUser(true);
        update new Order(Id = o.Id, OwnerId = editor.Id);
        CapturingPlacer c = capture();
        Map<String, Object> m;
        Test.startTest();
        System.runAs(editor) {
            Assert.isTrue([SELECT RecordId, HasEditAccess FROM UserRecordAccess
                WHERE UserId = :editor.Id AND RecordId = :o.Id].HasEditAccess, 'The user can edit the order');
            Assert.isTrue(Schema.SObjectType.OrderItem.isUpdateable(), 'The user can edit order products');
            Assert.isFalse(Schema.SObjectType.OrderItem.fields.BillingTreatmentId.isUpdateable(),
                'The user cannot edit the line treatment');
            m = (Map<String, Object>) JSON.deserializeUntyped(RLM_PreProcessOrderController.startPreprocess(o.Id));
        }
        Test.stopTest();
        Assert.areEqual(false, m.get('success'), 'A user without treatment edit is refused: ' + m);
        Assert.areEqual('Preprocess error: ' + RLM_PreProcessOrderController.NO_TREATMENT_EDIT_MESSAGE,
            m.get('errorMessage'), 'The refusal names the missing treatment edit access');
        Assert.areEqual(0, c.graphs.size(), 'Nothing is sent to the executor');
        Assert.areEqual(before, storedTreatments(o.Id), 'The stored lines are unchanged');
    }

    @isTest
    static void testStartPreprocess_LargeDeal_NoTreatmentReadRefused() {
        // A user who can read and edit the order but not read billing treatments is refused
        // by the read check before the lookup; that is an access refusal, so the action
        // stops without a retry, and nothing is sent.
        seedExcludeTreatment();
        Order o = buildOrderWithItems(true, 2);
        Map<Id, Id> before = storedTreatments(o.Id);
        User editor = orderUser(true, false);
        update new Order(Id = o.Id, OwnerId = editor.Id);
        CapturingPlacer c = capture();
        Map<String, Object> m;
        Test.startTest();
        System.runAs(editor) {
            Assert.areEqual(1, [SELECT COUNT() FROM Order WHERE Id = :o.Id WITH USER_MODE], 'The user can read the order');
            // Without the billing license the line's treatment field is not readable either,
            // though the set grants it.
            Assert.isFalse(Schema.SObjectType.BillingTreatment.isAccessible(), 'The user cannot read treatments');
            m = (Map<String, Object>) JSON.deserializeUntyped(RLM_PreProcessOrderController.startPreprocess(o.Id));
        }
        Test.stopTest();
        Assert.areEqual(false, m.get('success'), 'A user without treatment read is refused: ' + m);
        Assert.areEqual('access_refused', m.get('phase'), 'The refusal carries the phase: ' + m);
        Assert.areEqual('Preprocess error: ' + RLM_PreProcessOrderController.NO_TREATMENT_READ_MESSAGE,
            m.get('errorMessage'), 'The refusal names the missing read access');
        Assert.areEqual(0, c.graphs.size(), 'Nothing is sent to the executor');
        Assert.areEqual(before, storedTreatments(o.Id), 'The stored lines are unchanged');
    }

    @isTest
    static void testStartPreprocess_Refusals_CarryAccessRefusedPhase() {
        // Both access refusals carry phase access_refused, which the action reads to stop
        // without a retry; a reprice error does not carry it.
        seedExcludeTreatment();
        Order refused = buildOrderWithItems(true, 1);
        Order treatmentRefused = buildOrderWithItems(true, 1);
        Order failing = buildOrderWithItems(true, 1);
        User reader = orderUser(false);
        User editor = orderUser(true);
        update new Order(Id = treatmentRefused.Id, OwnerId = editor.Id);
        CapturingPlacer c = capture();
        c.results.add('[stand-in reprice error]');
        Map<String, Object> noOrderEdit;
        Map<String, Object> noTreatmentEdit;
        Test.startTest();
        System.runAs(reader) {
            noOrderEdit = (Map<String, Object>) JSON.deserializeUntyped(
                RLM_PreProcessOrderController.startPreprocess(refused.Id));
        }
        System.runAs(editor) {
            noTreatmentEdit = (Map<String, Object>) JSON.deserializeUntyped(
                RLM_PreProcessOrderController.startPreprocess(treatmentRefused.Id));
        }
        Map<String, Object> repriceError = (Map<String, Object>) JSON.deserializeUntyped(
            RLM_PreProcessOrderController.startPreprocess(failing.Id));
        Test.stopTest();
        Assert.areEqual(false, noOrderEdit.get('success'), 'No order edit is refused: ' + noOrderEdit);
        Assert.areEqual('access_refused', noOrderEdit.get('phase'), 'No order edit: ' + noOrderEdit);
        Assert.areEqual(false, noTreatmentEdit.get('success'), 'No treatment edit is refused: ' + noTreatmentEdit);
        Assert.areEqual('access_refused', noTreatmentEdit.get('phase'), 'No treatment edit: ' + noTreatmentEdit);
        Assert.areEqual(false, repriceError.get('success'), 'The reprice error fails the start: ' + repriceError);
        Assert.isTrue(String.valueOf(repriceError.get('errorMessage')).contains('Reprice failed: '),
            'The reprice error is surfaced: ' + repriceError);
        Assert.isNull(repriceError.get('phase'), 'A reprice error is not an access refusal: ' + repriceError);
        Assert.areEqual(1, c.graphs.size(), 'Only the admin start reaches the executor');
    }

    /**
     * A user who can read orders, order products and billing treatments, and edit orders
     * when canEditOrder is set; OrderItem.BillingTreatmentId is read-only either way.
     */
    private static User orderUser(Boolean canEditOrder) {
        return orderUser(canEditOrder, true);
    }

    /** As above; without canReadTreatment the user gets no billing license or set, so no treatment read. */
    private static User orderUser(Boolean canEditOrder, Boolean canReadTreatment) {
        User admin = new User(Id = UserInfo.getUserId());
        User u;
        System.runAs(admin) {
            Profile prof = [SELECT Id FROM Profile WHERE Name = 'Minimum Access - Salesforce' LIMIT 1];
            String key = String.valueOf(Crypto.getRandomInteger()).replace('-', '');
            u = new User(
                ProfileId = prof.Id, LastName = 'PreProc Reader', Alias = 'ppread',
                Email = 'ppread' + key + '@example.com', Username = 'ppread' + key + '@example.com',
                TimeZoneSidKey = 'America/Los_Angeles', LocaleSidKey = 'en_US',
                EmailEncodingKey = 'UTF-8', LanguageLocaleKey = 'en_US'
            );
            insert u;
            if (canReadTreatment) {
                // BillingTreatment needs the billing permission set license, as for a seller.
                List<PermissionSetLicense> psls = [
                    SELECT Id FROM PermissionSetLicense WHERE DeveloperName = 'RevLifecycleMgmtBillingPsl' LIMIT 1
                ];
                Assert.isFalse(psls.isEmpty(), 'The RevLifecycleMgmtBillingPsl permission set license is missing');
                insert new PermissionSetLicenseAssign(AssigneeId = u.Id, PermissionSetLicenseId = psls[0].Id);
            }
            PermissionSet ps = new PermissionSet(Name = 'PreProcReader' + key.left(8), Label = 'PreProc Reader ' + key.left(8));
            insert ps;
            List<ObjectPermissions> objs = new List<ObjectPermissions>();
            for (String sot : new List<String>{ 'Account', 'Order', 'Product2', 'Pricebook2' }) {
                objs.add(new ObjectPermissions(ParentId = ps.Id, SobjectType = sot, PermissionsRead = true,
                    PermissionsEdit = canEditOrder && sot == 'Order'));
            }
            insert objs;
            List<FieldPermissions> fls = new List<FieldPermissions>();
            for (String f : new List<String>{ 'OrderItem.BillingTreatmentId' }) {
                fls.add(new FieldPermissions(ParentId = ps.Id, SobjectType = f.substringBefore('.'),
                    Field = f, PermissionsRead = true, PermissionsEdit = false));
            }
            insert fls;
            insert new PermissionSetAssignment(AssigneeId = u.Id, PermissionSetId = ps.Id);
            if (canReadTreatment) {
                // The platform's billing operations set: read on BillingTreatment, no edit on Order.
                List<PermissionSet> billing = [
                    SELECT Id FROM PermissionSet WHERE Name = 'RevenueLifecycleManagementBillingOperations' LIMIT 1
                ];
                Assert.isFalse(billing.isEmpty(),
                    'The RevenueLifecycleManagementBillingOperations permission set is missing');
                insert new PermissionSetAssignment(AssigneeId = u.Id, PermissionSetId = billing[0].Id);
            }
        }
        return u;
    }

    /** Minimal large-deal order. Lets setup failures surface as a test failure
     *  (rather than a silent skip) so missing prerequisites are visible. */
    private static Order buildLargeDealOrder() {
        Account a = new Account(Name = 'PreProc Test Account');
        insert a;
        Order o = new Order(
            AccountId = a.Id,
            Status = 'Draft',
            EffectiveDate = Date.today(),
            IsLargeDeal = true
        );
        insert o;
        return o;
    }

    /** Order with `itemCount` order items; isLargeDeal toggles the gating flag. */
    private static Order buildOrderWithItems(Boolean isLargeDeal, Integer itemCount) {
        Account a = new Account(Name = 'PreProc Item Acct');
        insert a;
        Id pbId = Test.getStandardPricebookId();
        List<Product2> prods = new List<Product2>();
        for (Integer i = 0; i < itemCount; i++) {
            prods.add(new Product2(Name = 'PreProc Prod ' + i, IsActive = true));
        }
        insert prods;
        List<PricebookEntry> pbes = new List<PricebookEntry>();
        for (Product2 pr : prods) {
            pbes.add(new PricebookEntry(
                Pricebook2Id = pbId, Product2Id = pr.Id, UnitPrice = 10, IsActive = true
            ));
        }
        insert pbes;
        Order o = new Order(
            AccountId = a.Id,
            Status = 'Draft',
            EffectiveDate = Date.today(),
            IsLargeDeal = isLargeDeal,
            Pricebook2Id = pbId
        );
        insert o;
        List<OrderItem> items = new List<OrderItem>();
        for (PricebookEntry pbe : pbes) {
            items.add(new OrderItem(
                OrderId = o.Id, PricebookEntryId = pbe.Id, Product2Id = pbe.Product2Id,
                Quantity = 1, UnitPrice = 10
            ));
        }
        insert items;
        return o;
    }

    private static Order buildOrderWithItem(Boolean isLargeDeal) {
        return buildOrderWithItems(isLargeDeal, 1);
    }

    /** Seeds the Active Exclude-from-Billing treatment; returns its id. */
    private static Id seedExcludeTreatment() {
        return seedTreatment('RLM Large Deal Policy', RLM_PreProcessOrderController.LARGE_DEAL_EXCLUDE_TREATMENT);
    }

    /** An Active treatment under another name (the controller selects lines by treatment Id): a line's own treatment, never to be overwritten. */
    private static Id seedOtherTreatment() {
        return seedTreatment('PreProc Other Policy', 'PreProc Other Treatment');
    }

    private static Id seedTreatment(String policyName, String treatmentName) {
        return seedTreatment(policyName, treatmentName, 'Yes');
    }

    private static Id seedTreatment(String policyName, String treatmentName, String excludeFromBilling) {
        return seedTreatment(policyName, treatmentName, excludeFromBilling, 'Default');
    }

    private static Id seedTreatment(String policyName, String treatmentName, String excludeFromBilling, String selection) {
        return seedTreatment(policyName, treatmentName, excludeFromBilling, selection, true);
    }

    /**
     * As the seed does: an Active treatment, then its policy Active with the treatment as its
     * default; the policy stays Draft when activatePolicy is false.
     */
    private static Id seedTreatment(String policyName, String treatmentName, String excludeFromBilling, String selection,
            Boolean activatePolicy) {
        BillingPolicy p = new BillingPolicy(
            Name = policyName, Status = 'Draft', BillingTreatmentSelection = selection
        );
        insert p;
        BillingTreatment t = new BillingTreatment(
            Name = treatmentName,
            Status = 'Draft',
            BillingPolicyId = p.Id,
            ExcludeFromBilling = excludeFromBilling,
            IsMilestoneBilling = false
        );
        insert t;
        if (excludeFromBilling == 'No') {
            // A billable treatment needs an Active item before it can be activated.
            insert new BillingTreatmentItem(
                Name = treatmentName + ' Item', BillingTreatmentId = t.Id, BillingType = 'Advance',
                Controller = 'BillingScheduleGroup', Status = 'Draft', Type = 'Remainder', ProcessingOrder = 1,
                Sequencing = 'Manual', Handling0Amount = 'CreateInvoice');
            BillingTreatmentItem item = [SELECT Id FROM BillingTreatmentItem WHERE BillingTreatmentId = :t.Id];
            item.Status = 'Active';
            update item;
        }
        t = new BillingTreatment(Id = t.Id, Status = 'Active');
        update t;
        if (activatePolicy) {
            update new BillingPolicy(Id = p.Id, DefaultBillingTreatmentId = t.Id, Status = 'Active');
        }
        return t.Id;
    }
}
