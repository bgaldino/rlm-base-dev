# Ramped Quotes — The Create Ramp Schedule flow, uplift edits after creation, automatic ramping

> Sub-file of `.cursor/skills/ramped-quotes/SKILL.md`. Read it before replacing the flow behind Create Ramp Schedule,
> when a rep must change a segment's uplift after the schedule exists, or when asked to ramp products automatically.
> Tags dated 2026-11-29: "fresh scratch" is the org of the first group-ramp runs; "second fresh scratch" is a later fresh default build the same day. The Revenue Settings read in the first section was on another fresh build that day; these labels are not chronological beyond the first and second.

## What a custom Create Ramp Schedule flow receives and must return

Revenue Settings has "Set Up Flow for Creating Ramp Schedules" (org value `RampScheduleGuidedFlowName`
[Open: name from the core trace, not read on an org]), default `transactionManagement__CreateRampSched`
[Measured: 2026-11-29, read from the Revenue Settings input on a fresh 264 scratch org with group ramp access]. It is
readable only with group ramp access [Open: from the core trace, not tested on an org without group ramp access].

- **Inputs: none on 264.** A probe flow with `recordId`, `selectedScopeJson` and `source` input variables, launched from the
  quote's Create Ramp Schedule action, logged all three empty; the same flow launched by URL with `recordId` logged
  it (positive control). The guided modal passes an empty input list, so a custom flow cannot read the quote id, its
  dates or its term [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].
  [Open: later releases may pass a selection scope; probe the flow on the target release]
- **Outputs: the modal creates the schedule itself.** It reads the flow's `errorMessage` and schedule outputs, so a
  replacement flow must return the managed flow's output variables, not create groups itself
  [Platform behaviour, traced].
- **Quote context:** launch your own flow from a quote action (there `recordId` arrives) and build the schedule
  with the Place sequence in [build-sequence.md](build-sequence.md); wrapping the managed flow in an action was
  reported not to create groups [Open: partner report, not reproduced].
- **Setting it** is a Revenue Settings text box with its own Save button on the same row; this repo has no task that
  sets it. Browser recipe: [robot-testing/setup-ui-shadow-dom.md](../robot-testing/setup-ui-shadow-dom.md) rule 15.

## Editing a segment's uplift after creation

[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build], one Standard ramp in the quote UI:

- Create Ramp Schedule takes a per-segment Unit Price Uplift %. It defaults to 40 months with a trial; change both.
- **Edit Ramp Schedule** shows segment name, dates, duration, type and Ramp Uplift Type: no uplift column as built.
  **View Ramp Details** shows Unit Price Uplift and Applied Unit Price Uplift Percent read-only.
- The segment side panel shows the **Quote Line Group page layout**, which has no Unit Price Uplift by default. An admin
  adds the field to that layout for reps to edit it there [Help: ind.qocal_ramp_deal_compound_uplift_sales_reps.htm]
  [Open: the rep click path with the field added was not run].
- **Headless:** a Place PATCH of the segment `QuoteLineGroup` with `UnitPriceUplift` and `pricingPref: "Force"` saved,
  reached `CompletedWithPricing`, and repriced that segment's line (net 1,320 to 1,380 for a 10 to 15 uplift); the
  other segments' lines did not move. On a Compound ramp still read every segment's net prices afterwards
  ([pitfalls.md](pitfalls.md#partial-line-patch-on-a-compound-ramp)).

## Ramping products automatically

No setting ramps a rampable product when it is added [Help: ind.qocal_configure_ramp_segments.htm].
- **Group ramps (design path):** build the schedule first, then add products from segment 1's Browse Catalogs with
  *Current and Subsequent Segments*: one add places a simple Term Annual product in every Annual segment with ramp identity [Measured: 2026-11-29, 264, fresh scratch and second fresh scratch];
  whether a bundle is stamped depends on its shape, see [ui-group-ramp.md step 4](ui-group-ramp.md#steps). A product added at quote level lands in the first, unramped group.
- **Automation:** an after-insert flow or queueable on `QuoteLineItem` that calls the ramp Connect resources
  (create ramp deal, group ramp actions). [Open: untested here; needs a recursion guard and batching, because Place saves async and reprices]
