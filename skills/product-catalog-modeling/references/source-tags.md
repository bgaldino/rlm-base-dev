# Source tags in the two product catalog skills

Read when you need to know what a tag proves, or which kind of org a measurement came from. Moved from [SKILL.md](../SKILL.md) unchanged; `product-catalog-loading` uses the same tags.

Every product claim carries its source: `[Help: <article>]` (the 264 Help snapshot under
`docs/salesforce/264/help/articles/`), `[Dev guide: <article>]` (`docs/salesforce/264/dev-guide/articles/`),
`[Repo: <file>]`, or `[Measured: <date>, 264]` (a live 264 build; `[Measured: <date>, 264, fresh ent-sb0 scratch org]`
names the org: a newly built scratch org of the repo's `ent-sb0` shape; `[Measured: <date>, 264, existing org]` is an org built earlier, not evidence about fresh builds; `[Measured: <date>, 264, scratch]` is a scratch org whose build history was not recorded; `[Measured: <date>, 264, ent-sb0 harness build]` is a scratch org built by the build harness on the same shape; `[Measured: <date>, <build>, ent-r1 harness build]` is the same for the `ent-r1` shape (the build number is the org's release, for example `264.15.6 (USA1016)`); `[Measured: <date>, 264, org kind not recorded]` is a 264 org whose kind was not noted, so it is not evidence about fresh builds), `[Platform behaviour, traced]` (a platform mechanism read in source), `[Platform behaviour, traced in part]` (mechanism read in source, but scope, path or consequence not established), or `[inferred]` (a conclusion drawn from the cited evidence that no source states and no measurement shows). A claim only a live
org could settle is marked `[Open: <the check that would settle it>]`. Tags dated 2026-11-29: "fresh scratch" is the org of the first group-ramp runs; "second fresh scratch" is a later fresh default build the same day. Help article ids in these skills
drop the `.md` suffix of the snapshot file name.
