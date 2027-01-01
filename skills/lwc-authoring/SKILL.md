---
name: lwc-authoring
description: >-
  Author and review Lightning Web Components in Revenue Cloud Foundations: template and class bindings,
  modal and control accessibility, render performance, user-facing error messages, ESLint and Jest. Use
  when adding or editing an lwc bundle under force-app or unpackaged; use robot-testing for browser
  tests and apex-authoring for the controller.
metadata:
  area: builds
  title: "LWC Authoring"
  router: "Write or review Lightning Web Components (bindings, ARIA, Jest, lint)"
  min_door: "knowledge"
  full_doors: "workstation"
---

# LWC Authoring — Components, Accessibility and Jest

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

Existing bundles can pre-date a rule: `rlmSetUpQuoteHierarchyTree.html` still uses `class:` directives.
Fix what you touch; do not copy the pattern. [Repo: unpackaged/post_large_stx/lwc/rlmSetUpQuoteHierarchyTree]

## Quick Rules

1. **Build conditional classes in JS** and bind `class={computed}`. `class:foo={bar}` is not LWC: on API v67
   it deploys clean and is a silent runtime no-op.
2. **Every custom modal** needs `role="dialog"`, `aria-modal="true"` and `aria-labelledby`, initial focus
   on open and a focus trap while it is open. `rlmDecisionTableManager` is a worked example.
3. **Never `role="tablist"` without tabs.** A step indicator is a plain `<ol>`/`<ul>` with `aria-label`.
4. **Anything not a native `<button>`** needs `aria-label`, `aria-expanded` (`'true'`/`'false'` strings) when
   it toggles a region, and an `onkeydown` handler for Enter and Space.
5. **Pair `ondblclick` with a keyboard-reachable trigger**, for example a `lightning-button-icon` with
   `alternative-text`.
6. **Parse once per render.** Parse JSON in a getter once and pass the result down; do not re-parse in
   helpers.
7. **User-facing errors are short and actionable.** Put details in `console.error`, never raw JSON, char
   codes or file content in the UI.
8. **Lint and test.** `npm run lint` and `npm test` (`sfdx-lwc-jest`) must pass; put suites in a `__tests__`
   folder next to the component. [Repo: package.json, eslint.config.mjs, jest.config.js]

## DO NOT

- **DO NOT** use `class:foo={bar}` directives.
- **DO NOT** add `role="tablist"` to a list whose items are not tabs.
- **DO NOT** ship a custom modal without the three dialog attributes.
- **DO NOT** make rename or edit reachable only by `ondblclick`.
- **DO NOT** call `JSON.parse` (or a helper that does) repeatedly on the same property in one render.
- **DO NOT** surface debug output in a toast or error panel.
- **DO NOT** hand-edit components under `unpackaged/post_ux/`; it is assembler output. UX source is in
  `templates/`.
- **DO NOT** treat `robot --dryrun` or a Jest pass as proof of shadow-DOM behaviour in a real org; see
  `robot-testing` for the live-verification rule.

## Entry Conditions

| Task | Use |
|------|-----|
| Add or change an `lwc/` bundle (html, js, css, meta) | This skill |
| Write the `@AuraEnabled` controller it calls | `apex-authoring` (and `apex-security-hardening`) |
| Choose `force-app/` versus an `unpackaged/post_*` bundle | `repo-integration` |
| Drive the component in a browser, pierce shadow DOM | `robot-testing` (`setup-ui-shadow-dom.md`) |
| Expose the component on a record page or app | `repo-integration/references/ux-assembly-retrieve.md` |

## Conventions seen in this repo

