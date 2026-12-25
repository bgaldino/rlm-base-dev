// Assert the RATED results of a usage run. Part 2 of the consume->rate test:
// run scripts/apex/consumeUsageProfile.apex (or consumeUsageAllCurrencies.apex)
// first, wait for the orchestration to finish, then run this.
//
// The consume scripts only record usage and start the asynchronous orchestration. This
// is the assertion half: the journals became rated amounts, the amounts are
// arithmetically right, and a linked commitment drew down before the anchor grant.
//
// Keep this file well under 32,000 characters: anonymous Apex over the limit is refused
// ("Script too large"). tests/test_qb_usage_report.py checks it.
//
// SCOPING. Every query is scoped to the QuantumBit assets, or their binding targets, and the
// declared period, so an earlier demo's leftovers can neither fail nor satisfy this run. On a
// shared target the rated rows can include another product's.
//
// Collects every failure and throws once with a full report, matching
// validateMulticurrencyRates.apex, so one run tells you everything.
//
// NB: Apex cannot construct the abstract built-in Exception -- a custom
// subclass is required.
public class RatedUsageValidationException extends Exception {}

List<String> problems = new List<String>();
List<String> passed = new List<String>();
List<String> notChecked = new List<String>();   // printed apart: a skipped check is not a pass

Set<String> QB_USAGE_SKUS = new Set<String>{
    'QB-DB', 'QB-DB-TOKEN', 'QB-CMT-TKN-FLAT', 'QB-CMT-TKN-BND',
    'QB-CMT-TKN-EACH', 'QB-CMT-TKN-TIER', 'QB-QTY-CMT', 'QB-MTY-CMT',
    'QB-TOKENS-PACK', 'QB-DAT-THPT'
};

// ⚠ THE RUN UNDER TEST. Set these to the period the consume script recorded into
// (consumeUsageProfile.apex USAGE_DATE / consumeUsageAllCurrencies.apex USAGE_DATE).
//
// Without an explicit window a pending journal left by an earlier demo fails a clean run,
// and old rated summaries satisfy the arithmetic while the usage just uploaded never
// rated. Deriving the window from the journals would span all prior runs.
final Date USAGE_PERIOD_START = Date.newInstance(2026, 6, 1);
final Date USAGE_PERIOD_END   = Date.newInstance(2026, 6, 30);

// UsageRatableSummary.Status values (262 dev guide). Only RatingComplete means
// the row is settled; the rest are either in flight or failed.
final String RATING_COMPLETE = 'RatingComplete';
final Set<String> NONTERMINAL_STATUSES = new Set<String>{
    'New', 'SummaryCreated', 'InProgress'
};

// ------------------------------------------------------------------ QB assets
// Resolved once and bound as a Set<Id>. TransactionJournal.ReferenceRecordId is
// POLYMORPHIC, and a semi-join against a polymorphic lookup does not resolve --
// it silently matches nothing while reporting success.
Map<Id, Asset> qbAssets = new Map<Id, Asset>([
    SELECT Id, Account.Name, Product2.StockKeepingUnit, BindingInstanceTargetId
    FROM Asset
    WHERE Product2.StockKeepingUnit IN :QB_USAGE_SKUS
]);
if (qbAssets.isEmpty()) {
    throw new RatedUsageValidationException(
        'No QuantumBit usage assets exist -- build them with '
        + 'scripts/build_quote_to_asset.py before validating rated usage.');
}
Set<Id> qbAssetIds = qbAssets.keySet();

// The GRANT BINDING TARGET is what the platform rates against: the asset itself for a
// Self binding, otherwise the account, contract, custom object extension or anchor
// asset the line was bound to. Assets bound to one target share a wallet and get ONE
// UsageRatableSummary per resource, and on a non-asset target that row has no AssetId
// (measured on 264, 2026-12-24). So usage is correlated by target, not by asset.
Map<Id, Id> targetByAsset = new Map<Id, Id>();
for (Asset a : qbAssets.values()) {
    targetByAsset.put(a.Id, a.BindingInstanceTargetId == null ? a.Id : a.BindingInstanceTargetId);
}
Set<Id> qbTargetIds = new Set<Id>(targetByAsset.values());

