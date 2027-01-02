/**
 * Controller for the "Prepare for Activation" Order quick action (large deals).
 *
 * Large-deal (IsLargeDeal=true) orders bypass inline validation/treatment
 * resolution at activation. The platform instead requires an explicit
 * preProcessSalesTransaction call that runs asynchronously and stamps the
 * Order's PreprocessingStatus bits. Activation then only succeeds once bit 0
 * (Validation) is Completed ('C'). With invoicing disabled the billing/tax/usage
 * resolution steps self-skip (they skip themselves when invoicing is not enabled), so passing
 * their flags as true is safe regardless of org settings.
 *
 * PreprocessingStatus is a 4-char string, one char per bit:
 *   index 0 = Validation, 1 = BillingTreatment, 2 = TaxTreatment, 3 = UsageRate
 *   'C' = Completed, 'N' = Not started/skipped, 'Q' = Queued, 'F' = Failed
 */
public with sharing class RLM_PreProcessOrderController {

    private static final Set<String> DONE_STATUSES = new Set<String>{ 'Completed' };
    // A job that ended CompletedWithFailures did not do all its work: it is failed
    // unless Validation completed (see isPreprocessFailed).
    @TestVisible
    private static final Set<String> FAILED_STATUSES = new Set<String>{
        'CompletedWithFailures', 'Failed', 'Failure', 'Canceled', 'Cancelled'
    };
    private static final String ACTIVATED_STATUS = 'Activated';

    // AsyncOperationTracker terminal statuses (the job is no longer running).
    @TestVisible
    private static final Set<String> TRACKER_TERMINAL_STATUSES = new Set<String>{
        'Completed', 'CompletedWithFailures', 'Failed', 'Failure', 'Canceled', 'Cancelled'
    };

    // Order.CalculationStatus buckets. Used to classify a
    // large-deal reprice as in-progress / failed / committed before the preprocess
    // job is enqueued. NEGATIVE model (as the quote wizard uses): a value in NEITHER
    // the in-progress NOR the failed/investigate set is a terminal-success candidate.
    // The authoritative "safe to preprocess" gate, however, is
    // Order.ValidationResult == null — the field the platform preprocess validation
    // actually checks ("the prices aren't updated" fires while it is non-null).
    private static final Set<String> PRICING_IN_PROGRESS_STATUSES = new Set<String>{
        'NotStarted', 'ContextHydrationInProgress', 'QueuedForConfiguration',
        'ConfigurationInProgress', 'QueuedForPricing', 'QueuedForPricingAndSaving',
        'PriceCalculationInProgress', 'TaxCalculationWaiting', 'QueuedForSaving',
        'Saving', 'ReconciliationInProgress', 'QueuedForARC', 'ARCInProgress',
        'QueuedForClone', 'CloneInProgress'
    };
    private static final Set<String> PRICING_FAILED_STATUSES = new Set<String>{
        'PstBaseStepFailed', 'ConfigurationFailed', 'GroupRampConfigurationFailed',
        'PriceCalculationFailed', 'TaxCalculationFailed', 'SaveFailedOrIncomplete',
        'ReconciliationFailed', 'OrderRequestFailed'
    };
    // Partial saves, and failed ARC or clone steps (264), can leave the
    // order's lines incomplete; a reprice cannot repair them and would overwrite the
    // status. Surface for investigation, never auto-retry.
    private static final Set<String> PRICING_INVESTIGATE_STATUSES = new Set<String>{
        'OrderRequestPartiallySaved', 'PartialSaveSuccess', 'ARCStepFailed', 'CloneFailed'
    };

    /**
     * Seed treatment (created by seed_large_deal_billing_treatment) sent inside a
     * large-deal order's reprice for its lines (see repriceRecords). The lines kept it
     * through preprocessing, so preprocessing set no other treatment on them; that it
     * resolves a treatment only for lines that have none, and so skips the legal-entity
     * lookup reported as unreliable at high line counts, is [inferred from the measured
     * result in repriceRecords] [Open: the lookup itself not measured]. ExcludeFromBilling=Yes,
     * Default-selection policy, no LegalEntity.
     */
    @TestVisible
    private static final String LARGE_DEAL_EXCLUDE_TREATMENT = 'RLM Large Deal - Exclude from Billing';
    // The seed's policy, keyed as the seed keys it: this name and Default selection.
    @TestVisible
    private static final String LARGE_DEAL_POLICY = 'RLM Large Deal Policy';
    private static Id largeDealExcludeTreatmentId;
    private static Boolean excludeTreatmentResolved = false;
    // Set when the user can read more than one Active, exclude-billing treatment under the seed's
    // policy: no line is then sent one.
    private static Boolean excludeTreatmentAmbiguous = false;
    @TestVisible
    private static final String AMBIGUOUS_TREATMENT_NOTICE =
        'No order product was given the "' + LARGE_DEAL_EXCLUDE_TREATMENT + '" billing treatment: more'
        + ' than one active treatment of that name is under the active, Default-selection "'
        + LARGE_DEAL_POLICY + '" billing policies (one or more of that name). Ask an administrator'
        + ' to keep only one.';


    /** Lightweight order context for the action UI (gating + current state). */
    @AuraEnabled(cacheable=false)
    public static String getOrderInfo(String orderId) {
        if (String.isBlank(orderId)) {
            return errorJson('No order id provided.');
        }
        try {
            Id oid = Id.valueOf(orderId);
            List<Order> orders = [
                SELECT Id, OrderNumber, Status, IsLargeDeal, PreprocessingStatus
                FROM Order
                WHERE Id = :oid
                WITH USER_MODE
                LIMIT 1
            ];
            if (orders.isEmpty()) {
                return errorJson('Order not found or not accessible.');
            }
            Order o = orders[0];
            return JSON.serialize(new Map<String, Object>{
                'success' => true,
                'orderNumber' => o.OrderNumber,
                'status' => o.Status,
                'isLargeDeal' => o.IsLargeDeal == true,
                'preprocessingStatus' => o.PreprocessingStatus,
                'validationComplete' => isValidationComplete(o.PreprocessingStatus),
                'activated' => ACTIVATED_STATUS.equalsIgnoreCase(o.Status)
            });
        } catch (Exception e) {
            return errorJson(e.getMessage());
        }
    }

    /**
     * Phase 1 of Prepare-for-Activation. For a large deal, kick the async reprice
     * (an order created via createOrdersFromQuote can carry ValidationResult=
     * TransactionIncomplete, which the preprocess job rejects as "the prices aren't
     * updated"; two large orders from a quote read right after creation had it null
     * [Measured: 2027-01-01, 264, scratch, 10 lines], so the reprice runs either way);
     * the reprice request also carries the exclude-billing treatment for
     * the lines that need it, for the reprice's save to write. Does NOT enqueue the
     * preprocess job — that is enqueuePreprocess(), called by the LWC only after it
     * polls getPricingStatus() and confirms pricing committed. This split removes
     * the race where preprocess validated against still-async pricing and failed on
     * the first click. Standard orders return phase='ready_to_enqueue' (no reprice,
     * no treatment written) so the LWC enqueues immediately. An access refusal
     * (no read on billing treatments or the line treatment field, or no edit on the
     * order or the line treatment)
     * returns success=false with phase='access_refused', so the LWC stops without
     * retrying; any other failure carries no phase. When more than one treatment
     * matches the seed's keys, the reprice sends the header only and the result carries
     * a 'notice' saying so; the LWC shows it and carries on.
     */
    @AuraEnabled(cacheable=false)
    public static String startPreprocess(String orderId) {
        if (String.isBlank(orderId)) {
            return errorJson('No order id provided.');
        }
        try {
            Id oid = Id.valueOf(orderId);
            // Verify the order exists / is accessible first (consistent with getOrderInfo,
            // getPricingStatus, enqueuePreprocess) so we never return a misleading
            // "ready_to_enqueue" success for a missing or inaccessible order.
            List<Order> orders = [SELECT Id, IsLargeDeal FROM Order WHERE Id = :oid WITH USER_MODE LIMIT 1];
            if (orders.isEmpty()) {
                return errorJson('Order not found or not accessible.');
            }
            Boolean isLarge = orders[0].IsLargeDeal == true;
            // Large-deal reprice prices ASYNCHRONOUSLY (dispatch keyed on IsLargeDeal)
            // and its graph sends the exclude-billing treatment for its save to write;
            // throws on an access refusal or a synchronous accept failure. No-op for
            // standard/unknown.
            repriceLargeDealOrderIfNeeded(oid);
            Map<String, Object> result = new Map<String, Object>{
                'success' => true,
                'isLargeDeal' => isLarge,
                'phase' => isLarge ? 'repricing' : 'ready_to_enqueue'
            };
            if (isLarge && excludeTreatmentAmbiguous) {
                result.put('notice', AMBIGUOUS_TREATMENT_NOTICE);
            }
            return JSON.serialize(result);
        } catch (RLM_AccessRefusedException e) {
            return errorJson('Preprocess error: ' + e.getMessage(), ACCESS_REFUSED_PHASE);
        } catch (Exception e) {
            return errorJson('Preprocess error: ' + e.getMessage());
        }
    }

    /**
     * Phase 2. Classify the large-deal reprice's pricing state so the LWC poll can
     * wait, retry the reprice, or enqueue preprocess. Committed gate =
     * Order.ValidationResult == null (the field the platform preprocess validation
     * checks) AND a terminal-success CalculationStatus AND no pending async PST work.
     */
    @AuraEnabled(cacheable=false)
    public static String getPricingStatus(String orderId) {
        if (String.isBlank(orderId)) {
            return errorJson('No order id provided.');
        }
        try {
            Id oid = Id.valueOf(orderId);
            List<Order> orders = [
                SELECT Id, CalculationStatus, ValidationResult
                FROM Order WHERE Id = :oid WITH USER_MODE LIMIT 1
            ];
            if (orders.isEmpty()) {
                return errorJson('Order not found or not accessible.');
            }
            Order o = orders[0];
            Integer pendingAsyncCount = countPendingAsync(oid);
            return JSON.serialize(new Map<String, Object>{
                'success' => true,
                'phase' => classifyPricingPhase(o.CalculationStatus, o.ValidationResult, pendingAsyncCount),
                'calculationStatus' => o.CalculationStatus,
                'validationResult' => o.ValidationResult,
                'pendingAsyncCount' => pendingAsyncCount
            });
        } catch (Exception e) {
            return errorJson(e.getMessage());
        }
    }

    /**
     * Phase 3. Enqueue the async preprocess job — the ONLY place this happens.
     * Re-verifies committed pricing for large deals (guards a stale/racing client)
     * and runs a server-side idempotency guard (skips if validation already complete
     * or a preprocess job is already in flight) so re-opens / multiple tabs cannot
     * double-enqueue.
     */
    @AuraEnabled(cacheable=false)
    public static String enqueuePreprocess(String orderId) {
        if (String.isBlank(orderId)) {
            return errorJson('No order id provided.');
        }
        try {
            Id oid = Id.valueOf(orderId);
            List<Order> orders = [
                SELECT Id, IsLargeDeal, CalculationStatus, ValidationResult, PreprocessingStatus
                FROM Order WHERE Id = :oid WITH USER_MODE LIMIT 1
            ];
            if (orders.isEmpty()) {
                return errorJson('Order not found or not accessible.');
            }
            Order o = orders[0];
            // Large deals: do not enqueue until pricing has committed.
            if (o.IsLargeDeal == true) {
                Integer pendingAsyncCount = countPendingAsync(oid);
                if (classifyPricingPhase(o.CalculationStatus, o.ValidationResult, pendingAsyncCount) != 'pricing_committed') {
                    return JSON.serialize(new Map<String, Object>{
                        'success' => false,
                        'phase' => 'pricing_not_committed',
                        'errorMessage' => 'Pricing has not committed yet.'
                    });
                }
            }
            // Idempotency: validation already complete, or a preprocess job in flight.
            if (isValidationComplete(o.PreprocessingStatus)) {
                return JSON.serialize(new Map<String, Object>{
                    'success' => true, 'alreadyEnqueued' => true, 'requestId' => null
                });
            }
            List<AsyncOperationTracker> inflight = [
                SELECT Id, Status FROM AsyncOperationTracker
                WHERE ReferenceEntityId = :oid AND JobType = 'PreprocessOrder'
                  AND Status NOT IN :TRACKER_TERMINAL_STATUSES
                WITH USER_MODE
                ORDER BY CreatedDate DESC LIMIT 1
            ];
            if (!inflight.isEmpty()) {
                return JSON.serialize(new Map<String, Object>{
                    'success' => true, 'alreadyEnqueued' => true, 'requestId' => inflight[0].Id
                });
            }
            Invocable.Action action = Invocable.Action.createStandardAction('preProcessSalesTransaction');
            action.setInvocationParameter('salesTransactionId', String.valueOf(oid));
            action.setInvocationParameter('shouldValidateDataShape', true);
            // Self-gated on invoicing being enabled; harmless (no-op) when invoicing is off.
            action.setInvocationParameter('shouldResolveBillingTreatments', true);
            action.setInvocationParameter('shouldResolveTaxTreatments', true);
            action.setInvocationParameter('shouldResolveUsageRates', true);
            List<Invocable.Action.Result> results = action.invoke();
            if (results == null || results.isEmpty()) {
                return errorJson('Preprocess action returned no result.');
            }
            Invocable.Action.Result r = results[0];
            if (!r.isSuccess()) {
                return errorJson('Preprocess failed: ' + String.valueOf(r.getErrors()));
            }
            Map<String, Object> outParams = r.getOutputParameters();
            String requestId = outParams != null ? String.valueOf(outParams.get('requestId')) : null;
            return JSON.serialize(new Map<String, Object>{
                'success' => true, 'requestId' => requestId
            });
        } catch (Exception e) {
            return errorJson('Preprocess error: ' + e.getMessage());
        }
    }

    /** True when the order exists and is a large deal. */
    @TestVisible
    private static Boolean isLargeDealOrder(Id orderId) {
        List<Order> orders = [SELECT Id, IsLargeDeal FROM Order WHERE Id = :orderId WITH USER_MODE LIMIT 1];
        return !orders.isEmpty() && orders[0].IsLargeDeal == true;
    }

    /** Count of non-terminal AsyncOperationTracker rows for the order (pending PST/async work). */
    private static Integer countPendingAsync(Id orderId) {
        return [
            SELECT COUNT() FROM AsyncOperationTracker
            WHERE ReferenceEntityId = :orderId AND Status NOT IN :TRACKER_TERMINAL_STATUSES
            WITH USER_MODE
        ];
    }

    /**
     * Pure classification of a large-deal reprice's pricing state. Param-based (no
     * SOQL/DML) so it is unit-testable — CalculationStatus and ValidationResult are
     * read-only platform fields that cannot be set via DML. Committed = pricing's
     * dirty flag cleared (ValidationResult null) AND a terminal-success
     * CalculationStatus (not in the in-progress / failed / investigate sets) AND no
     * pending async work. Failed/investigate are keyed on CalculationStatus (current
     * order state, authoritative); everything else is still in progress.
     */
    @TestVisible
    private static String classifyPricingPhase(String calcStatus, String validationResult, Integer pendingAsyncCount) {
        if (calcStatus != null && PRICING_FAILED_STATUSES.contains(calcStatus)) {
            return 'pricing_failed';
        }
        if (calcStatus != null && PRICING_INVESTIGATE_STATUSES.contains(calcStatus)) {
            return 'pricing_investigate';
        }
        Boolean pricingFinished = String.isNotBlank(calcStatus)
            && !PRICING_IN_PROGRESS_STATUSES.contains(calcStatus);
        Boolean noPending = (pendingAsyncCount == null || pendingAsyncCount <= 0);
        if (String.isBlank(validationResult) && pricingFinished && noPending) {
            return 'pricing_committed';
        }
        return 'pricing_in_progress';
    }

    /** Polls the async job + current order state. LWC calls this on an interval. */
    @AuraEnabled(cacheable=false)
    public static String getStatus(String orderId, String requestId) {
        if (String.isBlank(orderId)) {
            return errorJson('No order id provided.');
        }
        try {
            Id oid = Id.valueOf(orderId);
            String trackerStatus = null;
            if (String.isNotBlank(requestId)) {
                Id reqId = Id.valueOf(requestId);
                // Scope the requestId to THIS order's preprocess job so a stale/foreign
                // tracker Id from the client can't report an unrelated job's status. A
                // non-match yields no rows and falls through to the per-order fallback below.
                List<AsyncOperationTracker> trackers = [
                    SELECT Id, Status FROM AsyncOperationTracker
                    WHERE Id = :reqId AND ReferenceEntityId = :oid AND JobType = 'PreprocessOrder'
                    WITH USER_MODE
                    LIMIT 1
                ];
                if (!trackers.isEmpty()) {
                    trackerStatus = trackers[0].Status;
                }
            }
            // Fallback: most recent PreprocessOrder tracker for this order.
            if (trackerStatus == null) {
                List<AsyncOperationTracker> trackers = [
                    SELECT Id, Status FROM AsyncOperationTracker
                    WHERE ReferenceEntityId = :oid AND JobType = 'PreprocessOrder'
                    WITH USER_MODE
                    ORDER BY CreatedDate DESC LIMIT 1
                ];
                if (!trackers.isEmpty()) {
                    trackerStatus = trackers[0].Status;
                }
            }
            List<Order> orders = [
                SELECT Id, Status, PreprocessingStatus FROM Order WHERE Id = :oid WITH USER_MODE LIMIT 1
            ];
            if (orders.isEmpty()) {
                return errorJson('Order not found or not accessible.');
            }
            Order o = orders[0];
            Boolean validationComplete = isValidationComplete(o.PreprocessingStatus);
            Boolean failed = isPreprocessFailed(trackerStatus, validationComplete);
            Boolean trackerDone = trackerStatus != null && DONE_STATUSES.contains(trackerStatus);
            return JSON.serialize(new Map<String, Object>{
                'success' => true,
                'trackerStatus' => trackerStatus,
                'preprocessingStatus' => o.PreprocessingStatus,
                'orderStatus' => o.Status,
                'done' => trackerDone || validationComplete,
                'failed' => failed,
                'ready' => validationComplete,
                // Validated, but a later step (billing, tax or usage-rate treatment) failed.
                'laterStepFailed' => validationComplete && trackerStatus != null
                    && FAILED_STATUSES.contains(trackerStatus),
                'activated' => ACTIVATED_STATUS.equalsIgnoreCase(o.Status)
            });
        } catch (Exception e) {
            return errorJson(e.getMessage());
        }
    }

    /** Sets the order to Activated. Surfaces the platform validation error if it still blocks. */
    @AuraEnabled(cacheable=false)
    public static String activateOrder(String orderId) {
        if (String.isBlank(orderId)) {
            return errorJson('No order id provided.');
        }
        try {
            Id oid = Id.valueOf(orderId);
            // User-mode DML: the activating user must have edit on Order.Status.
            update as user new Order(Id = oid, Status = ACTIVATED_STATUS);
            return JSON.serialize(new Map<String, Object>{ 'success' => true });
        } catch (Exception e) {
            return errorJson(e.getMessage());
        }
    }

    /**
     * A failed tracker blocks activation only when Validation (bit 0) did not complete:
     * a job that ends CompletedWithFailures after validating (a later step such as
     * billing treatment failed) still leaves the order ready to activate.
     */
    @TestVisible
    private static Boolean isPreprocessFailed(String trackerStatus, Boolean validationComplete) {
        return !validationComplete && trackerStatus != null && FAILED_STATUSES.contains(trackerStatus);
    }

    /** Bit 0 (Validation) is the only bit activation unconditionally requires. */
    @TestVisible
    private static Boolean isValidationComplete(String preprocessingStatus) {
        return String.isNotBlank(preprocessingStatus)
            && preprocessingStatus.length() >= 1
            && preprocessingStatus.substring(0, 1).equalsIgnoreCase('C');
    }

    /**
     * Reprice a large-deal order via a Place Sales Transaction (PATCH header, Force
     * pricing, Skip configuration). The reprice runs for every large-deal order, not
     * gated on CalculationStatus or ValidationResult (see startPreprocess). For a large
     * deal the executor returns on ACCEPT — pricing runs ASYNCHRONOUSLY (dispatch keyed
     * on IsLargeDeal), so a true `isSuccess` here does NOT mean pricing has committed.
     * The caller must not enqueue preprocess off this return: the LWC polls
     * getPricingStatus() until `ValidationResult == null` (pricing committed) first.
     * Throws RLM_AccessRefusedException before anything is sent when an access check
     * fails, and RLM_PreProcessException when the executor does not accept the graph.
     * No-op for standard orders and unknown ids. The graph (repriceRecords) also
     * carries the exclude-billing treatment for the reprice's save to write; this
     * method does no DML of its own.
     */
    @TestVisible
    private static void repriceLargeDealOrderIfNeeded(Id orderId) {
        List<RevSalesTrxn.RecordWithReferenceRequest> records = repriceRecords(orderId);
        if (records.isEmpty()) {
            return;
        }
        // The reprice save runs with full access, so check here what `update as user`
        // used to enforce; nothing is sent when the check fails. Index 0 is the header;
        // every later record is a line PATCH.
        assertCanEditOrder(orderId, records.size() > 1);
        String error = placer.place('PrepareForActivationReprice', records);
        if (error != null) {
            throw new RLM_PreProcessException('Reprice failed: ' + error);
        }
    }

    @TestVisible
    private static final String NO_ORDER_EDIT_MESSAGE =
        'You need edit access to this order to prepare it for activation.';
    @TestVisible
    private static final String NO_TREATMENT_READ_MESSAGE =
        'You need read access to Billing Treatments and to the Billing Treatment field of order'
        + ' products to prepare this order for activation.';
    @TestVisible
    private static final String NO_TREATMENT_EDIT_MESSAGE =
        'You need edit access to the Billing Treatment of order products to prepare this order for activation.';
    // The phase startPreprocess returns with an access refusal; the LWC matches it.
    @TestVisible
    private static final String ACCESS_REFUSED_PHASE = 'access_refused';

    /**
     * The Place Sales Transaction save runs with full access rights, so confirm the
     * running user may edit this order and, when the graph carries line PATCHes, edit
     * OrderItem.BillingTreatmentId. UserRecordAccess answers for the running user and
     * takes no USER_MODE clause.
     */
    private static void assertCanEditOrder(Id orderId, Boolean sendsLines) {
        List<UserRecordAccess> access = [
            SELECT RecordId, HasEditAccess
            FROM UserRecordAccess
            WHERE UserId = :UserInfo.getUserId() AND RecordId = :orderId
            LIMIT 1
        ];
        if (access.isEmpty() || access[0].HasEditAccess != true) {
            throw new RLM_AccessRefusedException(NO_ORDER_EDIT_MESSAGE);
        }
        // A header-only reprice (no seed treatment, or no line to send) needs only order
        // edit: the line pricing it writes is covered by that, since OrderItem sharing
        // follows the order. The field checks guard only the treatment PATCHes.
        if (sendsLines && (!Schema.SObjectType.OrderItem.isUpdateable()
                || !Schema.SObjectType.OrderItem.fields.BillingTreatmentId.isUpdateable())) {
            throw new RLM_AccessRefusedException(NO_TREATMENT_EDIT_MESSAGE);
        }
    }

    // Sends the reprice graph. A test replaces it, since the managed executor cannot run
    // in a test; the live check covers the real call.
    @TestVisible
    private static RepricePlacer placer = new RepricePlacer();

    // Call only after assertCanEditOrder: the save it starts runs with full access. It is
    // public so the test can replace it; org Apex could call the executor directly anyway.
    public virtual inherited sharing class RepricePlacer {
        // Returns null on success, otherwise the error text.
        public virtual String place(String graphId, List<RevSalesTrxn.RecordWithReferenceRequest> records) {
            // Typed nulls so the overloaded execute() signature resolves unambiguously.
            RevSalesTrxn.CatalogRatesPreferenceEnum ratesPref = null;
            RevSalesTrxn.TaxPreferenceEnum taxPref = null;
            RevSalesTrxn.PlaceSalesTransactionResponse resp =
                RevSalesTrxn.PlaceSalesTransactionExecutor.execute(
                    new RevSalesTrxn.GraphRequest(graphId, records),
                    RevSalesTrxn.PricingPreferenceEnum.FORCE,
                    RevSalesTrxn.ConfigurationExecutionEnum.SKIP,
                    new RevSalesTrxn.ConfigurationOptionsInput(),
                    null,
                    ratesPref,
                    taxPref,
                    null
                );
            if (resp == null) {
                return 'null response';
            }
            return resp.isSuccess ? null : String.valueOf(resp.errorResponse);
        }
    }

    /**
     * The reprice graph for a large-deal order: a PATCH of the order header, then one
     * OrderItem PATCH per line that needs the exclude-billing treatment, carrying only
     * BillingTreatmentId = that treatment. Empty for a standard order or an unknown id
     * (no reprice). The header alone when no line needs it, when no treatment is found
     * under an active, Default-selection RLM Large Deal Policy (the seed's policy
     * renamed, deactivated or its selection changed), or when more than one is found:
     * the graph then sets no line's treatment. A user without read on billing
     * treatments is refused before the lookup, even when none exists.
     *
     * Why inside the reprice: the reprice's save cleared a treatment written by
     * separate DML before it, and a line write after pricing committed marked the
     * order unpriced (ValidationResult), which preprocessing and activation then
     * refused [Measured: 2026-12-24, 264, scratch, one build without the
     * LargeTransactionPilot feature, 10 lines]. This graph sends the
     * treatment in the request for the save to write; every line still carried it
     * after preprocessing and after activation
     * [Measured: 2027-01-01, 264, scratch, harness build without the LargeTransactionPilot feature, 10 and 1,001 lines].
     *
     * Which lines: those with no treatment, and those that already carry the exclude
     * treatment, so a retried reprice sends it again (a reprice cleared a treatment
     * written by DML before it; that it clears one an earlier reprice wrote is
     * [inferred]). A line with any other treatment is not sent, and it kept that
     * treatment after the reprice, preprocessing and activation: on a large order of 10 lines,
     * 5 on a billable treatment kept it and the other 5 got the exclude treatment
     * [Measured: 2027-01-01, 264, scratch, 10 lines at quantity 1, a custom list-price
     * pricing procedure]. That billable treatment was also the products' billing-policy
     * default, so the run does not show whether the save kept it or resolved it again
     * [Open: a billable treatment outside the products' billing policy]; see the large-deal
     * section of datasets/sfdmu/qb/en-US/qb-billing/README.md.
     *
     * Size: four queries (the order, the treatments the user can read, those under the seed
     * policy, the order's lines; two or three when no single treatment is found) and one
     * graph record per line sent, so the request grows linearly with the line count:
     * 1 + N records. The REST form of this request held 1,002 records (1,001 lines) in about
     * 171 KB [Measured: 2026-12-24, 264, scratch, REST, with the LargeTransactionPilot feature].
     * No DML, so the DML-row limit does not apply; 1,001 lines is the largest order measured, and whether the reprice caps a larger graph is not known
     * [Open: an order of several thousand lines]. At 1,001 lines the Apex graph took about 112 KB of
     * heap and under 40 ms of CPU to build; startPreprocess used about 260 ms of CPU,
     * 4 queries and no DML, and sent one reprice [Measured: 2027-01-01, 264, scratch,
     * harness build without the LargeTransactionPilot feature]. The edit-access check adds one
     * query [Repo: unpackaged/post_large_stx/classes/RLM_PreProcessOrderController.cls], and a
     * 10-line order used 5 [Measured: 2027-01-01, 264, scratch, harness build without the
     * LargeTransactionPilot feature]; both counts predate the seed-policy scoping, which adds one
     * query [Repo: unpackaged/post_large_stx/classes/RLM_PreProcessOrderController.cls].
     */
    @TestVisible
    private static List<RevSalesTrxn.RecordWithReferenceRequest> repriceRecords(Id orderId) {
        List<RevSalesTrxn.RecordWithReferenceRequest> records =
            new List<RevSalesTrxn.RecordWithReferenceRequest>();
        List<Order> orders = [
            SELECT Id, IsLargeDeal FROM Order WHERE Id = :orderId WITH USER_MODE LIMIT 1
        ];
        if (orders.isEmpty() || orders[0].IsLargeDeal != true) {
            return records;
        }
        RevSalesTrxn.RecordResource header =
            new RevSalesTrxn.RecordResource(Order.getSObjectType(), 'PATCH', orderId);
        header.fieldValues = new Map<String, Object>();
        records.add(new RevSalesTrxn.RecordWithReferenceRequest('refHeader', header));

        Id treatmentId = resolveLargeDealExcludeTreatmentId();
        if (treatmentId == null) {
            return records;
        }
        Integer n = 0;
        for (OrderItem oi : [
            SELECT Id FROM OrderItem
            WHERE OrderId = :orderId
              AND (BillingTreatmentId = null OR BillingTreatmentId = :treatmentId)
            WITH USER_MODE
        ]) {
            RevSalesTrxn.RecordResource line =
                new RevSalesTrxn.RecordResource(OrderItem.getSObjectType(), 'PATCH', oi.Id);
            line.fieldValues = new Map<String, Object>{ 'BillingTreatmentId' => treatmentId };
            records.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + n++, line));
        }
        return records;
    }

    /**
     * Cached lookup of the seed Exclude-from-Billing treatment. Name isn't a unique
     * key, so also require ExcludeFromBilling = 'Yes': a billable same-named treatment
     * is never sent. And require the treatment to be Active under a policy keyed as
     * seedLargeDealBillingTreatment.apex keys it (named RLM Large Deal Policy, Default
     * selection) and Active, as the seed leaves it. Only treatments the user can read
     * count, and the match is by these keys, not by the seed's record: when the seed's
     * treatment is hidden or inactive, another visible one with the same keys, under any
     * policy so keyed, is used. The treatment
     * is sent for the lines repriceRecords selects, whatever their product's billing
     * policy. When more than one treatment passes these filters (say, two active policies
     * of that name), none is used and excludeTreatmentAmbiguous is set, so no line is
     * sent one that may not be the seed's. Returns null then, and when none passes.
     * Throws RLM_AccessRefusedException when the user cannot read the treatment fields
     * the lookup and the line query filter on.
     */
    @TestVisible
    private static Id resolveLargeDealExcludeTreatmentId() {
        // Checked on every call, not cached: a later caller may be another user.
        assertCanReadTreatments();
        if (!excludeTreatmentResolved) {
            excludeTreatmentResolved = true;
            // The treatments the user can read, in user mode as before.
            Map<Id, BillingTreatment> visible = new Map<Id, BillingTreatment>([
                SELECT Id FROM BillingTreatment
                WHERE Name = :LARGE_DEAL_EXCLUDE_TREATMENT
                  AND Status = 'Active'
                  AND ExcludeFromBilling = 'Yes'
                WITH USER_MODE
            ]);
            // Of those, the one under the seed policy, read in system mode for the policy
            // only. RLM_LargeSalesTransaction grants read on BillingTreatment, not on
            // BillingPolicy, and to a user without BillingPolicy read the user-mode query
            // has no BillingPolicyId field ("No such column") [Measured: 2027-01-01, 264,
            // scratch, Apex test run as a user with the standard billing operations set].
            // LIMIT 2: a second row is enough to know the match is not unique.
            List<BillingTreatment> bts = visible.isEmpty() ? new List<BillingTreatment>() : [
                SELECT Id FROM BillingTreatment
                WHERE Id IN :visible.keySet()
                  AND BillingPolicy.Name = :LARGE_DEAL_POLICY
                  AND BillingPolicy.BillingTreatmentSelection = 'Default'
                  AND BillingPolicy.Status = 'Active'
                WITH SYSTEM_MODE
                LIMIT 2
            ];
            excludeTreatmentAmbiguous = bts.size() > 1;
            largeDealExcludeTreatmentId = bts.size() == 1 ? bts[0].Id : null;
        }
        return largeDealExcludeTreatmentId;
    }

    /**
     * The treatment lookup and the line query read in user mode, so a user without read
     * on these fails there. Refuse that up front as an access refusal, which a retry
     * cannot fix, rather than as a query error.
     */
    private static void assertCanReadTreatments() {
        if (!Schema.SObjectType.BillingTreatment.isAccessible()
                || !Schema.SObjectType.BillingTreatment.fields.Name.isAccessible()
                || !Schema.SObjectType.BillingTreatment.fields.Status.isAccessible()
                || !Schema.SObjectType.BillingTreatment.fields.ExcludeFromBilling.isAccessible()
                || !Schema.SObjectType.OrderItem.fields.BillingTreatmentId.isAccessible()) {
            throw new RLM_AccessRefusedException(NO_TREATMENT_READ_MESSAGE);
        }
    }

    private static String errorJson(String msg) {
        return errorJson(msg, null);
    }

    private static String errorJson(String msg, String phase) {
        Map<String, Object> m = new Map<String, Object>{
            'success' => false,
            'errorMessage' => String.isBlank(msg) ? 'Unknown error' : msg
        };
        if (phase != null) {
            m.put('phase', phase);
        }
        return JSON.serialize(m);
    }

    public virtual class RLM_PreProcessException extends Exception {}
    // The running user lacks the read or edit access the reprice needs; a retry cannot fix it.
    public class RLM_AccessRefusedException extends RLM_PreProcessException {}
}
