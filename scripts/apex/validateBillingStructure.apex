// Run after the whole billing data load and before activateBillingRecords.apex.
// Fails if any BillingTreatment in the org, one of its own included, has null BillingPolicyId so we never activate with broken parent links.
// A reload sets the policy on Draft treatments only. On an Active one, set BillingPolicyId by hand: the platform accepts it.

// Apex cannot construct the abstract built-in Exception -- `new Exception(msg)` is a
// compile error ("Type cannot be constructed: Exception"), which made this script fail
// to compile on every run. A custom subclass is required.
public class BillingStructureException extends Exception {}

List<BillingTreatment> missingPolicy = [
    SELECT Id, Name, Status
    FROM BillingTreatment
    WHERE BillingPolicyId = null
];
if (!missingPolicy.isEmpty()) {
    List<String> names = new List<String>();
    for (BillingTreatment bt : missingPolicy) {
        names.add(bt.Name + ' (' + bt.Status + ')');
    }
    throw new BillingStructureException(
        'BillingTreatment records must have BillingPolicyId set before activation. '
        + 'The following records have null BillingPolicyId: ' + String.join(names, ', ')
        + '. For Draft ones, check that the org has the policy named in the data plan and load the billing data again. '
        + 'For Active ones, and any that the data plans do not create, set BillingPolicyId by hand: a load does not change them.'
    );
}