// ------------------------------------------------------------------ journals
// Every journal must have been absorbed into a summary. A journal left Pending
// is the signature of the most common failure: its period's UsageSummary had
// already reached RatableSummaryComplete, which NEVER reopens, so the usage is
// stranded permanently with no error reported anywhere.
// Bounded by the DECLARED window. StartDate is a Datetime, so the bounds cover the whole
// end day, and in GMT: billing-period boundaries are UTC midnights, while newInstance()
// uses the RUNNING USER's timezone and could select the next period.
Datetime windowFrom = Datetime.newInstanceGmt(USAGE_PERIOD_START, Time.newInstance(0, 0, 0, 0));
Datetime windowTo   = Datetime.newInstanceGmt(USAGE_PERIOD_END.addDays(1), Time.newInstance(0, 0, 0, 0));

List<TransactionJournal> journals = [
    SELECT Id, Status, StartDate, EndDate, UsageResourceId, UsageResource.Code,
           AccountId, Account.Name, Quantity, ReferenceRecordId
    FROM TransactionJournal
    WHERE UsageType = 'UsageManagement'
      AND ReferenceRecordId IN :qbAssetIds
      AND StartDate >= :windowFrom
      AND StartDate < :windowTo
];
if (journals.isEmpty()) {
    throw new RatedUsageValidationException(
        'No TransactionJournal records against QuantumBit usage assets between '
        + String.valueOf(USAGE_PERIOD_START) + ' and ' + String.valueOf(USAGE_PERIOD_END)
        + ' -- run scripts/apex/consumeUsageProfile.apex first, or correct '
        + 'USAGE_PERIOD_START/END to the period it recorded into.');
}

// Correlate the summaries to THIS run by the binding target+resource pairs the
// journals touched, within the declared window above.
// Keyed by the asset's binding TARGET, not its account: an account can hold several
// Self-bound assets for one SKU (--allow-existing-asset in build_quote_to_asset.py), and an
// account-level key lets one asset's summary cover another's unrated journal.
Set<String> journalKeys = new Set<String>();   // targetId|usageResourceId
Set<Id> journalTargetIds = new Set<Id>();
List<String> stranded = new List<String>();
for (TransactionJournal j : journals) {
    journalKeys.add(targetByAsset.get(j.ReferenceRecordId) + '|' + j.UsageResourceId);
    journalTargetIds.add(targetByAsset.get(j.ReferenceRecordId));
    if (j.Status != 'Processed') {
        stranded.add(j.Account.Name + '/' + j.UsageResource.Code + ' ('
            + String.valueOf(j.StartDate).left(10) + ', ' + j.Status + ')');
    }
}
if (!stranded.isEmpty()) {
    problems.add('TransactionJournal rows never aggregated (' + stranded.size() + '): '
        + String.join(stranded, ', ')
        + ' -- run qb_usage.py orchestrate and read what it says: a job may still be running, or'
        + ' the orchestration runs may be paused. If neither, their period usually closed before'
        + ' the usage was recorded. A summary at RatableSummaryComplete never reopens; consume'
        + ' BEFORE orchestrating that period.');
} else {
    passed.add('all ' + journals.size() + ' QuantumBit transaction journals were aggregated');
}

// ------------------------------------------------------------- commitment links
// Pairs come from the ACTUAL relationship (UsageCmtAssetRelatedObj), not the account name:
// an account can hold an unrelated commitment and anchor at the same time.
Map<Id, Set<Id>> anchorToCommitments = new Map<Id, Set<Id>>();
for (UsageCmtAssetRelatedObj link : [
        SELECT AssetId, RelatedObjectId
        FROM UsageCmtAssetRelatedObj
        WHERE AssetId IN :qbAssetIds OR RelatedObjectId IN :qbAssetIds]) {
    if (!anchorToCommitments.containsKey(link.RelatedObjectId)) {
        anchorToCommitments.put(link.RelatedObjectId, new Set<Id>());
    }
    anchorToCommitments.get(link.RelatedObjectId).add(link.AssetId);
}

