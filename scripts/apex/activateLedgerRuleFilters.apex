// Give the filtered ledger rules their filter rows, then activate them.
//
// The qb and mfg billing plans load six filtered GeneralLedgerAcctAsgntRule records Inactive. Their filter rows
// (BillingBatchFilterCriteria) can't come from SFDMU: the object can be created but not updated or deleted
// through the API, so SFDMU turns Upsert into Insert and adds the rows again on every load. This script adds
// only the rows that are missing. It deletes nothing and changes no row, so it is safe to run again.
//
// Run it through the CCI task activate_ledger_rule_filters, which first checks that the field the rows read is
// in the org. Apex can't make that check: its describe leaves out a field the running user has no access to.
//
// param1 (optional): "strict" fails when one of the six rules is missing, or has another priority or other filter
// rows; without it such a rule is only reported. The failed run is undone as a whole: the rows it added and the
// rules it activated or retired are as they were before. "check" reports and writes nothing; "check,strict" also
// fails when a rule is not ready.
//
// A run that writes, and does not fail, ends with an INTENDED line: each rule Id, and the class it should post
// or Inactive. The task reads those rules back afterwards and fails when the org holds something else.

public class LedgerRuleFilterException extends Exception {}

Set<String> modes = new Set<String>();
for (String mode : '%%%PARAM_1%%%'.toLowerCase().split(',')) {
    modes.add(mode.trim());
}
// Not passing param1 leaves the token unsubstituted rather than empty.
modes.removeAll(new Set<String>{ '', '%%%' + 'param_1' + '%%%' });
Set<String> unknownModes = modes.clone();
unknownModes.removeAll(new Set<String>{ 'check', 'strict' });
if (!unknownModes.isEmpty()) {
    throw new LedgerRuleFilterException('param1 must be "strict", "check" or "check,strict" (or left out), not: ' + String.join(new List<String>(modes), ','));
}
Boolean checkOnly = modes.contains('check');

// Rule name -> the class its one row compares with. The credit memo rules mirror the invoice line rules,
// because a credit or a void posts through the CreditMemoLine rules.
final String FIELD_NAME = 'RLM_Ledger_Class__c';
final Map<String, String> CLASS_BY_RULE = new Map<String, String>{
    'USD Revenue Rule - Subscriptions' => 'Subscription',
    'USD Revenue Rule - Deferred Services' => 'Deferred Service',
    'USD Revenue Rule - Services' => 'Service',
    'USD CML Charges - Subscriptions' => 'Subscription',
    'USD CML Charges - Deferred Services' => 'Deferred Service',
    'USD CML Charges - Services' => 'Service'
};
// Rule an earlier build may have left Active -> the general rule that posts its lines now. None of the three
// had filter rows, so with both Active the same line posts twice, or to the wrong account.
final Map<String, String> REPLACED_BY = new Map<String, String>{
    'USD Revenue Rule - Equipment' => 'USD Revenue Rule',
    'USD Invoice Line Hardware' => 'USD Revenue Rule',
    'USD Invoice Line Journal Entry Rule - SaaS Subscription Invoice (Deferred Revenue)' => 'USD Revenue Rule'
};

Set<String> allNames = new Set<String>(CLASS_BY_RULE.keySet());
allNames.addAll(REPLACED_BY.keySet());
allNames.addAll(REPLACED_BY.values());
Map<String, List<GeneralLedgerAcctAsgntRule>> rulesByName = new Map<String, List<GeneralLedgerAcctAsgntRule>>();
Set<Id> ruleIds = new Set<Id>();
for (GeneralLedgerAcctAsgntRule rule : [
    SELECT Id, Name, Status, Priority, LegalEntityId, TransactionType
    FROM GeneralLedgerAcctAsgntRule
    WHERE Name IN :allNames
]) {
    if (!rulesByName.containsKey(rule.Name)) {
        rulesByName.put(rule.Name, new List<GeneralLedgerAcctAsgntRule>());
    }
    rulesByName.get(rule.Name).add(rule);
    ruleIds.add(rule.Id);
}
Map<Id, List<BillingBatchFilterCriteria>> rowsByRule = new Map<Id, List<BillingBatchFilterCriteria>>();
for (BillingBatchFilterCriteria row : [
    SELECT BatchCriteriaId, ObjectName, ColumnEnum, CustomCriteriaFieldName, Operation, Value
    FROM BillingBatchFilterCriteria
    WHERE BatchCriteriaId IN :ruleIds
]) {
    if (!rowsByRule.containsKey(row.BatchCriteriaId)) {
        rowsByRule.put(row.BatchCriteriaId, new List<BillingBatchFilterCriteria>());
    }
    rowsByRule.get(row.BatchCriteriaId).add(row);
}

List<String> report = new List<String>();
Integer ready = 0;
Integer pending = 0;
// The name of each rule that needs attention: this script leaves it as it is.
List<String> blocked = new List<String>();
List<BillingBatchFilterCriteria> newRows = new List<BillingBatchFilterCriteria>();
List<GeneralLedgerAcctAsgntRule> toDeactivate = new List<GeneralLedgerAcctAsgntRule>();
List<GeneralLedgerAcctAsgntRule> toActivate = new List<GeneralLedgerAcctAsgntRule>();
Map<Id, String> intended = new Map<Id, String>();

