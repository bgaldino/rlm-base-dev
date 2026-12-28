/**
 * Stamps the Constraint Rules Engine node status on each new asset action source from the order
 * product that produced it, so the next amendment's lines start from the configurator's state.
 *
 * RLM_ConstraintNodeStatusHandler copies this field from an asset's sources onto its next quote and
 * order lines. On 264, activation leaves it blank on every source the order didn't already fill:
 * - without an Order-to-Asset rule in the Sales Transaction context, every source is blank;
 * - with the rule, a source made from an OrderItemDetail (the cancel-and-reprice pair an attribute
 *   amendment produces) is still blank, because the detail node carries no node status.
 *   Those rows hold the OrderItemDetail Id in ReferenceEntityItemId, though the 264 object
 *   reference lists only OrderItem and WorkOrderLineItem for that field (measured on a fresh
 *   264 scratch org, 2026-11-11).
 * A blank status makes the next solve reset every unchanged answer to its CML default.
 *
 * A status already set (by the context rule, or by a caller) is kept. See the handler.
 */
trigger RLM_AssetActionSourceTrigger on AssetActionSource (before insert) {
    RLM_ConstraintNodeStatusHandler.stampSources(Trigger.new);
}