// ------------------------------------------------------------------- summaries
// Consumption that reached a summary must actually carry a rated amount. The
// summary must START INSIDE the declared window, like the journals above. Mere overlap
// admits the ADJACENT OPEN period, which is InProgress by definition and never settles.
List<UsageRatableSummary> rated = [
    SELECT Id, Account.Name, AccountId, GrantBindingTargetId, UsageResourceId, UsageResource.Code,
           StartDateTime, EndDateTime, TierQuantity, OverageQuantity,
           NetUnitRate, TotalAmount, Status
    FROM UsageRatableSummary
    WHERE GrantBindingTargetId IN :qbTargetIds
      AND StartDateTime >= :windowFrom
      AND StartDateTime < :windowTo
];

// Keep the rows of the targets this run recorded usage on. A resource with no journal still
// counts when its row says something: token usage is journalled on the consumed resource but
// billed on the token's own row. An empty row there is an idle resource, and one can stay
// InProgress after its period closed (264, 2026-12-24), so an open one is reported, not
// failed. RatingFailed still fails, empty or not.
List<UsageRatableSummary> inScope = new List<UsageRatableSummary>();
Integer idleOpen = 0;
for (UsageRatableSummary r : rated) {
    if (!journalTargetIds.contains(r.GrantBindingTargetId)) continue;
    Boolean journalled = journalKeys.contains(r.GrantBindingTargetId + '|' + r.UsageResourceId);
    Boolean empty = (r.TierQuantity == null || r.TierQuantity == 0)
        && (r.OverageQuantity == null || r.OverageQuantity == 0);
    if (!journalled && empty && NONTERMINAL_STATUSES.contains(r.Status)) idleOpen++;
    else if (journalled || (r.Status != 'Inactive' && !(empty && r.Status == RATING_COMPLETE))) inScope.add(r);
}
if (idleOpen > 0) {
    notChecked.add(idleOpen + ' empty summar(ies) with no recorded usage that have not finished '
        + 'rating -- an idle resource, or a token row still to be rated');
}
// Per-KEY coverage, not merely "some summary exists": one stream (say one of seven
// currencies) can produce no summary at all while the others do.
Set<String> representedKeys = new Set<String>();
Set<String> activeKeys = new Set<String>();
for (UsageRatableSummary r : inScope) {
    representedKeys.add(r.GrantBindingTargetId + '|' + r.UsageResourceId);
    if (r.Status != 'Inactive') activeKeys.add(r.GrantBindingTargetId + '|' + r.UsageResourceId);
}
Set<String> inactiveOnly = new Set<String>(representedKeys);
inactiveOnly.removeAll(activeKeys);
if (!inactiveOnly.isEmpty()) {
    notChecked.add('rating of ' + inactiveOnly.size() + ' usage stream(s) whose only summary is Inactive');
}
Set<String> uncoveredKeys = new Set<String>(journalKeys);
uncoveredKeys.removeAll(representedKeys);
if (!uncoveredKeys.isEmpty()) {
    // Resolve the ids to something readable.
    Map<String, String> labelByKey = new Map<String, String>();
    for (TransactionJournal j : journals) {
        Id target = targetByAsset.get(j.ReferenceRecordId);
        labelByKey.put(target + '|' + j.UsageResourceId,
                       j.Account.Name + '/' + j.UsageResource.Code + ' [asset '
                       + j.ReferenceRecordId + (target == j.ReferenceRecordId ? '' : ', bound to ' + target) + ']');
    }
    List<String> uncovered = new List<String>();
    for (String k : uncoveredKeys) {
        uncovered.add(labelByKey.containsKey(k) ? labelByKey.get(k) : k);
    }
    problems.add(uncoveredKeys.size() + ' of ' + journalKeys.size() + ' recorded usage '
        + 'stream(s) produced NO UsageRatableSummary in this period: '
        + String.join(uncovered, ', ')
        + ' -- that usage was recorded but never rated.');
}

