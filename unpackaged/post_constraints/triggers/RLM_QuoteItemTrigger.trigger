/** Keeps an asset's saved configuration answers on a quote that amends it. See the handler. */
trigger RLM_QuoteItemTrigger on QuoteLineItem (before insert) {
    RLM_ConstraintNodeStatusHandler.stampQuoteLines(Trigger.new);
}