[Repo: force-app/main/default/lwc, unpackaged/*/lwc] A snapshot that will age; refresh with `ls`.

- Bundles use `@wire` for reactive reads and imperative Apex for actions, and `ShowToastEvent` for feedback
  (`rlmRefundButton`, `rlmInvoiceBatchRunMonitor`).
- Computed getters supply class strings and state flags rather than template expressions.
- ESLint extends `@salesforce/eslint-config-lwc/recommended.js`; `no-async-operation` is relaxed only in
  `__tests__`.
- Jest runs with `TZ=UTC` pinned; a suite that needs another zone sets it per case
  (`rlmInvoiceHealth.timezones.test.js`).
- Mocked Apex and wire adapters come from `@salesforce/sfdx-lwc-jest`; test the rendered output, not
  private fields.

## Patterns

### Computed class

```js
get rowClass() {
    return 'tree-row' + (this.isSelected ? ' tree-row-selected' : '');
}
```

```html
<div class={rowClass}></div>
```

### Modal

```html
<section class="modal-card" role="dialog" aria-modal="true" aria-labelledby="my-modal-title" tabindex="-1">
    <h2 id="my-modal-title">Modal title</h2>
</section>
```

Move focus into the modal when it opens: to its first control, or to the dialog element itself (it needs the
`tabindex="-1"`) when the first control is not a good place to start.

### Tabs

A real tab list needs all of it, not only the roles: `role="tablist"` on the list, `role="tab"` on each item,
`aria-selected="true"` on the selected tab and `"false"` on the others, and keyboard handling that moves between
the tabs (the arrow keys) and selects one. If you do not need that, use a plain list (Quick Rule 3).

### Rename trigger

Where a node can be renamed, provide both triggers: the button below for the keyboard, and `ondblclick` for the
mouse. Do not drop the double-click when you add the button.

```html
<lightning-button-icon icon-name="utility:edit" alternative-text="Rename" data-path={row.path}
    onclick={handleRenameClick}></lightning-button-icon>
```

### Parse once

```js
get visibleRows() {
    const pathCounts = this._pathCounts();      // parse once
    return this._buildRows(pathCounts);         // pass through
}
```

The same holds for the Apex behind a component. Do not call `parseParentsList()` to decide whether to count the CSV
rows: the counter reads the same `hierarchyJson` itself, and a CSV import can have lines where the hierarchy has no
parents. [Repo: unpackaged/post_large_stx/classes/RLM_SetUpQuoteLinePreview.cls]

### Configurator widget (custom LWC in a cloned configurator flow)

[Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build] through the documented third-party widget
integration [Help: ind.product_configurator_integrate_third_party_configurator_ui_components_into_first_party_configurator].

- Read attribute values from `S01_DataManager.attributeCategories`: each attribute's
  `attributePicklist.values` carries id, code, name, displayValue and textValue, so no Apex or extra read
  access is needed. `AttributePicklistValue` has no color or image field; a display value such as `#hex` reaches
  the widget.
- Publish the picklist value **Id**, keyed on `productKey`, on the message channel. A code or display text
  throws `Cannot read properties of undefined (reading 'textValue')` and the stock value stays.
- Mark the attribute `IsHidden` to replace the stock picklist with the widget. `ReadOnly` is not enforced on the
  channel (an update shows and saves), so the widget must honour `isReadOnly` itself.
- Open a child product's configuration through its gear, not by selecting it; selecting a descendant needs its
  parent level open, so navigate first and use the parent-path key.
- Line fields on the root line are not in a stock Product Header (no field-list property); show them from a
  custom component. Per-product flow assignment: `transaction-line-editor/references/stle-measured-behaviour.md` section 7.
- Always ship the `js-meta.xml` with an LWC bundle. [Open: a Tooling deploy of an LWC without a `js-meta.xml`
  `LightningComponentResource` was reported to be rejected ("doesn't implement any marker interface"); confirm.]

## Examples

- "Add a confirm dialog to the refund button": use the modal pattern, focus the first control on open, trap
  Tab, and close on Escape; add a Jest test that the dialog attributes render.
- "Highlight the selected row": add a `rowClass` getter, not `class:selected`.
- "Show a CSV import failure": `Invalid CSV header. Expected: <header>.` in the UI; the offending line to
  `console.error`.

## Validation Checks

```bash
rg -n "class:[A-Za-z]" -g '*.html' force-app unpackaged   # known: rlmSetUpQuoteHierarchyTree.html
rg -n 'role="tablist"' -g '*.html' force-app unpackaged   # each hit: role="tab", aria-selected and key handling
npm run lint
npm test
python scripts/ai/analyze_agent_tooling.py check
```

Jest runs in jsdom and proves logic and rendered markup, not platform behaviour. A behavioural change that
only shows in a browser needs a live run; `robot-testing` owns that rule.

For coverage run `npm run test:coverage`. It passes `--no-cache` because the cache key of `@lwc/jest-transformer`
ignores coverage: after a plain `npm test`, a cached coverage run leaves out every tested component and can report
0%. Add Jest arguments after one `--`, such as `npm run test:coverage -- rlmDateOnly`.
[Repo: package.json] [Measured: 2026-12-17, sfdx-lwc-jest 8.0.2]

## Related

`apex-authoring`, `robot-testing`, `repo-integration`, `apex-security-hardening`.