for (String name : CLASS_BY_RULE.keySet()) {
    List<GeneralLedgerAcctAsgntRule> found = rulesByName.get(name);
    if (found == null) {
        blocked.add(name);
        report.add('MISSING   ' + name + ': load the billing plan first (insert_billing_data for qb), or on an org with edited billing data or a closed '
            + 'period create the rule by hand, as in the plan CSV.');
        continue;
    }
    for (GeneralLedgerAcctAsgntRule rule : found) {
        List<BillingBatchFilterCriteria> rows = rowsByRule.containsKey(rule.Id)
            ? rowsByRule.get(rule.Id) : new List<BillingBatchFilterCriteria>();
        // Apex == ignores case, and so does the platform when it compares a line with Value. It does not for the
        // field name: a row that spells it in another case fails at posting, so that part is compared exactly.
        Boolean rowIsRight = rows.size() == 1
            && rows[0].ObjectName == rule.TransactionType
            && rows[0].ColumnEnum == 'TransactionJournalingCustomField'
            && FIELD_NAME.equals(rows[0].CustomCriteriaFieldName)
            && rows[0].Operation == 'Equals'
            && rows[0].Value == CLASS_BY_RULE.get(name);
        if (!rows.isEmpty() && !rowIsRight) {
            blocked.add(name);
            report.add('LEFT      ' + name + ' (' + rule.Status + '): it has other or repeated filter rows. '
                + 'The API can not remove a row; use Define Criteria on the rule, then run this again.');
        } else if (rule.Priority != 0) {
            blocked.add(name);
            report.add('LEFT      ' + name + ' (' + rule.Status + '): its priority is ' + rule.Priority
                + ', not 0, so its lines can post twice or to the general account. Set it Inactive, set its '
                + 'priority to 0, then run this again.');
        } else if (rowIsRight && rule.Status == 'Active') {
            ready++;
            intended.put(rule.Id, CLASS_BY_RULE.get(name));
            report.add('READY     ' + name);
        } else {
            pending++;
            report.add((checkOnly ? 'NOT READY ' : 'ACTIVATED ') + name + ' (was ' + rule.Status
                + (rows.isEmpty() ? ', filter row missing)' : ')'));
            if (rows.isEmpty()) {
                // The platform refuses a new row on an Active rule.
                if (rule.Status == 'Active') {
                    toDeactivate.add(new GeneralLedgerAcctAsgntRule(Id = rule.Id, Status = 'Inactive'));
                }
                newRows.add(new BillingBatchFilterCriteria(
                    BatchCriteriaId = rule.Id,
                    ObjectName = rule.TransactionType,
                    ColumnEnum = 'TransactionJournalingCustomField',
                    CustomCriteriaFieldName = FIELD_NAME,
                    CriteriaFieldType = 'Text',
                    Operation = 'Equals',
                    Value = CLASS_BY_RULE.get(name),
                    CriteriaSequence = 1
                ));
            }
            toActivate.add(new GeneralLedgerAcctAsgntRule(Id = rule.Id, Status = 'Active'));
            intended.put(rule.Id, CLASS_BY_RULE.get(name));
        }
    }
}

for (String oldName : REPLACED_BY.keySet()) {
    String newName = REPLACED_BY.get(oldName);
    if (!rulesByName.containsKey(oldName) || !rulesByName.containsKey(newName)) {
        continue;
    }
    Map<Id, Integer> priorityByEntity = new Map<Id, Integer>();
    for (GeneralLedgerAcctAsgntRule rule : rulesByName.get(newName)) {
        if (rule.Status == 'Active') {
            priorityByEntity.put(rule.LegalEntityId, rule.Priority);
        }
    }
    for (GeneralLedgerAcctAsgntRule rule : rulesByName.get(oldName)) {
        // Leave a rule with filter rows (someone's own split) and one behind the general rule (it posts nothing).
        if (rule.Status == 'Active' && !rowsByRule.containsKey(rule.Id)
            && priorityByEntity.containsKey(rule.LegalEntityId)
            && rule.Priority <= priorityByEntity.get(rule.LegalEntityId)) {
            pending++;
            report.add((checkOnly ? 'TO RETIRE ' : 'RETIRED   ') + oldName + (checkOnly ? ': would be set' : ': set')
                + ' Inactive. It has no filter rows and its priority, ' + rule.Priority + ', is not behind that of '
                + newName + ' on the same legal entity, so lines would post twice or to the wrong account. To keep it, '
                + 'give it a filter row and a priority that no other rule matching those lines has, then activate it.');
            toDeactivate.add(new GeneralLedgerAcctAsgntRule(Id = rule.Id, Status = 'Inactive'));
            intended.put(rule.Id, 'Inactive');
        }
    }
}

if (!checkOnly) {
    update toDeactivate;
    insert newRows;
    update toActivate;
}
System.debug(LoggingLevel.ERROR, '=== Filtered ledger rules' + (checkOnly ? ' (check only, nothing written)' : '')
    + ': ' + ready + ' ready, ' + pending + (checkOnly ? ' to fix' : ' changed (' + newRows.size() + ' filter rows added)')
    + ', ' + blocked.size() + ' need attention.\n' + String.join(report, '\n'));
if (!checkOnly && modes.contains('strict') && !blocked.isEmpty()) {
    // An uncaught error undoes every write above.
    throw new LedgerRuleFilterException(blocked.size() + ' ledger rule(s) need attention: ' + String.join(blocked, '; ')
        + '. This run is undone, so no rule was activated or retired and no filter row was added. The report above '
        + 'says what to do for each rule; then run activate_ledger_rule_filters again.');
}
if (!checkOnly) {
    System.debug(LoggingLevel.ERROR, 'INTENDED ' + JSON.serialize(intended));
}
if (checkOnly && pending + blocked.size() > 0) {
    String advice = 'Lines of a rule that is not ready post to the general account. '
        + 'Run activate_ledger_rule_filters after every load of a billing plan.';
    if (modes.contains('strict')) {
        throw new LedgerRuleFilterException((pending + blocked.size()) + ' ledger rule(s) not ready. ' + advice);
    }
    System.debug(LoggingLevel.ERROR, advice);
}