// One row per target cannot show that every asset behind it was counted: if one asset's
// Processed journals were missing from the pooled quantity, its siblings' usage would still
// cover the key. Comparing quantities would need each product's aggregation policy and units,
// so the limit is reported instead.
Map<String, Set<Id>> assetsByKey = new Map<String, Set<Id>>();
for (TransactionJournal j : journals) {
    String k = targetByAsset.get(j.ReferenceRecordId) + '|' + j.UsageResourceId;
    if (!assetsByKey.containsKey(k)) assetsByKey.put(k, new Set<Id>());
    assetsByKey.get(k).add(j.ReferenceRecordId);
}
Integer pooledStreams = 0;
for (String k : assetsByKey.keySet()) {
    if (assetsByKey.get(k).size() > 1 && representedKeys.contains(k)) pooledStreams++;
}
if (pooledStreams > 0) {
    notChecked.add('whether every asset\'s usage is in the pooled quantity, for ' + pooledStreams
        + ' summary stream(s) shared by several assets -- compare it with the journals by hand');
}

if (inScope.isEmpty()) {
    problems.add('No UsageRatableSummary covers the account/resource/period this run recorded. '
        + 'Either the orchestration has not finished (re-run it and wait), or every journal '
        + 'stranded -- see above.');
} else {
    // Rating must have SETTLED: a row still in flight can satisfy the arithmetic while
    // drawdown is untouched.
    List<String> unsettled = new List<String>();
    List<String> failedRating = new List<String>();
    List<UsageRatableSummary> settled = new List<UsageRatableSummary>();
    Integer settledStreams = 0;   // rows of recorded usage; a token row alone is not enough
    for (UsageRatableSummary r : inScope) {
        String label = r.Account.Name + '/' + r.UsageResource.Code + ' (' + r.Status + ')';
        if (r.Status == 'RatingFailed') {
            failedRating.add(label);
        } else if (NONTERMINAL_STATUSES.contains(r.Status)) {
            unsettled.add(label);
        } else if (r.Status == RATING_COMPLETE) {
            settled.add(r);
            if (journalKeys.contains(r.GrantBindingTargetId + '|' + r.UsageResourceId)) settledStreams++;
        }
        // 'Inactive' rows are neither settled nor in flight -- ignored on purpose.
    }
    if (!failedRating.isEmpty()) {
        problems.add('UsageRatableSummary rows with Status=RatingFailed ('
            + failedRating.size() + '): ' + String.join(failedRating, ', '));
    }
    if (!unsettled.isEmpty()) {
        problems.add('UsageRatableSummary rows have not finished rating ('
            + unsettled.size() + '): ' + String.join(unsettled, ', ')
            + ' -- orchestration has not settled. Re-run it and wait before validating.');
    }

    // A rated row must price what it OVERUSED. Per the 262 dev guide TotalAmount is
    // OverageQuantity at NetUnitRate; TierQuantity only selects the tier. The two quantities
    // match on an ordinary row and diverge where a grant or commitment absorbs usage.
    List<UsageRatableSummary> withQty = new List<UsageRatableSummary>();
    for (UsageRatableSummary r : settled) {
        if (r.OverageQuantity != null && r.OverageQuantity > 0) withQty.add(r);
    }
    // Zero overage is a LEGITIMATE settled result: a grant or commitment can absorb the
    // usage entirely (scenario 6 records 50 GB against the shipped 100 GB pack grant).
    //
    // But the usage must have gone SOMEWHERE, so each such row's own binding target must have
    // drawn something. Every asset bound to the target counts (a pack's own bucket absorbs an
    // anchor's usage), and so does a commitment linked to the target or to one of those assets:
    // it is never bound itself. One linked to several targets counts for each of them.
    List<UsageRatableSummary> zeroOverage = new List<UsageRatableSummary>();
    Set<Id> zeroTargetIds = new Set<Id>();
    for (UsageRatableSummary r : settled) {
        if (r.OverageQuantity == null || r.OverageQuantity <= 0) {
            zeroOverage.add(r);
            zeroTargetIds.add(r.GrantBindingTargetId);
        }
    }
    if (!zeroOverage.isEmpty()) {
        Map<Id, Set<Id>> targetsByDrawer = new Map<Id, Set<Id>>();   // asset -> targets it draws for
        for (Id assetId : targetByAsset.keySet()) {
            Id targetId = targetByAsset.get(assetId);
            if (zeroTargetIds.contains(targetId)) targetsByDrawer.put(assetId, new Set<Id>{ targetId });
        }
        for (Id linkedId : anchorToCommitments.keySet()) {
            Id targetId = targetByAsset.containsKey(linkedId) ? targetByAsset.get(linkedId) : linkedId;
            if (!zeroTargetIds.contains(targetId)) continue;
            for (Id commitId : anchorToCommitments.get(linkedId)) {
                if (!targetsByDrawer.containsKey(commitId)) targetsByDrawer.put(commitId, new Set<Id>());
                targetsByDrawer.get(commitId).add(targetId);
            }
        }
        Set<Id> drawerIds = targetsByDrawer.keySet();
        // Window-scoped like the drawdown buckets below (see the comment there).
        Set<Id> drawnTargetIds = new Set<Id>();
        for (AggregateResult ar : [SELECT TransactionUsageEntitlement.AssetId assetId,
                                          SUM(ConsumedEntitlement) c
                                   FROM UsageEntitlementBucket
                                   WHERE TransactionUsageEntitlement.AssetId IN :drawerIds
                                     AND EffectiveStartDateTime < :windowTo
                                     AND (EffectiveEndDateTime = null
                                          OR EffectiveEndDateTime > :windowFrom)
                                   GROUP BY TransactionUsageEntitlement.AssetId]) {
            Decimal c = (Decimal) ar.get('c');
            if (c != null && c > 0) drawnTargetIds.addAll(targetsByDrawer.get((Id) ar.get('assetId')));
        }
        List<String> undrawn = new List<String>();
        for (UsageRatableSummary r : zeroOverage) {
            if (!drawnTargetIds.contains(r.GrantBindingTargetId)) {
                undrawn.add(r.Account.Name + '/' + r.UsageResource.Code);
            }
        }
        if (undrawn.isEmpty()) {
            passed.add(zeroOverage.size() + ' settled summar(ies) with zero overage are on binding '
                + 'targets that drew down a grant/commitment (checked per target, not per resource)');
        } else {
            problems.add('Settled summaries carry no overage AND no bucket of their binding target '
                + 'or its commitments was drawn down (' + undrawn.size() + '): ' + String.join(undrawn, ', ')
                + ' -- the usage reached a summary but nothing consumed it. Expected either an '
                + 'overage amount or grant/commitment drawdown.');
        }
    }
    if (settledStreams == 0 && unsettled.isEmpty() && failedRating.isEmpty()) {
        problems.add('No settled UsageRatableSummary exists for this run at all -- the '
            + 'orchestration has not produced rated amounts.');
    }
    List<String> mismatched = new List<String>();
    Integer checkedRows = 0;
    for (UsageRatableSummary r : withQty) {
        if (r.NetUnitRate == null || r.TotalAmount == null) {
            mismatched.add(r.Account.Name + '/' + r.UsageResource.Code + ' has overage '
                + r.OverageQuantity + ' but no rate/amount');
            continue;
        }
        checkedRows++;
        Decimal expected = (r.OverageQuantity * r.NetUnitRate).setScale(4);
        Decimal actual = r.TotalAmount.setScale(4);
        // Tolerance absorbs the platform's own float noise (an exact 34,850 is
        // stored as 34849.9999998), not a genuine pricing difference.
        if ((expected - actual).abs() > 0.01) {
            mismatched.add(r.Account.Name + '/' + r.UsageResource.Code
                + ' overage=' + r.OverageQuantity + ' x rate=' + r.NetUnitRate
                + ' = ' + expected + ' but TotalAmount=' + actual
                + ' (tier=' + r.TierQuantity + ')');
        }
    }
    if (!mismatched.isEmpty()) {
        problems.add('UsageRatableSummary amount != overage quantity x net unit rate: '
            + String.join(mismatched, '; '));
    } else if (checkedRows > 0) {
        passed.add('all ' + checkedRows + ' settled summaries with overage price at overage x net unit rate');
    }
}

