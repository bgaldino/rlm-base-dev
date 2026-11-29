/**
 * Create one sample Self-Service Billing Portal user (todo 256).
 *
 * The user is a Customer Community Plus user for the bill-to contact of the default billing
 * account of 'Sample Standalone Policyholder', an account seed_billing_arrangement_sample
 * creates earlier in prepare_billing. Its three standalone billing schedules are due from the
 * day of the build, so generating invoices for that account gives the portal user invoices to see.
 *
 * Idempotent: an existing portal user for that contact is left as it is, so a rerun creates nothing.
 * The permission set license and permission set are assigned by the next steps of
 * prepare_billing_portal (assign_permission_set_licenses and assign_permission_sets with
 * user_alias billport), which skip assignments that exist.
 *
 * A Customer Community Plus user needs the account owner to have a role. When the owner has
 * none, the script gives the owner the CEO role that force-app deploys.
 */

String accountName = 'Sample Standalone Policyholder';
String userAlias = 'billport';
String profileName = 'Customer Community Plus User';

List<BillingAccount> billingAccounts = [
    SELECT Id, AccountId, Account.OwnerId, BillToContactId
    FROM BillingAccount
    WHERE Account.Name = :accountName AND IsDefaultBillingProfile = true AND BillToContactId != null
    ORDER BY CreatedDate
    LIMIT 1
];
if (billingAccounts.isEmpty()) {
    throw new System.AsyncException('No default billing account with a bill-to contact for ' + accountName
        + '. Run seed_billing_arrangement_sample (prepare_billing) first.');
}
BillingAccount billingAccount = billingAccounts[0];

List<User> existing = [SELECT Id, Username FROM User WHERE ContactId = :billingAccount.BillToContactId LIMIT 1];
if (!existing.isEmpty()) {
    System.debug('BILLING_PORTAL_USER exists ' + existing[0].Username + '; nothing created.');
    return;
}

User owner = [SELECT Id, UserRoleId FROM User WHERE Id = :billingAccount.Account.OwnerId];
if (owner.UserRoleId == null) {
    List<UserRole> ceo = [SELECT Id FROM UserRole WHERE DeveloperName = 'CEO' LIMIT 1];
    if (ceo.isEmpty()) {
        throw new System.AsyncException('The owner of ' + accountName + ' has no role and the CEO role is missing. '
            + 'A Customer Community Plus user needs the account owner to have a role.');
    }
    owner.UserRoleId = ceo[0].Id;
    update owner;
    System.debug('BILLING_PORTAL_USER gave the account owner the CEO role.');
}

Contact contact = [SELECT Id, FirstName, LastName FROM Contact WHERE Id = :billingAccount.BillToContactId];
Profile portalProfile = [SELECT Id FROM Profile WHERE Name = :profileName LIMIT 1];
// Usernames are unique across every Salesforce org, so the org id makes this one unique.
String username = 'billingportal.' + UserInfo.getOrganizationId() + '@example.org';
User portalUser = new User(
    ContactId = contact.Id,
    ProfileId = portalProfile.Id,
    FirstName = contact.FirstName,
    LastName = contact.LastName,
    Username = username,
    Email = 'billingportal@example.org',
    Alias = userAlias,
    CommunityNickname = 'billingportal' + String.valueOf(Crypto.getRandomInteger()).replace('-', ''),
    TimeZoneSidKey = 'America/Los_Angeles',
    LocaleSidKey = 'en_US',
    EmailEncodingKey = 'UTF-8',
    LanguageLocaleKey = 'en_US'
);
insert portalUser;
System.debug('BILLING_PORTAL_USER created ' + username + ' (' + portalUser.Id + ') for contact ' + contact.Id);
