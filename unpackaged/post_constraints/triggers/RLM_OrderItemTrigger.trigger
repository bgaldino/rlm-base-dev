/** Keeps an asset's saved configuration answers on an order that amends it directly. See the handler. */
trigger RLM_OrderItemTrigger on OrderItem (before insert) {
    RLM_ConstraintNodeStatusHandler.stampOrderLines(Trigger.new);
}
