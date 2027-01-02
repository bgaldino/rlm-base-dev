// Gives the running scratch org user a new random password. Nobody knows it: people and setup steps
// sign in with `sf org open`. Run it through the CumulusCI task set_scratch_org_password, which
// refuses an org that is not a scratch org and checks that the change took effect.
//
// Why: some scratch org definitions (notably the TSO / trialforce-derived templates such as
// tfid-cdo-rlm) flag the admin user to change the password at the next login. A browser step that then
// signs in lands on "Change Your Password" instead of its Setup page. System.setPassword clears the flag.
//
// Keep it one statement. The value is made where it is used, so no variable, debug line or request
// holds it, and a refusal stops the build. The ending is for orgs whose policy asks for an upper case
// letter and a symbol. tests/setup_ui/test_scratch_org_password.py checks this.
System.setPassword(UserInfo.getUserId(), EncodingUtil.convertToHex(Crypto.generateAesKey(256)) + 'A!');
