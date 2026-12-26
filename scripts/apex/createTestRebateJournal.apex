// Test data: one rebate journal for the member of the sample rebate program.
//
// mfg-rebates loads a program, its member and its payout periods, but no transactions, so a new build
// shows no calculated rebates. This script adds one TransactionJournal that the rebate calculation job
// counts. In no flow. Each run adds a journal, so the totals grow with every run.
//
// The job counts a journal only with UsageType Rebates, the Id of an active program member (not of an
// account) and a date inside an active payout period. Then run the job, which Apex could not start:
// unpackaged/post_manufacturing_rebates/README.md has the command. This script prints the Id it needs.

final String PROGRAM = 'Global Incentive Program';
final String JOB = 'RLM_MFG_Aggregate_by_Member_Rebates';

List<RebateProgramMember> members = [
    SELECT Id, AccountId, RebateProgramId FROM RebateProgramMember
    WHERE RebateProgram.Name = :PROGRAM AND RebateProgram.Status = 'Active' AND MemberStatus = 'Active'
    ORDER BY Name LIMIT 1];
if (members.isEmpty()) {
    throw new IllegalArgumentException('No active member of ' + PROGRAM + '. Run insert_mfg_rebates_data first.');
}
RebateProgramMember member = members[0];
Date today = System.now().dateGmt();
if ([SELECT COUNT() FROM RebateProgramPayoutPeriod
     WHERE RebateProgramId = :member.RebateProgramId AND Status = 'Active'
       AND StartDate <= :today AND EndDate >= :today] == 0) {
    throw new IllegalArgumentException(PROGRAM + ' has no active payout period for ' + String.valueOf(today) + '.');
}
List<BatchCalcJobDefinition> jobs = [SELECT Id FROM BatchCalcJobDefinition WHERE DeveloperName = :JOB];
if (jobs.isEmpty()) {
    throw new IllegalArgumentException(JOB + ' not found. Run deploy_post_manufacturing_rebates first.');
}

TransactionJournal journal = new TransactionJournal(
    UsageType = 'Rebates', MemberId = member.Id, AccountId = member.AccountId,
    ActivityDate = System.now(), JournalDate = System.now(),
    Quantity = 10, TransactionAmount = 1000, CurrencyIsoCode = 'USD', Status = 'Pending');
insert journal;
System.debug('Rebate journal ' + journal.Id + ' created. To total it, run the job with BatchCalcJobDefinitionId ' + jobs[0].Id);
