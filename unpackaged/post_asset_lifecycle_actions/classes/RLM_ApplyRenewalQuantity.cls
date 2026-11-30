/**
 * Applies the renewal quantity recorded on assets (Asset.RLM_Renewal_Quantity__c) to a renewal
 * quote's lines, then marks the quote (Quote.RLM_Renewal_Quantity_Applied__c).
 *
 * A renewal quote's line for an asset has a QuoteAction of Type 'Renew' whose SourceAssetId is
 * that asset. For each such line still at the asset's CurrentQuantity (today's quantity; a line on an
 * asset whose quantity changes before the renewal start won't match and is left alone)
 * whose asset has a renewal quantity above 0 that differs from it, one Place Sales Transaction
 * call per quote patches each line's Quantity, with configuration Skip and pricing Force, so the
 * changed lines are repriced. Lines whose asset has no renewal quantity keep the quantity the renewal gave them, and
 * a line whose quantity was already changed (by a rep, or an earlier apply carried onto a deep clone
 * of the quote) is left as it is.
 *
 * The flag is set, in one update after the calls, on every quote with Renew lines whose call
 * succeeded or that needed none, so the after-commit flow that calls this
 * (RLM_Apply_Renewal_Quantity) runs once per quote. It is not part of the graph: Place Sales
 * Transaction can commit the header while a line fails, which would set the flag with the line
 * unapplied. A failed quote keeps the flag off, so its next pricing tries again. A quote with no
 * Renew lines is left alone.
 *
 * Runs as the calling user: the queries are WITH USER_MODE and the flag update is user mode,
 * so the user needs permission set RLM_AssetLifecycleActions.
 */
