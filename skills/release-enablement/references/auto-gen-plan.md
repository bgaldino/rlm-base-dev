# Auto-Gen Pipeline (planned)

Read this before you build the render task, or when you need a PDF or Word file from an exercise today.
The pipeline is not built; the design and the manual Pandoc command are here. Moved from
[`SKILL.md`](../SKILL.md).

## Auto-Gen (planned)

The eventual goal is to invoke a single command and have all distribution artifacts produced for a release. Architecture sketch:

1. **Render task** in `tasks/rlm_render_enablement.py` (CCI custom task) reads frontmatter and source `.md`, calls Pandoc.
2. **Per-area templates** in `docs/enablement/_template/` define the cover page, header/footer, copyright, branding (per-release `release_name` swap).
3. **Cross-release diff** task identifies which areas changed since the prior release (frontmatter `last_updated` + content hash) so an incremental render only re-emits what changed.
4. **Journey map** is generated last, after all area files are at `status: final`.

Build the render task once the Markdown structure is stable. Until then, manual Pandoc:

```bash
pandoc docs/enablement/{version}/{version}-salesforce-pricing-hands-on.md \
  -o "{version} - Salesforce Pricing - Hands-On.pdf" \
  --pdf-engine=xelatex --toc --toc-depth=2
```
