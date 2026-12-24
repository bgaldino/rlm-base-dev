# Transaction Line Editor: UI checks and open items

Sub-file of the [Transaction Line Editor skill](../SKILL.md).

## Open items (UI checks)

Each check below runs in the quote UI. Items 2 to 6 were run on 2026-11-29 and now carry a measurement, the legacy TLE readings (item 1's header and the halves of items 4 and 5) on a test copy of the quote page with the STLE swapped for the TLE at its component defaults (`runtime_revenue_foundation:transactionLineTable`, the name App Builder's palette gives it; reach the copy as in `robot-testing/references/live-ui-checks.md`); item 1 cannot run on the repo builds checked.

1. The run-time action cap (10 actions, 10 slots or 10 groups): the App Builder UI, stored names and
   header adjustment name are measured in `page-configuration.md` section 4. Import Lines appears only with Import Quote Line Items on in Revenue Settings [Help: ind.qocal_set_up_quote_line_item_import]. A repo build can show at most 10 applicable actions (8 measured, plus Estimate Taxes and Import Lines), so it cannot reach the cap [inferred]. Not runnable on the repo builds checked: none rendered Generate Clauses or the insurance Reprice All, so the check needs an org where either applies [Measured: 2026-11-29, 264, fresh scratch; the build's header showed the same applicable set in the STLE; the legacy TLE showed it less Create Ramp Schedule, with Expand All and Collapse All in More Options]. [Open: on such an org, turn on every applicable action, set each group's count to its action count, open group-edit mode and count the rendered buttons, Expand All and Collapse All excluded; more than 10 means no cap at 10]
2. Whether Reprice All validates configuration on 264: it did not in the measured cases (one rules-off bundle, one constraint rule).
   Measured on a bundle saved with rules off in violation of a constraint rule, then made stale by an API line
   edit: Reprice All repriced the lines, cleared the banner and `ValidationResult`, and showed the toast
   "The prices were refreshed and the configuration was validated.", but ran no rules: no line message and no error
   log. The banner's Refresh link on an identical quote showed the same toast and did run the rules: the root line
   got the rule's message (warning marker, "Your attention, please.") and an error-log row was written ("Invalid
   Configuration. Please see Configurator ErrorMessage for details."). Neither changed quantities or attributes
   [Measured: 2026-11-29, 264, fresh scratch]. The same kind of bundle, on a fresh quote with no outside edit (no banner): Reprice All re-saved the lines and showed the same toast, again with no line message, no error log and `ValidationResult` null [Measured: 2026-11-29, 264, fresh scratch]. [Open: place a bundle that breaks another kind of configuration rule with rules off, run Reprice All, and read for a line message and an error log]
   Reprice All's request shape is Force pricing with configuration skipped [Platform behaviour, traced]. The configurator validated with its Product Validation toggle on (as in the measured run): Configure on the same kind of bundle opened with "Errors (1)", the rule's message, and Save & Exit disabled; Cancel changed nothing and wrote no error log [Measured: 2026-11-29, 264, fresh scratch]. To validate, use the banner's Refresh or the configurator with Product Validation on (Help: with it on, the rules run on every change in the product selection; Validate runs them manually [Help: ind.product_configurator_product_validation_enable]).
3. How renewal and cancellation lines display in the STLE. Measured on a renewal and a cancellation quote built from one-line Term Annual assets: each showed one line and no
   detail rows; the renewal line had no expand control. The renewal line showed quantity 1, the renewal term's dates, the list price and
   the net and total from its detail; Sales Price and Net Unit Price were blank, because the parent line's unit
   prices are null and the price sits on `QuoteLineDetail`. The cancellation line showed quantity -1, the cancellation
   date to the asset end, the list price, blank Sales and Net Unit Price, and the prorated credit as a negative Net
   Total and Total. The renewal's summary showed the difference between list and the carried net price as a
   Discount percentage [Measured: 2026-11-29, 264, fresh scratch]. Read unit prices for these quotes from
   `QuoteLineDetail`, not from the grid's Net Unit Price column [inferred]. Amendment lines were measured earlier (`runtime-behavior.md` section 7).
