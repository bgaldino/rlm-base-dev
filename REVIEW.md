# Code Review Guide

How pull requests in this repository get reviewed — by humans and by AI reviewers.

**Audience:** everyone. Salesforce employees (PMs, SEs), partners, customers and public
contributors all work in this repo, on a mix of workstations. Nothing here requires
Salesforce-internal tooling. Where such tooling exists it is an *accelerator*, never a
prerequisite — see [Optional accelerators](#optional-accelerators).

**For AI reviewers:** this file is read automatically alongside `AGENTS.md`. `AGENTS.md`
is the canonical source for *what the code must do*; this file governs *how review is
conducted*.

The two overlap on three points by design — verifying a finding, sweeping a class, and
push discipline (the blind pass before pushing is part of it). `AGENTS.md` carries the short operational form of each inside its
step-by-step PR protocol; this file carries the reasoning behind it. Keep those three in
sync when either file changes, and do not add duplication beyond them.

---

## The one instruction that matters most

> **Only report findings that are real problems: a defect, a security issue, a
> correctness gap, or a rule in `AGENTS.md` being broken. If there are none, say so and
> return nothing.**

Comment volume is not a quality signal. An empty review on a clean diff is a correct
review. The most common failure of a capable reviewer is producing plausible-sounding
comments to avoid staying silent — every false positive costs a contributor's attention
and trains them to skim.

Do **not** report: style preferences the linter does not enforce, speculative
refactors, "consider extracting this", or anything already covered by an automated
check.

---

## Severity

| Severity | Meaning | Expected action |
|----------|---------|-----------------|
| **Critical** | Data loss, a security hole, or a violation of a documented `AGENTS.md` DO NOT | Fix before merge, no exceptions |
| **Important** | Wrong behaviour under a reachable condition | Fix before merge, or state explicitly why not |
| **Nit** | Real but minor; correctness unaffected | Author's discretion |
| **Pre-existing** | Already on `main`, surfaced by this diff | Do not block; file follow-up work |

State the severity on every finding. An unranked list of comments is a dump, not a
review.

---

## What to look for

Ordered by priority. Weight the first two above everything else.

1. **Correctness** — does it do what it claims, including on the failure paths?
2. **Safety** — destructive operations, data deletion, `deleteOldData`, anything
   irreversible. See `AGENTS.md` → *DO NOT* and the SFDMU rules.
3. **Bulk safety (Apex)** — SOQL or DML inside a loop; unbounded queries; governor
   limits; missing `USER_MODE`/CRUD-FLS where required.
4. **Idempotency** — can this run twice without duplicating or corrupting?
5. **Verification** — is the claim actually tested, and by something that would fail if
   the behaviour regressed?
6. **Documentation drift** — does a doc, README or skill now say something untrue?
   `AGENTS.md` → *Documentation consistency* has the change-surface map.
7. **Mirror safety** — the repo is published to a public mirror, so nothing may cite an
   internal source by name (core paths, classes, branches, tickets, chats, internal tools).
   Source tags stay bare (`[Platform behaviour, traced]`); `mirror_safety` in the gate checks
   the patterns, a reviewer reads for the internal class and method names it cannot.

---

## The defect classes this repo actually produces

Derived from real findings on this repository. Check these specifically — they recur,
they are subtle, and they survive ordinary review.

**A partial failure hiding behind an aggregate.** A map or set built from query results
cannot contain what the query never returned, so any check that iterates it validates
only what already succeeded. *The fix is always to iterate the EXPECTED set and diff
against what was found.* This is the single most common defect class here.

**Reporting without failing.** Code that prints, logs or warns about a problem and then
returns success. A missing record printed but not counted; a skipped item logged but the
exit code still 0. If it is worth reporting, it is worth failing on — or the report must
say plainly that the operation was partial.

**A check scoped narrower than the bug it ships with.** A validation added alongside a
fix, but filtered so it cannot see the very failure that motivated it. When reviewing a
new check, ask: *would this have caught the bug in this same PR?*

**A field selected but never read.** `Status`, `IsActive` and similar pulled into a query
and then not used, so inactive or draft rows silently satisfy the check.

**A fix that stops the damage but does not propagate the signal.** An early return, a
clamp, or a guard that protects internal state while the caller still sees success.
Check the return value and the exit code, not just the logic.

**Silent scope narrowing.** A `WHERE` clause that quietly excludes rows the caller
believes are included — filtering by status, type or ownership without saying so.

**A step rewritten, its cross-references left behind.** When a guide step changes how it
works (copies a template instead of `echo`-appending lines, say), other sections still
describe it by number with the old mechanism: "the lines Steps 3 and 4 append", "the init
blocks Steps 3 and 4 add". Search the guide and its companions for the step number and fix
every sentence that restates what the step does.

**Unverified numbers in documentation.** Arithmetic, record counts and rates asserted in
a guide without a recorded live run behind them. Mark unverified figures as such rather
than stating them plainly.

---

## Verifying a finding before acting on it

**Applies to both directions:** to an AI reviewer writing a finding, and to anyone
triaging comments an AI reviewer produced.

1. **Open the file and confirm the claim.** Fluent, confident wording is not evidence.
   AI reviewers are wrong a substantial fraction of the time, and the wrong ones read
   exactly like the right ones.
2. **Classify it:** real / partially real / false positive.
3. **If real, sweep the whole class.** Fix every instance of the pattern in the change,
   not the cited line. A finding is a symptom; the pattern is the bug.
4. **If false, refute it with evidence** — quote the code, the schema, or the run that
   disproves it. Do not change correct code to silence a reviewer.
5. **Treat test changes with extra scrutiny.** An assertion edited to match new
   behaviour may be a fix or may be a bug being ratified. Establish which.

`AGENTS.md` → *Responding to Automated PR Reviews* defines the reply/resolve protocol
and the tooling. Every round ends at zero unresolved threads.

---

## Push discipline

**Batch fixes into one push per review round.**

Every push to an open PR triggers a fresh automated review, and hosted reviewers are
metered — most plans allow far fewer reviews per month than you would guess, and a
single PR reviewed per-fix can consume the lot. But cost is only half the reason:

- **Re-reviews are not incremental.** A hosted reviewer re-reads the whole diff and may
  repeat comments you already dismissed or resolved, so iterating with it means
  re-adjudicating the same findings.
- **A review races the next push.** Push again while one is running and it lands against
  a superseded commit, spending a full round on findings that no longer apply.

Neither improves with more pushes. So:

- Take **all** findings from a round, fix them, verify locally, push **once**.
- Multiple commits are fine — just do not push between them.
- Finish local verification *before* pushing, not between pushes.
- AI agents: run the blind pass below before each push.
- Never push a lone typo or comment fix; fold it into the next batch.
- **Request a re-review only at zero unresolved.** Do not post `@codex review` or
  re-request Copilot until every thread from the round is replied to and resolved
  (`pr_review.py verify` passes). A review requested while threads are still open races
  the fixes for them and is spent on a superseded head.

**Keep diffs small.** Beyond roughly 10,000 changed lines, automated reviewers begin
truncating or skipping. A PR that outgrows review is a PR that ships unreviewed.

---

## Blind pass before pushing

Required of every AI agent, on every push to a PR branch: the first push, and each push
of review fixes. A contributor working without an agent is asked to do the same read by
hand, and is not blocked for lacking the tooling.

A blind pass is one fresh reviewer that has seen none of the work: no history of earlier
rounds, no list of what was already fixed. A model reviewing its own output carries the
blind spots it had while writing, so the author's own re-read does not count.

1. Give it the diff against the PR's base, and the repository.
2. Have it read the **whole of each changed file**, not only the changed lines. Most of
   what a hosted reviewer finds on a small change is an unchanged line the change made
   false.
3. Have it report only real defects: a statement that contradicts another, a claim
   broader than its evidence, a broken link, a missed instance of a class.
4. Fix what it finds, then run another pass with a new reviewer. Any local commit after a
   pass needs another pass.
5. Stop when a pass returns nothing but nits. The gate must pass on the diff that is
   pushed: run it after the last pass, or again if a pass changed anything. Then push once.

**Documentation-only changes are not exempt.** They are where this is skipped, and where
it pays most: the mechanical checks verify links, tables and counts, not whether two
sentences agree. For a docs change, also search the other docs for every statement the
change makes false. Search for the claim, not for the wording you expect: "not yet
verified" and "the only route tried so far" say the same thing.

Size the pass to the change. One reviewer at ordinary effort is the rule; a panel of many
is not.

## Optional accelerators

Not required, and not available to every contributor. Use them where you have them.

- **A second, independent reviewer.** Coverage comes from *different* reviewers, not
  more passes from one — a model reviewing its own output carries the same blind spots
  it had while writing. If you have two, run the cheaper one first and reserve the other
  as a final sweep on an already-clean diff.
  **Fetch before you review.** A reviewer working from a stale clone compares the diff
  against an old base, which produces confident *false negatives* — the quiet kind you
  never notice. A cross-workstation review here reported a test file as "not present on
  any branch" when it had merged to `main` hours earlier; it was retracted, but only
  because someone checked. If tooling is misbehaving (`gh` auth, TLS), assume `git fetch`
  may be affected too, and confirm your base before trusting the pass.
- **Salesforce-internal reviewers** (PRizm, CodeGenie and similar) operate on internal
  Git hosts, not on this public repository. They are the internal-repo playbook, not an
  option here.

---

## When an automated reviewer catches something we missed

Add the pattern to *The defect classes this repo actually produces* above. That section
is not a fixed list — it is how review quality compounds. A class captured once is a
class caught for free on every later PR.