// -------------------------------------------------------------------- buckets
// Where a commitment was linked, consumption must draw the COMMITMENT before the
// anchor grant. The reverse ordering silently bills at the undiscounted rate.
//
// Aggregate per ASSET -- an asset can have several buckets, so accumulate
// rather than overwrite.
//
// Bounded by the declared window: only buckets whose effective period OVERLAPS it.
// Measured on 264 (2026-10-28) with a QB-DB-TOKEN anchor and a linked QB-CMT-TKN-TIER
// commitment, usage booked into June and July before orchestrating:
//   - a MONTHLY bucket carries all consumption and balance; term-length buckets (null
//     consumed) and open-ended ones carry zeros. Overlap selects the declared month only.
//   - no MONTHLY bucket was created for July on that backdated asset, and July rated at
//     full overage. Unscoped, June's drawdown passed July's draw-order check.
// ConsumedEntitlement, not TotalConsumedEntitlement: on the term-length bucket the latter is
// term-cumulative and would leak one period's consumption into every window it spans.
Map<Id, Decimal> anchorConsumedByAsset = new Map<Id, Decimal>();
Map<Id, Decimal> commitBalanceByAsset = new Map<Id, Decimal>();
Map<Id, Decimal> commitConsumedByAsset = new Map<Id, Decimal>();
for (UsageEntitlementBucket b : [
        SELECT ConsumedEntitlement, BucketBalance,
               TransactionUsageEntitlement.AssetId,
               TransactionUsageEntitlement.UsageModelType
        FROM UsageEntitlementBucket
        WHERE TransactionUsageEntitlement.AssetId IN :qbAssetIds
          AND EffectiveStartDateTime < :windowTo
          AND (EffectiveEndDateTime = null OR EffectiveEndDateTime > :windowFrom)]) {
    Id assetId = b.TransactionUsageEntitlement.AssetId;
    String model = b.TransactionUsageEntitlement.UsageModelType;
    Decimal consumed = b.ConsumedEntitlement == null ? 0 : b.ConsumedEntitlement;
    Decimal balance = b.BucketBalance == null ? 0 : b.BucketBalance;
    if (model == 'Anchor') {
        anchorConsumedByAsset.put(assetId,
            (anchorConsumedByAsset.containsKey(assetId) ? anchorConsumedByAsset.get(assetId) : 0) + consumed);
    } else if (model == 'Commit') {
        commitBalanceByAsset.put(assetId,
            (commitBalanceByAsset.containsKey(assetId) ? commitBalanceByAsset.get(assetId) : 0) + balance);
        commitConsumedByAsset.put(assetId,
            (commitConsumedByAsset.containsKey(assetId) ? commitConsumedByAsset.get(assetId) : 0) + consumed);
    }
}