4. Whether bundle child lines can be moved with **Move Selected Items**.
   Measured in the STLE: Move Selected Items (in the overflow menu beside Ungroup on a grouped quote) refuses a selected bundle
   child: "Child lines cannot be selected when moving lines." Selecting the bundle root opens "Move Items to Group";
   after Move Items and Save, the root and all its children landed in the chosen group, and the source group was left
   empty [Measured: 2026-11-29, 264, fresh scratch]. A bundle therefore moves as a whole, from its root [inferred].
   Selecting children and bulk editing them in the STLE was measured earlier: an Adjustment Type edit went to every selected child [Measured: 2026-11-11, 264, fresh ent-sb0 scratch org] (see `runtime-behavior.md` section 2).
   The legacy TLE behaved the same: a ticked child line got "Child lines cannot be selected when moving lines.", and a ticked root moved with all its children after Move Items and Save. Its Move Items to Group picker listed only the groups [Measured: 2026-11-29, 264, fresh scratch].
5. How filters and Group By treat bundle child lines.
   Measured: the STLE column search (Expand Search, Equals) on a bundle child's product name returned the whole bundle in its
   group: the root and every child, the non-matching children included. The same search on a top-level line's name
   returned only that line [Measured: 2026-11-29, 264, fresh scratch]. Child lines are therefore reachable by the column
   filter, through their bundle, not individually, unlike Help's statement that filtering excludes child items [inferred].
   STLE Advanced Filters did the same: `[Product ID] Product Name` equals a child-only product, or `List Price` equals a child-only price, showed the group, the root and every child; `List Price` equals a top-level line's price showed only that line [Measured: 2026-11-29, 264, fresh scratch].
   Predefined filters: with a child carrying a saved warning (`ValidationResult` Warning set by API, marker on the row), Errored Lines showed no rows. With an unsaved child row error (a 150% discount), choosing Errored Lines first asked to discard unsaved changes, so the filter never saw the error [Measured: 2026-11-29, 264, fresh scratch]. [Open: save an error on a child line only, choose Errored Lines, and read which rows show]
   Group By (legacy TLE): of the component's default columns, only Billing Frequency's header menu offered Group By. On a quote that already had groups it changed nothing visible. On an ungrouped quote it made one group per value, named "Billing Frequency: <value>", saved as Quote Line Group records on Save; the bundle's children stayed under their root in the root's group (blank), including a child whose own value was Annual [Measured: 2026-11-29, 264, fresh scratch].
6. Whether a discount entered on a group row reaches bundle child lines in that group.
   Measured: a group created with Discount 10 in the same Place request as its lines copied 10 into every line's own Discount, bundle children
   and root included, and each line priced 10% off like the non-bundle control. A later Place PATCH of the group's
   Discount (Force or System pricing) saved on the group and changed no line, bundle or not [Measured: 2026-11-29,
   264, fresh scratch]. Through the Place API the group value is therefore a default copied at line creation, not a discount the pricing
   procedure applies [inferred].
   The earlier API check (3899 to 3509.1 on a non-bundle line [Measured: 2026-11-28, 264, scratch org built from main], [`../../pricing-procedures/references/elements/price-propagation.md`](../../pricing-procedures/references/elements/price-propagation.md)) did not record whether the group carried the discount at line creation or got it by a later PATCH; the 2026-11-29 results suggest the former [inferred].
   An STLE edit does copy it to existing lines. With `QuoteLineItem.QuoteLineGroup.Discount[QuoteLineGroup]` added to Display Columns and to `adjustmentTypeFields` on a test page, a group row's Adjustment Type cell offered one type, Discount. Entering 10 on a group holding a bundle and a non-bundle line put 10% on every line of that group at once (root, children and the non-bundle line, with Instant Pricing on; off was not measured), and Save stored `Discount` 10 on the group and on each of those lines, priced 10% off; the other group's line was unchanged [Measured: 2026-11-29, 264, fresh scratch]. No line carried its own discount before the edit. [Open: set a discount on one line of a group, then edit the group's Discount in the STLE, save, and read that line's Discount]
