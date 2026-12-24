# Decisions, Phases and How the Build Repeats

Read this when writing the plan's decisions, phases and skill gaps (step 6), when a spike chooses between routes, or when
deciding how the finished build is loaded again on a new org and planning its loader (step 7). Moved from
[SKILL.md](../SKILL.md) unchanged; step and rule numbers are that file's.

## 6. Decisions, phases, sessions, skills

Write these in the template's order:
- **Decisions:** each one decided or recommended, with the alternative. Check every
  recommendation and fallback against the Quick Rules of the domain skills it touches.
  A decision that depends on a marker or flag names what sets it, on every path that
  creates the record (API, line editor, clone). Run the structure and decision checks in
  [prediction-checks.md](prediction-checks.md) (5–8): choose each structure against every
  lifecycle change, name each recommendation's mechanism, and name where each native
  guard is enforced.
- **Phases:** each with a gate and its skills, ordered by the prerequisite graph in
  [build-order.md](build-order.md). Record each `[inferred]` or unstated edge the order relies
  on as a decision.
- **Route prerequisites:** a spike that chooses between routes lists what each route
  needs from the catalog and the model. The catalog phase waits for that spike or
  builds them all, and the plan's dependency line shows that edge. A prior build let a
  pricing spike choose a route while the catalog was built beside it, and the catalog
  and model were amended after pricing had started.
- **Sessions:** see [session-orchestration.md](session-orchestration.md).
- **Skills:** a phase-by-skill matrix.
- **Skill gaps:** areas where the coverage sweep found no skill, and areas a phase
  will measure first. Propose each as a new skill or an extension of an existing one,
  drafted after the phase that exercises it, so it holds measured facts.

## 7. How the build repeats

Decide how the finished build is loaded again on a new org, and write it into the
plan:
- **Overlay pack (private first):** one folder outside the public tree holding the
  build's data plans, constraint models, procedure overlays and metadata, with a
  manifest that lists its steps, side effects and gates. A loader runs Foundations'
  own CCI tasks on it with explicit paths, onto a base build.
    - The repo ships no pack format or loader. The first build writes them, to the
      contract in [overlay-pack](../../overlay-pack/SKILL.md); plan that as build work, not
      as existing tooling.
    - **Write the loader at the end of the catalog phase and extend it at each later
      gate,** not only in the pack phase. Spike sessions after the catalog and orgs that
      replace expiring ones load from it, so the fresh-org load runs a loader exercised
      since the catalog phase. A prior build did this, filling its later spike orgs and
      its integration org with it. A multi-session build can outlast its orgs: the TUI
      caps an org at 30 days, and no harness or TUI code lengthens an existing org's life
      (`build-harness` → Keep an org for a multi-day build).
    - After every deploy, query the org for the components. A prior build saw a deploy
      from a path the project ignored (under a dot-folder) report success with an empty
      package; deploying from a temporary copy avoided it.
- **Feature flag (public):** the same content under `datasets/`, `unpackaged/` and
  `cumulusci.yml`, behind a flag (`repo-integration`, `cci-orchestration`).
- **Flow or task only:** when the build is small enough to live in one task.
