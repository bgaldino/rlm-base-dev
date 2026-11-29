/**
 * RLM_AccountUtilities
 *
 * Resets a demo account so it can be sold to again. Deletes the orders, assets,
 * contracts, billing records, collection plans, disputes, quotes and
 * opportunities built on the account, along with the usage and fulfillment
 * records that would otherwise block those deletes. Invoked by the
 * RLM_Account_Utilities screen flow (quick action Account.RLM_Reset_Account),
 * which shows the Result returned here.
 *
 * Two scopes (todo 048). `full`, the default: everything above. `transactional`: the
 * same, but it keeps the account's opportunities and quotes, except quotes built on its
 * assets (renewals and amendments), renewal opportunities, and an opportunity whose quotes
 * are all deleted, so a kept quote can be ordered again without rebuilding the sales
 * cycle. Neither scope keeps an asset, and there is no usage-only or rating-only scope
 * (measured live 264): deleting an asset's entitlement entries leaves its buckets'
 * consumed balance as it was, so clearing usage would not give a kept asset its allowance
 * back, and a rated or liable summary cannot be deleted while its usage summary exists.
 *
 * Admins only (owner decision, todo 397, 2026-11-26: "only let admins do account
 * resets. It's just for demos, POCs and testing"). A user without BOTH Modify All Data
 * and View All Data is refused (ADMIN_ONLY) before anything else is read or changed;
 * nothing about the account is read for them. An admin sees and can delete every
 * record, and the reset converges on an account with heavy usage over several runs.
 *
 * The reset runs in two phases:
 *  1. The usage graph: the account's own binding policies and rate card entries,
 *     usage summaries, entitlements and their buckets, and rated journals. Runs
 *     BEFORE the savepoint, so its progress survives a later failure.
 *  2. Everything else, inside a savepoint: collections, billing, fulfillment,
 *     contracts (with their binding policies, commitment links and rate card entries),
 *     orders, assets (with theirs), quotes and opportunities (in the transactional
 *     scope, only those built on the assets). If any of it fails, all of
 *     it rolls back, so a contract or asset that stays keeps its binding policies,
 *     commitment links and rate card entries, and the Result says why.
 *
 * Neither phase may exceed a governor limit: that throws a LimitException, which
 * cannot be caught and rolls back BOTH phases. So every delete is clamped to the
 * DML budget left (deleteRows), and the usage loop starts a round only while the
 * queries phase 2 needs are still available (QUERY_RESERVE). Running short in
 * phase 1 ends the run with a Result that asks for another run, which continues from
 * there. Running short in phase 2 rolls phase 2 back, so the next run gets further
 * only when phase 1 deleted something; the Result says which (PHASE_TWO_STOPPED_*).
 *
 * ⚠ Sharing: `without sharing`, declared deliberately rather than left implicit.
 * At API 68 `without sharing` alone no longer lets a plain query see records that sharing hides
 * from the running user, so every query in this class names WITH SYSTEM_MODE (static SOQL) or
 * AccessLevel.SYSTEM_MODE (Database.query). The two UserPermissionAccess reads stay as they
 * are: they describe the running user on purpose. The explicit mode is behaviour-neutral
 * today, because the ADMIN_ONLY gate (Modify All Data and View All Data) already lets only
 * users who see every record reach these queries. It is stated anyway so the intent
 * survives if that gate is ever widened.
 * The invocable's job is to clear an account's ENTIRE related graph so a demo
 * account can be rebuilt, and that graph routinely contains records owned by
 * other users — the integration user, an admin, another persona. Under
 * `with sharing` a non-admin assignee would delete only the records they can
 * see and silently leave the rest, producing a half-reset account that looks
 * successful: worse than refusing. A non-admin never reaches the deletes: the
 * reset refuses them first. The repo's Apex rules permit `without
 * sharing` for exactly this case provided the reason is documented, which is
 * what this note is. Access is controlled in the class: the reset refuses, before
 * it reads anything, a user without both Modify All Data and View All Data
 * (ADMIN_ONLY), whatever route reached it. Class access comes from the System
 * Administrator profile or RLM_UtilitiesPermset, which the build assigns only to
 * the running admin; neither is the gate.
 *
 * Previously this class declared NO sharing keyword, so it inherited whichever
 * context called it. An omitted keyword is NOT equivalent to `without sharing` in
 * general — from a `with sharing` caller it would have run WITH sharing. It is
 * equivalent for this class's actual callers, which is why pinning it changes
 * nothing today: every production entry is the Flow invocable, and the only Apex
 * callers are RLM_AccountUtilitiesTest and RLM_AccountUtilitiesCommitmentTest, both
 * `without sharing`. Adding a caller
 * that runs with sharing would previously have silently changed the reset's
 * behaviour; now it cannot.
 *
 * @author John Rozsits, Brian Galdino, Anthropic Claude 4 Sonnet
 * @date 2025-06-10
 */
