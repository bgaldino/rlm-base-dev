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
 * The bill-to contact must be on that account, and the account must be owned by the user running
 * the build. Otherwise the script stops before it changes anything: it only ever touches the
 * running user, never an owner found by account name.
 * A Customer Community Plus user needs the account owner to have a role, so when the running user
 * has none, the script gives it the CEO role that force-app deploys.
 */

String accountName = 'Sample Standalone Policyholder';
String userAlias = 'billport';
String profileName = 'Customer Community Plus User';

List<BillingAccount> billingAccounts = [
    SELECT Id, AccountId, Account.OwnerId, BillToContactId, BillToContact.AccountId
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

// The portal user belongs to the bill-to contact's account, so that must be the account checked below.
if (billingAccount.BillToContact.AccountId != billingAccount.AccountId) {
    throw new System.AsyncException('The sample portal user needs the bill-to contact of ' + accountName
        + '\'s default billing account to be on that account, and it is on another account. Nothing was changed.');
}

// Only the running user's role is ever changed, so the account must be the running user's.
if (billingAccount.Account.OwnerId != UserInfo.getUserId()) {
    throw new System.AsyncException('The sample portal user needs ' + accountName + ' to be owned by the user '
        + 'running the build, and it is owned by another user. Nothing was changed. Reassign the account to '
        + 'the user running the build, or delete it so seed_billing_arrangement_sample recreates it.');
}

User owner = [SELECT Id, UserRoleId FROM User WHERE Id = :UserInfo.getUserId()];
if (owner.UserRoleId == null) {
    List<UserRole> ceo = [SELECT Id FROM UserRole WHERE DeveloperName = 'CEO' LIMIT 1];
    if (ceo.isEmpty()) {
        throw new System.AsyncException('The user running the build has no role and the CEO role is missing. '
            + 'A Customer Community Plus user needs the account owner to have a role.');
    }
    owner.UserRoleId = ceo[0].Id;
    update owner;
    System.debug('BILLING_PORTAL_USER gave the running user (the account owner) the CEO role.');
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