public with sharing class RLM_ApplyRenewalQuantity {

    public class Request {
        @InvocableVariable(label='Quote Id' required=true)
        public Id quoteId;
    }

    public class Result {
        @InvocableVariable(label='Quote Id')
        public Id quoteId;
        @InvocableVariable(label='Lines Changed' description='Renew lines set to their asset\'s renewal quantity')
        public Integer linesChanged = 0;
        @InvocableVariable(label='Success')
        public Boolean isSuccess = true;
        @InvocableVariable(label='Error Message')
        public String errorMessage;
    }

    // Sends the Place Sales Transaction call. A test replaces it, since the call can't run in a
    // test; the live check covers the real call.
    @TestVisible
    private static TransactionPlacer placer = new TransactionPlacer();

    public virtual class TransactionPlacer {
        // Returns null on success, otherwise the error text.
        public virtual String place(Id quoteId, Map<Id, Decimal> newQuantityByLine) {
            RevSalesTrxn.PlaceSalesTransactionResponse response = RevSalesTrxn.PlaceSalesTransactionExecutor.execute(
                new RevSalesTrxn.GraphRequest('applyRenewalQuantity', graphNodes(quoteId, newQuantityByLine)),
                RevSalesTrxn.PricingPreferenceEnum.FORCE,
                RevSalesTrxn.ConfigurationExecutionEnum.SKIP,
                new RevSalesTrxn.ConfigurationOptionsInput(),
                null
            );
            if (response == null) {
                return 'Place Sales Transaction returned no response.';
            }
            return response.isSuccess ? null : errorText(response.errorResponse);
        }
    }

    @InvocableMethod(
        label='Apply Renewal Quantity'
        description='Sets each Renew line of a renewal quote to its asset\'s Renewal Quantity and reprices the quote.'
    )
    public static List<Result> apply(List<Request> requests) {
        List<Result> results = new List<Result>();
        if (requests == null || requests.isEmpty()) {
            return results;
        }
        Set<Id> quoteIds = new Set<Id>();
        for (Request r : requests) {
            if (r != null && r.quoteId != null) {
                quoteIds.add(r.quoteId);
            }
        }

        Map<Id, List<QuoteLineItem>> renewLinesByQuote = new Map<Id, List<QuoteLineItem>>();
        String readError;
        try {
            for (QuoteLineItem line : [
                SELECT Id, QuoteId, Quantity, QuoteAction.SourceAsset.CurrentQuantity, QuoteAction.SourceAsset.RLM_Renewal_Quantity__c
                FROM QuoteLineItem
                WHERE QuoteId IN :quoteIds AND QuoteAction.Type = 'Renew'
                WITH USER_MODE
                ORDER BY QuoteId
            ]) {
                if (!renewLinesByQuote.containsKey(line.QuoteId)) {
                    renewLinesByQuote.put(line.QuoteId, new List<QuoteLineItem>());
                }
                renewLinesByQuote.get(line.QuoteId).add(line);
            }
        } catch (QueryException e) {
            // A user without the fields' access (permission set RLM_AssetLifecycleActions) lands
            // here; on 264 a user-mode query naming a field the user can't read failed with
            // "Variable does not exist: tmpVar1" rather than a field-access message.
            readError = 'The renewal lines could not be read as the running user (does the user have permission set RLM_AssetLifecycleActions?): ' + e.getMessage();
        }

        // Quotes to mark: those needing no change and those whose Place Sales Transaction succeeded.
        List<Result> toMark = new List<Result>();
        for (Request r : requests) {
            Result result = new Result();
            result.quoteId = r == null ? null : r.quoteId;
            if (result.quoteId == null) {
                result.isSuccess = false;
                result.errorMessage = 'No quote Id was given.';
            } else if (readError != null) {
                result.isSuccess = false;
                result.errorMessage = readError;
            } else if (renewLinesByQuote.containsKey(result.quoteId)) {
                Map<Id, Decimal> changes = changedQuantities(renewLinesByQuote.get(result.quoteId));
                if (!changes.isEmpty()) {
                    placeChanges(result, changes);
                }
                if (result.isSuccess) {
                    toMark.add(result);
                }
            }
            results.add(result);
        }
        markApplied(toMark);
        return results;
    }

    // One Place Sales Transaction call per quote: each quote is its own graph. A throw is caught
    // so it fails only this quote's result, not the other quotes in the batch.
    @TestVisible
    private static void placeChanges(Result result, Map<Id, Decimal> newQuantityByLine) {
        String error;
        try {
            error = placer.place(result.quoteId, newQuantityByLine);
        } catch (Exception e) {
            error = 'Place Sales Transaction failed: ' + e.getMessage();
        }
        if (error == null) {
            result.linesChanged = newQuantityByLine.size();
        } else {
            result.isSuccess = false;
            result.errorMessage = error;
        }
    }

    // Sets the flag on the given results' quotes in one user-mode update and reports each failure.
    @TestVisible
    private static void markApplied(List<Result> results) {
        if (results.isEmpty()) {
            return;
        }
        List<Quote> quotes = new List<Quote>();
        for (Result result : results) {
            quotes.add(new Quote(Id = result.quoteId, RLM_Renewal_Quantity_Applied__c = true));
        }
        List<Database.SaveResult> saved = Database.update(quotes, false, AccessLevel.USER_MODE);
        for (Integer i = 0; i < saved.size(); i++) {
            if (!saved[i].isSuccess()) {
                results[i].isSuccess = false;
                results[i].errorMessage = saved[i].getErrors()[0].getMessage();
            }
        }
    }

    // Lines still at the asset's current quantity whose asset has a renewal quantity above 0 that
    // differs from it. A line at any other quantity was changed after the renewal and is kept.
    @TestVisible
    private static Map<Id, Decimal> changedQuantities(List<QuoteLineItem> renewLines) {
        Map<Id, Decimal> changed = new Map<Id, Decimal>();
        for (QuoteLineItem line : renewLines) {
            Asset source = line.QuoteAction?.SourceAsset;
            Decimal target = source?.RLM_Renewal_Quantity__c;
            if (target != null && target > 0 && target != line.Quantity && line.Quantity == source.CurrentQuantity) {
                changed.put(line.Id, target);
            }
        }
        return changed;
    }

    // The graph: the quote with no field changes (Place Sales Transaction refuses a graph without
    // it: "No quote found in the record list."), then a PATCH of each changed line's Quantity.
    @TestVisible
    private static List<RevSalesTrxn.RecordWithReferenceRequest> graphNodes(Id quoteId, Map<Id, Decimal> newQuantityByLine) {
        List<RevSalesTrxn.RecordWithReferenceRequest> nodes = new List<RevSalesTrxn.RecordWithReferenceRequest>();
        RevSalesTrxn.RecordResource quoteNode = new RevSalesTrxn.RecordResource(Quote.getSObjectType(), 'PATCH', quoteId);
        quoteNode.fieldValues = new Map<String, Object>();
        nodes.add(new RevSalesTrxn.RecordWithReferenceRequest('refQuote', quoteNode));
        Integer index = 0;
        for (Id lineId : newQuantityByLine.keySet()) {
            RevSalesTrxn.RecordResource lineNode = new RevSalesTrxn.RecordResource(QuoteLineItem.getSObjectType(), 'PATCH', lineId);
            lineNode.fieldValues = new Map<String, Object>{ 'Quantity' => newQuantityByLine.get(lineId) };
            nodes.add(new RevSalesTrxn.RecordWithReferenceRequest('refLine' + index++, lineNode));
        }
        return nodes;
    }

    @TestVisible
    private static String errorText(List<Object> errorResponse) {
        return errorResponse == null || errorResponse.isEmpty()
            ? 'Place Sales Transaction failed without an error message.'
            : String.valueOf(errorResponse);
    }
}