// Settled overage rows per binding target in the window: a linked commitment that drew nothing
// while its anchor rated overage is the undiscounted billing this check exists to catch.
// Counted, not summed: the rows are per usage resource, in different units. Keyed by
// target|resource so a pair only counts resources its commitment actually covers --
// overage on a resource the commitment does not carry is not a commitment failure.
// The junction may name an anchor asset or, per its field, an account, contract or custom
// object: an asset is looked up through its target, anything else is its own target. A
// commitment over an account, contract or custom object binding has not been measured.
Map<String, Integer> overageRowsByTargetResource = new Map<String, Integer>();
Set<Id> runTargetIds = new Set<Id>();   // binding targets this run produced summaries for
for (UsageRatableSummary r : inScope) {
    runTargetIds.add(r.GrantBindingTargetId);
    if (r.Status == RATING_COMPLETE && r.OverageQuantity != null && r.OverageQuantity > 0) {
        String k = r.GrantBindingTargetId + '|' + r.UsageResourceId;
        overageRowsByTargetResource.put(k, (overageRowsByTargetResource.containsKey(k)
            ? overageRowsByTargetResource.get(k) : 0) + 1);
    }
}
// The resources each commitment covers, from ALL its buckets -- deliberately unscoped by
// time: the failure this feeds is a window with no commitment bucket of its own.
Set<Id> linkedCommitIds = new Set<Id>();
for (Set<Id> ids : anchorToCommitments.values()) { linkedCommitIds.addAll(ids); }
Map<Id, Set<Id>> resourcesByCommit = new Map<Id, Set<Id>>();
for (UsageEntitlementBucket b : [
        SELECT UsageResourceId, TransactionUsageEntitlement.AssetId
        FROM UsageEntitlementBucket
        WHERE TransactionUsageEntitlement.AssetId IN :linkedCommitIds
          AND UsageResourceId != null]) {
    Id commitId = b.TransactionUsageEntitlement.AssetId;
    if (!resourcesByCommit.containsKey(commitId)) resourcesByCommit.put(commitId, new Set<Id>());
    resourcesByCommit.get(commitId).add(b.UsageResourceId);
}