public without sharing class RLM_AccountUtilities {
    // Constants

    // Usage summary teardown. The graph has circular delete constraints
    // (a ratable summary can be held by a usage summary and vice versa), so the
    // teardown alternates objects and converges. Six rounds has been ample on an
    // org with 831 summaries; the cap only exists so a pathological graph cannot
    // spin. In practice QUERY_RESERVE ends a run first, after five rounds (before the loop,
    // the admins-only permission check takes 1 of the 100 queries and phase 1's lookups 3,
    // and a round needs 64 left to start), and the next run carries on. The
    // permission check needs that query: no other read tells whether the user has Modify
    // All Data and View All Data (measured live 264: FeatureManagement.checkPermission
    // reads only custom permissions).
    //
    // TEARDOWN_BATCH is a per-QUERY ceiling only -- it does NOT bound the
    // transaction. The 10,000-row DML limit is per transaction and this loop
    // issues eight deletes per round, so the real guard is the remaining-budget
    // clamp inside deleteRows(), which stops the run with a Result instead of
    // a LimitException.
    private static final Integer MAX_TEARDOWN_ROUNDS = 6;
    private static final Integer TEARDOWN_BATCH = 2000;

    // The queries one teardown round issues, and what is kept back for phase 2. Counted from
    // the code with every option on and data in every branch, phase 2's fixed queries
    // total 46 on the drained path: 30 before the asset step (order data 10,
    // collections 5, schedule groups 1, billing 8, fulfillment 2, contracts 4), the asset
    // step 11 (entitlements bound to the assets 1, other asset references 2, resource
    // policies 2, rate card entries 3, commitment links 1, assets 2), quotes and
    // opportunities 5; in the transactional scope 6 instead, so 47 in all: what was built on
    // the assets 2 (renewal opportunities, quotes acting on an asset), read before the usage
    // retries, and at the end those opportunities with their quotes 1 and the quotes'
    // documents 3. Not counted: the bucket walks and the entitlement deletes after them,
    // which grow with the tree and are each guarded (below). PHASE_TWO_FIXED_MAX adds the
    // journal and its record alerts, the last of the usage retries, for 49; QUERY_RESERVE
    // keeps seven spare, 56. A teardown round starts only while its 8 and the 56 are left;
    // otherwise a large usage graph would spend phase 2's queries and end in a
    // LimitException. 32 is what an account with one asset and no other such data measures
    // in either scope, and a test holds that exactly and the reserve against the 49.
    //
    // The undrained path runs more, every one behind a guard (requireWalkQueries or
    // requireQueries) that stops the run with QUERY_LIMIT and its advice instead of a
    // LimitException: the usage retries' 9 fixed queries (entitlement, entitlement
    // account and journal lookups and deletes, the record alerts) and the asset step's
    // 5 lookups of what the teardown left, besides the bucket walks, which grow with the
    // tree. That is 60 before any walk (61 in the transactional scope), more than the
    // reserve, so on that path the guards decide: a run on an account with assets that
    // reaches phase 2 after five teardown rounds, the fifth removing nothing (56 queries
    // left), typically stops at the asset step's first guard, and the next run, with less
    // usage left, gets further.
    private static final Integer QUERIES_PER_ROUND = 8;
    @TestVisible
    private static final Integer QUERY_RESERVE = 56;
    @TestVisible
    private static final Integer PHASE_TWO_FIXED_MAX = 49;
    // The bucket walks (usage retries, the asset step's usage block) issue a number of
    // queries that grows with the tree. Each walk query first requires the queries that
    // can follow it before the next guard or the end of phase 2, counted from the code:
    //  - RETRY_TAIL, for the usage retries: at most 29 follow the journal guard (journal 1,
    //    its record alerts 1, collections 5, schedule groups 1, billing 8, fulfillment 2,
    //    contracts 4, the asset step with no assets 2, quotes and opportunities 5). 32 keeps
    //    three spare.
    //  - ASSET_TAIL, for the asset step: at most 15 follow its last guard (other asset
    //    references 2, resource policies 2, rate card entries 3, commitment links 1,
    //    assets 2, quotes and opportunities 5). 18 keeps three spare.
    // No walk can end in a LimitException. Sizing the guards by position stops a run with a
    // "run again" reason a little less often than one flat figure would; either way a stopped
    // run converges, because phase 1's progress persists. These figures must grow with any
    // query added after a guard; the tests cannot catch growth in the data-dependent branches.
    @TestVisible
    private static final Integer RETRY_TAIL = 32;
    @TestVisible
    private static final Integer ASSET_TAIL = 18;
    private static final Integer UNSEEN_QUERIES = 4;

    private static final String RUN_AGAIN = 'Run the reset again; it continues from where this run stopped.';
    @TestVisible
    private static final String ADMIN_ONLY = 'Account reset is for administrators: it needs the Modify All Data and '
        + 'View All Data permissions. Nothing was changed.';
    // Phase 2 keeps nothing when it stops. Phase 1 deleted something this run, so a rerun
    // may get further, but not always: phase 2's own work can need more than one run has.
    @TestVisible
    private static final String PHASE_TWO_STOPPED_AFTER_USAGE = 'Run the reset again: the usage records this run '
        + 'deleted stay deleted, so the next run may get further. If it stops at the same point, the account has '
        + 'more records than one run can clear; delete some of its usage records first.';
    @TestVisible
    private static final String PHASE_TWO_STOPPED_NO_PROGRESS = 'Running the reset again stops at the same point, '
        + 'because nothing this run deleted was kept. Delete some of the records in the largest groups first, then '
        + 'run it again.';
    // For a stop on queries: phase 2's fixed queries are kept back, so what runs out is the
    // walk of the usage bucket tree, a query a level and a retry.
    @TestVisible
    private static final String PHASE_TWO_QUERIES_NO_PROGRESS = 'Running the reset again stops at the same point, '
        + 'because nothing this run deleted was kept. The queries ran out walking the account\'s usage bucket '
        + 'tree, which takes one a level; delete some of its usage buckets or entitlements first, then run it again.';
    // For a stop on statements: every delete or update is one, and the bucket walks take one
    // a level of the tree.
    @TestVisible
    private static final String PHASE_TWO_STATEMENTS_NO_PROGRESS = 'Running the reset again stops at the same point, '
        + 'because nothing this run deleted was kept. Every delete or update is one of the statements a run may '
        + 'use, and the walk of the account\'s usage bucket tree takes one a level; delete some of its usage buckets '
        + 'or entitlements first, then run it again.';
    // How many of the largest groups a phase 2 stop names.
    private static final Integer GROUPS_NAMED = 3;
    // Reached only when the round cap binds before the query budget does: a caller with
    // more than the synchronous 100 queries (asynchronous gets 200). Tests lower the cap
    // through maxTeardownRoundsForTest.
    private static final String USAGE_TOO_LARGE = 'The account has more usage records than one run can remove.';
    private static final String ROLLED_BACK_FOREIGN_BUCKET =
        'not deleted: the run was rolled back; the bucket holds, or is above, another account\'s entitlement';
    private static final String FOREIGN_BUCKET = 'kept: holds, or is above, another account\'s entitlement';
    private static final String INCOMPLETE_BUCKETS = 'Usage Entitlement Buckets: the list of buckets the rollback restored may be '
        + 'incomplete, because the query limit was reached while listing them';
    @TestVisible
    private static final String DML_LIMIT = 'The reset reached the Salesforce limit on record changes in one run.';
    @TestVisible
    private static final String QUERY_LIMIT = 'The reset reached the Salesforce limit on queries in one run.';
    @TestVisible
    private static final String STATEMENT_LIMIT = 'The reset reached the Salesforce limit on delete and update '
        + 'statements in one run.';
    private static final String INVOICE_NEEDS_PERMISSION = 'not Draft or Canceled, and deleting them needs the '
        + 'Delete Invoice and Invoice Lines permission (permission set RLM_DeleteInvoices)';
    private static final String INVOICE_IN_PROGRESS = 'still processing; run the reset again once they finish';
    private static final String PAYMENTS_KEPT = 'payments are not deleted: Salesforce does not allow deleting processed payments';
    private static final String MEMO_ON_KEPT_INVOICE = 'applied to an invoice that was kept';
    @TestVisible
    private static final String LEFT_IN_DRAFT = 'left in Draft: set back to Draft to be deleted, then the delete was '
        + 'refused: ';
    private static final String DEBIT_MEMOS_KEPT = 'posted or void; Salesforce does not allow deleting them, or canceling a posted one';

    // The scopes (InputVariables.Scope). A blank scope is SCOPE_FULL.
    @TestVisible
    private static final String SCOPE_FULL = 'full';
    @TestVisible
    private static final String SCOPE_TRANSACTIONAL = 'transactional';

    /**
     * Input variables for the account cleanup process.
     * These variables control which types of objects should be deleted.
     */
    public class InputVariables {
        @InvocableVariable(required=true)
        public String accountId;

        // Optional: blank means full, so callers that don't pass it keep today's reset.
        @InvocableVariable(required=false label='Scope' description='full (the default) deletes everything the options cover, opportunities and quotes included. transactional deletes the same but keeps the account\'s opportunities and quotes, except quotes built on its assets (renewals and amendments), renewal opportunities, and an opportunity whose quotes are all deleted, so a kept quote can be ordered again.')
        public String Scope;

        @InvocableVariable(required=true)
        public Boolean DeleteFulfillment;

        @InvocableVariable(required=true)
        public Boolean DeleteBilling;

        // Optional (required=false) so callers that don't pass it keep working;
        // a null value is treated as false.
        @InvocableVariable(required=false)
        public Boolean DeleteCollectionPlans;

        // Optional (required=false) so callers that don't pass it keep working;
        // a null value is treated as false.
        @InvocableVariable(required=false)
        public Boolean PreserveContractsWithContractedPrices;
    }

    /**
     * What the reset did. When `completed` is false the run stopped early or
     * failed, everything phase 2 deleted was rolled back, and `reason` says why.
     * `cleared` is true only when the run completed and kept nothing its scope covers.
     */
    public class Result {
        @InvocableVariable(label='Completed' description='True when every reset step ran.')
        public Boolean completed;

        @InvocableVariable(label='Cleared' description='True when the reset completed and kept nothing its scope covers.')
        public Boolean cleared;

        @InvocableVariable(label='Reason' description='Why the reset stopped, when it did not complete.')
        public String reason;

        @InvocableVariable(label='Removed' description='Records the reset deleted, by object.')
        public String removedSummary;

        @InvocableVariable(label='Retained' description='Records the reset kept, by object, with the reason.')
        public String retainedSummary;
    }

    /** Ends a run early when a limit is close, before the platform throws a LimitException. */
    private class ResetStoppedException extends Exception {}

    /**
     * What the current run removed and kept. Copied before phase 2, so that a
     * rollback can restore what phase 1 actually did.
     */
    private class ResetReport {
        public List<String> removedLabels = new List<String>();
        public Map<String, Integer> removed = new Map<String, Integer>();
        public List<Kept> kept = new List<Kept>();
        // Rows a delete refused, with the error. A later attempt that removes the
        // row (the usage loop retries every round) takes it back out.
        public Map<Id, String> refused = new Map<Id, String>();
        // Buckets the usage retries left alone because they hold another account's
        // entitlement, or sit above one that does. A Set, so a bucket the retries meet
        // again is counted once.
        public Set<Id> foreignBuckets = new Set<Id>();
        // True when the bucket list after a rollback ran out of queries part way.
        public Boolean incompleteBuckets = false;

        public ResetReport copy() {
            ResetReport c = new ResetReport();
            c.removedLabels = removedLabels.clone();
            c.removed = removed.clone();
            c.kept = kept.clone();
            c.refused = refused.clone();
            c.foreignBuckets = foreignBuckets.clone();
            c.incompleteBuckets = incompleteBuckets;
            return c;
        }
    }

    /** Rows of one object kept for one reason. Replaced, never changed, so a shallow copy of the list is safe. */
    private class Kept {
        public String label;
        public String why;
        public Integer count;

        public Kept(String label, String why, Integer count) {
            this.label = label;
            this.why = why;
            this.count = count;
        }
    }

    private static ResetReport report = new ResetReport();

    // The account's assets, read at the start of the run by several steps in both phases.
    // The reset never creates one.
    private static Set<Id> accountAssetIds = new Set<Id>();

    // True when the last teardown round found no usage rows at all. Phase 2 then
    // skips the passes that only retry rows the teardown could not delete.
    private static Boolean usageDrained = false;

    // Rows the current teardown round found, deleted or not.
    private static Integer roundFound = 0;

    // Lets a test fail phase 2 after it has deleted something, to prove the rollback.
    @TestVisible
    private static Exception phaseTwoFailureForTest;

    // Lets a test shrink the teardown round cap. In a synchronous run the query budget
    // always ends the loop first (a round needs 64 queries left, and 100 allow five, after the
    // 4 queries spent before the loop: the admins-only check's 1, and phase 1's 3), so
    // USAGE_TOO_LARGE is the cap for callers with more queries (asynchronous, 200); a
    // test reaches it by lowering the cap.
    @TestVisible
    private static Integer maxTeardownRoundsForTest;

    // Lets a test cap the queries the rollback's bucket listing may spend (the two
    // lookups included), which a real run reaches only after phase 2 has spent nearly
    // all of them: under 4 stops it before any lookup; 4 lets the two lookups and two
    // levels of a deep tree through and stops the walk part way.
    @TestVisible
    private static Integer unseenQueriesForTest;
    // Queries the last rollback listing spent, so a test can tell which way it stopped.
    @TestVisible
    private static Integer unseenListQueriesSpentForTest;

    // Queries phase 2 spent in the last run, for a test to hold against PHASE_TWO_FIXED_MAX.
    @TestVisible
    private static Integer phaseTwoQueriesForTest;
    private static Integer phaseTwoQueriesAtStart;

    // Lets a test shrink the DML row budget, to prove a run that runs out stops cleanly.
    @TestVisible
    private static Integer dmlRowLimitForTest;

    // Rows phase 2 tried to delete, by object, each once, so a stop can name the largest
    // groups; null outside phase 2.
    @TestVisible
    private static Map<String, Set<Id>> phaseTwoRows;

    // Orders the last run set back to Draft.
    @TestVisible
    private static Integer ordersSetToDraftForTest;

    /**
     * The account's orders, invoices and fulfillment records, queried once at the
     * start of phase 2 and shared by the steps that delete them. The fulfillment
     * graph is queried only when it is going to be deleted.
     */
    private class OrderData {
        public List<Order> orders;
        public Set<Id> orderIds;
        public Set<Id> orderItemIds;
        // Status and PaymentScheduleId are for Delete Billing; the Ids also find the
        // fulfillment orders raised against an invoice.
        public List<Invoice> invoices;

        public List<FulfillmentOrder> fulfillmentOrders = new List<FulfillmentOrder>();
        public List<FulfillmentPlan> fulfillmentPlans = new List<FulfillmentPlan>();
        public Set<Id> fulfillmentStepIds = new Set<Id>();
        public List<FulfillmentAsset> fulfillmentAssets = new List<FulfillmentAsset>();
        public Set<Id> fulfillmentAssetIds = new Set<Id>();
        public List<FulfillmentOrderLineItem> fulfillmentOrderLineItems = new List<FulfillmentOrderLineItem>();
        public List<FulfillmentLineSourceRel> fulfillmentLineSourceRels = new List<FulfillmentLineSourceRel>();

        public OrderData(Id accountId, Boolean withFulfillment) {
            this.orders = [SELECT Id, Status FROM Order WHERE AccountId = :accountId WITH SYSTEM_MODE];
            this.orderIds = new Map<Id, Order>(this.orders).keySet();
            this.orderItemIds = new Map<Id, OrderItem>(
                [SELECT Id FROM OrderItem WHERE Order.AccountId = :accountId WITH SYSTEM_MODE]).keySet();
            this.invoices = [
                SELECT Id, Status, PaymentScheduleId FROM Invoice WHERE BillingAccountId = :accountId
                WITH SYSTEM_MODE
            ];
            if (withFulfillment) {
                loadFulfillment(accountId);
            }
        }

        /**
         * Queried in dependency order: fulfillment orders reference orders,
         * invoices and order summaries; plans reference orders and order items;
         * steps reference plans; line items reference fulfillment orders; source
         * relations reference order items and line items.
         */
        private void loadFulfillment(Id accountId) {
            Set<String> sourceIdentifiers = new Set<String>();
            for (Id orderItemId : this.orderItemIds) {
                sourceIdentifiers.add(orderItemId);
            }
            for (Id orderId : this.orderIds) {
                sourceIdentifiers.add(orderId);
            }
            Set<Id> invoiceIds = new Map<Id, Invoice>(this.invoices).keySet();
            Set<Id> summaryIds = new Map<Id, OrderSummary>(
                [SELECT Id FROM OrderSummary WHERE AccountId = :accountId WITH SYSTEM_MODE]).keySet();

            this.fulfillmentOrders = [
                SELECT Id
                FROM FulfillmentOrder
                WHERE AccountId = :accountId
                OR OrderId IN :this.orderIds
                OR InvoiceId IN :invoiceIds
                OR OrderSummaryId IN :summaryIds
                WITH SYSTEM_MODE
            ];
            this.fulfillmentPlans = [
                SELECT Id
                FROM FulfillmentPlan
                WHERE SourceIdentifier IN :sourceIdentifiers
                AND (SourceType = 'StandardOrder' OR SourceType = 'OrderItem')
                WITH SYSTEM_MODE
            ];
            Set<Id> planIds = new Map<Id, FulfillmentPlan>(this.fulfillmentPlans).keySet();
            this.fulfillmentStepIds = new Map<Id, FulfillmentStep>(
                [SELECT Id FROM FulfillmentStep WHERE FulfillmentPlanId IN :planIds WITH SYSTEM_MODE]).keySet();
            this.fulfillmentAssets = [SELECT Id FROM FulfillmentAsset WHERE AccountId = :accountId WITH SYSTEM_MODE];
            this.fulfillmentAssetIds = new Map<Id, FulfillmentAsset>(this.fulfillmentAssets).keySet();
            Set<Id> fulfillmentOrderIds = new Map<Id, FulfillmentOrder>(this.fulfillmentOrders).keySet();
            this.fulfillmentOrderLineItems = [
                SELECT Id FROM FulfillmentOrderLineItem WHERE FulfillmentOrderId IN :fulfillmentOrderIds
                WITH SYSTEM_MODE
            ];
            Set<Id> lineItemIds = new Map<Id, FulfillmentOrderLineItem>(this.fulfillmentOrderLineItems).keySet();
            this.fulfillmentLineSourceRels = [
                SELECT Id
                FROM FulfillmentLineSourceRel
                WHERE SourceLineItemId IN :this.orderItemIds
                OR FulfilmentOrderLineId IN :lineItemIds
                WITH SYSTEM_MODE
            ];
        }
    }

    /**
     * Main Method
     * Entry point for the account reset; see the class header for its two phases.
     *
     * @param request One InputVariables: the account, and which records to delete
     * @return One Result for the request, or none for an empty request
     */
    @InvocableMethod(label='Reset Account Related Objects' description='Deletes the records built on an account so it can be sold to again, and reports what it removed and what it kept')
    public static List<Result> delAccountRelatedObjects(List<InputVariables> request) {
        if (request == null || request.isEmpty()) {
            return new List<Result>();
        }
        if (request.size() > 1) {
            throw new IllegalArgumentException('RLM_AccountUtilities.delAccountRelatedObjects: only one request at a time is supported.');
        }
        return new List<Result>{ resetAccount(request.get(0)) };
    }

    private static Result resetAccount(InputVariables input) {
        startRun();
        // Admins only, decided before anything else is read: a user without both
        // permissions learns nothing about the account, and nothing is changed.
        if (!seesAndDeletesEverything()) {
            return finish(false, ADMIN_ONLY);
        }
        Id accountId = toAccountId(input.accountId);
        if (accountId == null) {
            return finish(false, 'Not an Account Id: ' + input.accountId);
        }
        String scope = String.isBlank(input.Scope) ? SCOPE_FULL : input.Scope.trim();
        if (scope != SCOPE_FULL && scope != SCOPE_TRANSACTIONAL) {
            return finish(false, 'Unknown scope "' + input.Scope + '": use ' + SCOPE_FULL + ' or '
                + SCOPE_TRANSACTIONAL + '. Nothing was changed.');
        }
        // Apex compares strings without regard to case.
        Boolean keepSalesCycle = scope == SCOPE_TRANSACTIONAL;
        Boolean deleteFulfillment = input.DeleteFulfillment == true;
        Boolean deleteBilling = input.DeleteBilling == true;
        // '== true' collapses both null (flag omitted) and false to false, so the
        // default/unchecked behavior is identical to the legacy delete-all path.
        Boolean deleteCollections = input.DeleteCollectionPlans == true;
        Boolean preserveContractsWithPrices = input.PreserveContractsWithContractedPrices == true;

        // ------------------------------------------------------------------
        // Phase 1: the usage graph, BEFORE the savepoint, deliberately.
        //
        // It is idempotent and convergent -- a rerun simply finds fewer rows --
        // and its partial progress MUST survive a later failure. Inside the
        // savepoint, a single exception anywhere in the order/asset/quote
        // cleanup below would roll back every usage row removed here, so the
        // reset could never converge across reruns: each attempt would start
        // from the same untouched graph and surface the same blocker. That is
        // exactly what made the original failure so hard to diagnose, and it
        // would defeat the DML-budget clamp in deleteRows(), whose whole point
        // is that a partial teardown is real progress to build on.
        //
        // Nothing here is coupled to the transactional deletes below, so there
        // is no atomicity to preserve -- only progress to lose. For the same
        // reason a failure here is returned as a Result rather than thrown: a
        // thrown exception fails the flow, which rolls back the whole
        // transaction, this progress included.
        try {
            accountAssetIds = new Map<Id, Asset>([SELECT Id FROM Asset WHERE AccountId = :accountId WITH SYSTEM_MODE]).keySet();

            // The account's own policies and rate card entries. Those of a contract or
            // asset go in phase 2 with it, so a rollback keeps them with what stays.
            deleteUsageResourcePolicies(accountId, new Set<Id>());
            deleteBindingObjRateCardEntries(accountId);

            // The summary graph must go FIRST. A UsageEntitlementEntry holds its
            // UsageSummary, and a bucket cannot be deleted while entitlement entries
            // still reference it -- so tearing down buckets before the summaries
            // (the previous order) fails on any account whose usage was ever rated.
            deleteUsageSummaryGraph(accountId);
        } catch (ResetStoppedException e) {
            return finish(false, e.getMessage()
                + ' The usage records removed so far stay deleted; nothing else was touched. ' + RUN_AGAIN);
        } catch (Exception e) {
            return finish(false, 'The usage cleanup failed: ' + e.getMessage()
                + ' The usage records it removed stay deleted; nothing else was touched.');
        }

        // ------------------------------------------------------------------
        // Phase 2: inside the savepoint. All of it is kept, or none of it.
        Savepoint sp = Database.setSavepoint();
        phaseTwoQueriesAtStart = Limits.getQueries();
        phaseTwoRows = new Map<String, Set<Id>>();
        ResetReport afterPhaseOne = report.copy();
        try {
            OrderData orderData = new OrderData(accountId, deleteFulfillment);
            // Read now, while their lines still name the assets the asset step deletes.
            BuiltOnAssets builtOnAssets = keepSalesCycle ? readBuiltOnAssets(accountId) : null;

            if (!usageDrained) {
                // The teardown loop left rows it could not delete. Retry them along
                // the bucket hierarchy, which the loop does not follow.
                deleteTransactionUsageEntitlement(accountId);
                deleteUsageEntitlementAccount(accountId);
                // Again: a TUE whose bucket an entitlement account held can go now.
                deleteTransactionUsageEntitlement(accountId);
                // Final sweep. The convergent teardown already drains journals as
                // their summaries release them; anything still here refused to delete
                // and will block asset deletion, so say so rather than failing later.
                deleteTransactionJournal(accountId);
            }

            // Before billing: deleting an invoice clears a dispute's link to it.
            if (deleteCollections) {
                deleteCollectionRecords(accountId, orderData.invoices);
            }

            // Delete Billing information
            deleteBillingScheduleGroups(accountId);
            if (deleteBilling) {
                deleteBillingRecords(accountId, orderData.invoices);
            }

            // Handle fulfillment records if needed (before contracts and orders)
            if (deleteFulfillment) {
                deleteFulfillmentLineSourceRel(orderData);
                deleteFulfillmentStepSource(orderData);
                deleteFulfillmentOrderLineItem(orderData);
                deleteFulfillmentOrder(orderData);
            }

            // Then handle contracts and orders
            deleteContracts(accountId, preserveContractsWithPrices);
            deleteOrders(orderData);

            if (deleteFulfillment) {
                deleteFulfillmentPlan(orderData);
                deleteAssetFulfillmentDecomp(orderData);
                deleteFulfillmentAsset(orderData);
            }

            // The assets, with everything that refers to them. Every scope deletes them (see
            // the class header).
            deleteAllRecordsReferencingAssets(accountId);

            // The assets' binding policies, here with the assets so a rollback keeps
            // them together, and the account's again: the entitlement teardown since
            // phase 1 can leave more. An asset cannot be deleted while any remain:
            //   "could not be completed because it is associated with the
            //    following binding object usage resource policies.: BOURP-..."
            // A policy that still refuses is reported as retained, and the asset
            // delete below then fails with the platform's reason.
            deleteUsageResourcePolicies(accountId, accountAssetIds);
            deleteBindingObjRateCardEntries(accountId);
            // Here, with the assets, not in phase 1: AssetRateCardEntry rows are
            // generated when the asset is created and are NOT recreated for an existing
            // asset, so a rollback must restore them with their assets, or the kept
            // asset could never rate again.
            deleteAssetRateCardEntries();
            // A binding rate card entry sourced from an asset blocks the asset's delete,
            // whatever it is bound to (measured live 264: "associated with the following
            // binding object rate card entries"), a contract the run keeps included.
            if (!accountAssetIds.isEmpty()) {
                deleteQuietly([SELECT Id FROM BindingObjectRateCardEntry WHERE SourceAssetId IN :accountAssetIds WITH SYSTEM_MODE]);
                // The commitment links (UsageCmtAssetRelatedObj) anchored on the assets.
                // Here, with the assets, not in phase 1: an anchor cannot be deleted while
                // one survives ("associated with the following usage commitment asset
                // related objects"), and nothing in phase 1 needs them gone (measured live
                // 264: every usage row deletes with them in place). So an asset a rollback
                // restores keeps its commitment link. A link whose commitment asset
                // (AssetId) is deleted goes with it (measured live 264), wherever it is
                // anchored; one anchored on a contract the run deletes goes with the
                // contract; one anchored on the account or a custom object blocks nothing
                // the reset deletes, so it stays until its commitment asset goes.
                deleteQuietly([
                    SELECT Id FROM UsageCmtAssetRelatedObj
                    WHERE AssetId IN :accountAssetIds OR RelatedObjectId IN :accountAssetIds
                    WITH SYSTEM_MODE
                ]);
            }

            deleteAssets();

            // Finally the quotes and opportunities: all of them, or in the transactional
            // scope only those built on the assets. QuoteAccountId is the quote's own
            // account and AccountId its opportunity's; a quote can have either alone.
            if (!keepSalesCycle) {
                deleteQuotesAndOpportunities(
                    [
                        SELECT Id FROM Quote WHERE QuoteAccountId = :accountId OR AccountId = :accountId
                        WITH SYSTEM_MODE
                    ],
                    [SELECT Id FROM Opportunity WHERE AccountId = :accountId WITH SYSTEM_MODE]
                );
            } else {
                deleteBuiltOnAssets(builtOnAssets);
            }

            if (phaseTwoFailureForTest != null) {
                throw phaseTwoFailureForTest;
            }
        } catch (Exception e) {
            Database.rollback(sp);
            phaseTwoQueriesForTest = Limits.getQueries() - phaseTwoQueriesAtStart;
            report = afterPhaseOne;
            reportUnseenBuckets(accountId);
            // Phase 2 kept nothing; only phase 1's deletes make a rerun get further.
            String cause = e.getMessage();
            if (e instanceof ResetStoppedException) {
                cause += ' ' + phaseTwoStopAdvice(e.getMessage(), !report.removedLabels.isEmpty());
            }
            phaseTwoRows = null;
            String kept = report.removedLabels.isEmpty()
                ? 'Nothing was deleted; the run was rolled back. '
                : 'Only what the usage cleanup deleted stays deleted (see Removed); everything else was rolled back. ';
            return finish(false, kept + cause);
        }
        phaseTwoQueriesForTest = Limits.getQueries() - phaseTwoQueriesAtStart;
        phaseTwoRows = null;
        return finish(true, null);
    }

    /**
     * The advice for a phase 2 stop, by its cause. After phase 1 deleted something, a rerun
     * may get further whatever ran out. Otherwise: for rows, the largest groups to thin out;
     * for queries or statements, the usage bucket tree, whose walk spends them.
     */
    @TestVisible
    private static String phaseTwoStopAdvice(String cause, Boolean phaseOneDeleted) {
        if (cause == DML_LIMIT) {
            return (phaseOneDeleted ? PHASE_TWO_STOPPED_AFTER_USAGE : PHASE_TWO_STOPPED_NO_PROGRESS) + largestGroups();
        }
        if (phaseOneDeleted) {
            return PHASE_TWO_STOPPED_AFTER_USAGE;
        }
        return cause == STATEMENT_LIMIT ? PHASE_TWO_STATEMENTS_NO_PROGRESS : PHASE_TWO_QUERIES_NO_PROGRESS;
    }

    /**
     * " The largest groups it reached: Asset Rate Card Entries: 9500; Opportunities: 300."
     * The groups phase 2 tried to delete before it stopped, largest first, so the advice to
     * delete some records first says which.
     */
    @TestVisible
    private static String largestGroups() {
        if (phaseTwoRows == null || phaseTwoRows.isEmpty()) {
            return '';
        }
        List<String> labels = new List<String>(phaseTwoRows.keySet());
        List<String> named = new List<String>();
        while (named.size() < GROUPS_NAMED && !labels.isEmpty()) {
            Integer largest = 0;
            for (Integer i = 1; i < labels.size(); i++) {
                if (phaseTwoRows.get(labels[i]).size() > phaseTwoRows.get(labels[largest]).size()) {
                    largest = i;
                }
            }
            named.add(labels[largest] + ': ' + phaseTwoRows.get(labels[largest]).size());
            labels.remove(largest);
        }
        return ' The largest groups it reached: ' + String.join(named, '; ') + '.';
    }

    /**
     * Notes the rows phase 2 tries to delete or update, by object, each once: the usage
     * retries and the bucket walks try the same rows again, which would inflate the counts.
     */
    @TestVisible
    private static void notePhaseTwoRows(List<SObject> records) {
        if (phaseTwoRows == null || records == null || records.isEmpty()) {
            return;
        }
        String label = labelOf(records[0].getSObjectType());
        if (!phaseTwoRows.containsKey(label)) {
            phaseTwoRows.put(label, new Set<Id>());
        }
        for (SObject record : records) {
            phaseTwoRows.get(label).add(record.Id);
        }
    }

    private static void startRun() {
        report = new ResetReport();
        accountAssetIds = new Set<Id>();
        usageDrained = false;
        unseenListQueriesSpentForTest = null;
        ordersSetToDraftForTest = null;
        phaseTwoRows = null;
    }

    /**
     * True when the running user has both Modify All Data and View All Data, which the
     * reset requires. UserPermissionAccess holds the user's effective permissions, from the
     * profile, permission sets and groups, and any user may read their own. It is one query
     * before phase 1, and the budgets count it.
     */
    @TestVisible
    private static Boolean seesAndDeletesEverything() {
        UserPermissionAccess access = [
            SELECT PermissionsModifyAllData, PermissionsViewAllData FROM UserPermissionAccess LIMIT 1
        ];
        return isAdmin(access.PermissionsModifyAllData, access.PermissionsViewAllData);
    }

    /** The gate's decision: an admin has both permissions. Null counts as without. */
    @TestVisible
    private static Boolean isAdmin(Boolean modifyAllData, Boolean viewAllData) {
        return modifyAllData == true && viewAllData == true;
    }

    /** The Id when `value` is an Account Id, else null. */
    private static Id toAccountId(String value) {
        if (String.isBlank(value)) {
            return null;
        }
        try {
            Id candidate = Id.valueOf(value);
            return candidate.getSObjectType() == Account.SObjectType ? candidate : null;
        } catch (StringException e) {
            return null;
        }
    }

    private static Result finish(Boolean completed, String reason) {
        // Refusals become retained rows. A refused row that a later attempt deleted
        // was taken back out; one that went with its parent came back as
        // ENTITY_IS_DELETED and never got in.
        Map<Schema.SObjectType, Integer> refusedCount = new Map<Schema.SObjectType, Integer>();
        Map<Schema.SObjectType, String> firstError = new Map<Schema.SObjectType, String>();
        for (Id rowId : report.refused.keySet()) {
            Schema.SObjectType type = rowId.getSObjectType();
            if (!refusedCount.containsKey(type)) {
                refusedCount.put(type, 0);
                firstError.put(type, report.refused.get(rowId));
            }
            refusedCount.put(type, refusedCount.get(type) + 1);
        }
        for (Schema.SObjectType type : refusedCount.keySet()) {
            recordRetained(type, refusedCount.get(type), 'could not be deleted: ' + firstError.get(type));
        }

        recordRetained(UsageEntitlementBucket.SObjectType, report.foreignBuckets.size(), FOREIGN_BUCKET);

        List<String> removed = new List<String>();
        for (String label : report.removedLabels) {
            removed.add(label + ': ' + report.removed.get(label));
        }
        List<String> kept = new List<String>();
        for (Kept k : report.kept) {
            kept.add(k.label + ': ' + k.count + ' (' + k.why + ')');
        }

        if (report.incompleteBuckets) {
            kept.add(INCOMPLETE_BUCKETS);
        }

        Result result = new Result();
        result.completed = completed;
        result.cleared = completed && kept.isEmpty();
        result.reason = reason;
        result.removedSummary = removed.isEmpty() ? null : String.join(removed, '; ');
        result.retainedSummary = kept.isEmpty() ? null : String.join(kept, '; ');
        return result;
    }

    private static String labelOf(Schema.SObjectType type) {
        return type.getDescribe().getLabelPlural();
    }

    private static void recordRemoved(Schema.SObjectType type, Integer count) {
        if (count <= 0) {
            return;
        }
        String label = labelOf(type);
        if (!report.removed.containsKey(label)) {
            report.removedLabels.add(label);
            report.removed.put(label, 0);
        }
        report.removed.put(label, report.removed.get(label) + count);
    }

    private static void recordRetained(Schema.SObjectType type, Integer count, String why) {
        if (count <= 0) {
            return;
        }
        String label = labelOf(type);
        for (Integer i = 0; i < report.kept.size(); i++) {
            Kept k = report.kept[i];
            if (k.label.equals(label) && k.why.equals(why)) {
                report.kept[i] = new Kept(label, why, k.count + count);
                return;
            }
        }
        report.kept.add(new Kept(label, why, count));
    }

    // DML statements no delete may use, in either phase (one dmlRowsLeft serves both):
    // phase 2's savepoint and its rollback each count as one (measured live 264). Phase 1
    // needs both left for phase 2; phase 2 needs only the rollback's, and keeps one spare.
    @TestVisible
    private static final Integer STATEMENTS_KEPT = 2;

    /**
     * Why the next delete or update would not fit: out of statements, or out of rows.
     * Read BEFORE the statement runs: a trimmed delete that runs out of rows spends a
     * statement itself, which could otherwise make a rows stop read as a statements one.
     */
    @TestVisible
    private static String dmlStopCause() {
        return Limits.getDmlStatements() >= Limits.getLimitDmlStatements() - STATEMENTS_KEPT ? STATEMENT_LIMIT : DML_LIMIT;
    }

    // Rows the next DML statement may touch: what is left of the transaction's row
    // budget, or none once all but STATEMENTS_KEPT of its statements are spent.
    private static Integer dmlRowsLeft() {
        if (Limits.getDmlStatements() >= Limits.getLimitDmlStatements() - STATEMENTS_KEPT) {
            return 0;
        }
        Integer rowLimit = dmlRowLimitForTest != null ? dmlRowLimitForTest : Limits.getLimitDmlRows();
        return rowLimit - Limits.getDmlRows();
    }

    /**
     * Deletes the rows and records the outcome: rows that went count as removed,
     * rows that refused as retained unless a later attempt removes them. With
     * allOrNone, a refusal throws instead, which rolls back phase 2.
     *
     * The 10,000-row DML limit is per TRANSACTION, not per statement, and the
     * teardown loop alone issues eight deletes per round. So the list is clamped to
     * the remaining budget here -- one clamp covers every call site. Running out
     * deletes what fits and then stops the run with a ResetStoppedException,
     * rather than a LimitException that rolls back all the progress made.
     *
     * @return The ids that are gone, including rows a parent's delete already took
     */
    private static Set<Id> deleteRows(List<SObject> records, Boolean allOrNone) {
        Set<Id> gone = new Set<Id>();
        if (records == null || records.isEmpty()) {
            return gone;
        }
        notePhaseTwoRows(records);
        Integer room = dmlRowsLeft();
        String stopCause = dmlStopCause();
        Boolean trimmed = records.size() > room;
        if (trimmed) {
            if (allOrNone || room <= 0) {
                throw new ResetStoppedException(stopCause);
            }
            List<SObject> fits = new List<SObject>();
            for (Integer i = 0; i < room; i++) {
                fits.add(records[i]);
            }
            records = fits;
        }
        Integer removed = 0;
        Database.DeleteResult[] results = Database.delete(records, allOrNone);
        for (Integer i = 0; i < results.size(); i++) {
            Id rowId = records[i].Id;
            if (results[i].isSuccess()) {
                removed++;
            } else if (results[i].getErrors()[0].getStatusCode() != StatusCode.ENTITY_IS_DELETED) {
                report.refused.put(rowId, results[i].getErrors()[0].getMessage());
                // Refused is the reason now; a bucket is never reported under both.
                report.foreignBuckets.remove(rowId);
                continue;
            }
            gone.add(rowId);
            report.refused.remove(rowId);
            report.foreignBuckets.remove(rowId);
        }
        recordRemoved(records[0].getSObjectType(), removed);
        if (trimmed) {
            throw new ResetStoppedException(stopCause);
        }
        return gone;
    }

    /**
     * Best-effort delete that reports how many rows went, so a convergence loop
     * can tell progress from a no-op round. A refusal is expected here (a row
     * still held by a parent) and is recorded, not thrown.
     */
    private static Integer deleteQuietly(List<SObject> records) {
        return deleteRows(records, false).size();
    }

    /** All-or-nothing delete: any refusal throws and rolls back phase 2. */
    private static void deleteAll(List<SObject> records) {
        deleteRows(records, true);
    }

    /**
     * Updates with allOrNone=false. A row that refuses is reported as retained,
     * with `failure` and the error as the reason; pass null when a later delete
     * reports it instead.
     *
     * @return The ids that were updated
     */
    private static Set<Id> updateRows(List<SObject> records, String failure) {
        Set<Id> updated = new Set<Id>();
        if (records.isEmpty()) {
            return updated;
        }
        // In the stop message's tally too: an update that does not fit names its group.
        notePhaseTwoRows(records);
        if (records.size() > dmlRowsLeft()) {
            throw new ResetStoppedException(dmlStopCause());
        }
        Database.SaveResult[] results = Database.update(records, false);
        for (Integer i = 0; i < results.size(); i++) {
            if (results[i].isSuccess()) {
                updated.add(records[i].Id);
            } else if (failure != null) {
                recordRetained(records[i].getSObjectType(), 1,
                    failure + ': ' + results[i].getErrors()[0].getMessage());
            }
        }
        return updated;
    }

    /** Stops the run while it still can, instead of letting the next query throw a LimitException. */
    private static void requireQueries(Integer needed) {
        if (Limits.getLimitQueries() - Limits.getQueries() < needed) {
            throw new ResetStoppedException(QUERY_LIMIT);
        }
    }

    /**
     * The usage retries and the asset step's usage block issue a number of queries
     * that grows with the bucket tree. Each one first requires the queries that can
     * follow it (`tail`: RETRY_TAIL or ASSET_TAIL), so a deep tree ends the run with a
     * reported reason instead of starving the later steps into an uncatchable
     * LimitException.
     */
    private static void requireWalkQueries(Integer tail) {
        requireQueries(1 + tail);
    }

    /**
     * Removes from `buckets` every bucket that holds an entitlement outside
     * `ownTueIds`, and every ancestor of one, and records them as kept: a reset never
     * touches another account's data, and a bucket cannot go while a child remains.
     * One exception, made by the asset step and not here: another account's entitlement
     * bound to one of this account's assets is deleted with the asset, and so is its bucket.
     * A bucket kept here and then deleted that way leaves the foreign set (deleteRows).
     * The ids come out of `report.refused` too, so a bucket is reported once.
     */
    private static void keepForeignBuckets(Map<Id, UsageEntitlementBucket> buckets, Set<Id> ownTueIds) {
        Set<Id> keep = foreignBucketIds(buckets, ownTueIds);
        buckets.keySet().removeAll(keep);
        report.foreignBuckets.addAll(keep);
        report.refused.keySet().removeAll(keep);
    }

    /** The buckets that hold an entitlement outside `ownTueIds`, and every ancestor of one. */
    private static Set<Id> foreignBucketIds(Map<Id, UsageEntitlementBucket> buckets, Set<Id> ownTueIds) {
        Set<Id> keep = new Set<Id>();
        for (UsageEntitlementBucket bucket : buckets.values()) {
            if (bucket.TransactionUsageEntitlementId == null
                || ownTueIds.contains(bucket.TransactionUsageEntitlementId)) {
                continue;
            }
            UsageEntitlementBucket up = bucket;
            while (up != null && keep.add(up.Id)) {
                up = buckets.get(up.ParentId);
            }
        }
        return keep;
    }

    /**
     * Delete Collection Plans: the account's collection plans with their items,
     * promise-to-pay payment schedules and cases, then its disputes, including
     * those raised against its invoices, with their items and cases. Only the
     * account's own cases go, and only those of a plan or dispute that was deleted.
     *
     * Deleting a plan does not take its cases (Case.SourceId) or promise-to-pay
     * schedules (PaymentSchedule.ReferenceEntityId or CollectionPlanItemId) with it,
     * it clears their link to the plan, so both are found before the plan goes. A
     * case cannot be deleted while a dispute references it, so cases go last. Plan,
     * dispute and payment schedule items go with their parents (live 264).
     *
     * Queried dynamically, so the class still deploys to an org without Collections
     * or Billing Dispute Management.
     */
    private static void deleteCollectionRecords(Id accountId, List<Invoice> invoices) {
        Map<String, Schema.SObjectType> types = Schema.getGlobalDescribe();
        Set<Id> caseIds = new Set<Id>();
        if (types.containsKey('CollectionPlan')) {
            List<SObject> plans = Database.query('SELECT Id FROM CollectionPlan WHERE AccountId = :accountId', AccessLevel.SYSTEM_MODE);
            Set<Id> planIds = new Map<Id, SObject>(plans).keySet();
            if (!planIds.isEmpty()) {
                // Bound, not a semi-join: SOQL does not allow a semi-join inside OR.
                Set<Id> itemIds = new Map<Id, SObject>(Database.query(
                    'SELECT Id FROM CollectionPlanItem WHERE CollectionPlanId IN :planIds', AccessLevel.SYSTEM_MODE)).keySet();
                deleteQuietly(Database.query('SELECT Id FROM PaymentSchedule WHERE ReferenceEntityId IN :planIds '
                    + 'OR CollectionPlanItemId IN :itemIds', AccessLevel.SYSTEM_MODE));
                Map<Id, Set<Id>> casesByPlan = new Map<Id, Set<Id>>();
                for (SObject planCase : Database.query(
                    'SELECT Id, SourceId FROM Case WHERE SourceId IN :planIds AND AccountId = :accountId'
                , AccessLevel.SYSTEM_MODE)) {
                    Id planId = (Id) planCase.get('SourceId');
                    if (!casesByPlan.containsKey(planId)) {
                        casesByPlan.put(planId, new Set<Id>());
                    }
                    casesByPlan.get(planId).add(planCase.Id);
                }
                for (Id planId : deleteRows(plans, false)) {
                    if (casesByPlan.containsKey(planId)) {
                        caseIds.addAll(casesByPlan.get(planId));
                    }
                }
            }
        }
        if (types.containsKey('Dispute')) {
            Set<Id> invoiceIds = new Map<Id, Invoice>(invoices).keySet();
            List<SObject> disputes = Database.query('SELECT Id, CaseId, Case.AccountId FROM Dispute '
                + 'WHERE AccountId = :accountId OR InvoiceId IN :invoiceIds', AccessLevel.SYSTEM_MODE);
            Set<Id> gone = deleteRows(disputes, false);
            for (SObject dispute : disputes) {
                SObject disputeCase = dispute.getSObject('Case');
                if (gone.contains(dispute.Id) && disputeCase != null && disputeCase.get('AccountId') == accountId) {
                    caseIds.add((Id) dispute.get('CaseId'));
                }
            }
        }
        List<Case> cases = new List<Case>();
        for (Id caseId : caseIds) {
            cases.add(new Case(Id = caseId));
        }
        deleteQuietly(cases);
    }

    /**
     * Delete Billing: the account's debit memos, then its invoices with their
     * documents and payment schedules, then its credit memos. Payments, and posted
     * or void debit memos, are left in place.
     *
     * Posted invoices need the "Delete Invoice and Invoice Lines" permission
     * (BillingInvoiceSuperUser, from RLM_DeleteInvoices). Without it only Draft
     * and Canceled invoices go, and the rest are reported as retained. Invoices
     * that are still processing stay either way.
     *
     * Posted invoices are attempted only for a user who has the permission, and the
     * invoices go in ONE delete call that is never retried. Do not add a retry or a
     * fallback attempt: an invoice the platform refuses must stay refused.
     *
     * Deleting an invoice takes its lines, taxes, billing period items, credit
     * memo and payment applications, and billing journals with it. It does not
     * take its payment schedule, files or DocumentGenerationProcess rows, which
     * are deleted here.
     */
    private static void deleteBillingRecords(Id accountId, List<Invoice> invoices) {
        // First, so that a debit memo line adjusting an invoice line, or a debit
        // memo raised from a credit memo, is gone before either is deleted.
        deleteDebitMemos(accountId);

        List<Invoice> deletable = new List<Invoice>();
        List<Invoice> needPermission = new List<Invoice>();
        Integer processing = 0;
        for (Invoice inv : invoices) {
            String status = inv.Status == null ? '' : inv.Status;
            if (status == 'Draft' || status == 'Canceled') {
                deletable.add(inv);
            } else if (status.endsWith('In Progress') || status == 'Processing') {
                processing++;
            } else {
                needPermission.add(inv);
            }
        }
        recordRetained(Invoice.SObjectType, processing, INVOICE_IN_PROGRESS);
        if (!needPermission.isEmpty()) {
            if (canDeletePostedInvoices()) {
                deletable.addAll(needPermission);
            } else {
                recordRetained(Invoice.SObjectType, needPermission.size(), INVOICE_NEEDS_PERMISSION);
            }
        }

        // Collected first: the delete takes the files' links with it.
        Map<Id, Set<Id>> files = exclusiveFiles(new Map<Id, Invoice>(deletable).keySet());
        Set<Id> deleted = deleteRows(deletable, false);

        Set<Id> keptInvoiceIds = new Set<Id>();
        Set<Id> schedules = new Set<Id>();
        Set<Id> keptSchedules = new Set<Id>();
        for (Invoice inv : invoices) {
            Boolean gone = deleted.contains(inv.Id);
            if (!gone) {
                keptInvoiceIds.add(inv.Id);
            }
            if (inv.PaymentScheduleId != null) {
                if (gone) {
                    schedules.add(inv.PaymentScheduleId);
                } else {
                    keptSchedules.add(inv.PaymentScheduleId);
                }
            }
        }
        // A schedule that a kept invoice still uses stays. Deleting one takes its
        // PaymentScheduleItems with it.
        schedules.removeAll(keptSchedules);
        List<PaymentSchedule> paymentSchedules = new List<PaymentSchedule>();
        for (Id scheduleId : schedules) {
            paymentSchedules.add(new PaymentSchedule(Id = scheduleId));
        }
        deleteQuietly(paymentSchedules);

        deleteGeneratedDocuments(deleted);
        Set<Id> orphanedFiles = new Set<Id>();
        for (Id fileId : files.keySet()) {
            if (deleted.containsAll(files.get(fileId))) {
                orphanedFiles.add(fileId);
            }
        }
        deleteFiles(orphanedFiles);

        deleteCreditMemos(accountId, keptInvoiceIds);
        recordRetained(Payment.SObjectType, [SELECT COUNT() FROM Payment WHERE AccountId = :accountId WITH SYSTEM_MODE], PAYMENTS_KEPT);
    }

    /**
     * True when the running user has BillingInvoiceSuperUser ("Delete Invoice and
     * Invoice Lines"), from their profile, a permission set or a group.
     * UserPermissionAccess holds the user's effective permissions, and any user may
     * read their own; a non-admin is refused PermissionSetAssignment. Dynamic, so a
     * release without the field reads as false instead of failing to compile.
     */
    @TestVisible
    private static Boolean canDeletePostedInvoices() {
        List<SObject> access;
        try {
            access = Database.query('SELECT PermissionsBillingInvoiceSuperUser FROM UserPermissionAccess');
        } catch (QueryException e) {
            return false;
        }
        return !access.isEmpty() && access[0].get('PermissionsBillingInvoiceSuperUser') == true;
    }

    /**
     * A posted credit memo cannot be deleted, but it can be canceled and a canceled
     * one deleted, which takes its lines and journals with it (live 264). Memos
     * applied to an invoice that was kept are left alone: canceling one would
     * change that invoice's balance.
     */
    private static void deleteCreditMemos(Id accountId, Set<Id> keptInvoiceIds) {
        Set<Id> onKeptInvoices = new Set<Id>();
        if (!keptInvoiceIds.isEmpty()) {
            for (CreditMemoInvApplication application : [
                SELECT CreditMemoId FROM CreditMemoInvApplication WHERE InvoiceId IN :keptInvoiceIds
                WITH SYSTEM_MODE
            ]) {
                onKeptInvoices.add(application.CreditMemoId);
            }
        }
        List<CreditMemo> deletable = new List<CreditMemo>();
        List<CreditMemo> posted = new List<CreditMemo>();
        Map<String, Integer> keptByStatus = new Map<String, Integer>();
        Integer applied = 0;
        for (CreditMemo memo : [SELECT Id, Status FROM CreditMemo WHERE BillingAccountId = :accountId WITH SYSTEM_MODE]) {
            if (onKeptInvoices.contains(memo.Id)) {
                applied++;
            } else if (memo.Status == 'Draft' || memo.Status == 'Canceled') {
                deletable.add(memo);
            } else if (memo.Status == 'Posted') {
                memo.Status = 'Canceled';
                posted.add(memo);
            } else {
                Integer soFar = keptByStatus.containsKey(memo.Status) ? keptByStatus.get(memo.Status) : 0;
                keptByStatus.put(memo.Status, soFar + 1);
            }
        }
        recordRetained(CreditMemo.SObjectType, applied, MEMO_ON_KEPT_INVOICE);
        for (String status : keptByStatus.keySet()) {
            recordRetained(CreditMemo.SObjectType, keptByStatus.get(status),
                'status ' + status + ' can be neither canceled nor deleted');
        }
        for (Id canceledId : updateRows(posted, 'could not be canceled')) {
            deletable.add(new CreditMemo(Id = canceledId));
        }
        deleteQuietly(deletable);
    }

    /**
     * Deletes the account's debit memos, which takes their lines with them. A
     * posted debit memo can be voided but not canceled, and Salesforce refuses to
     * delete a posted or void one even with Delete Invoice and Invoice Lines (live
     * 264), so those are kept and reported. Queried dynamically, so the class does
     * not depend on DebitMemo to deploy.
     */
    private static void deleteDebitMemos(Id accountId) {
        Schema.SObjectType memoType = Schema.getGlobalDescribe().get('DebitMemo');
        if (memoType == null) {
            return;
        }
        List<SObject> deletable = new List<SObject>();
        Integer locked = 0;
        for (SObject memo : Database.query('SELECT Id, Status FROM DebitMemo WHERE AccountId = :accountId', AccessLevel.SYSTEM_MODE)) {
            String status = (String) memo.get('Status');
            if (status == 'Posted' || status == 'Void') {
                locked++;
            } else {
                deletable.add(memo);
            }
        }
        recordRetained(memoType, locked, DEBIT_MEMOS_KEPT);
        deleteQuietly(deletable);
    }

    /**
     * Maps each file linked to the given records to the records it is linked to,
     * leaving out files that are also linked anywhere else (to avoid deleting
     * files shared with Opportunities, Orders, etc.). Call it BEFORE deleting the
     * records: their ContentDocumentLinks go with them, and with the links the
     * only way to find the files.
     */
    @TestVisible
    private static Map<Id, Set<Id>> exclusiveFiles(Set<Id> parentIds) {
        Map<Id, Set<Id>> parentsByFile = new Map<Id, Set<Id>>();
        if (parentIds.isEmpty()) {
            return parentsByFile;
        }
        // Two queries however many records there are, not one per chunk: phase 2's
        // query budget is the fixed QUERY_RESERVE, so a count that grows with the
        // account could exceed it and end in a LimitException.
        for (ContentDocumentLink cdl : [
            SELECT ContentDocumentId, LinkedEntityId FROM ContentDocumentLink WHERE LinkedEntityId IN :parentIds
            WITH SYSTEM_MODE
        ]) {
            if (!parentsByFile.containsKey(cdl.ContentDocumentId)) {
                parentsByFile.put(cdl.ContentDocumentId, new Set<Id>());
            }
            parentsByFile.get(cdl.ContentDocumentId).add(cdl.LinkedEntityId);
        }
        if (parentsByFile.isEmpty()) {
            return parentsByFile;
        }

        Set<Id> fileIds = new Set<Id>(parentsByFile.keySet());
        for (ContentDocumentLink cdl : [
            SELECT ContentDocumentId, LinkedEntityId, ShareType FROM ContentDocumentLink
            WHERE ContentDocumentId IN :fileIds
            WITH SYSTEM_MODE
        ]) {
            // Skip: linked to one of our records (expected), or a personal-library
            // link (ShareType='I') auto-created by the platform for the file owner --
            // every document has one, so counting it would skip them all.
            // NOTE: ShareType cannot be filtered in SOQL here because Salesforce only
            // allows non-Id field filters on ContentDocumentLink when filtering by
            // LinkedEntityId with the equals operator — not with ContentDocumentId IN.
            if (parentIds.contains(cdl.LinkedEntityId) || cdl.ShareType == 'I') {
                continue;
            }
            parentsByFile.remove(cdl.ContentDocumentId);
        }
        return parentsByFile;
    }

    /** Deleting a ContentDocument takes its links and versions with it. */
    private static void deleteFiles(Set<Id> fileIds) {
        List<ContentDocument> files = new List<ContentDocument>();
        for (Id fileId : fileIds) {
            files.add(new ContentDocument(Id = fileId));
        }
        deleteQuietly(files);
    }

    /**
     * DocumentGenerationProcess rows name their record in a text field
     * (ReferenceObject), so nothing cascades them: they orphan silently when the
     * record is deleted.
     */
    private static void deleteGeneratedDocuments(Set<Id> recordIds) {
        if (recordIds.isEmpty()) {
            return;
        }
        deleteQuietly([SELECT Id FROM DocumentGenerationProcess WHERE ReferenceObject IN :recordIds WITH SYSTEM_MODE]);
    }

    /**
     * What the transactional scope deletes besides the assets: what was built on them. Read
     * before the asset step, while the lines still name the assets.
     */
    private class BuiltOnAssets {
        // The renewal opportunities that order activation creates: a line names an asset.
        Set<Id> opportunityIds = new Set<Id>();
        // The quotes with a line acting on an asset (QuoteAction.SourceAssetId): renewal and
        // amendment quotes. Sync drops OpportunityLineItem.AssetId on a renewal opportunity
        // (measured 264), so its quote is found here, not through the opportunity.
        Set<Id> quoteIds = new Set<Id>();
        // Those quotes' opportunities, deleted when they keep no other quote.
        Set<Id> quoteOpportunityIds = new Set<Id>();
    }

    /** Two queries, and none when the account has no asset. */
    private static BuiltOnAssets readBuiltOnAssets(Id accountId) {
        BuiltOnAssets built = new BuiltOnAssets();
        if (accountAssetIds.isEmpty()) {
            return built;
        }
        for (OpportunityLineItem line : [
            SELECT OpportunityId FROM OpportunityLineItem
            WHERE AssetId IN :accountAssetIds AND Opportunity.AccountId = :accountId
            WITH SYSTEM_MODE
        ]) {
            built.opportunityIds.add(line.OpportunityId);
        }
        for (QuoteAction action : [
            SELECT QuoteId, Quote.OpportunityId FROM QuoteAction
            WHERE SourceAssetId IN :accountAssetIds
            AND (Quote.QuoteAccountId = :accountId OR Quote.AccountId = :accountId)
            WITH SYSTEM_MODE
        ]) {
            built.quoteIds.add(action.QuoteId);
            if (action.Quote.OpportunityId != null) {
                built.quoteOpportunityIds.add(action.Quote.OpportunityId);
            }
        }
        return built;
    }

    /**
     * Deletes the quotes built on the assets, the renewal opportunities with all their quotes,
     * and the opportunities of those quotes that keep no other quote. One query for the
     * opportunities and their quotes, besides the quotes' documents.
     */
    private static void deleteBuiltOnAssets(BuiltOnAssets built) {
        Set<Id> quoteIds = new Set<Id>(built.quoteIds);
        List<Opportunity> opportunities = new List<Opportunity>();
        Set<Id> candidates = new Set<Id>(built.opportunityIds);
        candidates.addAll(built.quoteOpportunityIds);
        if (!candidates.isEmpty()) {
            List<Opportunity> withQuotes = [
                SELECT Id, (SELECT Id FROM Quotes) FROM Opportunity WHERE Id IN :candidates WITH SYSTEM_MODE
            ];
            for (Opportunity o : withQuotes) {
                if (built.opportunityIds.contains(o.Id)) {
                    quoteIds.addAll(new Map<Id, Quote>(o.Quotes).keySet());
                }
            }
            for (Opportunity o : withQuotes) {
                if (quoteIds.containsAll(new Map<Id, Quote>(o.Quotes).keySet())) {
                    opportunities.add(new Opportunity(Id = o.Id));
                }
            }
        }
        List<Quote> quotes = new List<Quote>();
        for (Id quoteId : quoteIds) {
            quotes.add(new Quote(Id = quoteId));
        }
        deleteQuotesAndOpportunities(quotes, opportunities);
    }

    /** Deletes the quotes, with their files and generated documents, then the opportunities. */
    private static void deleteQuotesAndOpportunities(List<Quote> quotes, List<Opportunity> opportunities) {
        // Before the quotes: deleting a quote takes its file links, the only way to find its files.
        deleteQuoteDocuments(quotes);
        deleteAll(quotes);
        deleteAll(opportunities);
    }

    /**
     * Deletes the files and DocumentGenerationProcess rows of the account's quotes:
     * DocGen outputs and any manually attached quote files. Must be called BEFORE
     * the quotes are deleted, because the platform cascades their
     * ContentDocumentLink rows, making the files impossible to find afterwards.
     *
     * @param quotes Pre-fetched list of Quote records for the account
     */
    private static void deleteQuoteDocuments(List<Quote> quotes) {
        Set<Id> quoteIds = new Map<Id, Quote>(quotes).keySet();
        if (quoteIds.isEmpty()) {
            return;
        }
        deleteGeneratedDocuments(quoteIds);
        deleteFiles(exclusiveFiles(quoteIds).keySet());
    }

    /**
     * Deletes the account's orders, after setting those not in Draft back to Draft: an
     * activated order cannot be deleted. An order already in Draft is not updated.
     *
     * @param orderData The OrderData object containing pre-queried information
     */
    private static void deleteOrders(OrderData orderData) {
        if (orderData.orders.isEmpty()) {
            return;
        }
        List<Order> toDraft = new List<Order>();
        for (Order o : orderData.orders) {
            if (o.Status != 'Draft') {
                toDraft.add(new Order(Id = o.Id, Status = 'Draft'));
            }
        }
        ordersSetToDraftForTest = toDraft.size();
        Set<Id> setToDraft = updateRows(toDraft, null);
        deleteQuietly(orderData.orders);
        // An order set back to Draft whose delete is then refused (for example, live 264, a
        // usage entitlement that refers to one of its lines) stays, in Draft: say so, rather
        // than leave it de-activated without a word.
        Integer leftInDraft = 0;
        String firstError;
        for (Id orderId : setToDraft) {
            if (report.refused.containsKey(orderId)) {
                leftInDraft++;
                if (firstError == null) {
                    firstError = report.refused.get(orderId);
                }
                report.refused.remove(orderId);
            }
        }
        recordRetained(Order.SObjectType, leftInDraft, LEFT_IN_DRAFT + firstError);
    }

    /**
     * The buckets whose parent is one of `parentIds` or which hold one of
     * `heldByTueIds`, and every descendant of those, one level per query. Each query
     * first requires `reserve` more, for what the run still has to do.
     */
    private static Map<Id, UsageEntitlementBucket> loadBucketTree(
        Set<Id> parentIds, Set<Id> heldByTueIds, Integer reserve
    ) {
        requireQueries(1 + reserve);
        Map<Id, UsageEntitlementBucket> buckets = new Map<Id, UsageEntitlementBucket>([
            SELECT Id, TransactionUsageEntitlementId, ParentId
            FROM UsageEntitlementBucket
            WHERE ParentId IN :parentIds
            OR TransactionUsageEntitlementId IN :heldByTueIds
            WITH SYSTEM_MODE
        ]);
        Set<Id> frontier = new Set<Id>(buckets.keySet());
        while (!frontier.isEmpty()) {
            requireQueries(1 + reserve);
            Set<Id> known = new Set<Id>(buckets.keySet());
            List<UsageEntitlementBucket> children = [
                SELECT Id, TransactionUsageEntitlementId, ParentId
                FROM UsageEntitlementBucket
                WHERE ParentId IN :frontier
                AND Id NOT IN :known
                WITH SYSTEM_MODE
            ];
            frontier = new Set<Id>();
            for (UsageEntitlementBucket child : children) {
                buckets.put(child.Id, child);
                frontier.add(child.Id);
            }
        }
        return buckets;
    }

    /**
     * After a phase 2 rollback: the account's buckets that are still there and that
     * the teardown loop never saw (a bucket holding no entitlement is not reachable
     * through an entitlement's account) are reported kept. Skipped when the loop
     * drained the usage graph. When too few queries are left to look, or the walk
     * runs out of them, the report says the list may be incomplete.
     */
    private static void reportUnseenBuckets(Id accountId) {
        if (usageDrained) {
            return;
        }
        Integer unseen = 0;
        Integer foreign = 0;
        Integer queriesAtStart = Limits.getQueries();
        try {
            Integer left = Limits.getLimitQueries() - Limits.getQueries();
            Integer allowance = unseenQueriesForTest != null ? unseenQueriesForTest : left;
            if (allowance < UNSEEN_QUERIES) {
                throw new ResetStoppedException(QUERY_LIMIT);
            }
            Set<Id> ueaIds = new Map<Id, UsageEntitlementAccount>(
                [SELECT Id FROM UsageEntitlementAccount WHERE AccountId = :accountId WITH SYSTEM_MODE]).keySet();
            Set<Id> tueIds = new Map<Id, TransactionUsageEntitlement>(
                [SELECT Id FROM TransactionUsageEntitlement WHERE AccountId = :accountId WITH SYSTEM_MODE]).keySet();
            // The walk may spend `allowance` queries in all (the two lookups above count).
            Map<Id, UsageEntitlementBucket> tree = loadBucketTree(ueaIds, tueIds, left - allowance);
            // A completed run would keep these too, so they are not "rolled back" rows.
            Set<Id> foreignIds = foreignBucketIds(tree, tueIds);
            for (Id bucketId : tree.keySet()) {
                if (foreignIds.contains(bucketId)) {
                    // One chain gets one reason: a refused bucket above a foreign child
                    // is reported with the child, not with the platform's error.
                    report.refused.remove(bucketId);
                    foreign++;
                } else if (!report.refused.containsKey(bucketId)) {
                    unseen++;
                }
            }
        } catch (ResetStoppedException e) {
            report.incompleteBuckets = true;
        }
        unseenListQueriesSpentForTest = Limits.getQueries() - queriesAtStart;
        recordRetained(UsageEntitlementBucket.SObjectType, foreign, ROLLED_BACK_FOREIGN_BUCKET);
        recordRetained(UsageEntitlementBucket.SObjectType, unseen,
            'not deleted: the run was rolled back');
    }

    /**
     * Deletes the Usage Entitlement Buckets under the given entitlements (TUEs or
     * UEAs), leaves first: a bucket cannot go while it has children. For TUE
     * buckets, the TUE a leaf bucket holds is deleted just before the bucket.
     *
     * @param entitlementIds Set of entitlement IDs (TUE or UEA)
     * @param forTues True when `entitlementIds` are TUEs, false when UEAs
     * @param ownTueIds The account's own TUEs: a bucket holding any other stays
     */
    private static void deleteUsageEntitlementBucketsBottomUp(Set<Id> entitlementIds, Boolean forTues, Set<Id> ownTueIds) {
        Map<Id, UsageEntitlementBucket> buckets = loadBucketTree(
            entitlementIds, forTues ? entitlementIds : new Set<Id>(), RETRY_TAIL);
        // A bucket holding another account's entitlement, and the buckets above it, stay.
        keepForeignBuckets(buckets, ownTueIds);
        if (buckets.isEmpty()) {
            return;
        }

        // Leaves first, a level per round, until a round removes nothing.
        Set<Id> remaining = new Set<Id>(buckets.keySet());
        for (Integer round = 1; round <= 10 && !remaining.isEmpty(); round++) {
            Set<Id> parents = new Set<Id>();
            for (Id bucketId : remaining) {
                parents.add(buckets.get(bucketId).ParentId);
            }
            List<UsageEntitlementBucket> leaves = new List<UsageEntitlementBucket>();
            Set<Id> heldTues = new Set<Id>();
            for (Id bucketId : remaining) {
                if (!parents.contains(bucketId)) {
                    UsageEntitlementBucket leaf = buckets.get(bucketId);
                    leaves.add(leaf);
                    if (forTues && entitlementIds.contains(leaf.TransactionUsageEntitlementId)) {
                        heldTues.add(leaf.TransactionUsageEntitlementId);
                    }
                }
            }
            if (leaves.isEmpty()) {
                break;
            }
            if (!heldTues.isEmpty()) {
                requireWalkQueries(RETRY_TAIL);
                deleteQuietly([SELECT Id FROM TransactionUsageEntitlement WHERE Id IN :heldTues WITH SYSTEM_MODE]);
            }
            Set<Id> gone = deleteRows(leaves, false);
            if (gone.isEmpty()) {
                break;
            }
            remaining.removeAll(gone);
        }
    }

    /**
     * Deletes Transaction Usage Entitlements (TUE) and their related Usage Entitlement Buckets (UEB)
     * for a given account.
     *
     * @param accountId The ID of the account whose TUEs should be deleted
     */
    private static void deleteTransactionUsageEntitlement(Id accountId) {
        requireWalkQueries(RETRY_TAIL);
        Set<Id> tueIds = new Map<Id, TransactionUsageEntitlement>(
            [SELECT Id FROM TransactionUsageEntitlement WHERE AccountId = :accountId WITH SYSTEM_MODE]).keySet();
        if (tueIds.isEmpty()) {
            return;
        }
        // Buckets first, bottom-up; that also deletes the TUEs the buckets hold.
        deleteUsageEntitlementBucketsBottomUp(tueIds, true, tueIds);
        requireWalkQueries(RETRY_TAIL);
        deleteQuietly([SELECT Id FROM TransactionUsageEntitlement WHERE Id IN :tueIds WITH SYSTEM_MODE]);
    }

    /**
     * Deletes Usage Entitlement Accounts (UEA) and their related Usage Entitlement Buckets (UEB)
     * for a given account.
     *
     * @param accountId The ID of the account whose UEAs should be deleted
     */
    private static void deleteUsageEntitlementAccount(Id accountId) {
        requireWalkQueries(RETRY_TAIL);
        Set<Id> ueaIds = new Map<Id, UsageEntitlementAccount>(
            [SELECT Id FROM UsageEntitlementAccount WHERE AccountId = :accountId WITH SYSTEM_MODE]).keySet();
        if (ueaIds.isEmpty()) {
            return;
        }
        requireWalkQueries(RETRY_TAIL);
        Set<Id> ownTueIds = new Map<Id, TransactionUsageEntitlement>(
            [SELECT Id FROM TransactionUsageEntitlement WHERE AccountId = :accountId WITH SYSTEM_MODE]).keySet();
        deleteUsageEntitlementBucketsBottomUp(ueaIds, false, ownTueIds);
        requireWalkQueries(RETRY_TAIL);
        deleteQuietly([SELECT Id FROM UsageEntitlementAccount WHERE Id IN :ueaIds WITH SYSTEM_MODE]);
    }

    /**
     * Deletes TransactionJournal records for a given account.
     * These records represent financial transactions and can be related to:
     * - Account
     * - Orders
     * - Invoices
     *
     * @param accountId The ID of the account whose records should be deleted
     */
    private static void deleteTransactionJournal(Id accountId) {
        requireWalkQueries(RETRY_TAIL);
        List<TransactionJournal> journals = [SELECT Id FROM TransactionJournal WHERE AccountId = :accountId WITH SYSTEM_MODE];
        deleteJournalAlerts(new Map<Id, TransactionJournal>(journals).keySet());
        deleteQuietly(journals);
    }

    /**
     * Deletes the record alerts on the journals: an alert blocks its journal's delete
     * (restricted lookup; measured live 264: "associated with the following record
     * alerts"), so a journal with one could never go. Phase 1's rounds leave such a journal,
     * so the run takes the undrained path and this runs before the journal retry; RETRY_TAIL
     * and PHASE_TWO_FIXED_MAX count its query. WhatId and ParentId are polymorphic, so the
     * ids are bound rather than semi-joined.
     */
    private static void deleteJournalAlerts(Set<Id> journalIds) {
        if (journalIds.isEmpty() || !Schema.getGlobalDescribe().containsKey('RecordAlert')) {
            return;
        }
        deleteQuietly(Database.query('SELECT Id FROM RecordAlert WHERE WhatId IN :journalIds OR ParentId IN :journalIds', AccessLevel.SYSTEM_MODE));
    }

    /**
     * Tears down the usage summary graph for an account.
     *
     * Replaces the previous deleteUsageSummaries / deleteUsageLiableSummaries /
     * deleteUsageRatableSummaries trio, which had three defects:
     *
     *  1. UsageEntitlementEntry was never deleted at all. A fully rated
     *     UsageSummary is held by its entitlement entries ("associated with the
     *     following usage entitlement entries"), so any account whose usage
     *     reached LiableSummaryComplete could not be reset.
     *  2. Each method tried up to nine speculative queries and `break`-ed on the
     *     first non-empty one, so a summary linked by AssetId was left behind
     *     whenever the AccountId query happened to match first. Several of those
     *     object names (UsageLiableSummary, Usage_Ratable_Summary__c,
     *     UsageBillingPolicyItem) do not exist in this release.
     *  3. The fixed delete order cannot work in general: a UsageRatableSummary
     *     cannot be deleted while an associated UsageSummary exists, and some
     *     UsageSummary rows are in turn held by ratable rows.
     *
     * So this alternates the objects and stops when a full round makes no
     * progress, rather than hard-coding an order a future release can invert.
     * SOQL cost is fixed per round instead of growing with the org's history.
     * When the rounds or the query budget run out while rows are still going, it
     * stops the run: the rows removed so far stay removed, and the next run
     * continues.
     *
     * @param accountId The account whose usage summary graph should be removed
     */
    private static void deleteUsageSummaryGraph(Id accountId) {
        Set<Id> assetIds = accountAssetIds;

        // ONE convergent loop over the WHOLE usage graph. The delete constraints
        // are circular, so no fixed order can work:
        //   UsageSummary <-> UsageRatableSummary   (each can hold the other)
        //   UsageEntitlementEntry -> UsageSummary  (an entry holds its summary)
        //   TransactionJournal    -> UsageSummary  (a rated journal is held)
        //   UsageEntitlementBucket parent <-> child (3 levels)
        //   TransactionUsageEntitlement <- bucket
        //   UsageEntitlementAccount     <- TUE
        // Alternate them and stop when a full round makes no progress. Fixed, small
        // SOQL cost per round rather than one that grows with the org's history.
        Boolean queryBudgetSpent = false;
        Integer maxRounds = maxTeardownRoundsForTest != null ? maxTeardownRoundsForTest : MAX_TEARDOWN_ROUNDS;
        for (Integer round = 1; round <= maxRounds; round++) {
            if (Limits.getLimitQueries() - Limits.getQueries() < QUERIES_PER_ROUND + QUERY_RESERVE) {
                queryBudgetSpent = true;
                break;
            }
            roundFound = 0;
            Integer progress = 0;

            progress += drain([
                SELECT Id FROM UsageEntitlementEntry
                WHERE TransactionUsageEntitlement.Account.Id = :accountId WITH SYSTEM_MODE LIMIT :TEARDOWN_BATCH]);
            progress += drain([
                SELECT Id FROM UsageBillingPeriodItem
                WHERE AccountId = :accountId OR AssetId IN :assetIds WITH SYSTEM_MODE LIMIT :TEARDOWN_BATCH]);
            progress += drain([
                SELECT Id FROM UsageSummary
                WHERE AccountId = :accountId OR AssetId IN :assetIds WITH SYSTEM_MODE LIMIT :TEARDOWN_BATCH]);
            progress += drain([
                SELECT Id FROM UsageRatableSummary
                WHERE AccountId = :accountId OR AssetId IN :assetIds WITH SYSTEM_MODE LIMIT :TEARDOWN_BATCH]);
            progress += drain([
                SELECT Id FROM TransactionJournal
                WHERE AccountId = :accountId WITH SYSTEM_MODE LIMIT :TEARDOWN_BATCH]);
            progress += drain([
                SELECT Id FROM UsageEntitlementBucket
                WHERE TransactionUsageEntitlement.Account.Id = :accountId WITH SYSTEM_MODE LIMIT :TEARDOWN_BATCH]);
            progress += drain([
                SELECT Id FROM TransactionUsageEntitlement
                WHERE AccountId = :accountId WITH SYSTEM_MODE LIMIT :TEARDOWN_BATCH]);
            progress += drain([
                SELECT Id FROM UsageEntitlementAccount
                WHERE AccountId = :accountId WITH SYSTEM_MODE LIMIT :TEARDOWN_BATCH]);

            if (progress == 0) {
                usageDrained = roundFound == 0;
                return;
            }
        }
        // Still removing rows when the rounds or the query budget ran out. Not a
        // failure: the rows deleted so far are real progress, and phase 1 keeps them.
        throw new ResetStoppedException(queryBudgetSpent ? QUERY_LIMIT : USAGE_TOO_LARGE);
    }

    private static Integer drain(List<SObject> rows) {
        roundFound += rows.size();
        return deleteQuietly(rows);
    }

    /**
     * Deletes AssetRateCardEntry records for an account's assets.
     *
     * These were never removed, and they block deletion of the design-time
     * RateCardEntry rows they reference -- which is why reloading qb-rates
     * against an org with live assets inserts a second, Draft copy of every
     * entry instead of replacing the Active ones.
     */
    private static void deleteAssetRateCardEntries() {
        if (accountAssetIds.isEmpty()) {
            return;
        }
        deleteQuietly([SELECT Id FROM AssetRateCardEntry WHERE AssetId IN :accountAssetIds WITH SYSTEM_MODE]);
    }

    /**
     * Deletes BillingScheduleGroup records for a given account.
     * These records represent billing schedule groups and can be related to:
     * - Account
     * - BillingSchedules
     *
     * Runs before the orders are deleted: the billing schedules, which go with
     * their group, reference them.
     *
     * @param accountId The ID of the account whose records should be deleted
     */
    private static void deleteBillingScheduleGroups(Id accountId) {
        deleteQuietly([SELECT Id FROM BillingScheduleGroup WHERE BillingAccountId = :accountId WITH SYSTEM_MODE]);
    }

    /**
     * Deletes Contract records for a given account.
     * These records represent contracts and can be related to:
     * - Account
     * - Orders
     * - Assets
     *
     * When preserveContractsWithPrices is true, contracts that have at least one
     * ContractItemPrice (contracted price) child are kept. Because
     * ContractItemPrice.ContractId is a master-detail relationship, a surviving
     * Contract retains its contracted prices automatically — no explicit child
     * handling is required. The binding policies, rate card entries and commitment links
     * bound to a contract go with it, so a kept contract keeps them, with two exceptions:
     * an entry sourced from an asset the run deletes blocks that
     * asset's delete, so the asset step deletes it; and a commitment link whose
     * commitment asset is this account's goes with that asset.
     *
     * @param accountId The ID of the account whose records should be deleted
     * @param preserveContractsWithPrices When true, skip contracts that have
     *        ContractItemPrice children; when false, delete all contracts
     */
    private static void deleteContracts(Id accountId, Boolean preserveContractsWithPrices) {
        List<Contract> contracts = contractsToDelete(accountId, preserveContractsWithPrices);
        if (contracts.isEmpty()) {
            return;
        }
        // BindingObjectId is polymorphic, and a semi-join against it silently
        // matches nothing (see deleteUsageResourcePolicies), so bind the ids.
        Set<Id> contractIds = new Map<Id, Contract>(contracts).keySet();
        deleteUsageResourcePolicies(null, contractIds);
        // A commitment link anchored on a contract blocks its delete (measured live 264:
        // "associated with the following usage commitment asset related objects").
        deleteQuietly([SELECT Id FROM UsageCmtAssetRelatedObj WHERE RelatedObjectId IN :contractIds WITH SYSTEM_MODE]);
        deleteQuietly([SELECT Id FROM BindingObjectRateCardEntry WHERE BindingObjectId IN :contractIds WITH SYSTEM_MODE]);
        deleteAll(contracts);
    }

    /**
     * The contracts the run deletes: every contract of the account, or, with Preserve
     * Contracts with Contracted Prices, those with no ContractItemPrice child.
     */
    private static List<Contract> contractsToDelete(Id accountId, Boolean preserveContractsWithPrices) {
        if (preserveContractsWithPrices && Schema.getGlobalDescribe().containsKey('ContractItemPrice')) {
            // Select only contracts with NO ContractItemPrice children via a
            // semi-join on the master-detail FK. Dynamic SOQL keeps this class
            // deployable on editions where Contract Pricing is unavailable.
            return (List<Contract>) Database.query(
                'SELECT Id FROM Contract WHERE AccountId = :accountId ' +
                'AND Id NOT IN (SELECT ContractId FROM ContractItemPrice)', AccessLevel.SYSTEM_MODE);
        }
        // Without preserve, or without Contract Pricing (where no contract can
        // have a ContractItemPrice child, so none is priced): every contract.
        return [SELECT Id FROM Contract WHERE AccountId = :accountId WITH SYSTEM_MODE];
    }

    /**
     * Deletes ALL records that directly reference assets for the account.
     * This is a comprehensive cleanup method that ensures no records are left
     * that would prevent asset deletion.
     *
     * @param accountId The ID of the account whose asset-referencing records should be deleted
     */
    private static void deleteAllRecordsReferencingAssets(Id accountId) {
        Set<Id> assetIds = accountAssetIds;
        if (assetIds.isEmpty()) {
            return;
        }

        // =================================================================
        // Deletion order (confirmed from org diagnostics):
        //   UAG (UsageSummary) blocks → URS, UEB
        //   URS (UsageRatableSummary) blocks → UEB
        //   UBPI (UsageBillingPeriodItem / liable summaries) blocks → UEB
        //   UEB (UsageEntitlementBucket) blocks → TUE, UEA
        //   TUE, UEA, URS, UAG block → Asset
        //
        // So: UAG → URS → UBPI → UEB (leaf→parent) → TUE → UEA → Asset
        // =================================================================

        Set<Id> allTueIds = new Set<Id>();
        Set<Id> allUeaIds = new Set<Id>();
        if (!usageDrained) {
            // --- 1-3. Summaries the teardown loop could not delete; they block buckets ---
            requireWalkQueries(ASSET_TAIL);
            deleteQuietly([SELECT Id FROM UsageSummary WHERE AccountId = :accountId OR AssetId IN :assetIds WITH SYSTEM_MODE]);
            requireWalkQueries(ASSET_TAIL);
            deleteQuietly([SELECT Id FROM UsageRatableSummary WHERE AssetId IN :assetIds WITH SYSTEM_MODE]);
            requireWalkQueries(ASSET_TAIL);
            deleteQuietly([SELECT Id FROM UsageBillingPeriodItem WHERE AccountId = :accountId OR AssetId IN :assetIds WITH SYSTEM_MODE]);
            requireWalkQueries(ASSET_TAIL);
            allTueIds.addAll(new Map<Id, TransactionUsageEntitlement>(
                [SELECT Id FROM TransactionUsageEntitlement WHERE AccountId = :accountId WITH SYSTEM_MODE]).keySet());
            requireWalkQueries(ASSET_TAIL);
            allUeaIds.addAll(new Map<Id, UsageEntitlementAccount>(
                [SELECT Id FROM UsageEntitlementAccount WHERE AccountId = :accountId WITH SYSTEM_MODE]).keySet());
        }
        // TUEs bound to the assets themselves; the teardown loop only follows the account.
        requireWalkQueries(ASSET_TAIL);
        allTueIds.addAll(new Map<Id, TransactionUsageEntitlement>([
            SELECT Id FROM TransactionUsageEntitlement
            WHERE AssetId IN :assetIds OR GrantBindingTargetId IN :assetIds
            WITH SYSTEM_MODE
        ]).keySet());

        // --- 4. Delete UsageEntitlementBuckets (UEB) — blocks TUE and UEA ---
        Set<Id> bucketSearchIds = new Set<Id>(allTueIds);
        bucketSearchIds.addAll(allUeaIds);
        Set<Id> allBucketIds = new Set<Id>();
        if (!bucketSearchIds.isEmpty()) {
            // The tree under those entitlements, level by level. A bucket holding an
            // entitlement outside allTueIds (another account's), and the buckets above
            // it, stay.
            Map<Id, UsageEntitlementBucket> tree = loadBucketTree(bucketSearchIds, allTueIds, ASSET_TAIL);
            keepForeignBuckets(tree, allTueIds);
            allBucketIds.addAll(tree.keySet());
        }

        // Multi-pass bucket deletion (handles nested parent-child hierarchy)
        Integer before = allBucketIds.size();
        while (!allBucketIds.isEmpty()) {
            requireWalkQueries(ASSET_TAIL);
            List<UsageEntitlementBucket> toDelete = [SELECT Id FROM UsageEntitlementBucket WHERE Id IN :allBucketIds WITH SYSTEM_MODE];
            if (toDelete.isEmpty()) {
                break;
            }
            allBucketIds.removeAll(deleteRows(toDelete, false));
            // Break if no progress was made to avoid infinite loop
            if (allBucketIds.size() == before) {
                break;
            }
            before = allBucketIds.size();
        }

        // --- 5. Delete TUEs ---
        if (!allTueIds.isEmpty()) {
            requireWalkQueries(ASSET_TAIL);
            deleteQuietly([SELECT Id FROM TransactionUsageEntitlement WHERE Id IN :allTueIds WITH SYSTEM_MODE]);
        }

        // --- 6. Delete UEAs ---
        if (!allUeaIds.isEmpty()) {
            requireWalkQueries(ASSET_TAIL);
            deleteQuietly([SELECT Id FROM UsageEntitlementAccount WHERE Id IN :allUeaIds WITH SYSTEM_MODE]);
        }

        // --- 7. Delete other asset references (WorkOrder, Case) ---
        deleteOtherAssetReferences(assetIds);
    }

    /**
     * Deletes the work orders and cases that reference the assets. Both are queried
     * dynamically, so the class still deploys to an org without them, and an object
     * without AssetId is skipped. Only the query can tell: live 264, Case.AssetId was
     * missing from the org, yet this class's describe still listed it. ServiceContract
     * has no AssetId -- asset coverage lives on ContractLineItem -- so it is not queried.
     */
    private static void deleteOtherAssetReferences(Set<Id> assetIds) {
        Map<String, Schema.SObjectType> types = Schema.getGlobalDescribe();
        for (String objectName : new List<String>{ 'WorkOrder', 'Case' }) {
            if (!types.containsKey(objectName)) {
                continue;
            }
            requireQueries(1);
            List<SObject> referencing;
            try {
                referencing = Database.query('SELECT Id FROM ' + objectName + ' WHERE AssetId IN :assetIds', AccessLevel.SYSTEM_MODE);
            } catch (QueryException e) {
                if (!e.getMessage().contains('No such column')) {
                    throw e;
                }
                continue;
            }
            deleteQuietly(referencing);
        }
    }

    /**
     * Deletes the account's assets and their relationships.
     */
    private static void deleteAssets() {
        if (accountAssetIds.isEmpty()) {
            return;
        }
        deleteAll([SELECT Id FROM AssetRelationship WHERE AssetId IN :accountAssetIds WITH SYSTEM_MODE]);
        deleteAll([SELECT Id FROM Asset WHERE Id IN :accountAssetIds WITH SYSTEM_MODE]);
    }

    /**
     * Deletes FulfillmentLineSourceRel records for a given account.
     * These records establish relationships between:
     * - FulfillmentOrderLineItems and OrderItems
     * - FulfillmentOrderLineItems and other FulfillmentOrderLineItems
     *
     * This method must be called before deleting FulfillmentOrderLineItems
     * to maintain referential integrity.
     *
     * @param orderData The OrderData object containing pre-queried information
     */
    private static void deleteFulfillmentLineSourceRel(OrderData orderData) {
        deleteQuietly(orderData.fulfillmentLineSourceRels);
    }

    /**
     * Deletes FulfillmentStepSource records for a given account.
     * These records establish relationships between:
     * - FulfillmentSteps and OrderItems
     * - FulfillmentSteps and other FulfillmentSteps
     *
     * This method must be called before deleting FulfillmentSteps
     * to maintain referential integrity.
     *
     * @param orderData The OrderData object containing pre-queried information
     */
    private static void deleteFulfillmentStepSource(OrderData orderData) {
        deleteQuietly([
            SELECT Id
            FROM FulfillmentStepSource
            WHERE StepId IN :orderData.fulfillmentStepIds
            OR SourceLineItemId IN :orderData.orderItemIds
            WITH SYSTEM_MODE
        ]);
    }

    /**
     * Deletes FulfillmentOrderLineItem records for a given account.
     * These records represent line items in FulfillmentOrders and can be related to:
     * - FulfillmentOrders
     * - FulfillmentAssets
     *
     * This method must be called after deleting FulfillmentLineSourceRel records
     * but before deleting FulfillmentOrders to maintain referential integrity.
     *
     * @param orderData The OrderData object containing pre-queried information
     */
    private static void deleteFulfillmentOrderLineItem(OrderData orderData) {
        deleteQuietly(orderData.fulfillmentOrderLineItems);
    }

    /**
     * Deletes FulfillmentOrder records for a given account.
     * These records represent fulfillment orders and can be related to:
     * - Orders
     * - Invoices
     * - OrderSummaries
     *
     * This method must be called after deleting FulfillmentOrderLineItems
     * but before deleting FulfillmentPlans to maintain referential integrity.
     *
     * @param orderData The OrderData object containing pre-queried information
     */
    private static void deleteFulfillmentOrder(OrderData orderData) {
        deleteQuietly(orderData.fulfillmentOrders);
    }

    /**
     * Deletes FulfillmentPlan records for a given account.
     * These records represent fulfillment plans and can be related to:
     * - Orders (SourceType = 'StandardOrder')
     * - OrderItems (SourceType = 'OrderItem')
     *
     * This method must be called after deleting FulfillmentOrders
     * to maintain referential integrity.
     *
     * @param orderData The OrderData object containing pre-queried information
     */
    private static void deleteFulfillmentPlan(OrderData orderData) {
        deleteQuietly(orderData.fulfillmentPlans);
    }

    /**
     * Deletes FulfillmentAsset records for a given account.
     * These records represent fulfillment assets and are directly related to:
     * - Account
     *
     * This method must be called after deleting FulfillmentOrderLineItems
     * to maintain referential integrity.
     *
     * @param orderData The OrderData object containing pre-queried information
     */
    private static void deleteFulfillmentAsset(OrderData orderData) {
        deleteQuietly(orderData.fulfillmentAssets);
    }

    /**
     * Deletes AssetFulfillmentDecomp records for a given account.
     * These records represent asset fulfillment decompositions and can be related to:
     * - FulfillmentAssets (as source or target)
     *
     * This method must be called before deleting FulfillmentAssets
     * to maintain referential integrity.
     *
     * @param orderData The OrderData object containing pre-queried information
     */
    private static void deleteAssetFulfillmentDecomp(OrderData orderData) {
        deleteQuietly([
            SELECT Id
            FROM AssetFulfillmentDecomp
            WHERE FulfillmentSourceAssetId IN :orderData.fulfillmentAssetIds
            OR FulfillmentTargetAssetId IN :orderData.fulfillmentAssetIds
            WITH SYSTEM_MODE
        ]);
    }

    /**
     * Deletes the BindingObjUsageRsrcPlcy records bound to the account (when accountId
     * is not null) and to the given contracts or assets, in one delete. Phase 1 passes
     * the account alone; phase 2 passes the contracts it deletes (deleteContracts) and
     * the assets (the asset step, with the account again). A contract the run keeps
     * keeps its policies, and so does a contract or asset a phase 2 rollback restores.
     */
    private static void deleteUsageResourcePolicies(Id accountId, Set<Id> boundTo) {
        Map<Id, BindingObjUsageRsrcPlcy> policies = new Map<Id, BindingObjUsageRsrcPlcy>();
        if (accountId != null) {
            policies.putAll([SELECT Id FROM BindingObjUsageRsrcPlcy WHERE BindingObjectId = :accountId WITH SYSTEM_MODE]);
        }
        // BindingObjectId is POLYMORPHIC (Account / Asset / BindingObjectCustomExt /
        // Contract). A semi-join against a polymorphic lookup does not resolve --
        // it silently matches nothing, which is why asset deletion kept failing with
        // "associated with the following binding object usage resource policies"
        // even though this method reported success. Bind the materialised ids.
        if (!boundTo.isEmpty()) {
            policies.putAll([SELECT Id FROM BindingObjUsageRsrcPlcy WHERE BindingObjectId IN :boundTo WITH SYSTEM_MODE]);
        }
        deleteQuietly(policies.values());
    }

    /**
     * Deletes the BindingObjectRateCardEntry records bound to the Account itself.
     * Those bound to a contract are deleted with the contract (deleteContracts),
     * so contracts the reset keeps keep their rate card entries, except one sourced from
     * an asset the reset deletes: it blocks the asset's delete, so the
     * asset step deletes it too.
     */
    private static void deleteBindingObjRateCardEntries(Id accountId) {
        deleteQuietly([SELECT Id FROM BindingObjectRateCardEntry WHERE BindingObjectId = :accountId WITH SYSTEM_MODE]);
    }
}
