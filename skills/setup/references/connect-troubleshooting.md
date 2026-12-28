# When Connecting an Org Does Not Go as Written

Sub-file of [`SKILL.md`](../SKILL.md), for its steps 4 and 5. Its rules still hold here: the person types every credential, and
you put no username, org id or URL in your replies.

## Reading the list

`--all` matters: without it the CLI leaves out scratch orgs that have ended. Each `isExpired` mark belongs to the
alias on the line directly above it. A mark right after a group's own line, or a second mark in a row, is an org with
no alias. Other orgs with no alias do not show at all, and an empty list is not proof that nothing is signed in (a
scratch org is dropped when its dev hub cannot be reached).

## The list does not settle it

- **The person sees it, but with no alias:** it is signed in already. Have them give it one in their own
  terminal, `sf alias set <alias>=<username>`, so the username stays out of the chat. Then step 5.
- **The list failed:** do not sign in on a guess. Have the person run `sf org list --all` in their own
  terminal and tell you the error, without names or addresses. If it works there, your sandbox is what
  stops it: they run the `sf` commands. If it fails there too, treat it like a failed query in step 5.

## The sign-in fails

| It says | Do |
|---|---|
| `LightningDomain`, "Invalid instance URL" | The address ends in `lightning.force.com`. Change it to `.my.salesforce.com` |
| `AuthTimeoutError` | Nobody finished in the browser in time. Offer to run it again |
| `CannotOpenBrowserError` | No browser here (a remote shell, a container). Run setup on the computer that has the browser |
| Port 1717 in use | Another sign-in is still waiting. Ask the person to finish or close it |
| Blocked by your sandbox | Give the person the command to run in their own terminal |
| The browser says the app is blocked or needs approval | The org's admin has to allow the Salesforce CLI. Stop there |

## The check fails

If the query of step 5 fails, read the error before you act on it:

- **The sign-in is refused** (an expired or invalid token, or no authorization found): offer the
  sign-in of step 4 again, with the same alias and the org's URL.
- **The network, a proxy or a certificate:** signing in again will not help. If your sandbox has no
  network, give the person the command to run in their own terminal. For a certificate error, see
  [`managed-workstations.md`](../../toolchain/references/managed-workstations.md).
- **Anything else** (maintenance, a user with no API access): report it, without any username, org id or URL, and stop.

## The scripts check fails

Step 5's second command runs `skills/decision-tables/scripts/list_decision_tables.py`. It prints a count, such as `42 decision table(s), 8 usageType(s):`. `(no decision tables found)` also
means the scripts work; the org has none, or the user cannot see them. If it fails while step 5's
query worked, the connection is fine: the org may not have Revenue Cloud, or the user may lack access
to it [inferred]. Report the error the same way, and do not change permissions to get past it.
