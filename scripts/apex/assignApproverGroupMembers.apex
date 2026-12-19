// Put workshop approvers into the Advanced Approvals public groups Manager, Director and VP.
//
// RLM_Quote_Smart_Approval assigns its approval steps to those three groups
// (force-app/main/default/groups/), and the build ships them with no members. On a training org
// a quote that needs approval then waits on an empty group, and only an admin with Approval Admin
// can act on its work items (advanced-approvals skill, SKILL.md and matrix-modeling.md section 4).
// The partner workshop's Lab 3 has attendees submit a discounted quote and approve it themselves,
// so this script makes the running user a member of all three groups. Approval notifications for
// those steps then go to that user.
//
// Who is added:
//   - always the user who runs the script (the admin that cci authenticates as);
//   - and, when the task's param1 is given, each username in it (comma or space separated). A name
//     that matches no active user stops the run before anything is inserted, so a typo never
//     leaves a half-filled group.
// Idempotent: a user already in a group is skipped, and nobody is removed. GroupMember can't be
// deployed as metadata, so this is DML (the same pattern as createDocgenTemplateLibrary.apex).
// Run it in the Trialforce template org before capture so every attendee org copied from the
// template starts with the members, or on any single org. On a fresh Release 264 Enterprise
// scratch org from the default build, the first run added the running user to all three groups,
// a second run added nothing, and an unknown username stopped the run with no member added
// [Measured: 2026-12-19, 264, scratch, one org]. Usernames other than the running user's were not
// tried.

final List<String> GROUP_NAMES = new List<String>{ 'Manager', 'Director', 'VP' };

Map<String, Group> groupsByName = new Map<String, Group>();
for (Group g : [SELECT Id, DeveloperName FROM Group
                WHERE Type = 'Regular' AND DeveloperName IN :GROUP_NAMES]) {
    groupsByName.put(g.DeveloperName, g);
}
List<String> missing = new List<String>();
for (String name : GROUP_NAMES) {
    if (!groupsByName.containsKey(name)) missing.add(name);
}
if (!missing.isEmpty()) {
    throw new IllegalArgumentException(
        'Approver group(s) not found: ' + String.join(missing, ', ')
        + '. Deploy force-app (groups) before running this script.');
}

Set<Id> userIds = new Set<Id>{ UserInfo.getUserId() };
// The task (Base64ParamApexTask) sends PARAM_1 base64-encoded, so a quote or backslash in a
// username can't end this literal and change the script. An unset param arrives either empty or
// as the literal placeholder; treat both as "none".
String encoded = '%%%PARAM_1%%%'.trim();
String extra = (encoded.length() > 0 && !encoded.startsWith('%%%'))
    ? EncodingUtil.base64Decode(encoded).toString().trim() : '';
if (extra.length() > 0) {
    Set<String> usernames = new Set<String>();
    for (String token : extra.split('[,\\s]+')) {
        if (String.isNotBlank(token)) usernames.add(token.trim().toLowerCase());
    }
    Set<String> found = new Set<String>();
    for (User u : [SELECT Id, Username FROM User WHERE Username IN :usernames AND IsActive = true]) {
        userIds.add(u.Id);
        found.add(u.Username.toLowerCase());
    }
    usernames.removeAll(found);
    if (!usernames.isEmpty()) {
        throw new IllegalArgumentException(
            'No active user with username: ' + String.join(new List<String>(usernames), ', '));
    }
}

Map<Id, Set<Id>> existing = new Map<Id, Set<Id>>();
for (GroupMember m : [SELECT GroupId, UserOrGroupId FROM GroupMember
                      WHERE GroupId IN :groupsByName.values() AND UserOrGroupId IN :userIds]) {
    if (!existing.containsKey(m.GroupId)) existing.put(m.GroupId, new Set<Id>());
    existing.get(m.GroupId).add(m.UserOrGroupId);
}

List<GroupMember> toInsert = new List<GroupMember>();
for (String name : GROUP_NAMES) {
    Group g = groupsByName.get(name);
    Set<Id> already = existing.containsKey(g.Id) ? existing.get(g.Id) : new Set<Id>();
    for (Id userId : userIds) {
        if (!already.contains(userId)) {
            toInsert.add(new GroupMember(GroupId = g.Id, UserOrGroupId = userId));
        }
    }
}
if (!toInsert.isEmpty()) insert toInsert;

System.debug('Approver groups ' + String.join(GROUP_NAMES, ', ') + ': added '
    + toInsert.size() + ' membership(s) for ' + userIds.size() + ' user(s); '
    + (GROUP_NAMES.size() * userIds.size() - toInsert.size()) + ' already in place.');