List<String> drawOrder = new List<String>();
List<String> unapplied = new List<String>();
List<String> inert = new List<String>();
List<String> orderUnread = new List<String>();
Integer idlePairs = 0;
Map<Id, Integer> assetsPerTarget = new Map<Id, Integer>();
for (Id targetId : targetByAsset.values()) {
    assetsPerTarget.put(targetId, (assetsPerTarget.containsKey(targetId)
        ? assetsPerTarget.get(targetId) : 0) + 1);
}
Integer exercisedPairs = 0;
for (Id anchorAssetId : anchorToCommitments.keySet()) {
    Id anchorTargetId = targetByAsset.containsKey(anchorAssetId)
        ? targetByAsset.get(anchorAssetId) : anchorAssetId;
    Decimal anchorConsumed = anchorConsumedByAsset.containsKey(anchorAssetId)
        ? anchorConsumedByAsset.get(anchorAssetId) : 0;
    for (Id commitAssetId : anchorToCommitments.get(anchorAssetId)) {
        Decimal commitBalance = commitBalanceByAsset.containsKey(commitAssetId)
            ? commitBalanceByAsset.get(commitAssetId) : 0;
        Decimal commitConsumed = commitConsumedByAsset.containsKey(commitAssetId)
            ? commitConsumedByAsset.get(commitAssetId) : 0;
        String acct = qbAssets.containsKey(anchorAssetId)
            ? qbAssets.get(anchorAssetId).Account.Name : String.valueOf(anchorAssetId);
        String commitSku = qbAssets.containsKey(commitAssetId)
            ? qbAssets.get(commitAssetId).Product2.StockKeepingUnit : String.valueOf(commitAssetId);
        // An anchor draw while the commitment has balance is always wrong. NO anchor draw proves
        // the order only for a QuantumBit asset with a wallet to itself: otherwise (a link to an
        // account, a bound anchor, a pack on it) anchorConsumed misses what the others drew.
        Boolean orderReadable = anchorTargetId == anchorAssetId && qbAssetIds.contains(anchorAssetId)
            && assetsPerTarget.get(anchorAssetId) == 1;
        Boolean wrongOrder = anchorConsumed > 0 && commitBalance > 0;
        if (commitConsumed > 0) {
            if (!wrongOrder && orderReadable) exercisedPairs++;
            else if (!wrongOrder) orderUnread.add(acct + ': ' + commitSku);
        } else if (!resourcesByCommit.containsKey(commitAssetId)) {
            // No buckets at all: the commitment cannot absorb anything, in any period.
            // Only for anchors THIS run touched -- links span every QB asset in the org,
            // and another account's state must not fail this run (see the header).
            if (runTargetIds.contains(anchorTargetId)) {
                inert.add(acct + ': ' + commitSku);
            } else {
                idlePairs++;
            }
        } else {
            Integer overageRows = 0;
            for (Id resourceId : resourcesByCommit.get(commitAssetId)) {
                String k = anchorTargetId + '|' + resourceId;
                if (overageRowsByTargetResource.containsKey(k)) {
                    overageRows += overageRowsByTargetResource.get(k);
                }
            }
            if (overageRows > 0) {
                unapplied.add(acct + ': ' + overageRows + ' settled anchor summar(ies) on '
                    + 'resources the commitment covers rated overage while linked commitment '
                    + commitSku + ' drew nothing');
            } else if (!wrongOrder) {
                idlePairs++;
            }
        }
        if (wrongOrder) {
            drawOrder.add(acct + ': anchor grant drew ' + anchorConsumed
                + ' while linked commitment ' + commitSku + ' still had ' + commitBalance + ' available');
        }
    }
}
if (!drawOrder.isEmpty()) {
    problems.add('Anchor grant consumed before the commitment was exhausted (usage would bill '
        + 'at the undiscounted rate): ' + String.join(drawOrder, '; '));
}
if (!unapplied.isEmpty()) {
    problems.add('Linked commitment not applied in ' + String.valueOf(USAGE_PERIOD_START) + '..'
        + String.valueOf(USAGE_PERIOD_END) + ' -- usage rated at overage, undiscounted: '
        + String.join(unapplied, '; ') + '. Check for a commitment MONTHLY bucket overlapping '
        + 'the window; if the asset is backdated and this is not its first period, none may '
        + 'exist (see usage-consumption/references/building-usage-assets.md). A term-length or prepaid '
        + 'commitment exhausted in an earlier period also reads this way.');
}
if (!inert.isEmpty()) {
    problems.add('Linked commitment has no entitlement buckets at all -- the link is inert, so '
        + 'it can absorb nothing in any period: ' + String.join(inert, '; ')
        + '. Re-assetize the commitment, or check its usage entitlements.');
}
if (!orderUnread.isEmpty()) {
    notChecked.add('commitment draw-order for ' + orderUnread.size() + ' pair(s) whose link does not '
        + 'name a QuantumBit asset with a wallet to itself: ' + String.join(orderUnread, ', '));
}
if (idlePairs > 0) {
    notChecked.add('commitment draw-order for ' + idlePairs + ' linked pair(s) whose commitment drew '
        + 'nothing, with no overage on the resources it covers, in '
        + String.valueOf(USAGE_PERIOD_START) + '..' + String.valueOf(USAGE_PERIOD_END));
}
if (anchorToCommitments.isEmpty()) {
    notChecked.add('commitment draw-order: no UsageCmtAssetRelatedObj links exist');
}
if (drawOrder.isEmpty() && unapplied.isEmpty() && inert.isEmpty() && exercisedPairs > 0) {
    // Only claim this passed when a commitment was ACTUALLY drawn down. An untouched
    // commitment proves nothing about ordering.
    passed.add('no anchor grant drew while its linked commitment still had balance, across '
        + exercisedPairs + ' exercised commitment/anchor pair(s)');
}

// --------------------------------------------------------------------- report
for (String s : passed) { System.debug('PASS: ' + s); }
for (String s : notChecked) { System.debug('NOT CHECKED: ' + s); }
if (!problems.isEmpty()) {
    String msg = 'Rated usage validation FAILED (' + problems.size() + ' problem(s)):';
    for (String p : problems) { msg += '\n  - ' + p; }
    // The CLI prints only this message on a failure, not the debug lines above.
    if (!notChecked.isEmpty()) msg += '\n\nNot checked:\n  - ' + String.join(notChecked, '\n  - ');
    msg += '\n\nPassed ' + passed.size() + ' other check(s). If the orchestration is still '
        + 'running, wait and re-run -- rating and drawdown only settle once a period COMPLETES, '
        + 'and the current billing period stays open.';
    throw new RatedUsageValidationException(msg);
}
System.debug('RATED USAGE VALIDATION PASSED -- ' + passed.size() + ' check(s), '
    + notChecked.size() + ' not checked.');
