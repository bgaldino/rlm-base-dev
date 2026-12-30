/**
 * Invocable for "Set Up Quote" flow: create or modify quote, set Large Deal,
 * create top-level + nested groups (max 5 levels), add products per group (the RLM_DemoProductCodes rotation).
 * Modify + empty hierarchyJson parents + csvImportLineItemsJson: add CSV lines only (no QuoteLineGroup; flat QuoteLineItems).
 */
public with sharing class RLM_SetUpQuoteInvocable {

    private static final Integer MAX_TOP_LEVEL = 20;
    private static final Integer MAX_NESTED_PER_TOP = 10;

    private static final Map<String, String> PRICING_TERM_TO_BILLING_FREQUENCY = new Map<String, String>{
        'Months' => 'Monthly', 'Annual' => 'Annual', 'Quarterly' => 'Quarterly', 'Semi-Annual' => 'Semi-Annual', 'Weekly' => 'Weekly'
    };

    public class Input {
        @InvocableVariable(required=true label='Create new quote (true) or modify existing (false)')
        public Boolean isCreate;
        @InvocableVariable(label='Existing Quote Id (for modify)')
        public String quoteId;
        @InvocableVariable(label='New quote name (for create)')
        public String newQuoteName;
        @InvocableVariable(label='Mark as Large Deal')
        public Boolean largeDeal;
        // Tree structure (new flow): parent names, subgroup names per parent (CSV each), product counts per parent (CSV: parent then subgroups)
        @InvocableVariable(label='Parent group names (use for new parent/subgroup flow)')
        public List<String> parentGroupNames;
        @InvocableVariable(label='Subgroup names per parent (comma-separated per parent; same order as parent group names)')
        public List<String> subgroupNamesPerParent;
        @InvocableVariable(label='Product counts per parent (comma-separated: parent count then each subgroup; same order as parents)')
        public List<String> productCountsPerParent;
        // LWC hierarchy (5-level tree + counts)
        @InvocableVariable(label='Hierarchy JSON (from LWC: { parents: [ { name, path, children: [...] } ] }). Use {"parents":[]} when modifying a quote with csvImportLineItemsJson only (no QuoteLineGroup rows; flat lines).')
        public String hierarchyJson;
        @InvocableVariable(label='Product counts JSON (from LWC: { "0": 2, "0-0": 1, ... })')
        public String productCountsJson;
        @InvocableVariable(label='Ungrouped product count (quote-level lines, no QuoteLineGroup)')
        public Integer ungroupedProductCount;
        @InvocableVariable(label='Product set mode for count-based setup quote paths')
        public String productSetMode;
        /** A certified Favorite whose price book and currency a new quote takes. */
        @InvocableVariable(label='Favorite Developer Name for certified quote context')
        public String favoriteDeveloperName;
        /** CSV import: JSON array of { "path": "0-0", "productIdentifier": "QB-NETSECURE-10G", "quantity": 2 }. When set, used instead of productCountsJson (resolve by ProductCode then Name; PBE order OneTime→Evergreen→TermDefined; a row whose product has no active entry in the standard price book is refused). Rows that carry "portableVersion": 2 or 3 and the selling model columns are resolved exactly and refused when they do not match (see the bundle README). */
        @InvocableVariable(label='CSV import line items JSON (array of path, productIdentifier, quantity)')
        public String csvImportLineItemsJson;
        /**
         * Rows a caller adds in a later call, after this one creates the quote. Checked before anything
         * is written, by the rules that add applies, and never added by this call. Not a Flow input.
         */
        public String planCsvImportLineItemsJson;
        /** Repeat-buy lines a caller adds in a later call, after this one creates the quote. Checked first, never added here. Not a Flow input. */
        public String planRepeatBuyAssignmentsJson;
        /** When modifying: JSON array of QuoteLineGroup Ids to delete (group + descendants + line items). */
        @InvocableVariable(label='Group IDs to delete (modify only; JSON array of QuoteLineGroup Ids)')
        public String groupsToDeleteJson;
        /** When modifying: JSON object { "groupId": "newName", ... } to rename groups. */
        @InvocableVariable(label='Group renames (modify only; JSON object groupId -> new name)')
        public String groupRenamesJson;
        /** When modifying: JSON array [ { "parentGroupId", "name", "tempId" }, ... ] for new subgroups under existing. */
        @InvocableVariable(label='New subgroups under existing (modify only; JSON array)')
        public String newSubgroupsJson;
        /** When modifying: JSON object { "groupId": count, "tempId": count, ... } for existing groups and new subgroups. */
        @InvocableVariable(label='Product counts for existing groups (modify only; JSON object)')
        public String existingGroupCountsJson;
        /** Repeat-buy assignment payload (create previous-quotes mode). */
        @InvocableVariable(label='Repeat-buy line assignments JSON')
        public String repeatBuyAssignmentsJson;
        /** Repeat-buy selected account id; used to set target quote account linkage. */
        @InvocableVariable(label='Repeat-buy account Id')
        public String repeatBuyAccountId;
        /** Account action context; used to link newly created quotes to the source Account. */
        @InvocableVariable(label='Quote Account Id')
        public String quoteAccountId;
        // Legacy flat structure (old flow)
        @InvocableVariable(label='Number of top-level groups (legacy)')
        public Integer numTopLevel;
        @InvocableVariable(label='Number of nested groups under each top-level (legacy)')
        public Integer numNestedPerTop;
        @InvocableVariable(label='Product counts per group comma-separated (legacy)')
        public String productCountsCSV;
        /** When true, PST skips configuration so groups and line items persist even if org configuration (e.g. CPQ) would fail. Use for CSV import when you see "Configuration failed" and no QLIs. */
        @InvocableVariable(label='Skip configuration (PST)')
        public Boolean skipConfiguration;
        /**
         * DeveloperName of a TransactionProcessingType record (e.g. RLM_SUQ_PriceAndTax,
         * RLM_SUQ_SkipPriceAndTax). Selects the pricing/tax/rate permutation for the PST
         * call. Blank or unknown keeps the default: run pricing (Force) and run tax. The
         * name is also stamped on the Quote's TransactionType field for downstream re-pricing.
         */
        @InvocableVariable(label='Transaction Processing Type (DeveloperName)')
        public String transactionType;
    }

    public class Output {
        @InvocableVariable(label='Quote Id')
        public String quoteId;
        @InvocableVariable(label='Success')
        public Boolean success;
        @InvocableVariable(label='Error message')
        public String errorMessage;
        /** When CSV import was used and 0 line items were added (e.g. every row names a group the hierarchy does not have). */
        @InvocableVariable(label='Warning message')
        public String warningMessage;
    }

    @InvocableMethod(label='Set Up Quote' description='Create or modify quote, set Large Deal, create groups and nested groups, add products.')
    public static List<Output> execute(List<Input> inputs) {
        List<Output> results = new List<Output>();
        if (inputs == null || inputs.isEmpty()) {
            results.add(fail(null, 'No input'));
            return results;
        }
        Input in0 = inputs[0];
        Boolean useHier = useHierarchyJsonInput(in0);
        Boolean useTree = useTreeInput(in0);
        try {
            // Before anything is written: a removal that fails after it has landed, or lands while the
            // rest of the plan is refused, leaves the quote half changed.
            if (in0.isCreate != true && isRealEdit(in0.groupsToDeleteJson) && removalCarriesOtherWork(in0)) {
                throw new RLM_SetUpQuoteException(REMOVAL_RUNS_ALONE_MESSAGE);
            }
            List<Integer> csvLinesAddedOut = new List<Integer>();
            String qId;
            if (useHier) qId = runFromHierarchyJson(in0, csvLinesAddedOut);
            else if (useTree) qId = runTree(in0);
            else qId = run(in0);
            Output o = new Output();
            o.quoteId = qId;
            o.success = true;
            o.errorMessage = null;
            if (!csvLinesAddedOut.isEmpty() && csvLinesAddedOut[0] != null && csvLinesAddedOut[0] == 0) {
                o.warningMessage = 'No quote line items were added from the CSV. Check that each row names a product (Product or Bundle Product column) and, in a file of the earlier layout, a group the request has.';
            }
            results.add(o);
        } catch (Exception e) {
            String msg = e.getMessage();
            if (String.isBlank(msg)) msg = e.getTypeName();
            results.add(fail(null, 'Quote creation failed: ' + msg));
        }
        return results;
    }

    @TestVisible
    private static final String REMOVAL_RUNS_ALONE_MESSAGE =
        'A Run that removes groups does nothing else. Run the removal on its own first, then run the rest.';

    /** Whether a request that removes groups asks for anything else too. */
    private static Boolean removalCarriesOtherWork(Input in0) {
        return isRealEdit(in0.csvImportLineItemsJson)
            || isRealEdit(in0.planCsvImportLineItemsJson)
            || isRealEdit(in0.planRepeatBuyAssignmentsJson)
            || isRealEdit(in0.repeatBuyAssignmentsJson)
            || String.isNotBlank(in0.favoriteDeveloperName)
            || isRealEdit(in0.groupRenamesJson)
            || isRealEdit(in0.newSubgroupsJson)
            || isRealEdit(in0.existingGroupCountsJson)
            || isRealEdit(in0.productCountsJson)
            || (in0.ungroupedProductCount != null && in0.ungroupedProductCount > 0)
            || (in0.parentGroupNames != null && !in0.parentGroupNames.isEmpty())
            || hierarchyHasGroups(in0.hierarchyJson);
    }

    private static Boolean hierarchyHasGroups(String hierarchyJson) {
        if (String.isBlank(hierarchyJson)) return false;
        try {
            Object parents = ((Map<String, Object>) JSON.deserializeUntyped(hierarchyJson)).get('parents');
            return parents instanceof List<Object> && !((List<Object>) parents).isEmpty();
        } catch (Exception e) {
            // A hierarchy that cannot be read counts as other work.
            return true;
        }
    }

    /**
     * Aura-enabled entry point for LWC (e.g. Set Up Quote wizard modal).
     * Calls execute() directly so PST runs in Apex context and persists quote/groups/lines.
     * (When invoked via Flow, PST defaults persist to SKIP and the quote is empty.)
     * Pass a JSON object with same keys as Input; returns JSON with quoteId, success, errorMessage.
     */
    @AuraEnabled(cacheable=false)
    public static String runSetUpQuoteFromLWC(String inputJson) {
        if (String.isBlank(inputJson)) {
            return JSON.serialize(new Map<String, Object>{
                'quoteId' => null, 'success' => false, 'errorMessage' => 'No input'
            });
        }
        // Call invocable directly so PST runs in Apex context; when run via Flow, PST defaults
        // persist to SKIP and the quote is empty. Same code path as run-set-up-quote-invocable.apex.
        // Parse inside the try so malformed JSON returns a structured error, not an unhandled exception.
        try {
            Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(inputJson);
            Input in0 = inputFromMap(m);
            List<Output> outs = execute(new List<Input>{ in0 });
            if (outs.isEmpty()) {
                return JSON.serialize(new Map<String, Object>{
                    'quoteId' => null, 'success' => false, 'errorMessage' => 'No output from Set Up Quote'
                });
            }
            Output o = outs[0];
            return JSON.serialize(new Map<String, Object>{
                'quoteId' => o.quoteId, 'success' => o.success != null && o.success, 'errorMessage' => o.errorMessage, 'warningMessage' => o.warningMessage
            });
        } catch (Exception e) {
            String msg = e.getMessage();
            if (String.isBlank(msg)) msg = e.getTypeName();
            return JSON.serialize(new Map<String, Object>{
                'quoteId' => null, 'success' => false, 'errorMessage' => 'Quote creation failed: ' + msg
            });
        }
    }

    @AuraEnabled(cacheable=false)
    public static String getSetUpQuoteUiConfig() {
        Boolean showProductSetSelector = false;
        try {
            RLM_Set_Up_Quote_Settings__c settings = RLM_Set_Up_Quote_Settings__c.getOrgDefaults();
            showProductSetSelector = settings != null && settings.RLM_Show_Product_Set_Selector__c == true;
        } catch (Exception e) {
            showProductSetSelector = false;
        }
        // Selectable pricing/tax permutations for the Set Up Quote wizard. Only the builder's
        // canonical TransactionProcessingType records (the ones shipped in post_large_stx) are
        // offered — an explicit allowlist keeps org-only/test artifacts out of the dropdown.
        List<Map<String, Object>> transactionTypes = new List<Map<String, Object>>();
        try {
            // Filter by the allowlist in SOQL (not post-query in Apex) so only the
            // selectable types are fetched — bounded work even in CPQ-heavy orgs.
            for (TransactionProcessingType t : [
                SELECT DeveloperName, MasterLabel FROM TransactionProcessingType
                WHERE DeveloperName IN :SELECTABLE_TRANSACTION_TYPES
                WITH USER_MODE
                ORDER BY MasterLabel
            ]) {
                transactionTypes.add(new Map<String, Object>{
                    'value' => t.DeveloperName,
                    'label' => String.isNotBlank(t.MasterLabel) ? t.MasterLabel : t.DeveloperName
                });
            }
        } catch (Exception e) {
            // Leave the list empty; the wizard hides the selector when no types are available.
            System.debug(LoggingLevel.WARN, 'RLM_SetUpQuoteInvocable: transaction-type load failed: ' + e.getMessage());
        }
        return JSON.serialize(new Map<String, Object>{
            'showProductSetSelector' => showProductSetSelector,
            'transactionTypes' => transactionTypes,
            'defaultTransactionType' => DEFAULT_TRANSACTION_TYPE
        });
    }

    /** Default permutation the wizard preselects: run pricing and tax (full path). */
    @TestVisible
    private static final String DEFAULT_TRANSACTION_TYPE = 'RLM_SUQ_PriceAndTax';

    /** Canonical permutations shipped in post_large_stx — the only types offered in the wizard. */
    @TestVisible
    private static final Set<String> SELECTABLE_TRANSACTION_TYPES = new Set<String>{
        'RLM_SUQ_PriceAndTax',
        'RLM_SUQ_PriceSkipTax',
        'RLM_SUQ_SkipPriceRunTax',
        'RLM_SUQ_SkipPriceAndTax',
        'RLM_SUQ_PriceTaxFetchRates',
        'RLM_SUQ_PriceTaxStdConfig'
    };

    // A run's first status read asks for a window with sinceMs < 0; it opens this far before now,
    // so a failure from the run's own first moments (the empty quote's create) is counted.
    private static final Long RUN_WINDOW_MARGIN_MS = 10000;

    /**
     * Start of the present run's failure window: null when the caller has none (nothing is
     * counted), now minus the margin for a run's first read (sinceMs < 0), else sinceMs.
     */
    @TestVisible
    private static Datetime failureWindowStart(Long sinceMs, Long nowMs) {
        if (sinceMs == null) return null;
        return Datetime.newInstance(sinceMs < 0 ? nowMs - RUN_WINDOW_MARGIN_MS : sinceMs);
    }

    /**
     * Lightweight polling endpoint for the LWC Large Deal two-step path.
     * Large Deal PST hydration can report success before groups/lines are query-visible.
     * Failed background jobs and error-log rows are counted only when they are newer than
     * sinceMs (epoch milliseconds, the present run's start on the server clock). With no
     * sinceMs the two counts are 0: an earlier failed run must not refuse a later one. The
     * server's own clock comes back as serverNowMs for the caller to build that start from.
     */
    @AuraEnabled(cacheable=false)
    public static String getSetUpQuoteStatus(String quoteId, Long sinceMs) {
        if (String.isBlank(quoteId)) {
            return JSON.serialize(new Map<String, Object>{
                'success' => false,
                'errorMessage' => 'Quote Id is required'
            });
        }
        try {
            Id qId = Id.valueOf(quoteId);
            Quote q = [
                SELECT Id, Name, IsLargeDeal, LineItemCount, CalculationStatus
                FROM Quote
                WHERE Id = :qId
                WITH USER_MODE
                LIMIT 1
            ];
            Integer groupCount = [SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :qId WITH USER_MODE];
            Integer qliCount = [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :qId WITH USER_MODE];
            Datetime since = failureWindowStart(sinceMs, Datetime.now().getTime());
            Integer errorCount = since == null ? 0 : [
                SELECT COUNT() FROM RevenueTransactionErrorLog
                WHERE PrimaryRecordId = :qId AND CreatedDate >= :since
                WITH USER_MODE
            ];
            // Scope pending async strictly to this quote. PST trackers carry the quote
            // in ReferenceEntityId (the failedAsyncCount query below relies on the same),
            // so a broader CreatedById/JobType clause only risks counting unrelated PST
            // jobs from the user's other transactions and hanging the poller.
            // AsyncOperationTracker cannot be created in a test, so these two status
            // lists have no unit test.
            Integer pendingAsyncCount = [
                SELECT COUNT()
                FROM AsyncOperationTracker
                WHERE ReferenceEntityId = :qId
                AND Status NOT IN ('Completed', 'CompletedWithFailures', 'Failed', 'Failure', 'Canceled', 'Cancelled')
                WITH USER_MODE
            ];
            Integer failedAsyncCount = since == null ? 0 : [
                SELECT COUNT()
                FROM AsyncOperationTracker
                WHERE ReferenceEntityId = :qId
                AND Status IN ('CompletedWithFailures', 'Failed', 'Failure', 'Canceled', 'Cancelled')
                AND LastModifiedDate >= :since
                WITH USER_MODE
            ];
            return JSON.serialize(new Map<String, Object>{
                'success' => true,
                'quoteId' => String.valueOf(q.Id),
                'name' => q.Name,
                'isLargeDeal' => q.IsLargeDeal,
                'lineItemCount' => q.LineItemCount,
                'calculationStatus' => q.CalculationStatus,
                'groupCount' => groupCount,
                'qliCount' => qliCount,
                'revenueErrorCount' => errorCount,
                'pendingAsyncCount' => pendingAsyncCount,
                'failedAsyncCount' => failedAsyncCount,
                // Another Set Up Quote run on this quote is Queued or Waiting: the builder reads
                // it before removing groups, so a refused run does not follow the removal.
                'activeRun' => RLM_SetUpQuoteRunStore.hasActiveRun(qId),
                'serverNowMs' => Datetime.now().getTime()
            });
        } catch (Exception e) {
            String msg = e.getMessage();
            if (String.isBlank(msg)) msg = e.getTypeName();
            return JSON.serialize(new Map<String, Object>{
                'success' => false,
                'quoteId' => quoteId,
                'errorMessage' => msg
            });
        }
    }

    /**
     * Returns a list of quotes for the Modify flow: Id, Name, QuoteNumber, IsLargeDeal.
     * Used by Set Up Quote wizard to show a dropdown and to hide the Large Deal step when the selected quote already has Large Deal set.
     */
    @AuraEnabled(cacheable=false)
    public static List<Map<String, String>> getQuotesForModify() {
        List<Map<String, String>> options = new List<Map<String, String>>();
        for (Quote q : [SELECT Id, Name, QuoteNumber, IsLargeDeal FROM Quote WITH USER_MODE ORDER BY LastModifiedDate DESC LIMIT 100]) {
            Map<String, String> opt = new Map<String, String>();
            opt.put('value', q.Id);
            opt.put('label', (String.isNotBlank(q.Name) ? q.Name : q.QuoteNumber) + ' (' + q.QuoteNumber + ')');
            opt.put('isLargeDeal', q.IsLargeDeal == true ? 'true' : 'false');
            options.add(opt);
        }
        return options;
    }

    @AuraEnabled(cacheable=false)
    public static String detectQuoteProductSetMode(String quoteId) {
        if (String.isBlank(quoteId)) {
            return RLM_SetUpQuoteProductSets.PRODUCT_SET_QUANTUMBIT;
        }
        Set<String> sampleIdentifiers = RLM_SetUpQuoteProductSets.sampleProductIdentifierSet();
        Integer totalLines = 0;
        Integer sampleLines = 0;
        try {
            Id qId = Id.valueOf(quoteId);
            // Aggregate counts avoid materializing every QLI (no 5000-row cap),
            // so detection stays accurate and cheap on large quotes.
            totalLines = [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :qId WITH USER_MODE];
            sampleLines = [
                SELECT COUNT()
                FROM QuoteLineItem
                WHERE QuoteId = :qId
                  AND Product2.ProductCode IN :sampleIdentifiers
                WITH USER_MODE
            ];
        } catch (Exception e) {
            return RLM_SetUpQuoteProductSets.PRODUCT_SET_QUANTUMBIT;
        }
        if (totalLines > 0 && totalLines == sampleLines) {
            return RLM_SetUpQuoteProductSets.PRODUCT_SET_SAMPLE;
        }
        return RLM_SetUpQuoteProductSets.PRODUCT_SET_QUANTUMBIT;
    }

    /**
     * Returns existing quote line group hierarchy for the given quote (modify flow).
     * Structure: { parents: [ { id, name, lineItemCount, children: [ ... ] } ], ungroupedLineItemCount } with root groups first,
     * children by SortOrder; ungroupedLineItemCount counts the lines outside any group.
     */
    @AuraEnabled(cacheable=false)
    public static String getQuoteHierarchy(String quoteId) {
        final String emptyResult = JSON.serialize(new Map<String, Object>{ 'parents' => new List<Object>() });
        if (String.isBlank(quoteId)) return emptyResult;
        Id qId;
        try {
            qId = Id.valueOf(quoteId);
        } catch (Exception e) {
            return emptyResult;
        }
        List<QuoteLineGroup> groups = [SELECT Id, Name, ParentQuoteLineGroupId, SortOrder FROM QuoteLineGroup WHERE QuoteId = :qId WITH USER_MODE ORDER BY ParentQuoteLineGroupId NULLS FIRST, SortOrder NULLS LAST, Name];
        // Count lines per group with a server-side aggregate. This avoids loading
        // every QuoteLineItem into heap and the 50k-query-row limit, which matters
        // for the large-sales-transaction quotes this feature targets.
        // Lines outside any group come back under a null group, so a caller can count the
        // whole quote from this read.
        Map<Id, Integer> lineCountByGroup = new Map<Id, Integer>();
        Integer ungroupedLineItemCount = 0;
        for (AggregateResult ar : [
            SELECT QuoteLineGroupId groupId, COUNT(Id) lineCount
            FROM QuoteLineItem
            WHERE QuoteId = :qId
            WITH USER_MODE
            GROUP BY QuoteLineGroupId
        ]) {
            Id groupId = (Id) ar.get('groupId');
            Integer lineCount = (Integer) ar.get('lineCount');
            if (groupId == null) ungroupedLineItemCount = lineCount;
            else lineCountByGroup.put(groupId, lineCount);
        }
        Map<Id, List<QuoteLineGroup>> childrenByParent = new Map<Id, List<QuoteLineGroup>>();
        List<QuoteLineGroup> roots = new List<QuoteLineGroup>();
        for (QuoteLineGroup g : groups) {
            if (g.ParentQuoteLineGroupId == null) roots.add(g);
            else {
                if (!childrenByParent.containsKey(g.ParentQuoteLineGroupId)) childrenByParent.put(g.ParentQuoteLineGroupId, new List<QuoteLineGroup>());
                childrenByParent.get(g.ParentQuoteLineGroupId).add(g);
            }
        }
        List<Object> parentNodes = new List<Object>();
        for (QuoteLineGroup g : roots) parentNodes.add(buildGroupNode(g, childrenByParent, lineCountByGroup));
        return JSON.serialize(new Map<String, Object>{ 'parents' => parentNodes, 'ungroupedLineItemCount' => ungroupedLineItemCount });
    }

    private static Map<String, Object> buildGroupNode(QuoteLineGroup g, Map<Id, List<QuoteLineGroup>> childrenByParent, Map<Id, Integer> lineCountByGroup) {
        Map<String, Object> node = new Map<String, Object>();
        node.put('id', g.Id);
        node.put('name', String.isNotBlank(g.Name) ? g.Name : ('Group ' + g.Id));
        node.put('lineItemCount', lineCountByGroup.containsKey(g.Id) ? lineCountByGroup.get(g.Id) : 0);
        List<Object> childList = new List<Object>();
        if (childrenByParent.containsKey(g.Id)) {
            for (QuoteLineGroup c : childrenByParent.get(g.Id)) childList.add(buildGroupNode(c, childrenByParent, lineCountByGroup));
        }
        node.put('children', childList);
        return node;
    }

    /**
     * Deletes the given quote line groups (and all their descendants and line items),
     * restricted to groups that belong to the specified quote.
     * The quoteId ownership check prevents accidental cross-quote deletes caused by
     * stale UI state or crafted payloads.
     */
    private static void deleteQuoteLineGroups(String quoteId, String groupsToDeleteJson) {
        if (String.isBlank(quoteId) || String.isBlank(groupsToDeleteJson)) return;
        List<Object> arr;
        try {
            arr = (List<Object>) JSON.deserializeUntyped(groupsToDeleteJson);
        } catch (Exception e) {
            return; // malformed JSON — nothing to delete
        }
        Set<Id> candidateIds = new Set<Id>();
        for (Object o : arr) {
            if (o == null || String.isBlank(String.valueOf(o))) continue;
            try {
                candidateIds.add(Id.valueOf(String.valueOf(o)));
            } catch (Exception e) {
                continue; // skip individual invalid Id — don't abort the whole operation
            }
        }
        if (candidateIds.isEmpty()) return;
        // Ownership guard: only expand groups that actually belong to this quote
        Id qId = Id.valueOf(quoteId);
        Set<Id> rootIds = new Set<Id>();
        for (QuoteLineGroup g : [SELECT Id FROM QuoteLineGroup WHERE Id IN :candidateIds AND QuoteId = :qId WITH USER_MODE]) {
            rootIds.add(g.Id);
        }
        if (rootIds.isEmpty()) return;
        Set<Id> allGroupIds = new Set<Id>(rootIds);
        // Frontier-based BFS: only query newly discovered children each iteration
        Set<Id> frontier = new Set<Id>(rootIds);
        while (!frontier.isEmpty()) {
            Set<Id> nextFrontier = new Set<Id>();
            for (QuoteLineGroup g : [SELECT Id, ParentQuoteLineGroupId FROM QuoteLineGroup WHERE ParentQuoteLineGroupId IN :frontier AND QuoteId = :qId WITH USER_MODE]) {
                if (!allGroupIds.contains(g.Id)) {
                    allGroupIds.add(g.Id);
                    nextFrontier.add(g.Id);
                }
            }
            frontier = nextFrontier;
        }
        // A background run adds lines to this quote after the page has gone; deleting groups under it
        // would remove what it has just added. Lock the quote, as creating a run does, and refuse.
        // Background batches never carry a delete, so this only ever stops a direct one.
        // System mode: the lock must hold whatever the user's field access, and it reads only the Id. The
        // quote's groups are read in user mode below.
        List<Quote> lockedQuote = [SELECT Id FROM Quote WHERE Id = :qId WITH SYSTEM_MODE LIMIT 1 FOR UPDATE];
        if (RLM_SetUpQuoteRunStore.hasActiveRun(qId)) {
            throw new RLM_SetUpQuoteException(RLM_SetUpQuoteRunStore.ACTIVE_RUN_MESSAGE);
        }
        List<QuoteLineItem> toDeleteItems = [SELECT Id FROM QuoteLineItem WHERE QuoteLineGroupId IN :allGroupIds AND QuoteId = :qId WITH USER_MODE];
        markGroupEditWrite();
        if (!toDeleteItems.isEmpty()) delete as user toDeleteItems;
        List<QuoteLineGroup> toDeleteGroups = [SELECT Id, ParentQuoteLineGroupId FROM QuoteLineGroup WHERE Id IN :allGroupIds WITH USER_MODE];
        Map<Id, QuoteLineGroup> groupById = new Map<Id, QuoteLineGroup>(toDeleteGroups);
        Set<Id> remaining = new Set<Id>(allGroupIds);
        // Peel leaves level-by-level into a children-first list, then delete
        // once after the loop — no SOQL or DML inside the loop. Children-first
        // order keeps the self-referential ParentQuoteLineGroupId valid.
        List<QuoteLineGroup> orderedDeletes = new List<QuoteLineGroup>();
        while (!remaining.isEmpty()) {
            Set<Id> parentIdsInRemaining = new Set<Id>();
            for (QuoteLineGroup g : toDeleteGroups) {
                if (remaining.contains(g.Id) && g.ParentQuoteLineGroupId != null && remaining.contains(g.ParentQuoteLineGroupId)) parentIdsInRemaining.add(g.ParentQuoteLineGroupId);
            }
            List<Id> leafIds = new List<Id>();
            for (Id gid : remaining) if (!parentIdsInRemaining.contains(gid)) leafIds.add(gid);
            if (leafIds.isEmpty()) break;
            for (Id gid : leafIds) {
                if (groupById.containsKey(gid)) orderedDeletes.add(groupById.get(gid));
                remaining.remove(gid);
            }
        }
        if (!orderedDeletes.isEmpty()) delete as user orderedDeletes;
    }

    private static void applyGroupRenames(String quoteId, String groupRenamesJson) {
        if (String.isBlank(quoteId) || String.isBlank(groupRenamesJson)) return;
        Id qId = Id.valueOf(quoteId);
        Map<String, Object> m = (Map<String, Object>) JSON.deserializeUntyped(groupRenamesJson);
        // Build a map of requested Id -> new name, filtering out blank values
        Map<Id, String> requestedNamesByGroupId = new Map<Id, String>();
        for (String k : m.keySet()) {
            Object v = m.get(k);
            if (v == null || String.isBlank(String.valueOf(v))) continue;
            String newName = String.valueOf(v).trim();
            if (String.isBlank(newName)) continue;
            try { requestedNamesByGroupId.put(Id.valueOf(k), newName); } catch (Exception e) { continue; }
        }
        if (requestedNamesByGroupId.isEmpty()) return;
        // Ownership guard: only rename groups that actually belong to this quote
        List<QuoteLineGroup> toUpdate = new List<QuoteLineGroup>();
        for (QuoteLineGroup g : [
            SELECT Id
            FROM QuoteLineGroup
            WHERE Id IN :requestedNamesByGroupId.keySet()
              AND QuoteId = :qId
            WITH USER_MODE
        ]) {
            toUpdate.add(new QuoteLineGroup(Id = g.Id, Name = requestedNamesByGroupId.get(g.Id)));
        }
        if (toUpdate.isEmpty()) return;
        markGroupEditWrite();
        update as user toUpdate;
    }

    /** Returns map tempId -> new QuoteLineGroup Id. Processes in dependency order so parents (existing Id or tempId) are created before children. */
    private static Map<String, Id> createNewSubgroupsUnderExisting(String quoteId, String newSubgroupsJson) {
        if (String.isBlank(quoteId) || String.isBlank(newSubgroupsJson)) return new Map<String, Id>();
        List<Object> raw = (List<Object>) JSON.deserializeUntyped(newSubgroupsJson);
        if (raw.isEmpty()) return new Map<String, Id>();
        Id qId = Id.valueOf(quoteId);
        // Pre-compute the set of group Ids that belong to this quote — used to validate
        // real (non-tempId) parentGroupId values and prevent cross-quote subgroup creation.
        Set<Id> validGroupIdsForQuote = new Set<Id>();
        Map<Id, Integer> nextSortOrderByParent = new Map<Id, Integer>();
        for (QuoteLineGroup g : [SELECT Id, ParentQuoteLineGroupId, SortOrder FROM QuoteLineGroup WHERE QuoteId = :qId WITH USER_MODE]) {
            validGroupIdsForQuote.add(g.Id);
            if (g.ParentQuoteLineGroupId != null) {
                Id p = g.ParentQuoteLineGroupId;
                Integer so = g.SortOrder != null ? Integer.valueOf(String.valueOf(g.SortOrder)) : 0;
                nextSortOrderByParent.put(p, nextSortOrderByParent.containsKey(p) ? Math.max(nextSortOrderByParent.get(p), so) : so);
            }
        }
        List<Map<String, Object>> items = new List<Map<String, Object>>();
        for (Object o : raw) {
            Map<String, Object> item = (Map<String, Object>) o;
            String parentIdStr = item.containsKey('parentGroupId') ? String.valueOf(item.get('parentGroupId')) : null;
            String nameStr = item.containsKey('name') ? String.valueOf(item.get('name')).trim() : null;
            if (String.isBlank(parentIdStr) || String.isBlank(nameStr)) continue;
            items.add(item);
        }
        Map<String, Id> tempIdToNewId = new Map<String, Id>();
        Set<Integer> created = new Set<Integer>();
        while (created.size() < items.size()) {
            // Collect every item whose parent is already resolved, then insert
            // the whole pass in one DML (no insert in a loop). A child whose
            // parent is a new group created in THIS pass is deferred to the next
            // pass; the loop converges in tree-depth passes.
            List<QuoteLineGroup> toInsert = new List<QuoteLineGroup>();
            List<Integer> insertItemIdx = new List<Integer>();
            List<String> insertTempIds = new List<String>();
            for (Integer i = 0; i < items.size(); i++) {
                if (created.contains(i)) continue;
                Map<String, Object> item = items[i];
                String parentIdStr = String.valueOf(item.get('parentGroupId'));
                String nameStr = String.valueOf(item.get('name')).trim();
                String tempId = item.containsKey('tempId') ? String.valueOf(item.get('tempId')) : null;
                Id parentId = null;
                if (parentIdStr.length() == 15 || parentIdStr.length() == 18) {
                    try { parentId = Id.valueOf(parentIdStr); } catch (Exception e) { continue; }
                    // Ownership guard: reject real parentIds not belonging to this quote
                    if (!validGroupIdsForQuote.contains(parentId)) continue;
                } else if (tempIdToNewId.containsKey(parentIdStr)) {
                    parentId = tempIdToNewId.get(parentIdStr);
                } else continue;
                Integer nextSo = (nextSortOrderByParent.containsKey(parentId) ? nextSortOrderByParent.get(parentId) : 0) + 1;
                nextSortOrderByParent.put(parentId, nextSo);
                toInsert.add(new QuoteLineGroup(QuoteId = qId, ParentQuoteLineGroupId = parentId, Name = nameStr, SortOrder = nextSo));
                insertItemIdx.add(i);
                insertTempIds.add(tempId);
            }
            if (toInsert.isEmpty()) break; // no resolvable item this pass — stop
            markGroupEditWrite();
            insert as user toInsert;
            for (Integer j = 0; j < toInsert.size(); j++) {
                Id newId = toInsert[j].Id;
                validGroupIdsForQuote.add(newId); // allow as a parent in later passes
                String tId = insertTempIds[j];
                if (String.isNotBlank(tId)) tempIdToNewId.put(tId, newId);
                nextSortOrderByParent.put(newId, 0);
                created.add(insertItemIdx[j]);
            }
        }
        return tempIdToNewId;
    }

    private static Map<Id, Integer> parseExistingGroupCounts(String existingGroupCountsJson, Map<String, Id> tempIdToNewGroupId) {
        Map<String, Object> m;
        try {
            m = (Map<String, Object>) JSON.deserializeUntyped(existingGroupCountsJson);
        } catch (Exception e) {
            // Mirror the productCountsJson guard: fail loudly with an actionable message
            // instead of an opaque deserialization error.
            throw new RLM_SetUpQuoteException('Invalid existing group counts JSON: ' + e.getMessage());
        }
        if (m == null) {
            throw new RLM_SetUpQuoteException('Invalid existing group counts JSON: payload was null.');
        }
        Map<Id, Integer> groupIdToCount = new Map<Id, Integer>();
        for (String k : m.keySet()) {
            Object v = m.get(k);
            Integer count = RLM_SetUpQuoteProductSets.parseNonNegativeInteger(v);
            Id gid = null;
            if (tempIdToNewGroupId != null && tempIdToNewGroupId.containsKey(k)) gid = tempIdToNewGroupId.get(k);
            else try { gid = Id.valueOf(k); } catch (Exception e) { continue; }
            groupIdToCount.put(gid, count);
        }
        return groupIdToCount;
    }

    /** Ownership guard: returns only the entries whose group Id belongs to the given quote. */
    private static Map<Id, Integer> filterGroupCountsToQuote(String quoteId, Map<Id, Integer> groupIdToCount) {
        if (groupIdToCount == null || groupIdToCount.isEmpty() || String.isBlank(quoteId)) return new Map<Id, Integer>();
        Id qId;
        try {
            qId = Id.valueOf(quoteId);
        } catch (Exception e) {
            return new Map<Id, Integer>();
        }
        Set<Id> requestedGroupIds = new Set<Id>(groupIdToCount.keySet());
        Map<Id, Integer> filtered = new Map<Id, Integer>();
        for (QuoteLineGroup qlg : [SELECT Id FROM QuoteLineGroup WHERE QuoteId = :qId AND Id IN :requestedGroupIds WITH USER_MODE]) {
            if (groupIdToCount.containsKey(qlg.Id)) filtered.put(qlg.Id, groupIdToCount.get(qlg.Id));
        }
        return filtered;
    }

    private static void appendExistingGroupCounts(String quoteId, String existingGroupCountsJson, Map<String, Id> tempIdToNewGroupId) {
        if (String.isBlank(quoteId) || String.isBlank(existingGroupCountsJson)) return;
        Map<Id, Integer> groupIdToCount = parseExistingGroupCounts(existingGroupCountsJson, tempIdToNewGroupId);
        if (groupIdToCount.isEmpty()) return;
        Id pricebook2Id = getStandardPricebookId();
        try {
            Id qLookup = Id.valueOf(quoteId);
            for (Quote rq : [SELECT Pricebook2Id FROM Quote WHERE Id = :qLookup WITH USER_MODE LIMIT 1]) {
                if (rq.Pricebook2Id != null) {
                    pricebook2Id = rq.Pricebook2Id;
                }
            }
        } catch (Exception e) {
            // Keep the standard pricebook fallback when the quote lookup fails.
            System.debug(LoggingLevel.WARN, 'RLM_SetUpQuoteInvocable: quote pricebook lookup failed, keeping standard: ' + e.getMessage());
        }
        List<PricebookEntry> pbes = loadDemoRotationPricebookEntries(pricebook2Id);
        if (pbes.isEmpty()) return;
        Id qId = Id.valueOf(quoteId);
        // Ownership guard: discard any group Ids that don't belong to this quote
        Set<Id> requestedGroupIds = new Set<Id>(groupIdToCount.keySet());
        Set<Id> validGroupIds = new Set<Id>();
        for (QuoteLineGroup qlg : [SELECT Id FROM QuoteLineGroup WHERE QuoteId = :qId AND Id IN :requestedGroupIds WITH USER_MODE]) {
            validGroupIds.add(qlg.Id);
        }
        for (Id gid : new List<Id>(groupIdToCount.keySet())) {
            if (!validGroupIds.contains(gid)) groupIdToCount.remove(gid);
        }
        if (groupIdToCount.isEmpty()) return;
        List<Id> groupIds = new List<Id>(groupIdToCount.keySet());
        // Accumulate items across every group and insert once (no DML in a loop).
        List<QuoteLineItem> allNewItems = new List<QuoteLineItem>();
        for (Id gid : groupIds) {
            Integer count = groupIdToCount.get(gid);
            if (count <= 0) continue;
            for (Integer i = 0; i < count; i++) {
                PricebookEntry pbe = pbes.get(Math.mod(i, pbes.size()));
                QuoteLineItem li = new QuoteLineItem(QuoteId = qId, QuoteLineGroupId = gid, Product2Id = pbe.Product2Id, PricebookEntryId = pbe.Id, Quantity = 1, UnitPrice = pbe.UnitPrice != null ? pbe.UnitPrice : 0);
                if (pbe.ProductSellingModel != null) {
                    String st = String.valueOf(pbe.ProductSellingModel.SellingModelType);
                    String ptu = String.valueOf(pbe.ProductSellingModel.PricingTermUnit);
                    String bf = PRICING_TERM_TO_BILLING_FREQUENCY.get(ptu);
                    // Relative dates (today / +1yr), consistent with subscriptionStartDateIso().
                    if ('TermDefined' == st && String.isNotBlank(bf)) {
                        li.StartDate = Date.today();
                        li.EndDate = Date.today().addYears(1);
                        li.PeriodBoundary = 'Anniversary';
                        li.BillingFrequency = bf;
                    } else if ('Evergreen' == st && String.isNotBlank(bf)) {
                        li.StartDate = Date.today();
                        li.PeriodBoundary = 'Anniversary';
                        li.BillingFrequency = bf;
                    }
                }
                allNewItems.add(li);
            }
        }
        if (!allNewItems.isEmpty()) {
            markGroupEditWrite();
            insert as user allNewItems;
        }
    }

    private static Map<String, Object> buildFlowInputMap(Input in0) {
        Map<String, Object> inputMap = new Map<String, Object>();
        inputMap.put('var_IsCreate', in0.isCreate == true);
        inputMap.put('var_QuoteId', String.isBlank(in0.quoteId) ? null : in0.quoteId);
        inputMap.put('var_NewQuoteName', String.isBlank(in0.newQuoteName) ? null : in0.newQuoteName);
        inputMap.put('var_LargeDeal', in0.largeDeal == true);
        inputMap.put('var_HierarchyJson', String.isBlank(in0.hierarchyJson) ? null : in0.hierarchyJson);
        inputMap.put('var_ProductCountsJson', String.isBlank(in0.productCountsJson) ? null : in0.productCountsJson);
        inputMap.put('var_UngroupedProductCount', in0.ungroupedProductCount);
        inputMap.put('var_ProductSetMode', RLM_SetUpQuoteProductSets.normalizeProductSetMode(in0.productSetMode));
        inputMap.put('var_CsvImportLineItemsJson', String.isBlank(in0.csvImportLineItemsJson) ? null : in0.csvImportLineItemsJson);
        inputMap.put('var_GroupsToDeleteJson', String.isBlank(in0.groupsToDeleteJson) ? null : in0.groupsToDeleteJson);
        inputMap.put('var_GroupRenamesJson', String.isBlank(in0.groupRenamesJson) ? null : in0.groupRenamesJson);
        inputMap.put('var_NewSubgroupsJson', String.isBlank(in0.newSubgroupsJson) ? null : in0.newSubgroupsJson);
        inputMap.put('var_ExistingGroupCountsJson', String.isBlank(in0.existingGroupCountsJson) ? null : in0.existingGroupCountsJson);
        inputMap.put('var_RepeatBuyAssignmentsJson', String.isBlank(in0.repeatBuyAssignmentsJson) ? null : in0.repeatBuyAssignmentsJson);
        inputMap.put('var_RepeatBuyAccountId', String.isBlank(in0.repeatBuyAccountId) ? null : in0.repeatBuyAccountId);
        inputMap.put('var_QuoteAccountId', String.isBlank(in0.quoteAccountId) ? null : in0.quoteAccountId);
        inputMap.put('var_ParentNames', in0.parentGroupNames != null ? in0.parentGroupNames : new List<String>());
        inputMap.put('var_SubgroupCSVPerParent', in0.subgroupNamesPerParent != null ? in0.subgroupNamesPerParent : new List<String>());
        inputMap.put('var_ProductCountsCSVPerParent', in0.productCountsPerParent != null ? in0.productCountsPerParent : new List<String>());
        inputMap.put('var_SkipConfiguration', in0.skipConfiguration == true);
        return inputMap;
    }

    @TestVisible
    private static Input inputFromMap(Map<String, Object> m) {
        Input in0 = new Input();
        in0.isCreate = m.get('isCreate') == true;
        in0.quoteId = (String) m.get('quoteId');
        in0.newQuoteName = (String) m.get('newQuoteName');
        in0.largeDeal = m.get('largeDeal') == true;
        in0.hierarchyJson = (String) m.get('hierarchyJson');
        in0.productCountsJson = (String) m.get('productCountsJson');
        in0.ungroupedProductCount = RLM_SetUpQuoteProductSets.parseNonNegativeInteger(m.get('ungroupedProductCount'));
        in0.productSetMode = (String) m.get('productSetMode');
        in0.favoriteDeveloperName = (String) m.get('favoriteDeveloperName');
        in0.csvImportLineItemsJson = (String) m.get('csvImportLineItemsJson');
        in0.groupsToDeleteJson = (String) m.get('groupsToDeleteJson');
        in0.groupRenamesJson = (String) m.get('groupRenamesJson');
        in0.newSubgroupsJson = (String) m.get('newSubgroupsJson');
        in0.existingGroupCountsJson = (String) m.get('existingGroupCountsJson');
        in0.repeatBuyAssignmentsJson = (String) m.get('repeatBuyAssignmentsJson');
        in0.planCsvImportLineItemsJson = (String) m.get('planCsvImportLineItemsJson');
        in0.planRepeatBuyAssignmentsJson = (String) m.get('planRepeatBuyAssignmentsJson');
        in0.repeatBuyAccountId = (String) m.get('repeatBuyAccountId');
        in0.quoteAccountId = (String) m.get('quoteAccountId');
        in0.parentGroupNames = listOfStrings(m.get('parentGroupNames'));
        in0.subgroupNamesPerParent = listOfStrings(m.get('subgroupNamesPerParent'));
        in0.productCountsPerParent = listOfStrings(m.get('productCountsPerParent'));
        Object nt = m.get('numTopLevel');
        in0.numTopLevel = nt != null ? Integer.valueOf(nt) : null;
        Object nn = m.get('numNestedPerTop');
        in0.numNestedPerTop = nn != null ? Integer.valueOf(nn) : null;
        in0.productCountsCSV = (String) m.get('productCountsCSV');
        in0.skipConfiguration = m.get('skipConfiguration') == true;
        in0.transactionType = (String) m.get('transactionType');
        return in0;
    }

    private static List<String> listOfStrings(Object o) {
        if (o == null) return null;
        if (o instanceof List<Object>) {
            List<String> out = new List<String>();
            for (Object item : (List<Object>) o) {
                out.add(item != null ? String.valueOf(item) : '');
            }
            return out;
        }
        return null;
    }

    private static Output fail(String qId, String msg) {
        Output o = new Output();
        o.quoteId = qId;
        o.success = false;
        o.errorMessage = msg;
        return o;
    }

    private static Boolean useHierarchyJsonInput(Input in0) {
        return String.isNotBlank(in0.hierarchyJson);
    }

    private static Boolean useTreeInput(Input in0) {
        if (in0.parentGroupNames == null || in0.parentGroupNames.isEmpty()) return false;
        return true;
    }

    private static Id getStandardPricebookId() {
        try {
            return RLM_ProductCatalogPbeService.resolveStandardPricebook2Id();
        } catch (RLM_ProductCatalogPbeService.ProductCatalogPbeException e) {
            throw new RLM_SetUpQuoteException(e.getMessage());
        }
    }

    /**
     * The price book a request prices against. A new quote for a Favorite takes the Favorite's
     * certified price book; an expanded (portable) CSV added to an existing quote takes that
     * quote's own price book, falling back to the standard one when it has none. Every other
     * request uses the standard price book, as before.
     */
    @TestVisible
    private static Id getRequestedPricebookId(Input in0) {
        return getRequestedPricebookId(in0, null);
    }

    /** With strict given (whether the rows are expanded), in0's own rows are not read for it. */
    private static Id getRequestedPricebookId(Input in0, Boolean strict) {
        if (in0 != null && in0.isCreate == true && String.isNotBlank(in0.favoriteDeveloperName)) {
            // The count-based and earlier CSV paths pick entries without looking at the price book
            // or currency a Favorite sets, so a Favorite cannot be honoured there.
            if (!isStrict(in0, strict)) refuseFavoriteWithoutExpandedCsv();
            return RLM_FavoriteService.certifiedPriceBookId(in0.favoriteDeveloperName);
        }
        if (in0 != null && in0.isCreate != true && String.isNotBlank(in0.quoteId)
            && isStrict(in0, strict)) {
            return getQuotePricebookId(in0.quoteId);
        }
        return getStandardPricebookId();
    }

    private static Boolean isStrict(Input in0, Boolean strict) {
        return strict != null ? strict : hasStrictPortableRows(in0.csvImportLineItemsJson);
    }

    @TestVisible
    private static final String FAVORITE_SHELL_INPUT_MESSAGE = 'A Favorite with no hierarchy creates an empty quote, and its lines are added afterwards; it takes no Product counts or repeat-buy assignments. Remove them, or remove the Favorite.';

    private static void refuseFavoriteWithoutExpandedCsv() {
        throw new RLM_SetUpQuoteException('A Favorite applies only to an expanded CSV import (portableVersion 2 or 3) run from a hierarchy, or to an empty new quote that its lines are added to afterwards. Remove the Favorite, or import an expanded file.');
    }

    private static Id getQuotePricebookId(String quoteId) {
        Id parsedQuoteId;
        try {
            parsedQuoteId = Id.valueOf(quoteId);
        } catch (Exception e) {
            throw new RLM_SetUpQuoteException('A valid Quote Id is required for the expanded CSV check.');
        }
        List<Quote> rows = [SELECT Pricebook2Id FROM Quote WHERE Id = :parsedQuoteId WITH USER_MODE LIMIT 1];
        if (rows.isEmpty()) {
            throw new RLM_SetUpQuoteException('The Quote is unavailable or you do not have access to it.');
        }
        return rows[0].Pricebook2Id == null ? getStandardPricebookId() : rows[0].Pricebook2Id;
    }

    /**
     * The distinct identifiers (first-seen order) that name no active product with an active entry in
     * the price book, by the lookup the lines use (ProductCode, then Name, and the part before the
     * last comma when the whole names no active product). A line for one of these is dropped from the quote without a word, so a run refuses
     * it before it writes anything.
     */
    @TestVisible
    private static List<String> identifiersWithoutEntry(List<String> identifiers, Id pricebook2Id) {
        List<String> distinct = new List<String>();
        Set<String> seen = new Set<String>();
        for (String raw : identifiers) {
            if (String.isBlank(raw)) continue;
            String trimmed = raw.trim();
            if (seen.add(trimmed)) distinct.add(trimmed);
        }
        List<String> missing = new List<String>();
        if (distinct.isEmpty()) return missing;
        Set<String> priced = RLM_ProductCatalogPbeService.identifiersWithEntry(distinct, pricebook2Id);
        for (String trimmed : distinct) {
            if (!priced.contains(trimmed)) missing.add(trimmed);
        }
        return missing;
    }

    /** The first few names and a count of the rest, for a message. */
    @TestVisible
    private static String namesWithCount(List<String> names) {
        Integer shown = Math.min(names.size(), 5);
        List<String> head = new List<String>();
        for (Integer i = 0; i < shown; i++) head.add(names[i]);
        String text = String.join(head, ', ');
        if (names.size() > shown) text += ' and ' + (names.size() - shown) + ' more';
        return text;
    }

    /**
     * An expanded file is checked row by row when it is resolved. Any other file is resolved against
     * the standard price book and a row with no entry there would be dropped, so refuse it. The rows
     * are not looked up again: a row the resolution has no entry for is one with none.
     */
    private static void refuseUnpricedLegacyRows(CsvImportResolution resolution) {
        if (resolution.strictPortable) return;
        List<String> missing = new List<String>();
        Set<String> seen = new Set<String>();
        Integer unnamed = 0;
        for (Integer rowIndex = 0; rowIndex < resolution.items.size(); rowIndex++) {
            if (resolution.pbeByRowIndex.containsKey(rowIndex)) continue;
            Map<String, Object> item = csvRow(resolution.items[rowIndex]);
            String identifier = item != null && item.get('productIdentifier') != null ? String.valueOf(item.get('productIdentifier')).trim() : null;
            if (String.isBlank(identifier)) {
                // A row with no product adds nothing, so the file would import fewer lines than it has rows.
                unnamed += resolution.weightOf(rowIndex);
            } else if (seen.add(identifier)) {
                missing.add(identifier);
            }
        }
        if (unnamed > 0) {
            throw new RLM_SetUpQuoteException('The CSV cannot be imported: ' + unnamed + ' row(s) name no product. '
                + 'Give each row a product code or name, or remove it, then import again.');
        }
        if (missing.isEmpty()) return;
        throw new RLM_SetUpQuoteException('The CSV cannot be imported: ' + namesWithCount(missing)
            + ' ' + (missing.size() == 1 ? 'has' : 'have') + ' no active product or price book entry in the standard price book (a file of the earlier layout matches a product code or name with its exact case). Remove '
            + (missing.size() == 1 ? 'its row' : 'their rows') + ' or add the products to the price book, then import again.');
    }

    /**
     * The rows of a CSV as a check reads them: each distinct row once, by the values the check reads
     * (whether it is expanded and its version, product identifier, selling model type, pricing term
     * and unit, quantity, and pricing term count), with how many rows it stands for and the index of the first. Rows given in several
     * lists are numbered across them in order. A check of a long file with repeated rows then holds
     * the distinct rows, not every row, and refuses it with the same message.
     */
    public class CsvRowCheck {
        private Map<String, Integer> slotByKey = new Map<String, Integer>();
        private List<Object> distinctRows = new List<Object>();
        private List<Integer> weights = new List<Integer>();
        private List<Integer> firstRows = new List<Integer>();
        private Integer total = 0;
        private Boolean nonObjectRow = false;
        private Boolean strict = false;

        /** Adds the rows of one list; a null list adds nothing. */
        public void add(List<Object> rows) {
            if (rows == null) return;
            for (Object element : rows) {
                Integer rowIndex = total++;
                Map<String, Object> row = csvRow(element);
                if (row == null) {
                    nonObjectRow = true;
                    continue;
                }
                Boolean expanded = isStrictPortableVersion(row.get('portableVersion'));
                if (expanded) strict = true;
                String key = (expanded ? (isLengthVersion(row.get('portableVersion')) ? '3' : '2') : '1')
                    + keyPart(csvString(row, 'productIdentifier'))
                    + keyPart(csvString(row, 'sellingModelType'))
                    + keyPart(csvString(row, 'pricingTerm'))
                    + keyPart(csvString(row, 'pricingTermUnit'))
                    + keyPart(csvString(row, 'quantity'))
                    + keyPart(csvString(row, 'pricingTermCount'));
                Integer slot = slotByKey.get(key);
                if (slot == null) {
                    slotByKey.put(key, distinctRows.size());
                    distinctRows.add(row);
                    weights.add(1);
                    firstRows.add(rowIndex);
                } else {
                    weights[slot] = weights[slot] + 1;
                }
            }
        }

        /** How many rows were added, distinct or not. */
        public Integer size() {
            return total;
        }

        private String keyPart(String value) {
            // The length keeps two values from reading as one.
            return value == null ? '|' : '|' + value.length() + ':' + value;
        }

        private CsvImportResolution toResolution() {
            CsvImportResolution out = new CsvImportResolution();
            out.items = distinctRows;
            out.weights = weights;
            out.rowNumbers = firstRows;
            out.strictPortable = strict;
            return out;
        }
    }

    private static final String UNREADABLE_ROWS_MESSAGE = 'The CSV rows could not be read, or there are none to import.';
    private static final String NON_OBJECT_ROW_MESSAGE = 'The CSV rows could not be read: each row must be a JSON object.';

    /**
     * Resolve the rows of a CSV that a call adds now or a later call adds, against the price book that
     * add uses, and refuse the ones it would refuse or drop. Changes nothing. Returns how many lines
     * the rows add. The file is read once, and only its distinct rows are kept.
     */
    private static Integer checkCsvRows(Input p) {
        CsvRowCheck rows = new CsvRowCheck();
        rows.add(parseRowList(p.csvImportLineItemsJson));
        return checkCsvRows(p, rows);
    }

    /** The rows of a JSON array, or null when the text is blank or not a JSON array. */
    private static List<Object> parseRowList(String rowsJson) {
        try {
            return (List<Object>) JSON.deserializeUntyped(String.isBlank(rowsJson) ? 'null' : rowsJson);
        } catch (Exception e) {
            return null;
        }
    }

    /** Rows that are not a non-empty JSON array of objects cannot be checked, and would pass as nothing to add. */
    private static Integer checkCsvRows(Input p, CsvRowCheck rows) {
        return linesOf(resolveCheckedCsvRows(p, rows));
    }

    private static Integer linesOf(CsvImportResolution resolution) {
        Integer lines = 0;
        for (Integer slot : resolution.pbeByRowIndex.keySet()) {
            lines += resolution.weightOf(slot);
        }
        return lines;
    }

    private static CsvImportResolution resolveCheckedCsvRows(Input p, CsvRowCheck rows) {
        if (rows.size() == 0) throw new RLM_SetUpQuoteException(UNREADABLE_ROWS_MESSAGE);
        if (rows.nonObjectRow) throw new RLM_SetUpQuoteException(NON_OBJECT_ROW_MESSAGE);
        Id pricebook2Id = getRequestedPricebookId(p, rows.strict);
        CsvImportResolution resolution = rows.toResolution();
        resolution.pricebook2Id = pricebook2Id;
        if (resolution.strictPortable) {
            resolveStrictPortableRows(resolution, pricebook2Id, requestedCurrency(p));
        } else {
            // Only whether each row has an entry is needed here, so a file of the earlier layout
            // reads each product once rather than every entry it has.
            resolveLegacyCsvRows(resolution, pricebook2Id, false);
        }
        refuseUnpricedLegacyRows(resolution);
        return resolution;
    }

    /**
     * The identifiers, as the rows give them (trimmed), whose rows resolve to the sample bundle, so
     * the wizard counts each of those rows as the lines the bundle adds rather than one line.
     */
    private static List<String> sampleBundleIdentifiers(CsvImportResolution resolution) {
        Set<String> out = new Set<String>();
        Map<String, PricebookEntry> bundle = RLM_ProductCatalogPbeService.productIdsByIdentifierWithEntry(
            new List<String>{ RLM_SetUpQuoteProductSets.SAMPLE_BUNDLE_IDENTIFIER },
            resolution.pricebook2Id
        );
        PricebookEntry bundleEntry = bundle.get(RLM_SetUpQuoteProductSets.SAMPLE_BUNDLE_IDENTIFIER);
        if (bundleEntry == null || bundleEntry.Product2Id == null) return new List<String>();
        for (Integer slot : resolution.pbeByRowIndex.keySet()) {
            String identifier = csvString(csvRow(resolution.items[slot]), 'productIdentifier');
            if (identifier != null && resolution.pbeByRowIndex.get(slot).Product2Id == bundleEntry.Product2Id) out.add(identifier);
        }
        return new List<String>(out);
    }

    /**
     * Refuse the CSV rows that calls adding them to an existing quote would refuse or drop, by the
     * rules those calls apply. Changes nothing.
     */
    public static void checkCsvRowsForQuote(Id quoteId, String csvImportLineItemsJson) {
        CsvRowCheck rows = new CsvRowCheck();
        rows.add(parseRowList(csvImportLineItemsJson));
        checkCsvRowsForQuote(quoteId, rows);
    }

    /**
     * The same check for rows already gathered. A run that adds a file in batches gathers the rows of
     * every batch into one and checks them here first, before it writes anything.
     */
    public static void checkCsvRowsForQuote(Id quoteId, CsvRowCheck rows) {
        Input in0 = new Input();
        in0.isCreate = false;
        in0.quoteId = quoteId;
        checkCsvRows(in0, rows);
    }

    /** Previous-quote lines whose product has no entry would be dropped, so refuse them before any edit. */
    private static void refuseUnpricedRepeatBuyRows(String repeatBuyAssignmentsJson, Id csvPricebook2Id, Input in0) {
        refuseUnpricedRepeatBuyRows(repeatBuyAssignmentsJson, csvPricebook2Id, in0, true);
    }

    /**
     * With addsNow true the rows are added in this call, and the entries found here are the ones
     * added; with false a later call adds them, and only whether each has an entry is read.
     */
    private static void refuseUnpricedRepeatBuyRows(String repeatBuyAssignmentsJson, Id csvPricebook2Id, Input in0, Boolean addsNow) {
        if (String.isBlank(repeatBuyAssignmentsJson)) return;
        List<Object> rows;
        try {
            rows = (List<Object>) JSON.deserializeUntyped(repeatBuyAssignmentsJson);
        } catch (Exception e) {
            return;
        }
        if (rows == null) return;
        Boolean anyToAdd = false;
        for (Object rowObj : rows) {
            Map<String, Object> row = rowObj instanceof Map<String, Object> ? (Map<String, Object>) rowObj : null;
            if (row != null && row.get('removed') != true && repeatBuyRowNamesProduct(row)) {
                anyToAdd = true;
                break;
            }
        }
        // An empty list leaves the price book unasked, so its own refusals (a Favorite) keep their text.
        if (!anyToAdd) return;
        // A Favorite create with no expanded file is refused further on, with its own message.
        if (csvPricebook2Id == null && in0 != null && in0.isCreate == true && String.isNotBlank(in0.favoriteDeveloperName)
            && !hasStrictPortableRows(in0.csvImportLineItemsJson)) return;
        Id pricebook2Id = csvPricebook2Id != null ? csvPricebook2Id : getRequestedPricebookId(in0);
        Map<Integer, PricebookEntry> pbeByRow = resolveRepeatBuyRows(repeatBuyAssignmentsJson, rows, pricebook2Id, addsNow);
        List<String> missing = new List<String>();
        Set<String> seen = new Set<String>();
        for (Integer rowIndex = 0; rowIndex < rows.size(); rowIndex++) {
            Map<String, Object> row = rows[rowIndex] instanceof Map<String, Object> ? (Map<String, Object>) rows[rowIndex] : null;
            if (row == null || row.get('removed') == true || !repeatBuyRowNamesProduct(row) || pbeByRow.containsKey(rowIndex)) continue;
            String label = row.get('productIdentifier') != null ? String.valueOf(row.get('productIdentifier')).trim() : String.valueOf(row.get('productId'));
            if (seen.add(label)) missing.add(label);
        }
        if (missing.isEmpty()) return;
        throw new RLM_SetUpQuoteException('Lines from the previous quotes cannot be added: ' + namesWithCount(missing)
            + ' ' + (missing.size() == 1 ? 'has' : 'have') + ' no active product or entry in the price book the new lines use. Remove '
            + (missing.size() == 1 ? 'that line' : 'those lines') + ' from Assign and repeat.');
    }

    private static Boolean repeatBuyRowNamesProduct(Map<String, Object> row) {
        return repeatBuyProductId(row) != null
            || (row.get('productIdentifier') != null && String.isNotBlank(String.valueOf(row.get('productIdentifier'))));
    }

    /** The previous line's own product, when the row carries a valid Product2 Id. */
    private static Id repeatBuyProductId(Map<String, Object> row) {
        Object raw = row.get('productId');
        if (raw == null || String.isBlank(String.valueOf(raw))) return null;
        try {
            Id productId = Id.valueOf(String.valueOf(raw));
            return productId.getSObjectType() == Product2.SObjectType ? productId : null;
        } catch (Exception e) {
            return null;
        }
    }

    // The rows last resolved with their entries, so the add reuses the check's lookup.
    private static String repeatBuyResolvedJson;
    private static Id repeatBuyResolvedPricebookId;
    private static Map<Integer, PricebookEntry> repeatBuyResolved;

    /**
     * Each row still to add (not removed) mapped by index to its entry. A row with its line's
     * product Id is matched by that product; any other by its code or name. With withEntries false
     * a row with an entry maps to a stand-in, and nothing is kept for the add.
     */
    private static Map<Integer, PricebookEntry> resolveRepeatBuyRows(String json, List<Object> rows, Id pricebook2Id, Boolean withEntries) {
        if (withEntries && json != null && json.equals(repeatBuyResolvedJson) && pricebook2Id == repeatBuyResolvedPricebookId && repeatBuyResolved != null) {
            return repeatBuyResolved;
        }
        Set<Id> productIds = new Set<Id>();
        List<String> identifiers = new List<String>();
        for (Object rowObj : rows) {
            Map<String, Object> row = rowObj instanceof Map<String, Object> ? (Map<String, Object>) rowObj : null;
            if (row == null || row.get('removed') == true) continue;
            Id productId = repeatBuyProductId(row);
            if (productId != null) {
                productIds.add(productId);
            } else if (row.get('productIdentifier') != null && String.isNotBlank(String.valueOf(row.get('productIdentifier')))) {
                identifiers.add(String.valueOf(row.get('productIdentifier')).trim());
            }
        }
        Map<Id, PricebookEntry> byProduct = new Map<Id, PricebookEntry>();
        Map<String, PricebookEntry> byIdentifier = new Map<String, PricebookEntry>();
        if (withEntries) {
            byProduct = RLM_ProductCatalogPbeService.resolveProductIdsToPBEMap(productIds, pricebook2Id);
            if (!identifiers.isEmpty()) byIdentifier = RLM_ProductCatalogPbeService.resolveIdentifiers(identifiers, pricebook2Id);
        } else {
            for (Id productId : RLM_ProductCatalogPbeService.productIdsWithEntry(productIds, pricebook2Id)) {
                byProduct.put(productId, new PricebookEntry(Product2Id = productId));
            }
            if (!identifiers.isEmpty()) {
                for (String identifier : RLM_ProductCatalogPbeService.identifiersWithEntry(identifiers, pricebook2Id)) {
                    byIdentifier.put(identifier, new PricebookEntry());
                }
            }
        }
        Map<Integer, PricebookEntry> out = new Map<Integer, PricebookEntry>();
        for (Integer rowIndex = 0; rowIndex < rows.size(); rowIndex++) {
            Map<String, Object> row = rows[rowIndex] instanceof Map<String, Object> ? (Map<String, Object>) rows[rowIndex] : null;
            if (row == null || row.get('removed') == true) continue;
            Id productId = repeatBuyProductId(row);
            PricebookEntry pbe = productId != null
                ? byProduct.get(productId)
                : (row.get('productIdentifier') != null ? byIdentifier.get(String.valueOf(row.get('productIdentifier')).trim()) : null);
            if (pbe != null) out.put(rowIndex, pbe);
        }
        if (withEntries) {
            repeatBuyResolvedJson = json;
            repeatBuyResolvedPricebookId = pricebook2Id;
            repeatBuyResolved = out;
        }
        return out;
    }

    /** True when any row carries the expanded CSV marker (portableVersion 2 or 3). */
    @TestVisible
    private static Boolean hasStrictPortableRows(String rowsJson) {
        if (String.isBlank(rowsJson)) return false;
        if (rowsJson.equals(strictCheckedJson)) return strictCheckedResult;
        strictCheckedJson = rowsJson;
        strictCheckedResult = false;
        strictCheckedRows = null;
        try {
            strictCheckedRows = (List<Object>) JSON.deserializeUntyped(rowsJson);
            for (Object rowObj : strictCheckedRows) {
                Map<String, Object> row = csvRow(rowObj);
                if (row != null && isStrictPortableVersion(row.get('portableVersion'))) {
                    strictCheckedResult = true;
                    return true;
                }
            }
        } catch (Exception e) {
            return false;
        }
        return false;
    }

    // The last payload checked: one run asks about the same payload several times, and a 15,000-row
    // file is slow to parse.
    private static String strictCheckedJson;
    private static Boolean strictCheckedResult = false;
    // The parsed rows of that payload, so resolution does not parse the file a second time.
    private static List<Object> strictCheckedRows;

    /**
     * The currency an expanded CSV's price book entries must be in, or null when the org has one
     * currency. An existing quote keeps its own; a new quote takes the Favorite's certified
     * currency, else its Account's, else the user's.
     */
    @TestVisible
    private static String requestedCurrency(Input in0) {
        if (!UserInfo.isMultiCurrencyOrganization() || in0 == null) return null;
        if (in0.isCreate != true && String.isNotBlank(in0.quoteId)) {
            return currencyOf('Quote', in0.quoteId);
        }
        if (String.isNotBlank(in0.favoriteDeveloperName)) { // a new quote only: an existing one returned above
            String certified = RLM_FavoriteService.certifiedCurrencyCode(in0.favoriteDeveloperName);
            if (String.isNotBlank(certified)) return certified;
        }
        String accountId = String.isNotBlank(in0.quoteAccountId) ? in0.quoteAccountId : in0.repeatBuyAccountId;
        return String.isNotBlank(accountId) ? currencyOf('Account', accountId) : UserInfo.getDefaultCurrency();
    }

    /** Currency of one Quote or Account; the user's own when the record is unreadable or the Id malformed. */
    private static String currencyOf(String objectName, String recordId) {
        try {
            Id parsedId = Id.valueOf(recordId);
            List<SObject> rows = Database.queryWithBinds(
                'SELECT CurrencyIsoCode FROM ' + objectName + ' WHERE Id = :recordId LIMIT 1',
                new Map<String, Object>{ 'recordId' => parsedId },
                AccessLevel.USER_MODE
            );
            if (!rows.isEmpty() && rows[0].get('CurrencyIsoCode') != null) {
                return String.valueOf(rows[0].get('CurrencyIsoCode'));
            }
        } catch (Exception e) {
            // fall through to the user's currency
        }
        if (objectName == 'Quote') {
            throw new RLM_SetUpQuoteException('The quote\'s currency could not be read.');
        }
        return UserInfo.getDefaultCurrency();
    }

    /** Demo product rotation (RLM_DemoProductCodes order), resolved for the given price book. */
    private static List<PricebookEntry> loadDemoRotationPricebookEntries(Id pricebook2Id) {
        List<String> order = RLM_DemoProductCodes.orderedDemoProductIdentifiers();
        Map<String, PricebookEntry> m = RLM_ProductCatalogPbeService.resolveProductsToPBEMap(order, pricebook2Id);
        List<PricebookEntry> out = new List<PricebookEntry>();
        for (String k : order) {
            if (m.containsKey(k)) {
                out.add(m.get(k));
            }
        }
        return out;
    }

    private static Map<String, PricebookEntry> loadProductSetPricebookEntryMap(String productSetMode, Id pricebook2Id) {
        List<String> identifiers = RLM_SetUpQuoteProductSets.identifiersForResolution(productSetMode);
        Map<String, PricebookEntry> pbeMap = RLM_ProductCatalogPbeService.resolveProductsToPBEMap(identifiers, pricebook2Id);
        List<String> missing = new List<String>();
        for (String identifier : identifiers) {
            if (!pbeMap.containsKey(identifier)) {
                missing.add(identifier);
            }
        }
        if (!missing.isEmpty()) {
            throw new RLM_SetUpQuoteException('Missing active price book entries for product set ' + RLM_SetUpQuoteProductSets.normalizeProductSetMode(productSetMode) + ': ' + String.join(missing, ', '));
        }
        return pbeMap;
    }

    /**
     * The header of a new quote. The empty quote a Favorite or Product Set is added to later takes
     * that recipe's certified price book and currency here: the later prepare step only defaults a
     * price book the quote lacks. This is the one create without a CSV that a Favorite may name.
     */
    @TestVisible
    private static Map<String, Object> createQuoteHeaderFields(Input in0) {
        Boolean recipeShell = String.isNotBlank(in0.favoriteDeveloperName);
        Id pricebook2Id = recipeShell ? RLM_FavoriteService.certifiedPriceBookId(in0.favoriteDeveloperName) : getRequestedPricebookId(in0);
        return buildCreateQuoteHeaderFields(in0, pricebook2Id, recipeShell ? requestedCurrency(in0) : null);
    }

    @TestVisible
    private static Map<String, Object> buildCreateQuoteHeaderFields(Input in0, Id pricebook2Id, String currencyCode) {
        Map<String, Object> out = new Map<String, Object>{
            'Name' => in0.newQuoteName,
            'Pricebook2Id' => pricebook2Id
        };
        if (quoteHasField('CurrencyIsoCode') && String.isNotBlank(currencyCode)) out.put('CurrencyIsoCode', currencyCode);
        String accountId = String.isNotBlank(in0.quoteAccountId) ? in0.quoteAccountId : in0.repeatBuyAccountId;
        Id acctId = null;
        if (String.isNotBlank(accountId)) {
            try {
                acctId = Id.valueOf(accountId);
            } catch (Exception e) {
                acctId = null; // malformed id (bad client/Flow input) — skip account-derived header
            }
        }
        if (acctId != null) {
            out.put('QuoteAccountId', acctId);
            applyBillingHeaderDefaults(out, accountId);
        }
        // Service start, expiration, and term mirror the standard RLM_QuickQuote action.
        // Billing schedule generation and tax both key off these header values, so a
        // builder-created quote that omits them cannot bill/tax the way a Quick Quote can.
        out.put('StartDate', isoDate(Date.today()));
        out.put('ExpirationDate', isoDate(Date.today().addDays(30)));
        if (quoteHasField('RLM_TermMonths__c')) {
            out.put('RLM_TermMonths__c', 12);
        }
        // Stamp the validated TransactionProcessingType on the header so the sales transaction
        // line editor honors the same pricing/tax/rate permutation on later re-pricing.
        PstPrefs prefs = resolvePstPrefs(in0);
        if (String.isNotBlank(prefs.typeDeveloperName)) {
            out.put('TransactionType', prefs.typeDeveloperName);
        }
        return out;
    }

    /**
     * Copies the billing/shipping address and bill-to / primary contact from the source
     * Account onto a new quote header, mirroring the standard RLM_QuickQuote action.
     * Tax jurisdiction resolution and billing both rely on these values; a builder quote
     * that omits them is missing the billing information a Quick Quote would have set.
     * Only non-blank values are copied so we never overwrite with empty data.
     */
    private static void applyBillingHeaderDefaults(Map<String, Object> out, String accountId) {
        Id acctId;
        try {
            acctId = Id.valueOf(accountId);
        } catch (Exception e) {
            return; // invalid Id — leave header defaults to platform behavior
        }
        for (Account a : [
            SELECT BillingStreet, BillingCity, BillingState, BillingPostalCode, BillingCountry,
                   ShippingStreet, ShippingCity, ShippingState, ShippingPostalCode, ShippingCountry
            FROM Account WHERE Id = :acctId WITH USER_MODE LIMIT 1
        ]) {
            putIfNotBlank(out, 'BillingStreet', a.BillingStreet);
            putIfNotBlank(out, 'BillingCity', a.BillingCity);
            putIfNotBlank(out, 'BillingState', a.BillingState);
            putIfNotBlank(out, 'BillingPostalCode', a.BillingPostalCode);
            putIfNotBlank(out, 'BillingCountry', a.BillingCountry);
            putIfNotBlank(out, 'ShippingStreet', a.ShippingStreet);
            putIfNotBlank(out, 'ShippingCity', a.ShippingCity);
            putIfNotBlank(out, 'ShippingState', a.ShippingState);
            putIfNotBlank(out, 'ShippingPostalCode', a.ShippingPostalCode);
            putIfNotBlank(out, 'ShippingCountry', a.ShippingCountry);
        }
        for (Contact c : [
            SELECT Id, Email, Phone FROM Contact WHERE AccountId = :acctId WITH USER_MODE ORDER BY CreatedDate ASC LIMIT 1
        ]) {
            out.put('BillToContactId', c.Id);
            out.put('ContactId', c.Id);
            putIfNotBlank(out, 'Email', c.Email);
            putIfNotBlank(out, 'Phone', c.Phone);
        }
    }

    private static void putIfNotBlank(Map<String, Object> out, String fieldName, String value) {
        if (String.isNotBlank(value)) {
            out.put(fieldName, value);
        }
    }

    // Cached lowercase field-name set so the optional RLM_TermMonths__c custom field is
    // only written when the org actually has it (keeps the builder safe across editions).
    private static Set<String> quoteFieldNames;
    private static Boolean quoteHasField(String apiName) {
        if (quoteFieldNames == null) {
            quoteFieldNames = Schema.SObjectType.Quote.fields.getMap().keySet();
        }
        return quoteFieldNames.contains(apiName.toLowerCase());
    }

    private static String isoDate(Date d) {
        return DateTime.newInstanceGmt(d, Time.newInstance(0, 0, 0, 0)).formatGmt('yyyy-MM-dd');
    }

    /**
     * Resolved Place Sales Transaction preferences for one builder run.
     *
     * A TransactionProcessingType record bundles a pricing/tax/rate permutation, but its
     * TransactionType field on the Quote is only honored by the REST PST resource when the
     * request sends no top-level prefs. The Apex PlaceSalesTransactionExecutor the builder
     * uses always requires non-null pricing/config prefs, so the record's preferences are
     * translated into call-level enums here. The validated DeveloperName is still stamped on
     * the Quote header so downstream re-pricing in the sales transaction line editor uses it.
     */
    @TestVisible
    private class PstPrefs {
        // Defaults preserve the builder's prior behavior: force pricing, run tax, no rate fetch.
        public RevSalesTrxn.PricingPreferenceEnum pricingPref = RevSalesTrxn.PricingPreferenceEnum.FORCE;
        public RevSalesTrxn.TaxPreferenceEnum taxPref = null;                  // null => tax runs by default
        public RevSalesTrxn.CatalogRatesPreferenceEnum catalogRatesPref = null; // null => rates not fetched
        public String typeDeveloperName;                                       // stamped on header when resolved
    }

    private static Map<String, TransactionProcessingType> tptCache;

    /**
     * Translates the Input.transactionType selection into call-level PST preferences.
     * Blank or unknown names fall back to safe defaults so the builder keeps working in any org.
     */
    @TestVisible
    private static PstPrefs resolvePstPrefs(Input in0) {
        PstPrefs prefs = new PstPrefs();
        if (in0 == null || String.isBlank(in0.transactionType)) {
            return prefs;
        }
        TransactionProcessingType tpt = lookupTransactionProcessingType(in0.transactionType.trim());
        if (tpt == null) {
            return prefs;
        }
        prefs.typeDeveloperName = tpt.DeveloperName;
        prefs.pricingPref = toPricingEnum(tpt.PricingPreference);
        prefs.taxPref = toTaxEnum(tpt.TaxPreference);
        prefs.catalogRatesPref = toCatalogRatesEnum(tpt.RatingPreference);
        return prefs;
    }

    private static TransactionProcessingType lookupTransactionProcessingType(String devName) {
        if (tptCache == null) {
            tptCache = new Map<String, TransactionProcessingType>();
        }
        // Lazy, per-DeveloperName lookup with negative caching — a builder run needs only the
        // one selected type, so never scan the whole TransactionProcessingType table (cheap in
        // CPQ-heavy orgs). The cached null for a missing name avoids re-querying it.
        if (!tptCache.containsKey(devName)) {
            TransactionProcessingType found = null;
            for (TransactionProcessingType t : [
                SELECT DeveloperName, PricingPreference, TaxPreference, RatingPreference
                FROM TransactionProcessingType
                WHERE DeveloperName = :devName
                WITH USER_MODE
                LIMIT 1
            ]) {
                found = t;
            }
            tptCache.put(devName, found);
        }
        return tptCache.get(devName);
    }

    @TestVisible
    private static RevSalesTrxn.PricingPreferenceEnum toPricingEnum(String v) {
        if (v == 'Skip') return RevSalesTrxn.PricingPreferenceEnum.SKIP;
        if (v == 'System') return RevSalesTrxn.PricingPreferenceEnum.SYSTEM;
        // 'Force' or unset -> FORCE preserves the builder's existing default.
        return RevSalesTrxn.PricingPreferenceEnum.FORCE;
    }

    @TestVisible
    private static RevSalesTrxn.TaxPreferenceEnum toTaxEnum(String v) {
        // Skip is the only tax preference value; anything else (incl. unset) runs tax by default.
        return (v == 'Skip') ? RevSalesTrxn.TaxPreferenceEnum.SKIP : null;
    }

    @TestVisible
    private static RevSalesTrxn.CatalogRatesPreferenceEnum toCatalogRatesEnum(String v) {
        // Only fetch catalog rate cards when the selected type asks for it (usage-based products).
        return (v == 'Fetch') ? RevSalesTrxn.CatalogRatesPreferenceEnum.FETCH : null;
    }

    private static String runFromHierarchyJson(Input in0, List<Integer> csvLinesAddedOut) {
        if (String.isBlank(in0.hierarchyJson)) throw new RLM_SetUpQuoteException('Hierarchy JSON is required.');
        if (csvLinesAddedOut == null) csvLinesAddedOut = new List<Integer>();
        repeatBuyResolved = null;
        Boolean isCreate = (in0.isCreate == true);
        Boolean largeDeal = (in0.largeDeal == true);
        String productSetMode = RLM_SetUpQuoteProductSets.normalizeProductSetMode(in0.productSetMode);
        if (!isCreate && String.isBlank(in0.quoteId)
            && (String.isNotBlank(in0.csvImportLineItemsJson) || String.isNotBlank(in0.planCsvImportLineItemsJson))) {
            throw new RLM_SetUpQuoteException('Quote Id required when modifying.');
        }
        // A caller that adds in a later call checks that plan here, before anything is created, by
        // the rules that add applies.
        if (String.isBlank(in0.csvImportLineItemsJson) && String.isNotBlank(in0.planCsvImportLineItemsJson)) {
            Input planned = new Input();
            planned.isCreate = in0.isCreate;
            planned.quoteId = in0.quoteId;
            planned.quoteAccountId = in0.quoteAccountId;
            planned.favoriteDeveloperName = in0.favoriteDeveloperName;
            planned.csvImportLineItemsJson = in0.planCsvImportLineItemsJson;
            checkCsvRows(planned);
        }
        if (String.isNotBlank(in0.planRepeatBuyAssignmentsJson)) {
            // The later call is a modify, which prices against the standard price book.
            refuseUnpricedRepeatBuyRows(in0.planRepeatBuyAssignmentsJson, getStandardPricebookId(), in0, false);
        }
        // Resolve every CSV row before the first delete or rename, so a file the quote cannot take
        // changes nothing.
        // The price book and currency are worked out once and handed down.
        Id csvPricebook2Id = null;
        String csvCurrency = null;
        CsvImportResolution csvResolution = null;
        if (String.isNotBlank(in0.csvImportLineItemsJson)) {
            csvPricebook2Id = getRequestedPricebookId(in0);
            csvCurrency = hasStrictPortableRows(in0.csvImportLineItemsJson) ? requestedCurrency(in0) : null;
            csvResolution = resolveCsvImportRows(in0.csvImportLineItemsJson, csvPricebook2Id, csvCurrency);
            refuseUnpricedLegacyRows(csvResolution);
        }
        if (String.isNotBlank(in0.repeatBuyAssignmentsJson)) {
            refuseUnpricedRepeatBuyRows(in0.repeatBuyAssignmentsJson, csvPricebook2Id, in0);
        }
        // The group edits are DML that a later refusal or failure (a file row naming a group the
        // hierarchy lacks, duplicate group paths, the platform refusing the lines) must undo.
        // The savepoint is taken right before the first edit that writes (see markGroupEditWrite),
        // so a run whose edits write nothing holds none. execute() turns an exception into a
        // result and the transaction would otherwise commit the edits.
        groupEditsSavepoint = null;
        try {
            return runFromHierarchyJsonAfterGroupEdits(in0, csvLinesAddedOut, csvResolution, isCreate, largeDeal, productSetMode, csvPricebook2Id, csvCurrency);
        } catch (Exception e) {
            if (groupEditsSavepoint != null) Database.rollback(groupEditsSavepoint);
            throw e;
        } finally {
            groupEditsSavepoint = null;
        }
    }

    private static Savepoint groupEditsSavepoint;

    /** Call right before a group edit's first write: takes the run's savepoint once. */
    private static void markGroupEditWrite() {
        if (groupEditsSavepoint == null) groupEditsSavepoint = Database.setSavepoint();
    }

    /** Blank, "{}" and "[]" mean no edit. */
    @TestVisible
    private static Boolean isRealEdit(String json) {
        if (String.isBlank(json)) return false;
        String compact = json.deleteWhitespace();
        return compact != '{}' && compact != '[]';
    }

    private static String runFromHierarchyJsonAfterGroupEdits(
        Input in0, List<Integer> csvLinesAddedOut, CsvImportResolution csvResolution,
        Boolean isCreate, Boolean largeDeal, String productSetMode, Id csvPricebook2Id, String csvCurrency
    ) {
        if (!isCreate && String.isNotBlank(in0.groupsToDeleteJson)) deleteQuoteLineGroups(in0.quoteId, in0.groupsToDeleteJson);
        if (!isCreate && isRealEdit(in0.groupRenamesJson)) applyGroupRenames(in0.quoteId, in0.groupRenamesJson);
        Map<String, Id> tempIdToNewGroupId = new Map<String, Id>();
        if (!isCreate && String.isNotBlank(in0.newSubgroupsJson)) tempIdToNewGroupId = createNewSubgroupsUnderExisting(in0.quoteId, in0.newSubgroupsJson);
        Map<Id, Integer> sampleExistingGroupCounts = new Map<Id, Integer>();
        if (!isCreate && String.isNotBlank(in0.existingGroupCountsJson)) {
            if (RLM_SetUpQuoteProductSets.isSampleCatalog(productSetMode)) {
                // Ownership guard: only retain existing-group counts for groups on this quote
                sampleExistingGroupCounts = filterGroupCountsToQuote(in0.quoteId, parseExistingGroupCounts(in0.existingGroupCountsJson, tempIdToNewGroupId));
            } else {
                appendExistingGroupCounts(in0.quoteId, in0.existingGroupCountsJson, tempIdToNewGroupId);
            }
        }
        Map<String, Object> treeMap = (Map<String, Object>) JSON.deserializeUntyped(in0.hierarchyJson);
        List<Object> parentsList = (List<Object>) treeMap.get('parents');
        if (parentsList == null) parentsList = new List<Object>();
        Integer ungroupedProductCount = in0.ungroupedProductCount != null ? in0.ungroupedProductCount : 0;
        // Empty-hierarchy shell handling:
        //   - Create: empty quote (2-step flow Step 1 = empty quote + large deal). A create
        //     WITH CSV is left to the normal ungrouped path below, so it must not enter here.
        //   - Modify: CSV-only ungrouped import (runHierarchyEmptyCsvModifyQuote) or a no-op
        //     Large Deal flip. The modify+CSV case must be reachable, so don't require CSV
        //     to be blank for modify (only for create).
        Boolean emptyHierarchyShell = parentsList.isEmpty() && !hasPositiveIdCount(sampleExistingGroupCounts) && ungroupedProductCount <= 0;
        if (emptyHierarchyShell && (String.isBlank(in0.csvImportLineItemsJson) || !isCreate)) {
            if (isCreate) {
                if (String.isBlank(in0.newQuoteName)) throw new RLM_SetUpQuoteException('New quote name required when creating.');
                if (String.isNotBlank(in0.favoriteDeveloperName) && (isRealEdit(in0.productCountsJson) || isRealEdit(in0.repeatBuyAssignmentsJson))) {
                    throw new RLM_SetUpQuoteException(FAVORITE_SHELL_INPUT_MESSAGE);
                }
                RevSalesTrxn.RecordResource headerRecord = new RevSalesTrxn.RecordResource(Quote.getSObjectType(), 'POST');
                headerRecord.fieldValues = createQuoteHeaderFields(in0);
                List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords = new List<RevSalesTrxn.RecordWithReferenceRequest>{
                    new RevSalesTrxn.RecordWithReferenceRequest('refHeader', headerRecord)
                };
                RevSalesTrxn.GraphRequest graph = new RevSalesTrxn.GraphRequest('SetUpQuoteInvocable', listOfRecords);
                PstPrefs prefs = resolvePstPrefs(in0);
                RevSalesTrxn.PlaceSalesTransactionResponse resp = RevSalesTrxn.PlaceSalesTransactionExecutor.execute(
                    graph, prefs.pricingPref, RevSalesTrxn.ConfigurationExecutionEnum.SKIP,
                    new RevSalesTrxn.ConfigurationOptionsInput(), null, prefs.catalogRatesPref, prefs.taxPref, null);
                if (resp == null || !resp.isSuccess) throw new RLM_SetUpQuoteException(resp != null && resp.errorResponse != null ? String.valueOf(resp.errorResponse) : 'PST execution failed');
                Id quoteId = (Id) resp.salesTransactionId;
                if (largeDeal) update as user new Quote(Id = quoteId, IsLargeDeal = true);
                return quoteId;
            } else {
                if (String.isNotBlank(in0.csvImportLineItemsJson)) {
                    if (csvResolution.strictPortable && csvRowsNameAGroup(csvResolution)) {
                        throw new RLM_SetUpQuoteException('The CSV cannot be imported: its rows name groups, but the hierarchy has none.');
                    }
                    return runHierarchyEmptyCsvModifyQuote(in0, csvLinesAddedOut, csvResolution);
                }
                // A removal Run writes only the removal; the next Run sets the Large Deal mark.
                if (largeDeal && String.isNotBlank(in0.quoteId) && !isRealEdit(in0.groupsToDeleteJson)) {
                    update as user new Quote(Id = in0.quoteId, IsLargeDeal = true);
                }
                return in0.quoteId;
            }
        }
        Boolean useCsvImport = String.isNotBlank(in0.csvImportLineItemsJson);
        Map<String, Integer> countsMap = new Map<String, Integer>();
        if (!useCsvImport && String.isNotBlank(in0.productCountsJson)) {
            Map<String, Object> countsObj;
            try {
                countsObj = (Map<String, Object>) JSON.deserializeUntyped(in0.productCountsJson);
            } catch (Exception e) {
                // Malformed JSON must fail loudly: silently proceeding with an empty
                // counts map would create groups/lines with zero counts ("no lines added").
                throw new RLM_SetUpQuoteException('Invalid product counts JSON: ' + e.getMessage());
            }
            if (countsObj != null) {
                for (String k : countsObj.keySet()) {
                    Object v = countsObj.get(k);
                    Integer count = null;
                    try {
                        if (v instanceof Integer) count = (Integer) v;
                        else if (v instanceof Decimal) count = ((Decimal) v).intValue();
                        else if (v instanceof Long) count = ((Long) v).intValue();
                        else if (v instanceof Double) count = ((Double) v).intValue();
                        else if (v != null) count = Integer.valueOf(String.valueOf(v));
                    } catch (Exception e) {
                        // Skip a single unparseable entry rather than aborting the whole import.
                        continue;
                    }
                    if (count != null) countsMap.put(k, count);
                }
            }
        }
        Id pricebook2Id = csvPricebook2Id != null ? csvPricebook2Id : getRequestedPricebookId(in0);
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        RevSalesTrxn.RecordResource headerRecord;
        if (isCreate) {
            if (String.isBlank(in0.newQuoteName)) throw new RLM_SetUpQuoteException('New quote name required when creating.');
            headerRecord = new RevSalesTrxn.RecordResource(Quote.getSObjectType(), 'POST');
            headerRecord.fieldValues = buildCreateQuoteHeaderFields(in0, pricebook2Id, csvCurrency);
        } else {
            if (String.isBlank(in0.quoteId)) throw new RLM_SetUpQuoteException('Quote Id required when modifying.');
            headerRecord = new RevSalesTrxn.RecordResource(Quote.getSObjectType(), 'PATCH', in0.quoteId);
            headerRecord.fieldValues = new Map<String, Object>();
        }
        // Always add quote to graph so PST has a root and processes children. When modifying, use literal quoteId on groups/lines so they attach to existing quote (not a new one).
        listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refHeader', headerRecord));
        String quoteIdRef = isCreate ? '@{refHeader.id}' : String.valueOf(in0.quoteId);
        List<PricebookEntry> pbes = new List<PricebookEntry>();
        Map<String, PricebookEntry> productSetPbeMap = new Map<String, PricebookEntry>();
        Boolean hasProductSetGraphCounts = !useCsvImport && (hasPositivePathCount(countsMap) || hasPositiveIdCount(sampleExistingGroupCounts) || ungroupedProductCount > 0);
        if (hasProductSetGraphCounts) {
            productSetPbeMap = loadProductSetPricebookEntryMap(productSetMode, pricebook2Id);
        } else if (!useCsvImport && !countsMap.isEmpty()) {
            pbes = loadDemoRotationPricebookEntries(pricebook2Id);
            if (pbes.isEmpty()) throw new RLM_SetUpQuoteException('No valid price book entries found.');
        }
        Map<String, String> pathToGroupRef = new Map<String, String>();
        List<String> groupRefs = new List<String>();
        Integer sortOrder = 1;
        Integer refIdx = 0;
        List<Integer> lineIndexHolder = new List<Integer>{ 0 };
        Map<String, Integer> countsForGroups = useCsvImport ? new Map<String, Integer>() : countsMap;
        addLineItemsForExistingGroups(sampleExistingGroupCounts, listOfRecords, productSetPbeMap, productSetMode, lineIndexHolder, quoteIdRef);
        if (!isCreate && useCsvImport) {
            CsvMergeState mergeState = buildCsvMergeTargetsForModify(in0.quoteId, parentsList, listOfRecords, quoteIdRef, refIdx, sortOrder);
            pathToGroupRef.putAll(mergeState.pathToGroupTarget);
            refIdx = mergeState.refIdx;
            sortOrder = mergeState.sortOrder;
        } else {
            for (Integer pi = 0; pi < parentsList.size(); pi++) {
                Map<String, Object> parentNode = (Map<String, Object>) parentsList.get(pi);
                String path = parentNode.containsKey('path') ? String.valueOf(parentNode.get('path')) : String.valueOf(pi);
                String name = parentNode.containsKey('name') ? String.valueOf(parentNode.get('name')).trim() : ('Group ' + (pi + 1));
                if (String.isBlank(name)) name = 'Group ' + (pi + 1);
                String refName = 'refGrp_' + (refIdx++);
                pathToGroupRef.put(path, refName);
                RevSalesTrxn.RecordResource topRec = new RevSalesTrxn.RecordResource(QuoteLineGroup.getSObjectType(), 'POST');
                topRec.fieldValues = new Map<String, Object>{ 'Name' => name, 'QuoteId' => quoteIdRef, 'SortOrder' => sortOrder++ };
                listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(refName, topRec));
                groupRefs.add(refName);
                addLineItemsForGroup(path, refName, countsForGroups, listOfRecords, pbes, productSetPbeMap, productSetMode, lineIndexHolder, quoteIdRef);
                List<Object> children = (List<Object>) parentNode.get('children');
                if (children != null && !children.isEmpty()) {
                    sortOrder = addChildGroups(children, refName, listOfRecords, groupRefs, refIdx, sortOrder, path, countsForGroups, pbes, productSetPbeMap, productSetMode, lineIndexHolder, pathToGroupRef, quoteIdRef);
                    refIdx = groupRefs.size();
                }
            }
        }
        Integer linesAdded = 0;
        if (useCsvImport) {
            linesAdded = !isCreate
                ? addLineItemsFromCsvImportToResolvedGroups(csvResolution, pathToGroupRef, listOfRecords, lineIndexHolder, quoteIdRef)
                : addLineItemsFromCsvImport(csvResolution, pathToGroupRef, listOfRecords, lineIndexHolder, quoteIdRef);
            if (csvResolution.strictPortable && linesAdded != csvResolution.pbeByRowIndex.size()) {
                throw new RLM_SetUpQuoteException(
                    'The CSV cannot be imported: ' + (csvResolution.pbeByRowIndex.size() - linesAdded)
                        + ' row(s) name a group that is not in the hierarchy.'
                );
            }
            csvLinesAddedOut.clear();
            csvLinesAddedOut.add(linesAdded != null ? linesAdded : 0);
        }
        if (String.isNotBlank(in0.repeatBuyAssignmentsJson)) {
            addLineItemsFromRepeatBuyAssignments(
                in0.repeatBuyAssignmentsJson,
                pathToGroupRef,
                listOfRecords,
                pricebook2Id,
                lineIndexHolder,
                quoteIdRef
            );
        }
        if (!useCsvImport && ungroupedProductCount > 0) {
            addProductRequestsForCount(ungroupedProductCount, null, listOfRecords, pbes, productSetPbeMap, productSetMode, lineIndexHolder, quoteIdRef);
        }
        Boolean hasLineItems = useCsvImport ? (linesAdded != null && linesAdded > 0) : (!countsMap.isEmpty() || hasPositiveIdCount(sampleExistingGroupCounts) || ungroupedProductCount > 0);
        // Default (skipConfiguration not set): FORCE when line items present — same as before 2-step/skipConfiguration. CSV import path unchanged.
        RevSalesTrxn.ConfigurationExecutionEnum configEnum = (in0.skipConfiguration == true)
            ? RevSalesTrxn.ConfigurationExecutionEnum.SKIP
            : (hasLineItems ? RevSalesTrxn.ConfigurationExecutionEnum.FORCE : RevSalesTrxn.ConfigurationExecutionEnum.SKIP);
        RevSalesTrxn.GraphRequest graph = new RevSalesTrxn.GraphRequest('SetUpQuoteInvocable', listOfRecords);
        // Pricing/tax/rate preferences come from the selected TransactionProcessingType
        // (Input.transactionType). Defaults run pricing (Force) and tax, matching the
        // standard quote save; a Skip-tax type stamps no tax treatment, and a Fetch-rates
        // type retrieves usage rate cards. configEnum (configuration method) is independent.
        PstPrefs prefs = resolvePstPrefs(in0);
        RevSalesTrxn.PlaceSalesTransactionResponse resp = RevSalesTrxn.PlaceSalesTransactionExecutor.execute(
            graph, prefs.pricingPref, configEnum,
            new RevSalesTrxn.ConfigurationOptionsInput(), null, prefs.catalogRatesPref, prefs.taxPref, null);
        if (resp == null || !resp.isSuccess) throw new RLM_SetUpQuoteException(resp != null && resp.errorResponse != null ? String.valueOf(resp.errorResponse) : 'PST execution failed');
        Id quoteId = isCreate ? (Id) resp.salesTransactionId : in0.quoteId;
        if (largeDeal) {
            update as user new Quote(Id = quoteId, IsLargeDeal = true);
        }
        return quoteId;
    }

    /**
     * Modify existing quote with CSV line items only: no QuoteLineGroup records (flat QuoteLineItems).
     * Use hierarchyJson = {"parents":[]} plus csvImportLineItemsJson (path keys ignored for grouping).
     */
    private static String runHierarchyEmptyCsvModifyQuote(Input in0, List<Integer> csvLinesAddedOut, CsvImportResolution csvResolution) {
        if (csvLinesAddedOut == null) csvLinesAddedOut = new List<Integer>();
        if (String.isBlank(in0.quoteId)) {
            throw new RLM_SetUpQuoteException('Quote Id required when modifying.');
        }
        Boolean largeDeal = (in0.largeDeal == true);
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        RevSalesTrxn.RecordResource headerRecord = new RevSalesTrxn.RecordResource(Quote.getSObjectType(), 'PATCH', in0.quoteId);
        headerRecord.fieldValues = new Map<String, Object>();
        listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refHeader', headerRecord));
        String quoteIdRef = String.valueOf(in0.quoteId);
        List<Integer> lineIndexHolder = new List<Integer>{ 0 };
        Integer linesAdded = addLineItemsFromCsvImportUngrouped(csvResolution, listOfRecords, lineIndexHolder, quoteIdRef);
        csvLinesAddedOut.clear();
        csvLinesAddedOut.add(linesAdded != null ? linesAdded : 0);
        if (linesAdded == null || linesAdded == 0) {
            throw new RLM_SetUpQuoteException(
                'No quote line items were resolved from CSV for ungrouped import. Check that each row names a product (Product Code or Name).'
            );
        }
        RevSalesTrxn.ConfigurationExecutionEnum configEnum = (in0.skipConfiguration == true)
            ? RevSalesTrxn.ConfigurationExecutionEnum.SKIP
            : RevSalesTrxn.ConfigurationExecutionEnum.FORCE;
        RevSalesTrxn.GraphRequest graph = new RevSalesTrxn.GraphRequest('SetUpQuoteInvocable', listOfRecords);
        PstPrefs prefs = resolvePstPrefs(in0);
        RevSalesTrxn.PlaceSalesTransactionResponse resp = RevSalesTrxn.PlaceSalesTransactionExecutor.execute(
            graph,
            prefs.pricingPref,
            configEnum,
            new RevSalesTrxn.ConfigurationOptionsInput(),
            null,
            prefs.catalogRatesPref,
            prefs.taxPref,
            null
        );
        if (resp == null || !resp.isSuccess) {
            throw new RLM_SetUpQuoteException(resp != null && resp.errorResponse != null ? String.valueOf(resp.errorResponse) : 'PST execution failed');
        }
        Id quoteId = in0.quoteId;
        if (largeDeal) {
            update as user new Quote(Id = quoteId, IsLargeDeal = true);
        }
        return quoteId;
    }

    private class CsvMergeState {
        Map<String, String> existingPathToGroupId = new Map<String, String>();
        Map<String, String> createdPathToTarget = new Map<String, String>();
        Map<String, String> pathToGroupTarget = new Map<String, String>();
        Set<String> ambiguousPathKeys = new Set<String>();
        Integer refIdx = 0;
        Integer sortOrder = 1;
    }

    private static CsvMergeState buildCsvMergeTargetsForModify(
        String quoteId,
        List<Object> parentsList,
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords,
        String quoteIdRef,
        Integer startRefIdx,
        Integer startSortOrder
    ) {
        if (String.isBlank(quoteId)) {
            throw new RLM_SetUpQuoteException('Quote Id required when modifying.');
        }
        CsvMergeState state = buildExistingCsvMergeState(Id.valueOf(quoteId));
        state.refIdx = startRefIdx != null ? startRefIdx : 0;
        state.sortOrder = startSortOrder != null ? startSortOrder : 1;
        for (Object parentObj : parentsList) {
            resolveCsvMergeNode((Map<String, Object>) parentObj, new List<String>(), null, state, listOfRecords, quoteIdRef);
        }
        return state;
    }

    private static CsvMergeState buildExistingCsvMergeState(Id quoteId) {
        CsvMergeState state = new CsvMergeState();
        List<QuoteLineGroup> groups = [
            SELECT Id, Name, ParentQuoteLineGroupId, SortOrder
            FROM QuoteLineGroup
            WHERE QuoteId = :quoteId
            WITH USER_MODE
            ORDER BY ParentQuoteLineGroupId NULLS FIRST, SortOrder NULLS LAST, Name
        ];
        Map<Id, List<QuoteLineGroup>> childrenByParent = new Map<Id, List<QuoteLineGroup>>();
        List<QuoteLineGroup> roots = new List<QuoteLineGroup>();
        for (QuoteLineGroup groupRow : groups) {
            if (groupRow.ParentQuoteLineGroupId == null) {
                roots.add(groupRow);
            } else {
                if (!childrenByParent.containsKey(groupRow.ParentQuoteLineGroupId)) {
                    childrenByParent.put(groupRow.ParentQuoteLineGroupId, new List<QuoteLineGroup>());
                }
                childrenByParent.get(groupRow.ParentQuoteLineGroupId).add(groupRow);
            }
        }
        for (QuoteLineGroup root : roots) {
            collectExistingCsvPath(root, childrenByParent, new List<String>(), state);
        }
        if (!state.ambiguousPathKeys.isEmpty()) {
            throw new RLM_SetUpQuoteException(
                'Existing quote has duplicate group paths after CSV normalization: ' +
                String.join(new List<String>(state.ambiguousPathKeys), ', ') +
                '. Rename one group or adjust the CSV before importing.'
            );
        }
        return state;
    }

    private static void collectExistingCsvPath(
        QuoteLineGroup groupRow,
        Map<Id, List<QuoteLineGroup>> childrenByParent,
        List<String> parentNames,
        CsvMergeState state
    ) {
        List<String> names = new List<String>();
        names.addAll(parentNames);
        names.add(groupRow.Name);
        String key = csvMergePathKey(names);
        String groupId = String.valueOf(groupRow.Id);
        if (state.existingPathToGroupId.containsKey(key) && state.existingPathToGroupId.get(key) != groupId) {
            state.ambiguousPathKeys.add(key);
        } else {
            state.existingPathToGroupId.put(key, groupId);
        }
        if (childrenByParent.containsKey(groupRow.Id)) {
            for (QuoteLineGroup child : childrenByParent.get(groupRow.Id)) {
                collectExistingCsvPath(child, childrenByParent, names, state);
            }
        }
    }

    private static void resolveCsvMergeNode(
        Map<String, Object> node,
        List<String> parentNames,
        String parentTarget,
        CsvMergeState state,
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords,
        String quoteIdRef
    ) {
        if (node == null) return;
        String name = node.containsKey('name') ? String.valueOf(node.get('name')).trim() : null;
        if (String.isBlank(name)) {
            name = 'Group';
        }
        List<String> names = new List<String>();
        names.addAll(parentNames);
        names.add(name);
        String key = csvMergePathKey(names);
        String target = null;
        if (state.existingPathToGroupId.containsKey(key)) {
            target = state.existingPathToGroupId.get(key);
        } else if (state.createdPathToTarget.containsKey(key)) {
            target = state.createdPathToTarget.get(key);
        } else {
            String refName = 'refGrp_' + state.refIdx++;
            target = '@{' + refName + '.id}';
            state.createdPathToTarget.put(key, target);
            RevSalesTrxn.RecordResource groupRecord = new RevSalesTrxn.RecordResource(QuoteLineGroup.getSObjectType(), 'POST');
            groupRecord.fieldValues = new Map<String, Object>{
                'Name' => name,
                'QuoteId' => quoteIdRef,
                'SortOrder' => state.sortOrder++
            };
            if (String.isNotBlank(parentTarget)) {
                groupRecord.fieldValues.put('ParentQuoteLineGroupId', parentTarget);
            }
            listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(refName, groupRecord));
        }
        if (node.containsKey('path') && node.get('path') != null) {
            state.pathToGroupTarget.put(String.valueOf(node.get('path')), target);
        }
        List<Object> children = (List<Object>) node.get('children');
        if (children != null) {
            for (Object childObj : children) {
                resolveCsvMergeNode((Map<String, Object>) childObj, names, target, state, listOfRecords, quoteIdRef);
            }
        }
    }

    @TestVisible
    private static String csvMergePathKey(List<String> names) {
        List<String> parts = new List<String>();
        for (String name : names) {
            // Escaped, so a "|" inside a group name does not read as a level boundary.
            String part = normalizeCsvMergeSegment(name).replace('\\', '\\\\').replace('|', '\\|');
            if (String.isNotBlank(part)) {
                parts.add(part);
            }
        }
        return String.join(parts, '|');
    }

    private static String normalizeCsvMergeSegment(String value) {
        return String.isBlank(value) ? '' : value.trim().toLowerCase().replaceAll('\\s+', '');
    }

    private static Boolean hasPositiveIdCount(Map<Id, Integer> countsMap) {
        if (countsMap == null || countsMap.isEmpty()) return false;
        for (Integer count : countsMap.values()) {
            if (count != null && count > 0) return true;
        }
        return false;
    }

    private static Boolean hasPositivePathCount(Map<String, Integer> countsMap) {
        if (countsMap == null || countsMap.isEmpty()) return false;
        for (Integer count : countsMap.values()) {
            if (count != null && count > 0) return true;
        }
        return false;
    }

    private static void addLineItemsForExistingGroups(
        Map<Id, Integer> groupIdToCount,
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords,
        Map<String, PricebookEntry> productSetPbeMap,
        String productSetMode,
        List<Integer> lineIndexHolder,
        String quoteIdRef
    ) {
        if (groupIdToCount == null || groupIdToCount.isEmpty()) return;
        for (Id groupId : groupIdToCount.keySet()) {
            addProductRequestsForCount(groupIdToCount.get(groupId), String.valueOf(groupId), listOfRecords, null, productSetPbeMap, productSetMode, lineIndexHolder, quoteIdRef);
        }
    }

    private static void addLineItemsForGroup(
        String path,
        String groupRef,
        Map<String, Integer> countsMap,
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords,
        List<PricebookEntry> pbes,
        Map<String, PricebookEntry> productSetPbeMap,
        String productSetMode,
        List<Integer> lineIndexHolder,
        String quoteIdRef
    ) {
        Integer count = countsMap.containsKey(path) ? countsMap.get(path) : 0;
        if (count == null || count <= 0) return;
        addProductRequestsForCount(count, '@{' + groupRef + '.id}', listOfRecords, pbes, productSetPbeMap, productSetMode, lineIndexHolder, quoteIdRef);
    }

    private static void addProductRequestsForCount(
        Integer count,
        String quoteLineGroupIdRef,
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords,
        List<PricebookEntry> pbes,
        Map<String, PricebookEntry> productSetPbeMap,
        String productSetMode,
        List<Integer> lineIndexHolder,
        String quoteIdRef
    ) {
        if (count == null || count <= 0) return;
        Integer lineIndex = lineIndexHolder[0];
        if (productSetPbeMap != null && !productSetPbeMap.isEmpty()) {
            String productSetLabel = RLM_SetUpQuoteProductSets.isSampleCatalog(productSetMode) ? 'Sample catalog' : 'QuantumBit';
            for (RLM_SetUpQuoteProductSets.ProductRequest request : RLM_SetUpQuoteProductSets.allocateRequests(productSetMode, count)) {
                PricebookEntry pbe = productSetPbeMap.get(request.productIdentifier);
                if (pbe == null) {
                    throw new RLM_SetUpQuoteException('Missing price book entry for ' + productSetLabel + ' product ' + request.productIdentifier);
                }
                RevSalesTrxn.RecordResource lineRec = new RevSalesTrxn.RecordResource(QuoteLineItem.getSObjectType(), 'POST');
                lineRec.fieldValues = buildQuoteLineItemFields(pbe, quoteIdRef, quoteLineGroupIdRef);
                listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + lineIndex, lineRec));
                lineIndex++;
            }
        } else {
            for (Integer i = 0; i < count; i++) {
                PricebookEntry pbe = pbes.get(Math.mod(i, pbes.size()));
                RevSalesTrxn.RecordResource lineRec = new RevSalesTrxn.RecordResource(QuoteLineItem.getSObjectType(), 'POST');
                lineRec.fieldValues = buildQuoteLineItemFields(pbe, quoteIdRef, quoteLineGroupIdRef);
                listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + lineIndex, lineRec));
                lineIndex++;
            }
        }
        lineIndexHolder[0] = lineIndex;
    }

    @TestVisible
    private static Map<String, Object> buildQuoteLineItemFields(PricebookEntry pbe, String quoteIdRef, String quoteLineGroupIdRef) {
        return buildQuoteLineItemFields(pbe, quoteIdRef, quoteLineGroupIdRef, 1);
    }

    private static Map<String, Object> buildQuoteLineItemFields(PricebookEntry pbe, String quoteIdRef, String quoteLineGroupIdRef, Decimal quantity) {
        return buildQuoteLineItemFields(pbe, quoteIdRef, quoteLineGroupIdRef, quantity, null, null);
    }

    /**
     * A term-defined line spans the row's own term: it starts today and ends the day before the
     * term's anniversary (start + term - 1 day). A row without a usable term keeps the one-year span.
     */
    private static Map<String, Object> buildQuoteLineItemFields(PricebookEntry pbe, String quoteIdRef, String quoteLineGroupIdRef, Decimal quantity, Decimal rowTerm, String rowTermUnit) {
        Decimal unitPrice = (pbe.UnitPrice != null) ? pbe.UnitPrice : 0;
        String sellingModelType = pbe.ProductSellingModel != null ? String.valueOf(pbe.ProductSellingModel.SellingModelType) : null;
        String pricingTermUnit = pbe.ProductSellingModel != null ? String.valueOf(pbe.ProductSellingModel.PricingTermUnit) : null;
        String billingFrequency = (String.isNotBlank(pricingTermUnit) && PRICING_TERM_TO_BILLING_FREQUENCY.containsKey(pricingTermUnit)) ? PRICING_TERM_TO_BILLING_FREQUENCY.get(pricingTermUnit) : null;
        Map<String, Object> fields = new Map<String, Object>{
            'QuoteId' => quoteIdRef,
            'Product2Id' => pbe.Product2Id,
            'PricebookEntryId' => pbe.Id,
            'Quantity' => (quantity != null && quantity > 0) ? quantity : 1, // rule: no/zero quantity → 1
            'UnitPrice' => unitPrice
        };
        if (String.isNotBlank(quoteLineGroupIdRef)) {
            fields.put('QuoteLineGroupId', quoteLineGroupIdRef);
        }
        if ('TermDefined' == sellingModelType && String.isNotBlank(billingFrequency)) {
            fields.put('StartDate', subscriptionStartDateIso());
            fields.put('EndDate', termEndDateIso(rowTerm, rowTermUnit));
            // The platform sets the selling model's term count by hand; the same count the end date used.
            Integer termCount = usableTermCount(rowTerm, rowTermUnit);
            if (termCount != null) fields.put('SubscriptionTerm', termCount);
            fields.put('PeriodBoundary', 'Anniversary');
            fields.put('BillingFrequency', billingFrequency);
        } else if ('Evergreen' == sellingModelType && String.isNotBlank(billingFrequency)) {
            fields.put('StartDate', subscriptionStartDateIso());
            fields.put('PeriodBoundary', 'Anniversary');
            fields.put('BillingFrequency', billingFrequency);
        }
        return fields;
    }

    // Subscription line dates are relative to today so Set Up Quote runs never produce
    // stale fixed dates. Cached per transaction since buildQuoteLineItemFields is called
    // once per line item (potentially thousands of times).
    private static String startDateIsoCache;

    private static String subscriptionStartDateIso() {
        if (startDateIsoCache == null) {
            startDateIsoCache = DateTime.newInstanceGmt(Date.today(), Time.newInstance(0, 0, 0, 0)).formatGmt('yyyy-MM-dd') + 'T00:00:00.000Z';
        }
        return startDateIsoCache;
    }

    /** The last day of a term that starts today. */
    @TestVisible
    private static String termEndDateIso(Decimal term, String unit) {
        return isoMidnight(termEndDate(Date.today(), term, unit));
    }

    /**
     * The last day of a line that runs `term` units from start, a fraction allowed: the day before the
     * anniversary of its whole terms, plus the fraction of the next term counted in that term's days
     * (the platform's own rule: 1.5 on annual from 2026-12-28 ends 2028-06-27). One year when the term
     * or its unit is unusable.
     */
    @TestVisible
    private static Date termEndDate(Date start, Decimal term, String unit) {
        Integer unitMonths = termInMonths(1, unit);
        Integer unitDays = termInDays(1, unit);
        if (term == null || term <= 0 || (unitMonths == null && unitDays == null)) {
            return start.addYears(1).addDays(-1);
        }
        Integer whole = term.round(System.RoundingMode.DOWN).intValue();
        Decimal fraction = term - whole;
        if (unitMonths != null) {
            Date anniversary = start.addMonths(whole * unitMonths);
            Integer extraDays = 0;
            if (fraction > 0) {
                // The next term ends on the start's own day of the month, not the clamped anniversary's.
                Integer nextTermDays = anniversary.daysBetween(start.addMonths((whole + 1) * unitMonths));
                extraDays = (fraction * nextTermDays).setScale(0, System.RoundingMode.HALF_UP).intValue();
            }
            return anniversary.addDays(extraDays - 1);
        }
        Integer extraDays = (fraction * unitDays).setScale(0, System.RoundingMode.HALF_UP).intValue();
        return start.addDays(whole * unitDays + extraDays - 1);
    }

    private static final Decimal MAX_PRICING_TERM_COUNT = 10000;
    /** The last day a date field holds; a line that would end later cannot be saved. */
    private static final Date MAX_END_DATE = Date.newInstance(4000, 12, 31);

    /**
     * The row's line length (Pricing Term Count) when a version 3 row gives one, else its pricing term as
     * before. Only version 3 rows are checked for a count, so only they are read for one.
     */
    @TestVisible
    private static Decimal lineTermCount(Map<String, Object> item) {
        Decimal count = isLengthVersion(item.get('portableVersion')) ? csvDecimal(csvString(item, 'pricingTermCount')) : null;
        if (count != null) return count;
        // An unversioned row is not checked, so only a whole term is a length; any other keeps the one-year span.
        Decimal term = csvDecimal(csvString(item, 'pricingTerm'));
        return isPositiveWholeNumber(term) ? term : null;
    }

    /** True for a portableVersion of 3, the one that carries each line's length, written as 3, 3.0 or "3". */
    private static Boolean isLengthVersion(Object version) {
        if (version == null) return false;
        try {
            return Decimal.valueOf(String.valueOf(version).trim()) == 3;
        } catch (Exception e) {
            return false;
        }
    }

    /** True when the unit is one a dated line is built with, written in any case. */
    public static Boolean unitSetsEndDate(String unit) {
        if (unit == null) return false;
        for (String known : PRICING_TERM_TO_BILLING_FREQUENCY.keySet()) {
            if (known.equalsIgnoreCase(unit.trim())) return true;
        }
        return false;
    }

    /**
     * Why a row's pricing term count cannot be used, or null when it is blank or usable. It must be a positive
     * number of the row's pricing term unit, on a term-defined row, long enough to span a day and short
     * enough to give a valid end date.
     */
    @TestVisible
    private static String pricingTermCountIssue(Map<String, Object> item, String modelType, String unit) {
        String given = csvString(item, 'pricingTermCount');
        if (given == null) return null;
        if (!isLengthVersion(item.get('portableVersion'))) return 'A pricing term count needs portableVersion 3';
        Decimal count = csvDecimal(given);
        if (count == null || count <= 0) return 'Pricing term count must be a number greater than zero';
        if (modelType != 'TermDefined') return 'A pricing term count applies only to a term-defined row';
        if (!unitSetsEndDate(unit)) {
            return 'A pricing term count needs a pricing term unit that sets an end date';
        }
        if (count > MAX_PRICING_TERM_COUNT) return 'Pricing term count is too long to place an end date';
        try {
            Date lastDay = termEndDate(Date.today(), count, unit);
            if (lastDay < Date.today()) return 'Pricing term count is shorter than one day';
            if (lastDay > MAX_END_DATE) return 'Pricing term count is too long to place an end date';
        } catch (Exception e) {
            return 'Pricing term count is too long to place an end date';
        }
        return null;
    }

    private static Integer termInMonths(Decimal term, String unit) {
        if (!isPositiveWholeNumber(term) || String.isBlank(unit)) return null;
        Integer n = term.intValue();
        String u = unit.trim().toLowerCase();
        if (u == 'months') return n;
        if (u == 'quarterly') return n * 3;
        if (u == 'semi-annual') return n * 6;
        if (u == 'annual' || u == 'years') return n * 12;
        return null;
    }

    private static Integer termInDays(Decimal term, String unit) {
        if (!isPositiveWholeNumber(term) || String.isBlank(unit)) return null;
        String u = unit.trim().toLowerCase();
        if (u == 'days') return term.intValue();
        if (u == 'weekly') return term.intValue() * 7;
        return null;
    }

    /** The row's term count when its unit gives an end date, else null (the one-year span has no count). */
    @TestVisible
    private static Integer usableTermCount(Decimal term, String unit) {
        return termInMonths(term, unit) != null || termInDays(term, unit) != null ? term.intValue() : null;
    }

    private static String isoMidnight(Date d) {
        return DateTime.newInstanceGmt(d, Time.newInstance(0, 0, 0, 0)).formatGmt('yyyy-MM-dd') + 'T00:00:00.000Z';
    }

    /**
     * The rows of a CSV import and the price book entry each one resolved to (by row index). For a
     * check (CsvRowCheck) the items are the distinct rows, each with the number of rows it stands for
     * and the index of the first of them in the file.
     */
    @TestVisible
    private class CsvImportResolution {
        public List<Object> items = new List<Object>();
        public Map<Integer, PricebookEntry> pbeByRowIndex = new Map<Integer, PricebookEntry>();
        public Boolean strictPortable = false;
        public List<Integer> weights;
        public List<Integer> rowNumbers;
        public Id pricebook2Id;

        public Integer weightOf(Integer itemIndex) {
            return weights == null ? 1 : weights[itemIndex];
        }

        public Integer rowNumberOf(Integer itemIndex) {
            return rowNumbers == null ? itemIndex : rowNumbers[itemIndex];
        }
    }

    private static final Set<String> PORTABLE_SELLING_MODEL_TYPES = new Set<String>{ 'OneTime', 'Evergreen', 'TermDefined' };
    private static final Integer PORTABLE_ISSUE_LIMIT = 20;

    /**
     * Resolve every CSV row to a price book entry once, before anything is written. A file whose
     * rows carry portableVersion 2 or 3 (the expanded export) is checked strictly: each row must name
     * one active product and match exactly one active entry by selling model type, term and unit
     * (and by currency in a multi-currency org). Any other file keeps the original product-only
     * resolution.
     */
    @TestVisible
    private static CsvImportResolution resolveCsvImportRows(String csvImportLineItemsJson, Id pricebook2Id, String currencyCode) {
        return resolveCsvImportRows(csvImportLineItemsJson, pricebook2Id, currencyCode, true);
    }

    /**
     * With withEntries false, a file of the earlier layout maps each row that has an entry to a
     * stand-in (its product only), for a check that adds nothing. An expanded file is always
     * resolved to its entries.
     */
    private static CsvImportResolution resolveCsvImportRows(String csvImportLineItemsJson, Id pricebook2Id, String currencyCode, Boolean withEntries) {
        CsvImportResolution out = new CsvImportResolution();
        if (String.isBlank(csvImportLineItemsJson)) return out;
        hasStrictPortableRows(csvImportLineItemsJson);
        if (strictCheckedRows != null && csvImportLineItemsJson.equals(strictCheckedJson)) {
            out.items = strictCheckedRows;
        } else {
            try {
                out.items = (List<Object>) JSON.deserializeUntyped(csvImportLineItemsJson);
            } catch (Exception e) {
                out.items = new List<Object>();
            }
        }
        if (out.items == null || out.items.isEmpty()) {
            out.items = new List<Object>();
            return out;
        }
        out.strictPortable = hasStrictPortableRows(csvImportLineItemsJson);
        if (out.strictPortable) {
            resolveStrictPortableRows(out, pricebook2Id, currencyCode);
        } else {
            resolveLegacyCsvRows(out, pricebook2Id, withEntries);
        }
        return out;
    }

    private static void resolveLegacyCsvRows(CsvImportResolution out, Id pricebook2Id, Boolean withEntries) {
        List<String> allIdentifiers = new List<String>();
        for (Object itemObj : out.items) {
            Map<String, Object> item = csvRow(itemObj);
            String productIdentifier = item != null && item.containsKey('productIdentifier') ? String.valueOf(item.get('productIdentifier')) : null;
            if (String.isNotBlank(productIdentifier)) allIdentifiers.add(productIdentifier.trim());
        }
        Map<String, PricebookEntry> pbeMap = new Map<String, PricebookEntry>();
        if (withEntries) {
            pbeMap = RLM_ProductCatalogPbeService.resolveIdentifiers(allIdentifiers, pricebook2Id);
        } else {
            pbeMap = RLM_ProductCatalogPbeService.productIdsByIdentifierWithEntry(allIdentifiers, pricebook2Id);
        }
        for (Integer rowIndex = 0; rowIndex < out.items.size(); rowIndex++) {
            Map<String, Object> item = csvRow(out.items[rowIndex]);
            String productIdentifier = item != null && item.containsKey('productIdentifier') ? String.valueOf(item.get('productIdentifier')) : null;
            if (String.isBlank(productIdentifier)) continue;
            PricebookEntry pbe = pbeMap.get(productIdentifier.trim());
            if (pbe != null) out.pbeByRowIndex.put(rowIndex, pbe);
        }
    }

    private static void resolveStrictPortableRows(CsvImportResolution out, Id pricebook2Id, String currencyCode) {
        PortableIssues issues = new PortableIssues();
        Set<String> identifiers = new Set<String>();
        for (Integer rowIndex = 0; rowIndex < out.items.size(); rowIndex++) {
            Map<String, Object> item = csvRow(out.items[rowIndex]);
            String identifier = csvString(item, 'productIdentifier');
            if (item == null || !isStrictPortableVersion(item.get('portableVersion'))) {
                issues.add('Row is not in the expanded format (portableVersion 2 or 3)', out, rowIndex, identifier);
                continue;
            } else if (identifier == null) {
                issues.add('Row has no product identifier', out, rowIndex, identifier);
            } else {
                identifiers.add(identifier);
            }
            String modelType = canonicalModelType(csvString(item, 'sellingModelType'));
            if (modelType == null) {
                issues.add('Selling model type must be OneTime, Evergreen or TermDefined', out, rowIndex, identifier);
            }
            String term = csvString(item, 'pricingTerm');
            String unit = csvString(item, 'pricingTermUnit');
            if ((term == null) != (unit == null)) {
                issues.add('Pricing term and unit must be given together', out, rowIndex, identifier);
            } else if (term != null && !isPositiveWholeNumber(csvDecimal(term))) {
                issues.add('Pricing term must be a positive whole number', out, rowIndex, identifier);
            }
            String countIssue = pricingTermCountIssue(item, modelType, unit);
            if (countIssue != null) issues.add(countIssue, out, rowIndex, identifier);
            String qty = csvString(item, 'quantity');
            Decimal qtyValue = csvDecimal(qty);
            if (qty != null && (qtyValue == null || qtyValue <= 0)) {
                issues.add('Quantity must be a number greater than zero', out, rowIndex, identifier);
            }
        }
        if (!issues.isEmpty()) throwPortableIssues(issues);

        // The query matches without regard to case, so the lookups below do too.
        Map<String, Set<Id>> byCode = new Map<String, Set<Id>>();
        Map<String, Set<Id>> byName = new Map<String, Set<Id>>();
        if (!identifiers.isEmpty()) {
            for (Product2 prod : [
                SELECT Id, ProductCode, Name FROM Product2
                WHERE (ProductCode IN :identifiers OR Name IN :identifiers) AND IsActive = true
                WITH USER_MODE
            ]) {
                addProductCandidate(byCode, prod.ProductCode, prod.Id);
                addProductCandidate(byName, prod.Name, prod.Id);
            }
        }
        Map<Integer, Id> productByRow = new Map<Integer, Id>();
        Set<Id> productIds = new Set<Id>();
        for (Integer rowIndex = 0; rowIndex < out.items.size(); rowIndex++) {
            String identifier = csvString(csvRow(out.items[rowIndex]), 'productIdentifier');
            String lowered = identifier.toLowerCase();
            Set<Id> hits = byCode.containsKey(lowered) ? byCode.get(lowered) : byName.get(lowered);
            if (hits == null || hits.isEmpty()) {
                issues.add('No active product matches the identifier', out, rowIndex, identifier);
            } else if (hits.size() > 1) {
                issues.add('More than one active product matches the identifier', out, rowIndex, identifier);
            } else {
                Id productId = new List<Id>(hits)[0];
                productByRow.put(rowIndex, productId);
                productIds.add(productId);
            }
        }
        if (!issues.isEmpty()) throwPortableIssues(issues);

        String pbeSoql = 'SELECT Id, Product2Id, UnitPrice, ProductSellingModel.SellingModelType, ' +
            'ProductSellingModel.PricingTerm, ProductSellingModel.PricingTermUnit FROM PricebookEntry ' +
            'WHERE Product2Id IN :productIds AND Pricebook2Id = :pricebook2Id AND IsActive = true' +
            (String.isNotBlank(currencyCode) ? ' AND CurrencyIsoCode = :currencyCode' : '');
        List<PricebookEntry> entries = Database.queryWithBinds(
            pbeSoql,
            new Map<String, Object>{ 'productIds' => productIds, 'pricebook2Id' => pricebook2Id, 'currencyCode' => currencyCode },
            AccessLevel.USER_MODE
        );
        // One lookup per row: product, selling model type, term and unit together.
        Map<String, List<PricebookEntry>> entriesByKey = new Map<String, List<PricebookEntry>>();
        for (PricebookEntry pbe : entries) {
            if (pbe.ProductSellingModel == null) continue;
            String key = portableEntryKey(
                pbe.Product2Id,
                String.valueOf(pbe.ProductSellingModel.SellingModelType),
                pbe.ProductSellingModel.PricingTerm,
                pbe.ProductSellingModel.PricingTermUnit == null ? null : String.valueOf(pbe.ProductSellingModel.PricingTermUnit)
            );
            if (!entriesByKey.containsKey(key)) entriesByKey.put(key, new List<PricebookEntry>());
            entriesByKey.get(key).add(pbe);
        }
        for (Integer rowIndex = 0; rowIndex < out.items.size(); rowIndex++) {
            Map<String, Object> item = csvRow(out.items[rowIndex]);
            String modelType = canonicalModelType(csvString(item, 'sellingModelType'));
            Decimal term = csvDecimal(csvString(item, 'pricingTerm'));
            String unit = csvString(item, 'pricingTermUnit');
            List<PricebookEntry> matches = entriesByKey.get(portableEntryKey(productByRow.get(rowIndex), modelType, term, unit));
            if (matches != null && matches.size() == 1) {
                out.pbeByRowIndex.put(rowIndex, matches[0]);
            } else {
                issues.add(
                    (matches == null ? 'No' : 'More than one') + ' active price book entry matches the selling model ' + portableTermLabel(modelType, term, unit)
                        + (String.isNotBlank(currencyCode) ? ' in ' + currencyCode : ''),
                    out, rowIndex, csvString(item, 'productIdentifier')
                );
            }
        }
        if (!issues.isEmpty()) throwPortableIssues(issues);
    }

    private static Boolean isPositiveWholeNumber(Decimal value) {
        return value != null && value > 0 && value == value.setScale(0);
    }

    /** True for a portableVersion of 2 (eleven columns) or 3 (adds each line's length), written as 2, 2.0 or "2". */
    public static Boolean isStrictPortableVersion(Object version) {
        if (version == null) return false;
        try {
            Decimal parsed = Decimal.valueOf(String.valueOf(version).trim());
            return parsed == 2 || parsed == 3;
        } catch (Exception e) {
            return false;
        }
    }

    /** The canonical selling model type for a value written in any case, or null when it is not one. */
    private static String canonicalModelType(String value) {
        if (value == null) return null;
        for (String known : PORTABLE_SELLING_MODEL_TYPES) {
            if (known.equalsIgnoreCase(value)) return known;
        }
        return null;
    }

    private static Boolean csvRowsNameAGroup(CsvImportResolution resolution) {
        for (Object rowObj : resolution.items) {
            if (csvString(csvRow(rowObj), 'path') != null) return true;
        }
        return false;
    }

    private static String portableEntryKey(Id productId, String modelType, Decimal term, String unit) {
        return productId + '|' + (modelType == null ? '' : modelType.toLowerCase()) + '|' + (term == null ? '' : term.stripTrailingZeros().toPlainString()) + '|' + (unit == null ? '' : unit.toLowerCase());
    }

    /** A CSV element as a row, or null when it is not a JSON object. */
    private static Map<String, Object> csvRow(Object element) {
        return element instanceof Map<String, Object> ? (Map<String, Object>) element : null;
    }

    private static String csvString(Map<String, Object> item, String key) {
        if (item == null || !item.containsKey(key) || item.get(key) == null) return null;
        String value = String.valueOf(item.get(key)).trim();
        return String.isBlank(value) ? null : value;
    }

    private static Decimal csvDecimal(String value) {
        if (value == null) return null;
        try {
            return Decimal.valueOf(value);
        } catch (Exception e) {
            return null;
        }
    }

    private static String portableTermLabel(String modelType, Decimal term, String unit) {
        return modelType + (term == null ? '' : ' ' + term.stripTrailingZeros().toPlainString() + ' ' + unit);
    }

    private static void addProductCandidate(Map<String, Set<Id>> byKey, String key, Id productId) {
        if (String.isBlank(key)) return;
        String lower = key.toLowerCase();
        if (!byKey.containsKey(lower)) byKey.put(lower, new Set<Id>());
        byKey.get(lower).add(productId);
    }

    /** Distinct refusal messages in first-seen order, each with its row count and first offending row. */
    private class PortableIssues {
        Map<String, Integer> counts = new Map<String, Integer>();
        Map<String, String> firstAt = new Map<String, String>();
        List<String> order = new List<String>();

        /** A problem of the resolution's item, counted once for each row the item stands for. */
        void add(String message, CsvImportResolution resolution, Integer itemIndex, String identifier) {
            Integer rowIndex = resolution.rowNumberOf(itemIndex);
            if (!counts.containsKey(message)) {
                counts.put(message, 0);
                order.add(message);
                firstAt.put(message, 'first at row ' + (rowIndex + 1) + (identifier == null ? '' : ': \'' + identifier + '\''));
            }
            counts.put(message, counts.get(message) + resolution.weightOf(itemIndex));
        }

        Boolean isEmpty() {
            return order.isEmpty();
        }
    }

    private static void throwPortableIssues(PortableIssues issues) {
        List<String> lines = new List<String>();
        for (String message : issues.order) {
            if (lines.size() == PORTABLE_ISSUE_LIMIT) break;
            Integer count = issues.counts.get(message);
            lines.add(message + ' (' + (count > 1 ? count + ' rows, ' : '') + issues.firstAt.get(message) + ')');
        }
        Integer more = issues.order.size() - lines.size();
        throw new RLM_SetUpQuoteException(
            'The CSV cannot be imported: ' + String.join(lines, '; ') + (more > 0 ? '; and ' + more + ' more problem(s)' : '') + '.'
        );
    }

    /**
     * Check a CSV without changing anything, so a file is refused before a run starts.
     * An expanded file on an existing quote is checked against its own price book and currency; on a
     * new one against the Favorite's (when given) or the standard price book, in the Favorite's,
     * Account's or user's currency. Any other file is checked against the standard price book.
     */
    @AuraEnabled(cacheable=false)
    public static String validatePortableCsvImport(String csvImportLineItemsJson, String quoteId, String accountId, String favoriteDeveloperName) {
        try {
            Input in0 = new Input();
            in0.isCreate = String.isBlank(quoteId);
            if (!in0.isCreate) {
                try {
                    in0.quoteId = Id.valueOf(quoteId);
                } catch (Exception e) {
                    throw new RLM_SetUpQuoteException('A valid Quote Id is required for the expanded CSV check.');
                }
            }
            in0.quoteAccountId = accountId;
            in0.favoriteDeveloperName = favoriteDeveloperName;
            in0.csvImportLineItemsJson = csvImportLineItemsJson;
            CsvRowCheck rows = new CsvRowCheck();
            rows.add(parseRowList(csvImportLineItemsJson));
            CsvImportResolution resolution = resolveCheckedCsvRows(in0, rows);
            return JSON.serialize(new Map<String, Object>{
                'success' => true,
                'lineItemCount' => linesOf(resolution),
                'bundleIdentifiers' => sampleBundleIdentifiers(resolution)
            });
        } catch (RLM_SetUpQuoteException e) {
            return JSON.serialize(new Map<String, Object>{ 'success' => false, 'errorMessage' => e.getMessage() });
        } catch (RLM_FavoriteService.FavoriteConfigurationException e) {
            return JSON.serialize(new Map<String, Object>{ 'success' => false, 'errorMessage' => e.getMessage() });
        } catch (Exception e) {
            return JSON.serialize(new Map<String, Object>{ 'success' => false, 'errorMessage' => 'The CSV could not be checked.' });
        }
    }

    @TestVisible
    private static Integer addLineItemsFromCsvImport(CsvImportResolution resolution, Map<String, String> pathToGroupRef, List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords, List<Integer> lineIndexHolder, String quoteIdRef) {
        List<Object> items = resolution.items;
        if (items == null || items.isEmpty()) return 0;
        Integer lineIndex = lineIndexHolder[0];
        Integer linesAdded = 0;
        Map<String, Integer> sortByGroup = new Map<String, Integer>();
        for (Integer rowIndex = 0; rowIndex < items.size(); rowIndex++) {
            Map<String, Object> item = csvRow(items[rowIndex]);
            String path = item != null && item.containsKey('path') && item.get('path') != null ? String.valueOf(item.get('path')) : null;
            String productIdentifier = item != null && item.containsKey('productIdentifier') ? String.valueOf(item.get('productIdentifier')) : null;
            Object qtyObj = (item != null && item.containsKey('quantity')) ? item.get('quantity') : null;
            // Rule: if no quantity is provided (or it is non-numeric), treat quantity as 1
            Decimal qty = parseCsvQuantity(qtyObj);
            if (String.isBlank(productIdentifier)) continue;
            String quoteLineGroupIdRef = null;
            if (String.isNotBlank(path)) {
                String groupRef = pathToGroupRef.get(path);
                if (String.isBlank(groupRef)) continue;
                quoteLineGroupIdRef = '@{' + groupRef + '.id}';
            }
            PricebookEntry pbe = resolution.pbeByRowIndex.get(rowIndex);
            if (pbe == null) continue;
            RevSalesTrxn.RecordResource lineRec = new RevSalesTrxn.RecordResource(QuoteLineItem.getSObjectType(), 'POST');
            lineRec.fieldValues = buildQuoteLineItemFields(pbe, quoteIdRef, quoteLineGroupIdRef, qty, lineTermCount(item), csvString(item, 'pricingTermUnit'));
            lineRec.fieldValues.put('SortOrder', csvLineSortOrder(item, quoteLineGroupIdRef, sortByGroup));
            listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + lineIndex, lineRec));
            lineIndex++;
            linesAdded++;
        }
        lineIndexHolder[0] = lineIndex;
        return linesAdded;
    }

    /**
     * Parse a CSV row quantity defensively. Missing, blank, or non-numeric
     * values (e.g. "1,000" or "two") default to 1 instead of throwing and
     * aborting the entire Set Up Quote run.
     */
    @TestVisible
    private static Decimal parseCsvQuantity(Object qtyObj) {
        if (qtyObj instanceof Integer) return (Integer) qtyObj;
        if (qtyObj instanceof Decimal) return (Decimal) qtyObj;
        if (qtyObj == null) return 1;
        String s = String.valueOf(qtyObj);
        if (String.isBlank(s)) return 1;
        try {
            return Decimal.valueOf(s.trim());
        } catch (Exception e) {
            return 1;
        }
    }

    private static Integer addLineItemsFromCsvImportToResolvedGroups(
        CsvImportResolution resolution,
        Map<String, String> pathToGroupTarget,
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords,
        List<Integer> lineIndexHolder,
        String quoteIdRef
    ) {
        List<Object> items = resolution.items;
        if (items == null || items.isEmpty()) return 0;
        Integer lineIndex = lineIndexHolder[0];
        Integer linesAdded = 0;
        Map<String, Integer> sortByGroup = new Map<String, Integer>();
        for (Integer rowIndex = 0; rowIndex < items.size(); rowIndex++) {
            Map<String, Object> item = csvRow(items[rowIndex]);
            String path = item != null && item.containsKey('path') && item.get('path') != null ? String.valueOf(item.get('path')) : null;
            String productIdentifier = item != null && item.containsKey('productIdentifier') ? String.valueOf(item.get('productIdentifier')) : null;
            Object qtyObj = (item != null && item.containsKey('quantity')) ? item.get('quantity') : null;
            Decimal qty = parseCsvQuantity(qtyObj);
            if (String.isBlank(productIdentifier)) continue;
            String groupTarget = null;
            if (String.isNotBlank(path)) {
                groupTarget = pathToGroupTarget.get(path);
                if (String.isBlank(groupTarget)) continue;
            }
            PricebookEntry pbe = resolution.pbeByRowIndex.get(rowIndex);
            if (pbe == null) continue;
            RevSalesTrxn.RecordResource lineRec = new RevSalesTrxn.RecordResource(QuoteLineItem.getSObjectType(), 'POST');
            lineRec.fieldValues = buildQuoteLineItemFields(pbe, quoteIdRef, groupTarget, qty, lineTermCount(item), csvString(item, 'pricingTermUnit'));
            lineRec.fieldValues.put('SortOrder', csvLineSortOrder(item, groupTarget, sortByGroup));
            listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + lineIndex, lineRec));
            lineIndex++;
            linesAdded++;
        }
        lineIndexHolder[0] = lineIndex;
        return linesAdded;
    }

    /**
     * The line's place among its group's lines. A row that carries its own position in the file
     * (the builder numbers rows per group, so a long file split into batches keeps one order) uses
     * it; otherwise lines are numbered 1, 2, 3 ... in file order within each group of this request.
     */
    private static Integer csvLineSortOrder(Map<String, Object> item, String groupKey, Map<String, Integer> sortByGroup) {
        Decimal given = csvDecimal(csvString(item, 'sortOrder'));
        if (isPositiveWholeNumber(given)) return given.intValue();
        Integer next = (sortByGroup.containsKey(groupKey) ? sortByGroup.get(groupKey) : 0) + 1;
        sortByGroup.put(groupKey, next);
        return next;
    }

    /** Same as addLineItemsFromCsvImport but QuoteLineItem has no QuoteLineGroupId (path not matched to groups). */
    private static Integer addLineItemsFromCsvImportUngrouped(
        CsvImportResolution resolution,
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords,
        List<Integer> lineIndexHolder,
        String quoteIdRef
    ) {
        List<Object> items = resolution.items;
        if (items == null || items.isEmpty()) return 0;
        Integer lineIndex = lineIndexHolder[0];
        Integer linesAdded = 0;
        Map<String, Integer> sortByGroup = new Map<String, Integer>();
        for (Integer rowIndex = 0; rowIndex < items.size(); rowIndex++) {
            Map<String, Object> item = csvRow(items[rowIndex]);
            String productIdentifier = item != null && item.containsKey('productIdentifier') ? String.valueOf(item.get('productIdentifier')) : null;
            Object qtyObj = (item != null && item.containsKey('quantity')) ? item.get('quantity') : null;
            Decimal qty = parseCsvQuantity(qtyObj);
            if (String.isBlank(productIdentifier)) continue;
            PricebookEntry pbe = resolution.pbeByRowIndex.get(rowIndex);
            if (pbe == null) continue;
            RevSalesTrxn.RecordResource lineRec = new RevSalesTrxn.RecordResource(QuoteLineItem.getSObjectType(), 'POST');
            lineRec.fieldValues = buildQuoteLineItemFields(pbe, quoteIdRef, null, qty, lineTermCount(item), csvString(item, 'pricingTermUnit'));
            lineRec.fieldValues.put('SortOrder', csvLineSortOrder(item, '', sortByGroup));
            listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + lineIndex, lineRec));
            lineIndex++;
            linesAdded++;
        }
        lineIndexHolder[0] = lineIndex;
        return linesAdded;
    }

    private static void addLineItemsFromRepeatBuyAssignments(
        String repeatBuyAssignmentsJson,
        Map<String, String> pathToGroupRef,
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords,
        Id pricebook2Id,
        List<Integer> lineIndexHolder,
        String quoteIdRef
    ) {
        if (String.isBlank(repeatBuyAssignmentsJson) || pathToGroupRef == null || pathToGroupRef.isEmpty()) return;
        List<Object> rows;
        try {
            rows = (List<Object>) JSON.deserializeUntyped(repeatBuyAssignmentsJson);
        } catch (Exception e) {
            return;
        }
        if (rows == null || rows.isEmpty()) return;

        // The rows were resolved when they were checked, before any edit; the same entries are added.
        Map<Integer, PricebookEntry> pbeByRow = resolveRepeatBuyRows(repeatBuyAssignmentsJson, rows, pricebook2Id, true);
        Integer lineIndex = lineIndexHolder[0];

        for (Integer rowIndex = 0; rowIndex < rows.size(); rowIndex++) {
            Map<String, Object> row = rows[rowIndex] instanceof Map<String, Object> ? (Map<String, Object>) rows[rowIndex] : null;
            if (row == null) continue;
            Boolean removed = row.containsKey('removed') && row.get('removed') == true;
            if (removed) continue;

            if (!repeatBuyRowNamesProduct(row)) continue;
            String sourcePath = row.containsKey('sourcePath') ? String.valueOf(row.get('sourcePath')) : null;
            String targetPath = row.containsKey('targetPath') ? String.valueOf(row.get('targetPath')) : null;
            if (String.isBlank(targetPath)) targetPath = sourcePath;
            if (String.isBlank(targetPath)) continue;

            Decimal qty = 1;
            if (row.containsKey('quantity') && row.get('quantity') != null) {
                try {
                    qty = Decimal.valueOf(String.valueOf(row.get('quantity')));
                } catch (Exception e) {
                    qty = 1;
                }
            }
            if (qty == null || qty <= 0) qty = 1;

            PricebookEntry pbe = pbeByRow.get(rowIndex);
            if (pbe == null) continue;

            Boolean duplicateToTarget = row.containsKey('duplicateToTarget') && row.get('duplicateToTarget') == true;
            if (duplicateToTarget && String.isNotBlank(sourcePath) && sourcePath != targetPath) {
                String srcRef = pathToGroupRef.get(sourcePath);
                if (String.isNotBlank(srcRef)) {
                    RevSalesTrxn.RecordResource srcLineRec = new RevSalesTrxn.RecordResource(QuoteLineItem.getSObjectType(), 'POST');
                    srcLineRec.fieldValues = buildQuoteLineItemFields(pbe, quoteIdRef, '@{' + srcRef + '.id}', qty);
                    listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + lineIndex, srcLineRec));
                    lineIndex++;
                }
            }

            String tgtRef = pathToGroupRef.get(targetPath);
            if (String.isBlank(tgtRef)) continue;
            RevSalesTrxn.RecordResource lineRec = new RevSalesTrxn.RecordResource(QuoteLineItem.getSObjectType(), 'POST');
            lineRec.fieldValues = buildQuoteLineItemFields(pbe, quoteIdRef, '@{' + tgtRef + '.id}', qty);
            listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + lineIndex, lineRec));
            lineIndex++;
        }
        lineIndexHolder[0] = lineIndex;
    }

    @AuraEnabled(cacheable=false)
    public static List<Map<String, String>> getAccountsForRepeatBuy() {
        List<Map<String, String>> out = new List<Map<String, String>>();
        for (Account a : [
            SELECT Id, Name
            FROM Account
            WITH USER_MODE
            ORDER BY Name
            LIMIT 200
        ]) {
            out.add(new Map<String, String>{
                'value' => a.Id,
                'label' => String.isNotBlank(a.Name) ? a.Name : ('Account ' + a.Id)
            });
        }
        return out;
    }

    @AuraEnabled(cacheable=false)
    public static List<Map<String, String>> getRecentQuotesForRepeatBuy(String accountId) {
        List<Map<String, String>> out = new List<Map<String, String>>();
        if (String.isBlank(accountId)) return out;
        List<Quote> rows = [
            SELECT Id, Name, QuoteNumber, Status, LastModifiedDate
            FROM Quote
            WHERE AccountId = :accountId OR QuoteAccountId = :accountId
            WITH USER_MODE
            ORDER BY LastModifiedDate DESC
            LIMIT 10
        ];
        for (Quote q : rows) {
            out.add(new Map<String, String>{
                'value' => q.Id,
                'label' => (String.isNotBlank(q.Name) ? q.Name : q.QuoteNumber) + ' (' + q.QuoteNumber + ')',
                'status' => String.valueOf(q.Status),
                'lastModified' => String.valueOf(q.LastModifiedDate)
            });
        }
        return out;
    }

    // Bounds for the repeat-buy preview so a caller-supplied selection can't exhaust
    // query-row/heap limits (the flow targets large deals, so quotes can be big).
    @TestVisible
    private static final Integer MAX_REPEAT_BUY_QUOTES = 50;
    @TestVisible
    private static final Integer MAX_REPEAT_BUY_LINES = 5000;

    @AuraEnabled(cacheable=false)
    public static String getRepeatBuyLines(String quoteIdsJson) {
        if (String.isBlank(quoteIdsJson)) return '[]';
        List<Object> arr = (List<Object>) JSON.deserializeUntyped(quoteIdsJson);
        Set<Id> quoteIds = new Set<Id>();
        for (Object o : arr) {
            if (o != null && String.isNotBlank(String.valueOf(o))) {
                try {
                    quoteIds.add(Id.valueOf(String.valueOf(o)));
                } catch (Exception e) {
                    // Skip malformed quote ids.
                    System.debug(LoggingLevel.WARN, 'RLM_SetUpQuoteInvocable: skipping malformed quote id: ' + e.getMessage());
                }
            }
        }
        if (quoteIds.isEmpty()) return '[]';
        if (quoteIds.size() > MAX_REPEAT_BUY_QUOTES) {
            throw new RLM_SetUpQuoteException('Select at most ' + MAX_REPEAT_BUY_QUOTES + ' quotes for repeat buy.');
        }

        Map<Id, Quote> quoteById = new Map<Id, Quote>([
            SELECT Id, Name, QuoteNumber, Status, LastModifiedDate
            FROM Quote
            WHERE Id IN :quoteIds
            WITH USER_MODE
        ]);

        // Dynamic net-total field fallback by org capability.
        String netField = 'TotalPrice';
        Map<String, Schema.SObjectField> fld = Schema.SObjectType.QuoteLineItem.fields.getMap();
        if (fld.containsKey('NetAmount')) netField = 'NetAmount';
        else if (fld.containsKey('SBQQ__NetTotal__c')) netField = 'SBQQ__NetTotal__c';

        String soql =
            'SELECT Id, QuoteId, Quantity, UnitPrice, Product2Id, Product2.Name, Product2.ProductCode, QuoteLineGroupId, QuoteLineGroup.Name, ' +
            netField +
            ' FROM QuoteLineItem WHERE QuoteId IN :quoteIds WITH USER_MODE' +
            ' ORDER BY QuoteId, QuoteLineGroup.Name, CreatedDate' +
            ' LIMIT ' + String.valueOf(MAX_REPEAT_BUY_LINES + 1);
        List<QuoteLineItem> lines = Database.query(soql);
        // Defensive backstop: never let an oversized selection blow heap/row limits in this
        // preview. Fail with guidance rather than silently truncating the previewed lines.
        if (lines.size() > MAX_REPEAT_BUY_LINES) {
            throw new RLM_SetUpQuoteException(
                'The selected quotes have too many lines to preview at once. Select fewer or smaller quotes.');
        }

        // A line whose product has no active entry in the standard price book cannot be added to a new
        // quote; say so here so the page can stop before a run drops it. The line's own product is
        // checked, and the page hands its Id back so the run adds that product.
        Set<Id> lineProductIds = new Set<Id>();
        for (QuoteLineItem li : lines) {
            if (li.Product2Id != null) lineProductIds.add(li.Product2Id);
        }
        Set<Id> priceable = RLM_ProductCatalogPbeService.productIdsWithEntry(lineProductIds, getStandardPricebookId());

        Map<Id, List<Map<String, Object>>> grouped = new Map<Id, List<Map<String, Object>>>();
        for (QuoteLineItem li : lines) {
            if (!grouped.containsKey(li.QuoteId)) grouped.put(li.QuoteId, new List<Map<String, Object>>());
            grouped.get(li.QuoteId).add(new Map<String, Object>{
                'lineId' => li.Id,
                'groupName' => (li.QuoteLineGroup != null && String.isNotBlank(li.QuoteLineGroup.Name)) ? li.QuoteLineGroup.Name : 'Ungrouped',
                'productName' => (li.Product2 != null ? li.Product2.Name : null),
                'productCode' => (li.Product2 != null ? li.Product2.ProductCode : null),
                'productId' => li.Product2Id,
                'historicalQuantity' => li.Quantity,
                'editableQuantity' => li.Quantity,
                'historicalUnitPrice' => li.UnitPrice,
                'historicalNetTotal' => li.get(netField),
                'canBePriced' => li.Product2Id != null && priceable.contains(li.Product2Id)
            });
        }

        List<Map<String, Object>> payload = new List<Map<String, Object>>();
        for (Id qId : quoteIds) {
            Quote q = quoteById.get(qId);
            if (q == null) continue;
            payload.add(new Map<String, Object>{
                'quoteId' => q.Id,
                'quoteLabel' => (String.isNotBlank(q.Name) ? q.Name : q.QuoteNumber) + ' (' + q.QuoteNumber + ')',
                'status' => q.Status,
                'lines' => (grouped.containsKey(qId) ? grouped.get(qId) : new List<Map<String, Object>>())
            });
        }
        return JSON.serialize(payload);
    }

    private static Integer addChildGroups(
        List<Object> children,
        String parentRef,
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords,
        List<String> groupRefs,
        Integer refIdx,
        Integer sortOrder,
        String parentPath,
        Map<String, Integer> countsMap,
        List<PricebookEntry> pbes,
        Map<String, PricebookEntry> productSetPbeMap,
        String productSetMode,
        List<Integer> lineIndexHolder,
        Map<String, String> pathToGroupRef,
        String quoteIdRef
    ) {
        for (Integer ci = 0; ci < children.size(); ci++) {
            Map<String, Object> node = (Map<String, Object>) children.get(ci);
            String path = node.containsKey('path') ? String.valueOf(node.get('path')) : (parentPath != '' ? parentPath + '-' + ci : String.valueOf(ci));
            String name = node.containsKey('name') ? String.valueOf(node.get('name')).trim() : ('Group ' + path);
            if (String.isBlank(name)) name = 'Group ' + path;
            String refName = 'refGrp_' + refIdx++;
            if (pathToGroupRef != null) pathToGroupRef.put(path, refName);
            RevSalesTrxn.RecordResource rec = new RevSalesTrxn.RecordResource(QuoteLineGroup.getSObjectType(), 'POST');
            rec.fieldValues = new Map<String, Object>{
                'Name' => name, 'QuoteId' => quoteIdRef, 'ParentQuoteLineGroupId' => '@{' + parentRef + '.id}', 'SortOrder' => sortOrder++
            };
            listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(refName, rec));
            groupRefs.add(refName);
            addLineItemsForGroup(path, refName, countsMap, listOfRecords, pbes, productSetPbeMap, productSetMode, lineIndexHolder, quoteIdRef);
            List<Object> sub = (List<Object>) node.get('children');
            if (sub != null && !sub.isEmpty()) sortOrder = addChildGroups(sub, refName, listOfRecords, groupRefs, refIdx, sortOrder, path, countsMap, pbes, productSetPbeMap, productSetMode, lineIndexHolder, pathToGroupRef, quoteIdRef);
            refIdx = groupRefs.size();
        }
        return sortOrder;
    }

    private static String getPathByIndex(Map<String, Object> treeMap, Integer index) {
        List<String> paths = new List<String>();
        List<Object> parents = (List<Object>) treeMap.get('parents');
        if (parents == null) return '';
        collectPaths(parents, '', paths);
        return index < paths.size() ? paths.get(index) : '';
    }

    private static void collectPaths(List<Object> nodes, String basePath, List<String> out) {
        for (Integer i = 0; i < nodes.size(); i++) {
            Map<String, Object> n = (Map<String, Object>) nodes.get(i);
            String path = basePath != '' ? basePath + '-' + i : String.valueOf(i);
            out.add(path);
            List<Object> children = (List<Object>) n.get('children');
            if (children != null && !children.isEmpty()) collectPaths(children, path, out);
        }
    }

    private static String runTree(Input in0) {
        List<String> parentNames = in0.parentGroupNames != null ? in0.parentGroupNames : new List<String>();
        if (parentNames.isEmpty()) {
            throw new RLM_SetUpQuoteException('Add at least one parent group. Enter a parent group name and click Next, then choose 2 for "Add another parent?".');
        }
        Boolean isCreate = (in0.isCreate == true);
        Boolean largeDeal = (in0.largeDeal == true);
        List<String> subgroupCSVList = in0.subgroupNamesPerParent != null ? in0.subgroupNamesPerParent : new List<String>();
        List<String> countCSVList = in0.productCountsPerParent != null ? in0.productCountsPerParent : new List<String>();
        // Pad to match parent count (flow may send shorter lists)
        while (subgroupCSVList.size() < parentNames.size()) subgroupCSVList.add('');
        while (countCSVList.size() < parentNames.size()) countCSVList.add('');

        // These paths take no CSV, so a Favorite's price book and currency cannot be honoured.
        if (isCreate && String.isNotBlank(in0.favoriteDeveloperName)) refuseFavoriteWithoutExpandedCsv();
        Id pricebook2Id = getRequestedPricebookId(in0);
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords = new List<RevSalesTrxn.RecordWithReferenceRequest>();

        RevSalesTrxn.RecordResource headerRecord;
        if (isCreate) {
            if (String.isBlank(in0.newQuoteName)) throw new RLM_SetUpQuoteException('New quote name required when creating.');
            headerRecord = new RevSalesTrxn.RecordResource(Quote.getSObjectType(), 'POST');
            Map<String, Object> headerFields = buildCreateQuoteHeaderFields(in0, pricebook2Id, null);
            if (largeDeal) headerFields.put('IsLargeDeal', true);
            headerRecord.fieldValues = headerFields;
        } else {
            if (String.isBlank(in0.quoteId)) throw new RLM_SetUpQuoteException('Quote Id required when modifying.');
            headerRecord = new RevSalesTrxn.RecordResource(Quote.getSObjectType(), 'PATCH', in0.quoteId);
            if (largeDeal) headerRecord.fieldValues = new Map<String, Object>{ 'IsLargeDeal' => true };
        }
        listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refHeader', headerRecord));

        List<String> groupRefs = new List<String>();
        List<Integer> groupsPerParent = new List<Integer>();
        Integer sortOrder = 1;
        for (Integer p = 0; p < parentNames.size(); p++) {
            String raw = parentNames[p];
            String parentName = String.isNotBlank(raw) ? raw.trim() : ('Group ' + (p + 1));
            String refTop = 'refTop' + (p + 1);
            RevSalesTrxn.RecordResource topRec = new RevSalesTrxn.RecordResource(QuoteLineGroup.getSObjectType(), 'POST');
            topRec.fieldValues = new Map<String, Object>{
                'Name' => parentName,
                'QuoteId' => '@{refHeader.id}',
                'SortOrder' => sortOrder++
            };
            listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(refTop, topRec));
            groupRefs.add(refTop);
            List<String> subgroups = new List<String>();
            if (p < subgroupCSVList.size() && String.isNotBlank(subgroupCSVList[p])) {
                for (String s : subgroupCSVList[p].split(',')) {
                    String t = s.trim();
                    if (String.isNotBlank(t)) subgroups.add(t);
                }
            }
            groupsPerParent.add(1 + subgroups.size());
            for (Integer s = 0; s < subgroups.size(); s++) {
                String refNest = 'refNest' + (p + 1) + '_' + (s + 1);
                RevSalesTrxn.RecordResource nestRec = new RevSalesTrxn.RecordResource(QuoteLineGroup.getSObjectType(), 'POST');
                nestRec.fieldValues = new Map<String, Object>{
                    'Name' => subgroups[s],
                    'QuoteId' => '@{refHeader.id}',
                    'ParentQuoteLineGroupId' => '@{' + refTop + '.id}',
                    'SortOrder' => sortOrder++
                };
                listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(refNest, nestRec));
                groupRefs.add(refNest);
            }
        }

        List<Integer> productCounts = new List<Integer>();
        for (Integer p = 0; p < parentNames.size(); p++) {
            Integer numGroupsForParent = p < groupsPerParent.size() ? groupsPerParent.get(p) : 1;
            String csv = p < countCSVList.size() ? countCSVList[p] : '';
            List<Integer> counts = parseProductCounts(csv, numGroupsForParent);
            productCounts.addAll(counts);
        }

        List<PricebookEntry> pbes = loadDemoRotationPricebookEntries(pricebook2Id);
        if (pbes.isEmpty()) throw new RLM_SetUpQuoteException('No valid price book entries found.');

        Integer lineIndex = 0;
        for (Integer g = 0; g < groupRefs.size(); g++) {
            Integer count = g < productCounts.size() ? productCounts.get(g) : 0;
            if (count == null || count <= 0) continue;
            String groupRef = groupRefs.get(g);
            for (Integer i = 0; i < count; i++) {
                PricebookEntry pbe = pbes.get(Math.mod(i, pbes.size()));
                RevSalesTrxn.RecordResource lineRec = new RevSalesTrxn.RecordResource(QuoteLineItem.getSObjectType(), 'POST');
                lineRec.fieldValues = buildQuoteLineItemFields(pbe, '@{refHeader.id}', '@{' + groupRef + '.id}');
                listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + lineIndex, lineRec));
                lineIndex++;
            }
        }

        RevSalesTrxn.GraphRequest graph = new RevSalesTrxn.GraphRequest('SetUpQuoteInvocable', listOfRecords);
        PstPrefs prefs = resolvePstPrefs(in0);
        RevSalesTrxn.PlaceSalesTransactionResponse resp = RevSalesTrxn.PlaceSalesTransactionExecutor.execute(
            graph,
            prefs.pricingPref,
            RevSalesTrxn.ConfigurationExecutionEnum.FORCE,
            new RevSalesTrxn.ConfigurationOptionsInput(),
            null,
            prefs.catalogRatesPref,
            prefs.taxPref,
            null
        );
        if (resp == null || !resp.isSuccess) {
            throw new RLM_SetUpQuoteException(resp != null && resp.errorResponse != null ? String.valueOf(resp.errorResponse) : 'PST execution failed');
        }
        return isCreate ? resp.salesTransactionId : in0.quoteId;
    }

    private static String run(Input in0) {
        Boolean isCreate = (in0.isCreate == true);
        if (in0.numTopLevel == null) throw new RLM_SetUpQuoteException('Add at least one parent group or provide number of top-level groups.');
        Integer numTop = Math.max(1, Math.min(in0.numTopLevel, MAX_TOP_LEVEL));
        Integer numNested = in0.numNestedPerTop == null ? 0 : Math.max(0, Math.min(in0.numNestedPerTop, MAX_NESTED_PER_TOP));
        Boolean largeDeal = (in0.largeDeal == true);

        List<Integer> productCounts = parseProductCounts(in0.productCountsCSV, numTop * (1 + numNested));

        // These paths take no CSV, so a Favorite's price book and currency cannot be honoured.
        if (isCreate && String.isNotBlank(in0.favoriteDeveloperName)) refuseFavoriteWithoutExpandedCsv();
        Id pricebook2Id = getRequestedPricebookId(in0);
        List<RevSalesTrxn.RecordWithReferenceRequest> listOfRecords = new List<RevSalesTrxn.RecordWithReferenceRequest>();

        RevSalesTrxn.RecordResource headerRecord;
        if (isCreate) {
            if (String.isBlank(in0.newQuoteName)) throw new RLM_SetUpQuoteException('New quote name required when creating.');
            headerRecord = new RevSalesTrxn.RecordResource(Quote.getSObjectType(), 'POST');
            Map<String, Object> headerFields = buildCreateQuoteHeaderFields(in0, pricebook2Id, null);
            if (largeDeal) headerFields.put('IsLargeDeal', true);
            headerRecord.fieldValues = headerFields;
        } else {
            if (String.isBlank(in0.quoteId)) throw new RLM_SetUpQuoteException('Quote Id required when modifying.');
            headerRecord = new RevSalesTrxn.RecordResource(Quote.getSObjectType(), 'PATCH', in0.quoteId);
            if (largeDeal) headerRecord.fieldValues = new Map<String, Object>{ 'IsLargeDeal' => true };
        }
        listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refHeader', headerRecord));

        List<String> groupRefs = new List<String>();
        Integer sortOrder = 1;
        for (Integer t = 1; t <= numTop; t++) {
            RevSalesTrxn.RecordResource topRec = new RevSalesTrxn.RecordResource(QuoteLineGroup.getSObjectType(), 'POST');
            topRec.fieldValues = new Map<String, Object>{
                'Name' => 'Group ' + t,
                'QuoteId' => '@{refHeader.id}',
                'SortOrder' => sortOrder++
            };
            String refTop = 'refTop' + t;
            listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(refTop, topRec));
            groupRefs.add(refTop);
            for (Integer n = 1; n <= numNested; n++) {
                RevSalesTrxn.RecordResource nestRec = new RevSalesTrxn.RecordResource(QuoteLineGroup.getSObjectType(), 'POST');
                nestRec.fieldValues = new Map<String, Object>{
                    'Name' => 'Nested ' + t + '-' + n,
                    'QuoteId' => '@{refHeader.id}',
                    'ParentQuoteLineGroupId' => '@{' + refTop + '.id}',
                    'SortOrder' => sortOrder++
                };
                String refNest = 'refNest' + t + '_' + n;
                listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest(refNest, nestRec));
                groupRefs.add(refNest);
            }
        }

        List<PricebookEntry> pbes = loadDemoRotationPricebookEntries(pricebook2Id);
        if (pbes.isEmpty()) throw new RLM_SetUpQuoteException('No valid price book entries found.');

        Integer lineIndex = 0;
        for (Integer g = 0; g < groupRefs.size(); g++) {
            Integer count = g < productCounts.size() ? productCounts.get(g) : 0;
            if (count == null || count <= 0) continue;
            String groupRef = groupRefs.get(g);
            for (Integer i = 0; i < count; i++) {
                PricebookEntry pbe = pbes.get(Math.mod(i, pbes.size()));
                RevSalesTrxn.RecordResource lineRec = new RevSalesTrxn.RecordResource(QuoteLineItem.getSObjectType(), 'POST');
                lineRec.fieldValues = buildQuoteLineItemFields(pbe, '@{refHeader.id}', '@{' + groupRef + '.id}');
                listOfRecords.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + lineIndex, lineRec));
                lineIndex++;
            }
        }

        RevSalesTrxn.GraphRequest graph = new RevSalesTrxn.GraphRequest('SetUpQuoteInvocable', listOfRecords);
        PstPrefs prefs = resolvePstPrefs(in0);
        RevSalesTrxn.PlaceSalesTransactionResponse resp = RevSalesTrxn.PlaceSalesTransactionExecutor.execute(
            graph,
            prefs.pricingPref,
            RevSalesTrxn.ConfigurationExecutionEnum.FORCE,
            new RevSalesTrxn.ConfigurationOptionsInput(),
            null,
            prefs.catalogRatesPref,
            prefs.taxPref,
            null
        );
        if (resp == null || !resp.isSuccess) {
            throw new RLM_SetUpQuoteException(resp != null && resp.errorResponse != null ? String.valueOf(resp.errorResponse) : 'PST execution failed');
        }
        return isCreate ? resp.salesTransactionId : in0.quoteId;
    }

    private static List<Integer> parseProductCounts(String csv, Integer expectedSize) {
        List<Integer> counts = new List<Integer>();
        if (expectedSize == null || expectedSize <= 0) return counts;
        if (String.isNotBlank(csv)) {
            for (String s : csv.split(',')) {
                s = s.trim();
                if (String.isBlank(s)) counts.add(0);
                else {
                    try { counts.add(Integer.valueOf(s)); } catch (Exception e) { counts.add(0); }
                }
            }
        }
        while (counts.size() < expectedSize) counts.add(0);
        return counts;
    }

    /** All group paths in hierarchy JSON (same path rules as PST group creation). Used for CSV import preview. */
    public static void collectHierarchyPathsIntoSet(String hierarchyJson, Set<String> pathsOut) {
        if (String.isBlank(hierarchyJson) || pathsOut == null) {
            return;
        }
        try {
            Map<String, Object> treeMap = (Map<String, Object>) JSON.deserializeUntyped(hierarchyJson);
            List<Object> parentsList = (List<Object>) treeMap.get('parents');
            if (parentsList == null) {
                return;
            }
            for (Integer pi = 0; pi < parentsList.size(); pi++) {
                Map<String, Object> parentNode = (Map<String, Object>) parentsList.get(pi);
                String path = parentNode.containsKey('path') ? String.valueOf(parentNode.get('path')) : String.valueOf(pi);
                pathsOut.add(path);
                List<Object> children = (List<Object>) parentNode.get('children');
                if (children != null && !children.isEmpty()) {
                    collectHierarchyChildPaths(children, path, pathsOut);
                }
            }
        } catch (Exception e) {
            // Malformed hierarchy JSON — return whatever paths were collected so far.
            System.debug(LoggingLevel.WARN, 'RLM_SetUpQuoteInvocable: hierarchy path collection failed: ' + e.getMessage());
        }
    }

    private static void collectHierarchyChildPaths(List<Object> children, String parentPath, Set<String> pathsOut) {
        for (Integer ci = 0; ci < children.size(); ci++) {
            Map<String, Object> node = (Map<String, Object>) children.get(ci);
            String path = node.containsKey('path')
                ? String.valueOf(node.get('path'))
                : (parentPath != '' ? parentPath + '-' + ci : String.valueOf(ci));
            pathsOut.add(path);
            List<Object> sub = (List<Object>) node.get('children');
            if (sub != null && !sub.isEmpty()) {
                collectHierarchyChildPaths(sub, path, pathsOut);
            }
        }
    }

    /**
     * Counts the QuoteLineItems a CSV import will produce, mirroring the exact rules of
     * addLineItemsFromCsvImport so the preview total matches the actual import:
     *   - A row with no productIdentifier, or one that does not resolve to a PricebookEntry, is not counted.
     *   - A row whose path is non-blank but does NOT match any hierarchy path is skipped
     *     (in the import its group ref resolves blank and the row is dropped).
     *   - A row with a blank/missing path IS counted: the import adds it as an ungrouped
     *     line on the quote, so excluding it here would undercount the projection.
     * Each surviving row counts as one QuoteLineItem (quantity lives on the line, not as extra rows).
     */
    public static Integer countCsvImportLinesForPreview(String hierarchyJson, String csvImportLineItemsJson) {
        return countCsvImportLinesForPreview(hierarchyJson, csvImportLineItemsJson, null);
    }

    /**
     * As above; resolvedOut, when given, receives the identifier-to-entry map the count read (the
     * comma fallback applied; each entry holds its product's Id only), so a caller that needs the
     * same products does not query the catalog again.
     */
    public static Integer countCsvImportLinesForPreview(
        String hierarchyJson,
        String csvImportLineItemsJson,
        Map<String, PricebookEntry> resolvedOut
    ) {
        Set<String> validPaths = new Set<String>();
        collectHierarchyPathsIntoSet(hierarchyJson, validPaths);
        if (String.isBlank(csvImportLineItemsJson)) {
            return 0;
        }
        List<Object> items;
        try {
            items = (List<Object>) JSON.deserializeUntyped(csvImportLineItemsJson);
        } catch (Exception e) {
            return 0;
        }
        if (items == null || items.isEmpty()) {
            return 0;
        }
        List<String> allIdentifiers = new List<String>();
        for (Object itemObj : items) {
            Map<String, Object> item = (Map<String, Object>) itemObj;
            String productIdentifier = item != null && item.containsKey('productIdentifier')
                ? String.valueOf(item.get('productIdentifier'))
                : null;
            if (String.isNotBlank(productIdentifier)) {
                allIdentifiers.add(productIdentifier.trim());
            }
        }
        Id pricebook2Id = getStandardPricebookId();
        // Each identifier with an entry, the comma fallback applied, mapped to a stand-in entry that
        // holds its product's Id only (identifiersWithEntry is this map's key set).
        Map<String, PricebookEntry> pricedEntries = RLM_ProductCatalogPbeService.productIdsByIdentifierWithEntry(allIdentifiers, pricebook2Id);
        if (resolvedOut != null) {
            resolvedOut.putAll(pricedEntries);
        }
        Set<String> priced = pricedEntries.keySet();
        Integer linesAdded = 0;
        for (Object itemObj : items) {
            Map<String, Object> item = (Map<String, Object>) itemObj;
            String productIdentifier = item != null && item.containsKey('productIdentifier')
                ? String.valueOf(item.get('productIdentifier'))
                : null;
            if (String.isBlank(productIdentifier)) {
                continue;
            }
            if (!csvRowPathLands(item, validPaths)) {
                continue;
            }
            if (!priced.contains(productIdentifier.trim())) {
                continue;
            }
            linesAdded++;
        }
        return linesAdded;
    }

    /**
     * Mirrors addLineItemsFromCsvImport for a row's path: with groups in the hierarchy, a
     * non-blank path that matches none of them is dropped; a blank or missing path lands as an
     * ungrouped line. With no groups every row lands ungrouped, whatever its path.
     * validPaths comes from collectHierarchyPathsIntoSet.
     */
    public static Boolean csvRowPathLands(Map<String, Object> item, Set<String> validPaths) {
        if (validPaths == null || validPaths.isEmpty()) {
            return true;
        }
        String path = item != null && item.get('path') != null ? String.valueOf(item.get('path')) : null;
        return String.isBlank(path) || validPaths.contains(path);
    }

    /** Sum of integer values in productCountsJson map (demo line count per path). */
    public static Integer sumProductCountsJsonValues(String productCountsJson) {
        if (String.isBlank(productCountsJson)) {
            return 0;
        }
        Integer sum = 0;
        try {
            Map<String, Object> countsObj = (Map<String, Object>) JSON.deserializeUntyped(productCountsJson);
            for (String k : countsObj.keySet()) {
                Object v = countsObj.get(k);
                Integer count = null;
                if (v instanceof Integer) {
                    count = (Integer) v;
                } else if (v instanceof Decimal) {
                    count = ((Decimal) v).intValue();
                } else if (v instanceof Long) {
                    count = ((Long) v).intValue();
                } else if (v instanceof Double) {
                    count = ((Double) v).intValue();
                } else if (v != null) {
                    count = Integer.valueOf(String.valueOf(v));
                }
                if (count != null && count > 0) {
                    sum += count;
                }
            }
        } catch (Exception e) {
            // Malformed counts JSON — return the partial sum accumulated so far.
            System.debug(LoggingLevel.WARN, 'RLM_SetUpQuoteInvocable: count summation failed: ' + e.getMessage());
        }
        return sum;
    }

    public class RLM_SetUpQuoteException extends Exception {}
}
