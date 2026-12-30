import { api, LightningElement, track, wire } from "lwc";
import { CurrentPageReference, NavigationMixin } from "lightning/navigation";
import { CloseActionScreenEvent } from "lightning/actions";
import { ShowToastEvent } from "lightning/platformShowToastEvent";
import { RefreshEvent } from "lightning/refresh";
import runSetUpQuoteFromLWC from "@salesforce/apex/RLM_SetUpQuoteInvocable.runSetUpQuoteFromLWC";
import getSetUpQuoteStatus from "@salesforce/apex/RLM_SetUpQuoteInvocable.getSetUpQuoteStatus";
import getQuotesForModify from "@salesforce/apex/RLM_SetUpQuoteInvocable.getQuotesForModify";
import getQuoteHierarchy from "@salesforce/apex/RLM_SetUpQuoteInvocable.getQuoteHierarchy";
import detectQuoteProductSetMode from "@salesforce/apex/RLM_SetUpQuoteInvocable.detectQuoteProductSetMode";
import getRecentQuotesForRepeatBuy from "@salesforce/apex/RLM_SetUpQuoteInvocable.getRecentQuotesForRepeatBuy";
import getAccountsForRepeatBuy from "@salesforce/apex/RLM_SetUpQuoteInvocable.getAccountsForRepeatBuy";
import getRepeatBuyLines from "@salesforce/apex/RLM_SetUpQuoteInvocable.getRepeatBuyLines";
import getSetUpQuoteUiConfig from "@salesforce/apex/RLM_SetUpQuoteInvocable.getSetUpQuoteUiConfig";
import validatePortableCsvImport from "@salesforce/apex/RLM_SetUpQuoteInvocable.validatePortableCsvImport";
import previewQuoteLineCounts from "@salesforce/apex/RLM_SetUpQuoteLinePreview.previewQuoteLineCounts";
import getActiveFavorites from "@salesforce/apex/RLM_FavoriteService.getActiveFavorites";
import getActiveProductSets from "@salesforce/apex/RLM_FavoriteService.getActiveProductSets";
import prepareNewFavoriteQuote from "@salesforce/apex/RLM_FavoriteService.prepareNewFavoriteQuote";
import prepareNewProductSetQuote from "@salesforce/apex/RLM_FavoriteService.prepareNewProductSetQuote";
import resolveProductSetTargetCount from "@salesforce/apex/RLM_FavoriteService.resolveProductSetTargetCount";
import runFavorite from "@salesforce/apex/RLM_FavoriteService.runFavorite";
import runProductSet from "@salesforce/apex/RLM_FavoriteService.runProductSet";
import startAsyncRun from "@salesforce/apex/RLM_SetUpQuoteAsyncService.startRun";
import continueAsyncRun from "@salesforce/apex/RLM_SetUpQuoteAsyncService.continueRun";
import getAsyncRunStatus from "@salesforce/apex/RLM_SetUpQuoteAsyncService.getRunStatus";
import startQuoteExport from "@salesforce/apex/RLM_QuoteExportService.startExport";
import getQuoteExportStatus from "@salesforce/apex/RLM_QuoteExportService.getExportStatus";
import USER_ID from "@salesforce/user/Id";

const STEP_CREATE_OR_MODIFY = 1;
const STEP_QUOTE_INFO = 2;
const STEP_HIERARCHY = 3;
const STEP_ASSIGN_REPEAT = 4;
const STEP_PRODUCT_COUNTS = 5;
const STEP_LARGE_DEAL = 6;
const STEP_CONFIRM = 7;
const STEP_RESULT = 8;

const LARGE_DEAL_COMPLEX_BATCH_QLI_LIMIT = 2000;
const LARGE_DEAL_CSV_BATCH_QLI_LIMIT = 4000;
const LARGE_DEAL_POLL_INTERVAL_MS = 3000;
const LARGE_DEAL_MAX_POLL_ATTEMPTS = 50;
const LARGE_DEAL_SETTLE_EXTENSION_ATTEMPTS = 100;
// Consecutive polls with unchanged counts (after async has settled) before we
// treat Large Deal processing as complete even if the line count came in below
// the client-side estimate. ~3 polls ≈ 9s of stability.
const LARGE_DEAL_STABLE_POLLS_REQUIRED = 3;
const LARGE_DEAL_UNSETTLED_CALCULATION_STATUSES = [
  "ConfigurationInProgress",
  "ContextHydrationInProgress",
  "PricingInProgress",
  "PriceCalculationInProgress",
  "QueuedForConfiguration",
  "QueuedForPricing",
  "QueuedForPricingAndSaving",
  "PriceCalculationQueued",
  "TaxInProgress",
  "TaxCalculationWaiting",
  "TaxCalculationInProcess",
  "ReconciliationInProgress",
  "ImportQLIInProgress",
  "QueuedForSaving",
  "Saving",
  "Pending",
];
// At/above this projected line count the Large Deal box is auto-selected and
// required (cannot be unchecked), restoring the pre-rewrite guardrail that
// keeps over-threshold quotes on the Large Deal (batched) path.
const LARGE_DEAL_THRESHOLD = 500;
const MANUAL_GROUPED_PROJECTED_TOTAL_LIMIT = 5000;
const MANUAL_UNGROUPED_PROJECTED_TOTAL_LIMIT = 4999;
const MANUAL_TOTAL_LIMIT_MESSAGE =
  "A manual selection adds at most 5,000 lines in one run. Reduce the request to 5,000 or fewer lines, or use a CSV file or a Favorite for more.";
const UNGROUPED_TOTAL_LIMIT_MESSAGE =
  "A manual selection with ungrouped lines adds at most 4,999 lines in one run. To add 5,000, assign every line to a quote line group.";
const PRODUCT_SET_QUANTUMBIT = "QUANTUMBIT";
const PRODUCT_SET_SAMPLE = "SAMPLE";
const SAMPLE_BUNDLE_IDENTIFIER = "BE2:L-BF-1114";
const SAMPLE_BUNDLE_QLI_COST = 4;
const TRANSACTION_TYPE_SKIP_PRICE_AND_TAX = "RLM_SUQ_SkipPriceAndTax";
const DEFAULT_FAVORITE = "Gold";
// A quote that is not Large Deal holds up to 1,000 lines from a Favorite.
const FAVORITE_LARGE_DEAL_THRESHOLD = 1000;
const REPEAT_BUY_LINE_LIMIT_MESSAGE =
  "Create from previous quotes saves at most 2,000 lines in one request. Deselect some source quotes or lines, then run again.";
const HIERARCHY_LINE_LIMIT_MESSAGE =
  "A new group hierarchy, with any ungrouped products added alongside it, saves at most 2,000 lines in one run. Import the lines from a CSV file, or create the quote with fewer lines and add the rest afterwards.";
const NEW_GROUP_BATCH_LIMIT_MESSAGE =
  "New groups or subgroups on an existing quote take at most 2,000 lines in one run, counting lines added to existing groups. Add fewer lines now and the rest to the groups afterwards.";
const QUOTE_LINE_LIMIT = 15000;
const EXISTING_GROUPS_FILL_CSV_BATCH_MESSAGE =
  "Existing-group additions fill the certified CSV batch. Reduce those additions before importing the CSV.";
// Word for word the server's refusal of a removal that carries other work.
const REMOVAL_RUNS_ALONE_MESSAGE =
  "A Run that removes groups does nothing else. Run the removal on its own first, then run the rest.";
// A removal Run writes only the removal, so the Large Deal mark waits for the next Run.
const REMOVAL_LEAVES_LARGE_DEAL_MESSAGE =
  "The removal does not change the quote's Large Deal mark. To mark it Large Deal, choose Large Deal on a later Run.";
// Word for word the run store's refusal of a second run on a quote.
const ACTIVE_RUN_MESSAGE =
  "Another run on this quote is still in progress. Wait for it to finish, then start again.";
// The most batches one background run takes.
const ASYNC_RUN_MAX_BATCHES = 50;
const CSV_BATCH_COUNT_MESSAGE =
  "This file splits into more than 50 batches, the most one run takes. Add fewer lines to existing groups in the same run, or import the file in parts.";
const MANUAL_BATCH_COUNT_MESSAGE =
  "This selection splits into more than 50 batches, the most one run takes. Add fewer lines in this run, and add the rest in another run.";
const RUN_CLOSED_BEFORE_CHANGE_MESSAGE =
  "The builder was closed before the selected groups were removed. Nothing was changed.";
const RUN_CONTINUES_MESSAGE =
  "The builder was closed. The run continues in the background; open the builder on this record to follow it.";
const EXPORT_POLL_INTERVAL_MS = 3000;
const EXPORT_MAX_AUTO_POLLS = 200;
// Background work queued this long before a run's first status read still counts as the run's.
const RUN_WINDOW_MARGIN_MS = 10000;

/**
 * A Pricing Term Count as plain decimal text, or null when it is not a positive decimal number.
 * The count stays text because the end date depends on its exact digits, which a JavaScript
 * number would round; only the server turns it into a number.
 */
function pricingTermCountText(value) {
  const text = (value || "").trim();
  if (!/^(\d+(\.\d+)?|\.\d+)$/.test(text) || !/[1-9]/.test(text)) return null;
  return text.startsWith(".") ? `0${text}` : text;
}

// The first few names and a count of the rest, for a message.
const namesWithCount = (names, shown = 5) =>
  names.slice(0, shown).join(", ") +
  (names.length > shown ? ` and ${names.length - shown} more` : "");

export default class RlmSetUpQuoteWizard extends NavigationMixin(
  LightningElement,
) {
  _recordId;
  _connected = false;
  _resumeStarted = false;
  _runWindowStartMs = null;
  _createdQuoteId = null;

  // A screen action gets its recordId after connectedCallback, and the saved run is keyed by
  // it, so the saved run is looked for when both are there, once.
  @api
  get recordId() {
    return this._recordId;
  }
  set recordId(value) {
    this._recordId = value;
    this.resumeSavedRunOnce();
  }

  @api objectApiName;

  @track step = STEP_CREATE_OR_MODIFY;
  @track isCreate = true;
  @track isExportMode = false;
  @track newQuoteName = "";
  @track quoteId = "";
  /** Raw list from getQuotesForModify: [{ value, label, isLargeDeal }] */
  @track quoteOptions = [];
  @track quoteOptionsLoading = false;
  @track quoteProductSetDetectionLoading = false;
  @track largeDeal = false;
  @track result = null; // { quoteId, success, errorMessage }
  @track loading = false;
  @track setupProgressMessage = "";
  @track activeAsyncRunId = null;
  @track exportStatus = null;
  @track exportPollCount = 0;
  @track exportStatusEnteredAt = 0;
  @track exportLastCheckedAt = 0;
  @track exportClock = 0;
  @track exportObservedStage = 0;
  @track exportPollingUnavailable = false;
  @track exportChecking = false;
  /** Account launch: Export was chosen and the quote is still to be picked. */
  @track exportQuotePending = false;
  @track _hierarchyJson = null;
  @track _productCountsJson = "{}";
  @track ungroupedProductCount = 0;
  @track productSetMode = PRODUCT_SET_QUANTUMBIT;
  /** Modify only: existing quote hierarchy from getQuoteHierarchy. */
  @track existingHierarchy = null;
  @track existingHierarchyLoading = false;
  /** Modify only: QuoteLineGroup Ids the user chose to delete (and their line items). */
  @track groupsToDelete = [];
  /** Modify only: group Id -> new name (for rename). */
  @track groupRenames = {};
  /** Modify only: pending new subgroups under existing [{ parentGroupId, name, tempId }]. */
  @track newSubgroupsUnderExisting = [];
  /** Modify only: JSON for c-rlm-set-up-quote-hierarchy-tree (existing groups tree). */
  @track existingTreeDisplayJson = '{"parents":[]}';
  /** Modify only: QuoteLineGroup Id -> name from server when hierarchy was loaded. */
  originalGroupNamesById = {};
  /** Modify only: product counts for existing groups and new subgroups (groupId or tempId -> count). */
  @track _existingGroupCounts = {};
  /** Create only: 'manual' | 'csv' — how user adds groups. */
  @track importMethod = null;
  /** Create + CSV: { hierarchyJson, csvImportLineItemsJson } after parsing. */
  @track csvImportData = null;
  _csvReadToken = 0;
  _csvPreflightToken = null;
  /** Create + CSV: error or validation message. */
  @track csvFileError = null;
  /** Create + CSV: summary { rowCount, groupCount, lineItemCount } for display. */
  @track csvSummary = null;
  /** Create + CSV: chosen file name for display. */
  @track csvFileName = null;
  /** Create mode lock for a run: SCRATCH | CSV | FAVORITE | PREVIOUS_QUOTES */
  @track createMode = "SCRATCH";
  /** Previous-quotes mode: fixed launch-account scope and source selection. */
  @track repeatBuyAccountId = "";
  @track repeatBuyAccountOptions = [];
  @track repeatBuyAccountsLoading = false;
  @track repeatBuyQuoteOptions = [];
  @track repeatBuyQuotesLoading = false;
  @track repeatBuySourceError = null;
  @track repeatBuySelectedQuoteIds = [];
  @track repeatBuyPayload = [];
  @track repeatBuyLinesLoading = false;
  @track repeatBuyFilter = "";
  @track repeatBuyAssignments = [];
  @track repeatBuySelectedMasterKey = "";
  @track repeatBuyBulkTargetPath = "";
  @track repeatBuyLastActionMessage = "";
  @track repeatBuyDuplicateResolutionMode = "MERGE";
  @track hierarchyValidationError = null;
  @track quoteInfoNextLocked = false;
  /** Modify, step 3: which master–detail pane is active — existing tree | manual new groups | CSV new groups. */
  @track modifyHierarchyRail = "existing";
  /** Modify, step 4: product counts — existing groups | new manual tree (same style as hierarchy rail). */
  @track modifyProductCountsRail = "existing";
  /** Step 4 / Confirm: QuoteLineItem count preview from Apex (no threshold enforcement). */
  @track quoteLinePreview = null;
  @track showProductSetSelectorFromConfig = false;
  /** Pricing/tax permutation options (TransactionProcessingType) from Apex config. */
  @track transactionTypeOptions = [];
  /** Selected TransactionProcessingType DeveloperName; passed to PST in the invocable. */
  @track transactionType = null;
  /** Set when projected lines >= LARGE_DEAL_THRESHOLD; forces the Large Deal box selected + required. */
  @track largeDealRequiredByThreshold = false;
  @track favoriteOptions = [];
  @track favoriteDeveloperName = DEFAULT_FAVORITE;
  @track pcmProductSetOptions = [];
  @track pcmProductSetDeveloperName = "";
  @track favoriteCount = null;
  @track favoriteCurrentLineCount = 0;
  @track favoriteCurrentGroupCount = 0;
  @track favoriteConfigurationError = null;
  @track pcmProductSetConfigurationError = null;
  _quoteLinePreviewTimer;
  // Counts the preview requests; only the latest one's reply is kept.
  _previewRequestId = 0;
  // The inputs of the request still waiting for its reply; an ask for the same inputs waits for it.
  _previewPendingJson = null;
  _quoteInfoNextLockTimer;
  _quoteContextInitialized = false;
  _quoteContextInitialization;
  _exportPollTimer;
  _exportClockTimer;
  _stepFocusTimer;
  _exportSessionId = 0;
  _runSession = 0;
  /** Current quote lines read for a CSV run that skips Product counts. */
  _csvCurrentLineCount = 0;
  /** Last line count read for the quote being modified (preview reply or status read). */
  _knownQuoteLineCount = 0;
  /** The quote that count was read for; it counts for no other. */
  _knownQuoteLineCountQuoteId = null;
  /** Raised when the seller moves on, so a pending status answer is dropped. */
  _statusReadToken = 0;
  /** The token of the status read behind Next that holds the spinner. */
  _statusReadPending = null;
  _exportPollInFlightSession = null;

  connectedCallback() {
    this.loadSetUpQuoteUiConfig();
    this.loadActiveFavorites();
    this.loadActiveProductSets();
    this._connected = true;
    this.resumeSavedRunOnce();
  }

  resumeSavedRunOnce() {
    if (!this._connected || !this._recordId || this._resumeStarted) return;
    this._resumeStarted = true;
    this.resumeSavedAsyncRun();
  }

  disconnectedCallback() {
    this._exportSessionId += 1;
    this._runSession += 1;
    this._supersedeStatusRead();
    window.clearTimeout(this._exportPollTimer);
    window.clearTimeout(this._stepFocusTimer);
    window.clearTimeout(this._quoteLinePreviewTimer);
    window.clearTimeout(this._quoteInfoNextLockTimer);
    window.clearInterval(this._exportClockTimer);
    this._exportPollTimer = null;
    this._stepFocusTimer = null;
    this._quoteLinePreviewTimer = null;
    this._quoteInfoNextLockTimer = null;
    this._exportClockTimer = null;
  }

  @wire(CurrentPageReference)
  handleCurrentPageReference(pageReference) {
    const state = pageReference?.state || {};
    const attributes = pageReference?.attributes || {};
    const contextRecordId =
      state.recordId || state.c__recordId || attributes.recordId;
    const contextObjectApiName =
      state.objectApiName || state.c__objectApiName || attributes.objectApiName;
    if (
      contextRecordId &&
      (contextObjectApiName === "Quote" ||
        String(contextRecordId).startsWith("0Q0"))
    ) {
      this.recordId = contextRecordId;
      this.objectApiName = "Quote";
      this.tryInitializeQuoteRecordContext();
    }
  }

  tryInitializeQuoteRecordContext() {
    if (
      this._quoteContextInitialized ||
      !this.recordId ||
      (this.objectApiName !== "Quote" &&
        !String(this.recordId).startsWith("0Q0"))
    ) {
      return;
    }
    this._quoteContextInitialized = true;
    this._quoteContextInitialization = this.initializeQuoteRecordContext();
  }

  async loadActiveFavorites() {
    this.favoriteConfigurationError = null;
    try {
      const raw = await getActiveFavorites();
      const favorites = typeof raw === "string" ? JSON.parse(raw) : raw;
      this.favoriteOptions = Array.isArray(favorites) ? favorites : [];
      if (
        this.favoriteOptions.length &&
        !this.favoriteOptions.some(
          (favorite) => favorite.value === this.favoriteDeveloperName,
        )
      ) {
        this.favoriteDeveloperName = this.favoriteOptions[0].value;
      }
      if (!this.favoriteOptions.length) {
        this.favoriteConfigurationError =
          "No active Favorites are configured. Run Revalidate Favorites.";
      }
    } catch (e) {
      this.favoriteOptions = [];
      this.favoriteConfigurationError =
        e.body?.message ||
        e.message ||
        "Unable to load Favorites. Run Revalidate Favorites.";
    }
  }

  async loadActiveProductSets() {
    this.pcmProductSetConfigurationError = null;
    try {
      const raw = await getActiveProductSets();
      const productSets = typeof raw === "string" ? JSON.parse(raw) : raw;
      this.pcmProductSetOptions = Array.isArray(productSets)
        ? productSets
        : [];
      if (
        this.pcmProductSetOptions.length &&
        !this.pcmProductSetOptions.some(
          (productSet) =>
            productSet.value === this.pcmProductSetDeveloperName,
        )
      ) {
        this.pcmProductSetDeveloperName =
          this.pcmProductSetOptions[0].value;
      }
      if (!this.pcmProductSetOptions.length) {
        this.pcmProductSetConfigurationError =
          "No certified Product Sets are available. Run Revalidate Product Sets.";
      }
    } catch (e) {
      this.pcmProductSetOptions = [];
      this.pcmProductSetDeveloperName = "";
      this.pcmProductSetConfigurationError =
        e.body?.message ||
        e.message ||
        "Unable to load Product Sets. Run Revalidate Product Sets.";
    }
  }

  async loadSetUpQuoteUiConfig() {
    try {
      const rawConfig = await getSetUpQuoteUiConfig();
      const config =
        typeof rawConfig === "string" ? JSON.parse(rawConfig) : rawConfig;
      this.showProductSetSelectorFromConfig =
        config && config.showProductSetSelector === true;
      const types =
        config && Array.isArray(config.transactionTypes)
          ? config.transactionTypes
          : [];
      this.transactionTypeOptions = types.map((t) => ({
        label: t.label,
        value: t.value,
      }));
      const defaultType = config && config.defaultTransactionType;
      if (defaultType && types.some((t) => t.value === defaultType)) {
        this.transactionType = defaultType;
      } else if (this.transactionTypeOptions.length) {
        this.transactionType = this.transactionTypeOptions[0].value;
      } else {
        // No selectable types — clear any prior selection so we never send a
        // transactionType the (now-hidden) selector can't represent.
        this.transactionType = null;
      }
    } catch (e) {
      // eslint-disable-next-line no-console
      console.error("RLM_SetUpQuoteWizard: getSetUpQuoteUiConfig failed", e);
      this.showProductSetSelectorFromConfig = false;
      // Clear BOTH the options and the selected value: keep the invariant that
      // transactionType is null whenever the selector is hidden, so a failed
      // (re)load can't leave a stale transactionType in the submit payload.
      this.transactionTypeOptions = [];
      this.transactionType = null;
    }
    if (!this.showProductSetSelectorFromConfig) {
      this.productSetMode = PRODUCT_SET_QUANTUMBIT;
    }
  }

  get showTransactionTypeSelector() {
    return (
      Array.isArray(this.transactionTypeOptions) &&
      this.transactionTypeOptions.length > 0
    );
  }

  handleTransactionTypeChange(event) {
    this.transactionType = event.detail.value;
  }

  /** When modifying a quote that already has Large Deal set, we skip the Large Deal step (5-step flow). */
  get skipLargeDealStep() {
    if (this.isCreate) return false;
    if (!this.quoteId) return false;
    const opt = (this.quoteOptions || []).find((o) => o.value === this.quoteId);
    return opt && opt.isLargeDeal === "true";
  }

  get quoteOptionsForCombobox() {
    const list = this.quoteOptions || [];
    return [
      { label: "-- Select a quote --", value: "" },
      ...list.map((o) => ({ label: o.label, value: o.value })),
    ];
  }

  get isQuoteRecordContext() {
    return (
      !!this.recordId &&
      (this.objectApiName === "Quote" ||
        String(this.recordId).startsWith("0Q0"))
    );
  }

  get currentQuoteLabel() {
    const currentId = this.isQuoteRecordContext ? this.recordId : this.quoteId;
    const current = (this.quoteOptions || []).find(
      (option) => option.value === currentId,
    );
    return current?.label || "Current quote";
  }

  get modifyIntentLabel() {
    return this.isQuoteRecordContext
      ? "Modify current quote"
      : "Modify an existing quote";
  }

  get modifyIntentScope() {
    return this.isQuoteRecordContext ? "Current quote" : "Existing quote";
  }

  get modifyIntentDescription() {
    return this.isQuoteRecordContext
      ? "Update hierarchy, add products, or import lines without creating a duplicate quote."
      : "Select an existing quote, then update its hierarchy, products, or imported lines.";
  }

  get stepTitle() {
    const titles = {
      [STEP_CREATE_OR_MODIFY]: "Choose an action",
      [STEP_QUOTE_INFO]: this.isCreate ? "Quote details" : "Select quote",
      [STEP_HIERARCHY]: "Build group hierarchy",
      [STEP_ASSIGN_REPEAT]: this.repeatBuyHasRealGroups
        ? "Assign repeated lines to groups"
        : "Review repeated lines",
      [STEP_PRODUCT_COUNTS]: "Product count per group",
      [STEP_LARGE_DEAL]: "Large Deal",
      [STEP_CONFIRM]: "Review and run",
      [STEP_RESULT]: "Result",
    };
    return titles[this.step] || "";
  }

  /** Step indicator: 7 steps normally, 6 when Large Deal step is skipped. */
  get stepsList() {
    if (this.isExportMode) {
      const steps = [
        { id: STEP_CREATE_OR_MODIFY, label: "Action" },
        { id: STEP_CONFIRM, label: "Review and download" },
      ];
      return steps.map((s, idx) => {
        const isActive = this.step === s.id;
        const isCompleted = this.step > s.id;
        let stepClass = "step-dot";
        if (isCompleted) stepClass += " step-dot-done";
        else if (isActive) stepClass += " step-dot-active";
        return {
          ...s,
          stepNum: idx + 1,
          totalSteps: steps.length,
          isActive,
          isCompleted,
          ariaCurrent: isActive ? "step" : null,
          accessibleLabel: `Step ${idx + 1} of ${steps.length}: ${s.label}. ${
            isCompleted
              ? "Completed"
              : isActive
                ? "Current step"
                : "Not started"
          }`,
          stepClass,
          isLast: idx === steps.length - 1,
        };
      });
    }
    let steps = this.isCreatePreviousMode
      ? [
          { id: 1, label: "Action" },
          { id: 2, label: "Quote" },
          { id: 3, label: "Hierarchy" },
          { id: 4, label: "Assign repeat lines" },
          { id: 5, label: "Products" },
          { id: 6, label: "Large Deal" },
          { id: 7, label: "Confirm" },
          { id: 8, label: "Result" },
        ]
      : [
          { id: 1, label: "Action" },
          { id: 2, label: "Quote" },
          { id: 3, label: "Hierarchy" },
          { id: 5, label: "Products" },
          { id: 6, label: "Large Deal" },
          { id: 7, label: "Confirm" },
          { id: 8, label: "Result" },
        ];
    if (this.isCreatePreviousMode && !this.repeatBuyHasRealGroups) {
      steps = steps.filter((s) => s.id !== STEP_HIERARCHY);
    }
    if (this.skipLargeDealStep) {
      const filtered = steps.filter((s) => s.id !== STEP_LARGE_DEAL);
      return filtered.map((s, idx) => {
        const isActive = this._stepIndexForIndicator === idx + 1;
        const isCompleted = this._stepIndexForIndicator > idx + 1;
        let stepClass = "step-dot";
        if (isCompleted) stepClass += " step-dot-done";
        else if (isActive) stepClass += " step-dot-active";
        return {
          ...s,
          stepNum: idx + 1,
          totalSteps: filtered.length,
          isActive,
          isCompleted,
          ariaCurrent: isActive ? "step" : null,
          accessibleLabel: `Step ${idx + 1} of ${filtered.length}: ${s.label}. ${
            isCompleted
              ? "Completed"
              : isActive
                ? "Current step"
                : "Not started"
          }`,
          stepClass,
          isLast: idx === filtered.length - 1,
        };
      });
    }
    return steps.map((s, idx) => {
      const isActive = this.step === s.id;
      const isCompleted = this.step > s.id;
      let stepClass = "step-dot";
      if (isCompleted) stepClass += " step-dot-done";
      else if (isActive) stepClass += " step-dot-active";
      return {
        ...s,
        stepNum: idx + 1,
        totalSteps: steps.length,
        isActive,
        isCompleted,
        ariaCurrent: isActive ? "step" : null,
        accessibleLabel: `Step ${idx + 1} of ${steps.length}: ${s.label}. ${
          isCompleted
            ? "Completed"
            : isActive
              ? "Current step"
              : "Not started"
        }`,
        stepClass,
        isLast: idx === steps.length - 1,
      };
    });
  }

  /** For 6-step flow (skip Large Deal), map internal step to indicator index. */
  get _stepIndexForIndicator() {
    let steps = this.isCreatePreviousMode
      ? [1, 2, 3, 4, 5, 6, 7, 8]
      : [1, 2, 3, 5, 6, 7, 8];
    if (this.isCreatePreviousMode && !this.repeatBuyHasRealGroups) {
      steps = steps.filter((id) => id !== STEP_HIERARCHY);
    }
    const filtered = this.skipLargeDealStep
      ? steps.filter((id) => id !== STEP_LARGE_DEAL)
      : steps;
    const idx = filtered.indexOf(this.step);
    return idx >= 0 ? idx + 1 : 1;
  }

  get showBack() {
    return (
      !this.isExportMode &&
      this.step > STEP_CREATE_OR_MODIFY &&
      this.step < STEP_RESULT
    );
  }

  get isCreatePreviousMode() {
    return this.isCreate && this.createMode === "PREVIOUS_QUOTES";
  }

  get isFavoriteMode() {
    return this.isCreate
      ? this.createMode === "FAVORITE"
      : this.modifyHierarchyRail === "favorite";
  }

  get isPcmProductSetMode() {
    return this.isCreate
      ? this.createMode === "PRODUCT_SET"
      : this.modifyHierarchyRail === "productSet";
  }

  get isFavoriteLikeMode() {
    return this.isFavoriteMode || this.isPcmProductSetMode;
  }

  get hasCertifiedProductSets() {
    return this.pcmProductSetOptions.length > 0;
  }

  get selectedRecipeDeveloperName() {
    return this.isPcmProductSetMode
      ? this.pcmProductSetDeveloperName
      : this.favoriteDeveloperName;
  }

  /** Set on an option when the recipe names a product that needs a choice with no default. */
  get selectedRecipeConfigurationWarning() {
    const options = this.isPcmProductSetMode
      ? this.pcmProductSetOptions
      : this.favoriteOptions;
    const selected = (options || []).find(
      (option) => option.value === this.selectedRecipeDeveloperName,
    );
    return selected?.configurationWarning || null;
  }

  get favoriteCountValue() {
    return this.favoriteCount == null ? "" : this.favoriteCount;
  }

  get requestedRecipeCountValue() {
    return this.isPcmProductSetMode
      ? this.effectiveFavoriteCount
      : this.favoriteCountValue;
  }

  get favoriteCountIsValid() {
    const count = Number(this.favoriteCount);
    if (this.isPcmProductSetMode) {
      return (
        Number.isInteger(count) &&
        count >= 0 &&
        count <= 5000 &&
        this.effectiveFavoriteCount >= 1
      );
    }
    return Number.isInteger(count) && count >= 1 && count <= 5000;
  }

  get selectedProductSetMemberCount() {
    const selected = (this.pcmProductSetOptions || []).find(
      (productSet) => productSet.value === this.pcmProductSetDeveloperName,
    );
    return Number(selected?.memberCount) || 0;
  }

  get effectiveFavoriteCount() {
    const count = Number(this.favoriteCount);
    if (this.isPcmProductSetMode && count === 0) {
      return this.selectedProductSetMemberCount;
    }
    return count;
  }

  get favoriteDisplayName() {
    const options = this.isPcmProductSetMode
      ? this.pcmProductSetOptions
      : this.favoriteOptions;
    const selected = (options || []).find(
      (recipe) => recipe.value === this.selectedRecipeDeveloperName,
    );
    return selected
      ? selected.label
      : this.selectedRecipeDeveloperName ||
          (this.isPcmProductSetMode ? "Product Set" : "Favorite");
  }

  get favoriteEstimatedPostRunTotal() {
    return (
      (this.favoriteCurrentLineCount || 0) + (this.effectiveFavoriteCount || 0)
    );
  }

  get favoriteRequiresLargeDeal() {
    // A new quote from a Favorite is filled by the background run, which
    // marks it Large Deal whatever its size.
    return (
      this.isCreate ||
      this.favoriteEstimatedPostRunTotal > FAVORITE_LARGE_DEAL_THRESHOLD
    );
  }

  get showFavoriteCreateInputs() {
    return this.isCreate && this.createMode === "FAVORITE";
  }

  get showProductSetCreateInputs() {
    return this.isCreate && this.createMode === "PRODUCT_SET";
  }

  get showFavoriteLikeCreateInputs() {
    return this.showFavoriteCreateInputs || this.showProductSetCreateInputs;
  }

  get selectedRecipeOptions() {
    return this.isPcmProductSetMode
      ? this.pcmProductSetOptions
      : this.favoriteOptions;
  }

  get selectedRecipeLabel() {
    return this.isPcmProductSetMode ? "Product Set" : "Favorite";
  }

  get selectedRecipeHelpText() {
    return this.isPcmProductSetMode
      ? "Leave blank or enter 0 to add every set member once. Enter 1–5000 for an exact transaction-line target."
      : "Enter any whole number from 1–5000. Products are added at quote level with the org-certified Favorite recipe.";
  }

  get selectedRecipeConfigurationError() {
    return this.isPcmProductSetMode
      ? this.pcmProductSetConfigurationError
      : this.favoriteConfigurationError;
  }

  get showCreateModeEntryControls() {
    return this.isCreate;
  }

  get repeatBuyHasQuoteSelection() {
    return (
      this.repeatBuySelectedQuoteIds &&
      this.repeatBuySelectedQuoteIds.length > 0
    );
  }

  get repeatBuyAssignmentsVisible() {
    return (
      this.isCreatePreviousMode &&
      this.repeatBuyAssignments &&
      this.repeatBuyAssignments.length > 0
    );
  }

  get repeatBuyHasRealGroups() {
    return (this.repeatBuyAssignments || []).some(
      (row) =>
        Array.isArray(row.groupPathSegments) &&
        row.groupPathSegments.length > 0,
    );
  }

  get repeatBuyFilteredAssignments() {
    const q = (this.repeatBuyFilter || "").trim().toLowerCase();
    if (!q) return this.repeatBuyAssignments || [];
    return (this.repeatBuyAssignments || []).filter((r) => {
      const p = String(r.productName || "").toLowerCase();
      const c = String(r.productCode || "").toLowerCase();
      const g = String(r.historicalGroupName || "").toLowerCase();
      return p.includes(q) || c.includes(q) || g.includes(q);
    });
  }

  get repeatBuyMasterNodes() {
    const rows = this.repeatBuyFilteredAssignments || [];
    const nodes = new Map();
    rows.forEach((r) => {
      const quoteKey = String(r.sourceQuoteKey || "q0");
      const groupPath = String(r.sourcePath || "");
      const quoteLabel = r.quoteLabel || `Quote ${quoteKey}`;
      const groupLabel = r.historicalGroupName || "Ungrouped";
      if (!nodes.has(`quote:${quoteKey}`)) {
        nodes.set(`quote:${quoteKey}`, {
          key: `quote:${quoteKey}`,
          label: quoteLabel,
          kind: "quote",
          quoteKey,
          count: 0,
          selected: false,
          cssClass: "",
          depth: 0,
        });
      }
      nodes.get(`quote:${quoteKey}`).count += 1;
      const gk = `group:${quoteKey}:${groupPath}`;
      if (!nodes.has(gk)) {
        nodes.set(gk, {
          key: gk,
          label: groupLabel,
          kind: "group",
          groupPath,
          quoteKey,
          count: 0,
          selected: false,
          cssClass: "",
          depth: 1,
        });
      }
      nodes.get(gk).count += 1;
    });
    const ordered = [];
    const seenQuoteKeys = new Set();
    const seenGroupKeys = new Set();
    rows.forEach((r) => {
      const quoteKey = String(r.sourceQuoteKey || "q0");
      const quoteNodeKey = `quote:${quoteKey}`;
      const groupNodeKey = `group:${quoteKey}:${String(r.sourcePath || "")}`;
      if (!seenQuoteKeys.has(quoteNodeKey) && nodes.has(quoteNodeKey)) {
        seenQuoteKeys.add(quoteNodeKey);
        ordered.push(nodes.get(quoteNodeKey));
      }
      if (!seenGroupKeys.has(groupNodeKey) && nodes.has(groupNodeKey)) {
        seenGroupKeys.add(groupNodeKey);
        ordered.push(nodes.get(groupNodeKey));
      }
    });
    const selected =
      this.repeatBuySelectedMasterKey || (ordered[0] && ordered[0].key);
    return ordered.map((n) => {
      const isSel = selected === n.key;
      return {
        ...n,
        selected: isSel,
        cssClass: `repeat-master-node${isSel ? " repeat-master-node_selected" : ""}${n.depth > 0 ? " repeat-master-node_child" : ""}`,
      };
    });
  }

  get repeatBuyDetailRows() {
    const key = this.repeatBuySelectedMasterKey;
    const rows = this.repeatBuyFilteredAssignments || [];
    const decorate = (arr) =>
      arr.map((r) => ({
        ...r,
        duplicateActionLabel: r.duplicateToTarget
          ? "Undo duplicate"
          : "Duplicate to target",
        removeActionLabel: r.removed ? "Restore" : "Remove from add",
        removeActionClass: r.removed
          ? "repeat-action-btn repeat-action-btn_restore"
          : "repeat-action-btn",
        duplicateActionIcon: r.duplicateToTarget
          ? "utility:undo"
          : "utility:copy",
        removeActionIcon: r.removed ? "utility:refresh" : "utility:delete",
      }));
    if (!key) return decorate(rows);
    if (key.startsWith("quote:")) {
      const quoteKey = key.replace("quote:", "");
      return decorate(
        rows.filter((r) => String(r.sourceQuoteKey || "q0") === quoteKey),
      );
    }
    if (key.startsWith("group:")) {
      const parts = key.split(":");
      const quoteKey = parts[1] || "";
      const gp = parts.slice(2).join(":");
      return decorate(
        rows.filter(
          (r) =>
            String(r.sourceQuoteKey || "q0") === quoteKey &&
            String(r.sourcePath || "") === gp,
        ),
      );
    }
    return decorate(rows);
  }

  get repeatBuySelectedMasterLabel() {
    const key = this.repeatBuySelectedMasterKey;
    const node = (this.repeatBuyMasterNodes || []).find((n) => n.key === key);
    return node ? node.label : "All repeated lines";
  }

  get hasRepeatBuyDetailRows() {
    return (this.repeatBuyDetailRows || []).length > 0;
  }

  get repeatBuySelectedCount() {
    return (this.repeatBuyAssignments || []).filter((r) => r.selected === true)
      .length;
  }

  get hasRepeatBuySelection() {
    return this.repeatBuySelectedCount > 0;
  }

  get repeatBuyBulkActionsDisabled() {
    return !this.hasRepeatBuySelection;
  }

  get repeatBuyStats() {
    const rows = this.repeatBuyAssignments || [];
    let selected = 0;
    let removed = 0;
    let duplicated = 0;
    let moved = 0;
    let active = 0;
    let duplicateExtra = 0;
    let projectedRowsToAdd = 0;
    rows.forEach((r) => {
      if (r.selected === true) selected++;
      const isRemoved = r.removed === true;
      const isDup = r.duplicateToTarget === true;
      const source = String(r.sourcePath || "");
      const target = String(r.targetPath || "");
      const movedToOther = !isRemoved && source && target && source !== target;
      if (isRemoved) removed++;
      if (isDup) duplicated++;
      if (movedToOther) moved++;
      if (!isRemoved) {
        active++;
        const expectedQliCost = this.getRepeatBuyRowQliCost(r);
        projectedRowsToAdd += expectedQliCost;
        if (isDup && movedToOther) duplicateExtra++;
        if (isDup && movedToOther) projectedRowsToAdd += expectedQliCost;
      }
    });
    return {
      totalRows: rows.length,
      selectedRows: selected,
      removedRows: removed,
      duplicatedRows: duplicated,
      movedRows: moved,
      activeRows: active,
      duplicateExtraRows: duplicateExtra,
      projectedRowsToAdd,
    };
  }

  get repeatBuyStatusText() {
    const s = this.repeatBuyStats;
    return `Total ${s.totalRows} | Selected ${s.selectedRows} | Active ${s.activeRows} | Duplicate +${s.duplicateExtraRows} | Removed ${s.removedRows} | Projected add ${s.projectedRowsToAdd}`;
  }

  get repeatBuyTotalCount() {
    return (this.repeatBuyAssignments || []).length;
  }

  get repeatBuyAllSelectedGlobal() {
    const rows = this.repeatBuyAssignments || [];
    if (!rows.length) return false;
    return rows.every((r) => r.selected === true);
  }

  get assignmentTargetOptions() {
    const out = [];
    const flat = this.confirmHierarchyFlatList || [];
    flat.forEach((n) => out.push({ label: n.name, value: n.path }));
    return out;
  }

  // Lines a create-from-previous run would send to a group that is not on the
  // page. A removed line is not added, so it is not one of them.
  repeatBuyLinesWithoutGroup() {
    if (!this.isCreatePreviousMode) return [];
    const groups = new Set(
      this.assignmentTargetOptions.map((o) => String(o.value)),
    );
    return (this.repeatBuyAssignments || [])
      .filter(
        (r) =>
          r.removed !== true &&
          !groups.has(String(r.targetPath ?? "")),
      )
      .map((r) => r.productName || r.productCode || r.sourcePath);
  }

  // Previous-quote lines whose product has no active price book entry. The run
  // would drop them without a word, so they are named here and held at Next.
  // A line from a server that does not say (canBePriced absent) is not held.
  get repeatBuyUnpricedLines() {
    if (!this.isCreatePreviousMode) return [];
    // One name per product: many lines of one product name it once.
    return [
      ...new Set(
        (this.repeatBuyAssignments || [])
          .filter((r) => r.removed !== true && r.canBePriced === false)
          .map((r) => {
            if (r.productName && r.productCode && r.productName !== r.productCode) {
              return `${r.productName} (${r.productCode})`;
            }
            return r.productName || r.productCode;
          }),
      ),
    ];
  }

  get repeatBuyUnpricedMessage() {
    const names = this.repeatBuyUnpricedLines;
    if (!names.length) return "";
    const one = names.length === 1;
    const lineCount = (this.repeatBuyAssignments || []).filter(
      (r) => r.removed !== true && r.canBePriced === false,
    ).length;
    const lines = one && lineCount > 1 ? "its lines" : one ? "that line" : "those lines";
    return (
      `${namesWithCount(names)} ${one ? "has" : "have"} no active price book entry, ` +
      `so ${one ? "it" : "they"} cannot be added to the new quote. ` +
      `Remove ${lines} to go on.`
    );
  }

  get assignRepeatNextDisabled() {
    return this.loading || this.repeatBuyUnpricedLines.length > 0;
  }

  get isCsvImport() {
    return this.importMethod === "csv";
  }

  get repeatBuyDuplicateResolutionOptions() {
    return [
      { label: "Merge duplicate names (recommended)", value: "MERGE" },
      { label: "Keep separate and auto-rename duplicates", value: "RENAME" },
    ];
  }

  /** Create + CSV, or Modify + CSV with no existing groups to count → skip product-count step. */
  get skipProductCountsStepEntirely() {
    if (this.importMethod !== "csv") return false;
    if (this.isCreate) return true;
    return !(
      this.existingHierarchyFlatList && this.existingHierarchyFlatList.length
    );
  }

  get showHierarchyTree() {
    if (!this.isCreate) return false;
    if (this.isCreatePreviousMode) return true;
    if (this.importMethod === "csv") {
      return !!(this.csvImportData && this.csvImportData.hierarchyJson);
    }
    if (!this.importMethod) return false;
    return this.importMethod === "manual";
  }
  /** When CSV: pass parsed hierarchy so the tree shows it (read-only). Create or Modify. */
  get csvHierarchyForTree() {
    if (this.isCreatePreviousMode && this._hierarchyJson)
      return this._hierarchyJson;
    if (
      this.importMethod !== "csv" ||
      !this.csvImportData ||
      !this.csvImportData.hierarchyJson
    )
      return undefined;
    return this.csvImportData.hierarchyJson;
  }
  get isCsvImportReadOnlyHierarchy() {
    return this.importMethod === "csv" && !!this.csvImportData;
  }

  /** Modify, CSV pane: show parsed preview tree. */
  get modifyCsvPreviewTreeVisible() {
    return !!(this.csvImportData && this.csvImportData.hierarchyJson);
  }

  get modifyRailExistingClass() {
    const base = "modify-hierarchy-rail-btn";
    return this.modifyHierarchyRail === "existing"
      ? `${base} modify-hierarchy-rail-btn_active`
      : base;
  }

  get modifyRailManualClass() {
    const base = "modify-hierarchy-rail-btn";
    return this.modifyHierarchyRail === "manual"
      ? `${base} modify-hierarchy-rail-btn_active`
      : base;
  }

  get modifyRailCsvClass() {
    const base = "modify-hierarchy-rail-btn";
    return this.modifyHierarchyRail === "csv"
      ? `${base} modify-hierarchy-rail-btn_active`
      : base;
  }

  get modifyRailFavoriteClass() {
    const base = "modify-hierarchy-rail-btn";
    return this.modifyHierarchyRail === "favorite"
      ? `${base} modify-hierarchy-rail-btn_active`
      : base;
  }

  get modifyRailProductSetClass() {
    const base = "modify-hierarchy-rail-btn";
    return this.modifyHierarchyRail === "productSet"
      ? `${base} modify-hierarchy-rail-btn_active`
      : base;
  }

  get modifyPaneExistingClass() {
    let c = "modify-hierarchy-pane-section";
    if (this.modifyHierarchyRail !== "existing") c += " slds-hide";
    return c;
  }

  get modifyPaneManualClass() {
    let c = "modify-hierarchy-pane-section";
    if (this.modifyHierarchyRail !== "manual") c += " slds-hide";
    return c;
  }

  get modifyPaneCsvClass() {
    let c = "modify-hierarchy-pane-section";
    if (this.modifyHierarchyRail !== "csv") c += " slds-hide";
    return c;
  }

  get modifyPaneFavoriteClass() {
    let c = "modify-hierarchy-pane-section";
    if (this.modifyHierarchyRail !== "favorite") c += " slds-hide";
    return c;
  }

  get modifyPaneProductSetClass() {
    let c = "modify-hierarchy-pane-section";
    if (this.modifyHierarchyRail !== "productSet") c += " slds-hide";
    return c;
  }

  get modifyRailExistingAriaCurrent() {
    return this.modifyHierarchyRail === "existing" ? "page" : undefined;
  }

  get modifyRailManualAriaCurrent() {
    return this.modifyHierarchyRail === "manual" ? "page" : undefined;
  }

  get modifyRailCsvAriaCurrent() {
    return this.modifyHierarchyRail === "csv" ? "page" : undefined;
  }

  get modifyRailFavoriteAriaCurrent() {
    return this.modifyHierarchyRail === "favorite" ? "page" : undefined;
  }

  get modifyRailProductSetAriaCurrent() {
    return this.modifyHierarchyRail === "productSet" ? "page" : undefined;
  }

  get modifyProductCountsRailExistingClass() {
    const base = "modify-hierarchy-rail-btn";
    return this.modifyProductCountsRail === "existing"
      ? `${base} modify-hierarchy-rail-btn_active`
      : base;
  }

  get modifyProductCountsRailManualClass() {
    const base = "modify-hierarchy-rail-btn";
    return this.modifyProductCountsRail === "manual"
      ? `${base} modify-hierarchy-rail-btn_active`
      : base;
  }

  get modifyProductCountsPaneExistingClass() {
    let c = "modify-hierarchy-pane-section";
    if (this.modifyProductCountsRail !== "existing") c += " slds-hide";
    return c;
  }

  get modifyProductCountsPaneManualClass() {
    let c = "modify-hierarchy-pane-section";
    if (this.modifyProductCountsRail !== "manual") c += " slds-hide";
    return c;
  }

  get existingGroupCountsJsonForTree() {
    try {
      return JSON.stringify(this._existingGroupCounts || {});
    } catch {
      return "{}";
    }
  }

  get hasNewManualGroupsForProductCounts() {
    if (this.isCreate || this.importMethod === "csv") return false;
    try {
      const h =
        typeof this._hierarchyJson === "string"
          ? JSON.parse(this._hierarchyJson || "{}")
          : this._hierarchyJson || {};
      return (h.parents && h.parents.length) > 0;
    } catch {
      return false;
    }
  }

  get hasProductCountsModifyExistingPane() {
    return !this.isCreate && (this.existingHierarchyFlatList || []).length > 0;
  }

  get productCountsTreeAllowAdd() {
    return false;
  }

  get productCountsTreeAllowRename() {
    return false;
  }

  get productCountsTreeShowSectionHeader() {
    return false;
  }

  /** Boolean bindings for existing-groups tree (do not use attribute="false" — LWC treats that as true). */
  get existingGroupsTreeShowSectionHeader() {
    return false;
  }

  /** Hierarchy step: manual + modify allow adds; CSV import does not. */
  get hierarchyEditAllowAddNodes() {
    return !this.isCsvImportReadOnlyHierarchy;
  }

  /** Confirm step tree: JSON string for c-rlm-set-up-quote-hierarchy-tree. */
  get confirmDisplayHierarchyJson() {
    const h = this._hierarchyJson;
    if (h == null || h === "") return '{"parents":[]}';
    if (typeof h === "string") return h;
    try {
      return JSON.stringify(h);
    } catch {
      return '{"parents":[]}';
    }
  }

  get hierarchyConfirmAllowAddNodes() {
    return false;
  }

  get hierarchyConfirmAllowRename() {
    return false;
  }

  get hierarchyConfirmShowSectionHeader() {
    return false;
  }

  get hierarchyConfirmShowProductCounts() {
    return true;
  }

  get hierarchyConfirmSuppressSync() {
    return true;
  }

  get step3NextDisabled() {
    if (this.loading) return true;
    if (this.isFavoriteLikeMode) {
      return (
        !this.favoriteCountIsValid ||
        !this.selectedRecipeOptions.length ||
        !!this.selectedRecipeConfigurationError
      );
    }
    if (!this.isCreate && this.modifyHierarchyRail === "csv") {
      return !this.csvImportData;
    }
    if (this.isCreate && this.importMethod === "csv" && !this.csvImportData)
      return true;
    return false;
  }

  get showNext() {
    return this.step > STEP_CREATE_OR_MODIFY && this.step < STEP_CONFIRM;
  }

  get step2NextDisabled() {
    return (
      this.loading ||
      this.repeatBuyLinesLoading ||
      this.quoteInfoNextLocked ||
      this.quoteProductSetDetectionLoading ||
      (this.showFavoriteLikeCreateInputs &&
        (!this.favoriteCountIsValid ||
          !this.selectedRecipeOptions.length ||
          !!this.selectedRecipeConfigurationError))
    );
  }

  get showSubmit() {
    return this.step === STEP_CONFIRM && !this.isExportMode;
  }

  get showDone() {
    return this.step === STEP_RESULT && !this.loading;
  }

  get showExportActions() {
    return this.isExportMode && this.step === STEP_CONFIRM;
  }

  get exportSummary() {
    return this.exportStatus?.summary || {};
  }

  get exportWarnings() {
    return Array.isArray(this.exportSummary.warnings)
      ? this.exportSummary.warnings
      : [];
  }

  get exportHasWarnings() {
    return this.exportWarnings.length > 0;
  }

  get exportHasSnapshot() {
    return this.exportSummary.physicalLineCount != null;
  }

  get exportSnapshotHeadline() {
    if (!this.exportHasSnapshot) return "";
    return [
      `${this.formatExportCount(this.exportSummary.physicalLineCount)} lines`,
      `${this.formatExportCount(this.exportSummary.exportedRootCount)} roots`,
      `${this.formatExportCount(this.exportSummary.bundleRootCount)} bundles`,
    ].join(" · ");
  }

  get exportIsComplete() {
    return this.exportStatus?.completed === true;
  }

  get exportHasFailed() {
    return (
      this.exportStatus?.failed === true ||
      this.exportStatus?.success === false
    );
  }

  get exportIsRunning() {
    return (
      !!this.exportStatus?.runId &&
      !this.exportIsComplete &&
      !this.exportHasFailed
    );
  }

  get exportBackendStatus() {
    return this.exportStatus?.status || "Starting";
  }

  get exportActiveStage() {
    if (this.exportBackendStatus === "ExportQueued") return 2;
    if (this.exportBackendStatus === "ExportGenerating") return 2;
    return 0;
  }

  get exportMilestones() {
    const definitions = [
      {
        label: "Capture snapshot",
        description: "Lock the quote structure used by this export.",
      },
      {
        label: "Accept request",
        description: "Confirm a secure server request and request ID.",
      },
      {
        label: "Build and validate",
        description: "Wait for processing, then create one complete file.",
      },
      {
        label: "Download",
        description: "Download the finished CSV.",
      },
    ];
    const activeStage = this.exportActiveStage;
    const failureStage = Math.min(
      Math.max(this.exportObservedStage, 0),
      definitions.length - 1,
    );
    return definitions.map((definition, index) => {
      let state = "pending";
      if (this.exportIsComplete) {
        state = index < definitions.length - 1 ? "complete" : "ready";
      } else if (this.exportHasFailed) {
        if (index < failureStage) state = "complete";
        else if (index === failureStage) state = "error";
      } else if (index < activeStage) {
        state = "complete";
      } else if (index === activeStage) {
        state = "active";
      }
      const stateText = {
        active: "In progress",
        complete: "Completed",
        error: "Needs attention",
        pending: "Not started",
        ready: "Ready to download",
      }[state];
      return {
        ...definition,
        id: `export-milestone-${index + 1}`,
        number: index + 1,
        itemClass: `export-milestone export-milestone_${state}`,
        showCompletedIcon: state === "complete",
        showErrorIcon: state === "error",
        showReadyIcon: state === "ready",
        showActiveMarker: state === "active",
        showNumber: state === "pending",
        stateText,
        ariaCurrent:
          state === "active" || state === "ready" ? "step" : null,
      };
    });
  }

  get exportStatusTitle() {
    if (this.exportIsComplete) return "Your CSV is ready";
    if (this.exportHasFailed) return "Export couldn’t be completed";
    if (this.exportBackendStatus === "ExportGenerating") {
      return "Generating your CSV";
    }
    if (this.exportBackendStatus === "ExportQueued") {
      return "Your export is queued";
    }
    return "Starting export";
  }

  get exportStatusMessage() {
    if (this.exportIsComplete) {
      if (this.exportDownloadUnavailable) {
        return "The export completed, but the download link is not available. Select Check now to retrieve it.";
      }
      return "The export completed successfully and is ready to download.";
    }
    if (this.exportHasFailed) {
      return (
        this.exportStatus?.errorMessage ||
        "No file was created. Start a new export or keep the request ID for support."
      );
    }
    if (
      this.exportPollCount >= EXPORT_MAX_AUTO_POLLS &&
      this.exportStatus?.runId
    ) {
      if (this.exportPollingUnavailable) {
        return "Automatic checks are paused and the last status check did not succeed. Select Check now to retry.";
      }
      return "Automatic checks are paused. The server request is still active; select Check now for the latest status.";
    }
    if (this.exportBackendStatus === "ExportGenerating") {
      return "The server is building one downloadable file. Large exports can take several minutes.";
    }
    if (this.exportBackendStatus === "ExportQueued") {
      return "The server accepted your request. Large exports can remain queued for several minutes.";
    }
    return "Sending the export request. Keep this window open until the request is accepted.";
  }

  get exportStatusClass() {
    if (this.exportHasFailed) {
      return "export-progress-card export-progress-card_error";
    }
    if (this.exportIsComplete) {
      return "export-progress-card export-progress-card_complete";
    }
    return "export-progress-card export-progress-card_running";
  }

  get exportLongWait() {
    return (
      this.exportIsRunning &&
      !this.exportPollingUnavailable &&
      this.exportClock - this.exportStatusEnteredAt >= 120000
    );
  }

  get exportStatusDurationLabel() {
    if (
      !this.exportStatusEnteredAt ||
      this.exportIsComplete ||
      this.exportHasFailed
    ) {
      return "";
    }
    return `In this stage for ${this.formatExportDuration(
      this.exportClock - this.exportStatusEnteredAt,
    )}`;
  }

  get exportLastCheckedLabel() {
    if (!this.exportLastCheckedAt) return "Waiting for server acknowledgment";
    const seconds = Math.max(
      0,
      Math.floor((this.exportClock - this.exportLastCheckedAt) / 1000),
    );
    if (seconds < 15) return "Last checked just now";
    if (seconds < 60) return `Last checked ${seconds} seconds ago`;
    const minutes = Math.floor(seconds / 60);
    return `Last checked ${minutes} ${minutes === 1 ? "minute" : "minutes"} ago`;
  }

  get exportSafeCloseMessage() {
    if (this.exportPollingUnavailable) {
      return "You can close this window. Closing does not cancel the request; if it completes, the file will be linked to this Quote.";
    }
    return "You can close this window. The export continues on the server, and the completed file will be linked to this Quote.";
  }

  get showExportRefresh() {
    return this.exportIsRunning || this.exportDownloadUnavailable;
  }

  get showExportRetry() {
    return this.exportHasFailed;
  }

  get showExportDownload() {
    return this.exportIsComplete && !!this.exportDownloadUrl;
  }

  get exportDownloadUnavailable() {
    return this.exportIsComplete && !this.exportDownloadUrl;
  }

  get exportRefreshLabel() {
    return this.exportChecking ? "Checking…" : "Check now";
  }

  get exportRunId() {
    return this.exportStatus?.runId || "";
  }

  get exportFileName() {
    return this.exportStatus?.fileName || "";
  }

  get exportDownloadUrl() {
    const versionId = this.exportStatus?.contentVersionId;
    return versionId
      ? `/sfc/servlet.shepherd/version/download/${versionId}`
      : "";
  }

  formatExportCount(value) {
    const numberValue = Number(value);
    return Number.isFinite(numberValue)
      ? new Intl.NumberFormat("en-US").format(numberValue)
      : "—";
  }

  formatExportDuration(milliseconds) {
    const seconds = Math.max(0, Math.floor(Number(milliseconds || 0) / 1000));
    if (seconds < 10) return "a few seconds";
    if (seconds < 60) return `${seconds} seconds`;
    const minutes = Math.floor(seconds / 60);
    const remainingSeconds = seconds % 60;
    if (remainingSeconds < 10) {
      return `${minutes} ${minutes === 1 ? "minute" : "minutes"}`;
    }
    return `${minutes} ${minutes === 1 ? "minute" : "minutes"} ${remainingSeconds} seconds`;
  }

  /** Step 4 list: when modify = existing + new subgroups + new tree; when create = new tree only. Modify + CSV: existing groups only (products for new tree come from CSV). */
  get productCountsFlatList() {
    if (this.isCreate) {
      if (this.importMethod === "csv") return [];
      return (this.confirmHierarchyFlatList || []).map((n) => ({
        ...n,
        groupKey: n.path,
        keyType: "newTree",
      }));
    }
    const existingList = (this.existingHierarchyFlatList || []).map((n) => ({
      groupKey: n.tempId || n.id,
      keyType: "existing",
      name: n.name,
      count:
        this._existingGroupCounts[n.tempId || n.id] != null
          ? this._existingGroupCounts[n.tempId || n.id]
          : 0,
      indentStyle: n.indentStyle,
    }));
    if (this.importMethod === "csv") {
      return existingList;
    }
    const newTreeList = (this.confirmHierarchyFlatList || []).map((n) => ({
      groupKey: n.path,
      keyType: "newTree",
      name: n.name,
      count: (() => {
        try {
          const c = JSON.parse(this._productCountsJson || "{}");
          return c[n.path] != null ? c[n.path] : 0;
        } catch {
          return 0;
        }
      })(),
      indentStyle: n.indentStyle,
    }));
    return [...existingList, ...newTreeList];
  }

  get hasProductCountsStep() {
    return (
      this.productCountsFlatList.length > 0 ||
      this.showUngroupedProductCountInput
    );
  }

  get showUngroupedProductCountInput() {
    if (this.importMethod === "csv" || this.isCreatePreviousMode) return false;
    if (this.isCreate) {
      return (this.confirmHierarchyFlatList || []).length === 0;
    }
    return this.modifyProductCountsRail === "existing";
  }

  get ungroupedProductCountValue() {
    return this.ungroupedProductCount || 0;
  }

  get productSetOptions() {
    return [
      { label: "QuantumBit demo products", value: PRODUCT_SET_QUANTUMBIT },
      { label: "Sample catalog products", value: PRODUCT_SET_SAMPLE },
    ];
  }

  get productSetSelectorVisible() {
    return this.productSetSelectorEnabled && !this.isCreatePreviousMode;
  }

  get productSetSelectorEnabled() {
    return this.showProductSetSelectorFromConfig === true;
  }

  get showQuoteInfoProductSetSelector() {
    return (
      this.isStep2 && !this.exportQuotePending && this.productSetSelectorVisible
    );
  }

  get effectiveProductSetMode() {
    return this.productSetSelectorVisible
      ? this.productSetMode
      : PRODUCT_SET_QUANTUMBIT;
  }

  get actionAccountId() {
    return this.objectApiName === "Account" && this.recordId
      ? this.recordId
      : null;
  }

  get confirmProductSetVisible() {
    if (this.isFavoriteLikeMode) return false;
    return (
      this.productSetSelectorVisible ||
      (!this.isCreatePreviousMode &&
        this.effectiveProductSetMode === PRODUCT_SET_SAMPLE)
    );
  }

  get confirmProductSetLabel() {
    return this.effectiveProductSetMode === PRODUCT_SET_SAMPLE
      ? "Sample catalog products"
      : "QuantumBit demo products";
  }

  get quoteInfoProductSetHelpText() {
    if (this.isCreate) {
      if (this.createMode === "CSV") {
        return "CSV products come from the file; this selection applies to manual count-based product additions.";
      }
      return "Choose this before building the hierarchy so the group structure matches the product set.";
    }
    if (this.quoteProductSetDetectionLoading) {
      return "Detecting product set from the selected quote...";
    }
    return "Default is detected from existing quote lines when possible. Mixed, empty, or unknown quotes default to QuantumBit and can be changed.";
  }

  get quoteInfoProductSetClass() {
    return this.isCreate
      ? "slds-m-bottom_x-small"
      : "slds-m-top_medium slds-m-bottom_x-small";
  }

  get step4EmptyHelperMessage() {
    if (!this.isCreate && this.importMethod === "csv") {
      return "No existing groups need demo product counts on this step. New groups use products from your CSV. Go back if you need to change the file.";
    }
    return "No groups in hierarchy. Go back and add at least one group.";
  }

  /** Modify only: flat list of existing + pending new groups for step 3 display (excluding deleted). */
  get existingHierarchyFlatList() {
    const toDelete = this.groupsToDelete || [];
    const renames = this.groupRenames || {};
    const pending = this.newSubgroupsUnderExisting || [];
    const hideSet = new Set();
    const collectDescendantIds = (nodes) => {
      if (!nodes) return;
      (nodes || []).forEach((n) => {
        const id = n.id || n.Id;
        if (id) hideSet.add(id);
        if (n.children && n.children.length) collectDescendantIds(n.children);
      });
    };
    const parents =
      (this.existingHierarchy && this.existingHierarchy.parents) || [];
    toDelete.forEach((rootId) => {
      const findAndCollect = (nodes) => {
        if (!nodes) return false;
        for (const n of nodes || []) {
          if ((n.id || n.Id) === rootId) {
            collectDescendantIds([n]);
            return true;
          }
          if (findAndCollect(n.children)) return true;
        }
        return false;
      };
      findAndCollect(parents);
    });
    const list = [];
    const addPendingWithDescendants = (parentKey, baseDepth) => {
      pending
        .filter((p) => p.parentGroupId === parentKey)
        .forEach((p) => {
          list.push({
            uniqueKey: p.tempId,
            id: null,
            tempId: p.tempId,
            name: p.name,
            originalName: p.name,
            lineItemCount: 0,
            depth: baseDepth,
            indentStyle: "margin-left: " + baseDepth * 20 + "px",
            canAddSubgroup: baseDepth < 4,
            isPending: true,
          });
          addPendingWithDescendants(p.tempId, baseDepth + 1);
        });
    };
    const walk = (nodes, depth) => {
      if (!nodes) return;
      (nodes || []).forEach((n) => {
        const id = n.id || n.Id;
        if (id && hideSet.has(id)) return;
        const originalName = n.name || "Group " + id;
        list.push({
          uniqueKey: id,
          id,
          tempId: null,
          name: renames[id] !== undefined ? renames[id] : originalName,
          originalName,
          lineItemCount: n.lineItemCount != null ? n.lineItemCount : 0,
          depth,
          indentStyle: "margin-left: " + depth * 20 + "px",
          canAddSubgroup: depth < 4,
          isPending: false,
        });
        pending
          .filter((p) => p.parentGroupId === id)
          .forEach((p) => {
            list.push({
              uniqueKey: p.tempId,
              id: null,
              tempId: p.tempId,
              name: p.name,
              originalName: p.name,
              lineItemCount: 0,
              depth: depth + 1,
              indentStyle: "margin-left: " + (depth + 1) * 20 + "px",
              canAddSubgroup: depth + 1 < 4,
              isPending: true,
            });
            addPendingWithDescendants(p.tempId, depth + 2);
          });
        if (n.children && n.children.length) walk(n.children, depth + 1);
      });
    };
    walk(parents, 0);
    return list;
  }

  get hasExistingGroupsToShow() {
    return (
      !this.isCreate &&
      this.existingHierarchyFlatList &&
      this.existingHierarchyFlatList.length > 0
    );
  }

  get showCancel() {
    return this.step === STEP_CREATE_OR_MODIFY;
  }

  get isStep1() {
    return this.step === STEP_CREATE_OR_MODIFY;
  }
  get isStep2() {
    return this.step === STEP_QUOTE_INFO;
  }
  get isStep3() {
    return this.step === STEP_HIERARCHY;
  }
  get isStep4() {
    return this.step === STEP_ASSIGN_REPEAT;
  }
  get isStep5() {
    return this.step === STEP_PRODUCT_COUNTS;
  }
  get isStep6() {
    return this.step === STEP_LARGE_DEAL;
  }
  get isStep7() {
    return this.step === STEP_CONFIRM;
  }
  get isStep8() {
    return this.step === STEP_RESULT;
  }

  get confirmModeLabel() {
    if (this.isFavoriteMode)
      return this.isCreate ? "Create with Favorite" : "Modify with Favorite";
    if (this.isPcmProductSetMode)
      return this.isCreate
        ? "Create with Product Set"
        : "Modify with Product Set";
    if (!this.isCreate) return "Modify";
    if (this.createMode === "CSV") return "Create from CSV";
    if (this.createMode === "PREVIOUS_QUOTES")
      return "Create from previous quotes";
    return "Create from scratch";
  }
  get confirmQuoteLabel() {
    return this.isCreate ? this.newQuoteName : this.quoteId || "—";
  }
  get confirmGroupsToDeleteCount() {
    return !this.isCreate &&
      this.groupsToDelete &&
      this.groupsToDelete.length > 0
      ? this.groupsToDelete.length
      : 0;
  }
  get confirmRenamesCount() {
    if (this.isCreate || !this.existingHierarchy) return 0;
    let count = 0;
    const renames = this.groupRenames || {};
    Object.keys(renames).forEach((id) => {
      const orig = this.originalGroupNamesById[id];
      const ren = String(renames[id] || "").trim();
      if (orig !== undefined && ren && ren !== orig) count++;
    });
    return count;
  }
  get confirmNewSubgroupsCount() {
    return !this.isCreate &&
      this.newSubgroupsUnderExisting &&
      this.newSubgroupsUnderExisting.length
      ? this.newSubgroupsUnderExisting.length
      : 0;
  }
  get confirmUngroupedProductCount() {
    return this.ungroupedProductCount && this.ungroupedProductCount > 0
      ? this.ungroupedProductCount
      : 0;
  }

  // On a quote that has a group when these lines are added (one kept after the
  // removals, or a new one this run adds first), the platform puts lines sent
  // with no group into one of the quote's groups, not at quote level.
  get ungroupedProductsGoToAGroup() {
    return (
      !this.isCreate &&
      (this.hasExistingGroupsToShow || this.confirmHasHierarchy)
    );
  }

  get ungroupedProductCountNote() {
    return this.ungroupedProductsGoToAGroup
      ? "The quote has quote line groups, so these products are added to one of its groups, not directly to the quote."
      : "These products will be added directly to the quote without a quote line group.";
  }

  get confirmUngroupedProductLabel() {
    const count = this.confirmUngroupedProductCount;
    return this.ungroupedProductsGoToAGroup
      ? `${count} product(s), added to one of the quote's groups`
      : `${count} ungrouped product(s)`;
  }
  get confirmLargeDealLabel() {
    if (this.skipLargeDealStep) return "Yes (already set on quote)";
    return this.effectiveLargeDeal ? "Yes" : "No";
  }

  get isLargeDealRequired() {
    return this.largeDealRequiredByThreshold;
  }

  get estimatedProjectedTotalForLargeDealRequirement() {
    if (this.isFavoriteLikeMode) return this.favoriteEstimatedPostRunTotal;
    const csvTotal = this.csvDirectEstimatedTotal;
    if (csvTotal !== null) return csvTotal;
    const p = this.quoteLinePreview;
    if (this._previewAnswersCurrentInputs(p) && !p.error) {
      return this.quoteLinePreviewProjectedTotal;
    }
    // Fallback while the preview for these inputs is still loading: reuse the projection helpers so
    // the displayed estimate matches the guardrail logic (counts ungrouped
    // products and bundle expansion, not just a raw per-group sum).
    const projection = this._buildProjectionPayloadFromState();
    if (this.isCreate) {
      return this.getProjectedNewLineCount(projection);
    }
    const existingRows = this.existingQuoteLineCountForEstimate;
    return (
      existingRows +
      this.getProjectedExistingGroupLineCount(projection) +
      this.getProjectedNewLineCount({
        ...projection,
        existingGroupCountsJson: "{}",
      })
    );
  }

  get effectiveLargeDeal() {
    return this.largeDeal || this.isLargeDealRequired || this.skipLargeDealStep;
  }

  get largeDealRequirementHelpText() {
    if (!this.isLargeDealRequired) return null;
    if (this.isFavoriteLikeMode && this.isCreate) {
      return (
        "A new quote from a " +
        this.selectedRecipeLabel +
        " is a Large Deal quote. It has been selected automatically and cannot be changed."
      );
    }
    if (this.isFavoriteLikeMode) {
      return (
        "A quote that would hold more than " +
        FAVORITE_LARGE_DEAL_THRESHOLD.toLocaleString() +
        " lines after this " +
        this.selectedRecipeLabel +
        " needs Large Deal. It has been selected automatically and cannot be changed."
      );
    }
    return (
      "Estimated total is " +
      this.estimatedProjectedTotalForLargeDealRequirement +
      ". Large Deal is required at " +
      LARGE_DEAL_THRESHOLD +
      "+ lines and has been selected automatically."
    );
  }

  _projectionRepeatBuyAssignmentsJson() {
    if (
      !this.isCreatePreviousMode ||
      !this.repeatBuyAssignments ||
      !this.repeatBuyAssignments.length
    ) {
      return null;
    }
    return JSON.stringify(
      this.repeatBuyAssignments.map((r) => ({
        removed: r.removed === true,
        duplicateToTarget: r.duplicateToTarget === true,
      })),
    );
  }

  _buildProjectionPayloadFromState() {
    return {
      isCreate: this.isCreate,
      productSetMode: this.effectiveProductSetMode,
      productCountsJson: this._productCountsJson || "{}",
      existingGroupCountsJson: JSON.stringify(this._existingGroupCounts || {}),
      ungroupedProductCount: this.ungroupedProductCount || 0,
      csvImportLineItemsJson: this.activeCsvLineItemsJson,
      repeatBuyAssignmentsJson: this._projectionRepeatBuyAssignmentsJson(),
    };
  }

  computeLargeDealRequiredSnapshot() {
    const projection = this._buildProjectionPayloadFromState();
    // Create mode: reuse the same projection the batching path uses so the
    // threshold accounts for ungrouped counts, bundle expansion, and
    // repeat-buy adds (not just a raw per-group count sum).
    if (this.isCreate) {
      return this.getProjectedNewLineCount(projection) >= LARGE_DEAL_THRESHOLD;
    }
    // Modify mode: prefer the authoritative Apex preview total when it answers these inputs.
    const p = this.quoteLinePreview;
    if (this._previewAnswersCurrentInputs(p) && !p.error) {
      return this.quoteLinePreviewProjectedTotal >= LARGE_DEAL_THRESHOLD;
    }
    // Fallback (preview unavailable): current quote lines + projected adds
    // from existing groups, new groups, and ungrouped counts.
    const existingRows = this.existingQuoteLineCountForEstimate;
    const addsExistingGroups =
      this.getProjectedExistingGroupLineCount(projection);
    const addsNewAndUngrouped = this.getProjectedNewLineCount({
      ...projection,
      existingGroupCountsJson: "{}",
    });
    return (
      existingRows + addsExistingGroups + addsNewAndUngrouped >=
      LARGE_DEAL_THRESHOLD
    );
  }

  get createModeScratchClass() {
    const base = "choice-card";
    return this.createMode === "SCRATCH"
      ? `${base} choice-card-selected`
      : base;
  }

  get createModeCsvClass() {
    const base = "choice-card";
    return this.createMode === "CSV" ? `${base} choice-card-selected` : base;
  }

  get createModeFavoriteClass() {
    const base = "choice-card";
    return this.createMode === "FAVORITE"
      ? `${base} choice-card-selected`
      : base;
  }

  get createModePreviousClass() {
    const base = "choice-card";
    return this.createMode === "PREVIOUS_QUOTES"
      ? `${base} choice-card-selected`
      : base;
  }

  get exportIntentScope() {
    return this.isQuoteRecordContext ? "Current quote" : "Existing quote";
  }

  get createModeProductSetClass() {
    const base = "choice-card";
    return this.createMode === "PRODUCT_SET"
      ? `${base} choice-card-selected`
      : base;
  }

  get modalCardClass() {
    const base = "modal-card";
    if (this.step === STEP_CREATE_OR_MODIFY) {
      return base + " modal-card-intent";
    }
    if (
      this.step === STEP_HIERARCHY ||
      this.step === STEP_ASSIGN_REPEAT ||
      this.step === STEP_PRODUCT_COUNTS ||
      this.step === STEP_CONFIRM
    ) {
      let c = base + " modal-card-wide";
      if (
        !this.isCreate &&
        (this.step === STEP_HIERARCHY || this.step === STEP_PRODUCT_COUNTS)
      ) {
        c += " modal-card-modify-hierarchy";
      }
      if (this.step === STEP_ASSIGN_REPEAT) c += " modal-card-repeat-assign";
      return c;
    }
    return base;
  }

  /** For Confirm step: flat list of { path, name, count } from _hierarchyJson + _productCountsJson (read-only summary without hierarchy component). */
  get confirmHierarchyFlatList() {
    let tree = { parents: [] };
    let counts = {};
    try {
      tree =
        typeof this._hierarchyJson === "string"
          ? JSON.parse(this._hierarchyJson || "{}")
          : this._hierarchyJson || {};
      if (!tree.parents) tree.parents = [];
    } catch {
      /* ignore */
    }
    try {
      counts =
        typeof this._productCountsJson === "string"
          ? JSON.parse(this._productCountsJson || "{}")
          : this._productCountsJson || {};
    } catch {
      /* ignore */
    }
    const list = [];
    const walk = (nodes, basePath) => {
      if (!nodes) return;
      nodes.forEach((n, i) => {
        const path = basePath !== "" ? `${basePath}-${i}` : String(i);
        list.push({
          path,
          name: n.name || "Group " + path,
          depth: path.split("-").length - 1,
          count: counts[path] != null ? counts[path] : 0,
        });
        if (n.children && n.children.length) walk(n.children, path);
      });
    };
    walk(tree.parents, "");
    return list.map((n) => ({
      ...n,
      indentStyle: "margin-left: " + n.depth * 20 + "px",
    }));
  }

  get confirmHasHierarchy() {
    return (
      this.confirmHierarchyFlatList && this.confirmHierarchyFlatList.length > 0
    );
  }

  get confirmEffectiveProductCountsJson() {
    if (!this.isCreatePreviousMode) return this._productCountsJson;
    const counts = {};
    try {
      const base =
        typeof this._productCountsJson === "string"
          ? JSON.parse(this._productCountsJson || "{}")
          : this._productCountsJson || {};
      Object.keys(base || {}).forEach((k) => {
        const n = parseInt(base[k], 10);
        counts[k] = Number.isFinite(n) && n > 0 ? n : 0;
      });
    } catch {
      // keep empty map on parse error
    }
    (this.repeatBuyAssignments || []).forEach((r) => {
      if (r.removed === true) return;
      const source = String(r.sourcePath || "");
      const target = String(r.targetPath || "");
      if (target) counts[target] = (counts[target] || 0) + 1;
      if (r.duplicateToTarget === true && source && source !== target) {
        counts[source] = (counts[source] || 0) + 1;
      }
    });
    return JSON.stringify(counts);
  }

  handleCreate() {
    this._supersedeStatusRead();
    this.exportQuotePending = false;
    this.isExportMode = false;
    this.isCreate = true;
    this.quoteId = "";
    this.newQuoteName = "";
    this.largeDealRequiredByThreshold = false;
    this.favoriteDeveloperName = DEFAULT_FAVORITE;
    this.pcmProductSetDeveloperName =
      this.pcmProductSetOptions[0]?.value || "";
    this.favoriteCount = null;
    this.favoriteCurrentLineCount = 0;
    this.favoriteCurrentGroupCount = 0;
    this.modifyProductCountsRail = "existing";
    this.importMethod = null;
    this.createMode = "SCRATCH";
    this._supersedeCsvRead();
    this.csvImportData = null;
    this.csvFileError = null;
    this.csvSummary = null;
    this.repeatBuyAccountId = "";
    this.repeatBuyQuoteOptions = [];
    this.repeatBuySelectedQuoteIds = [];
    this.repeatBuyPayload = [];
    this.repeatBuyAssignments = [];
    this.repeatBuySelectedMasterKey = "";
    this.repeatBuyFilter = "";
    this.repeatBuySourceError = null;
    this._hierarchyJson = null;
    this._productCountsJson = "{}";
    this.step = STEP_QUOTE_INFO;
  }

  async handleExportIntent() {
    this._supersedeStatusRead();
    if (!this.isQuoteRecordContext) {
      // Account launch: choose the quote on the next step, then start.
      this.exportQuotePending = true;
      this.isExportMode = false;
      this.isCreate = false;
      this.quoteId = "";
      this.step = STEP_QUOTE_INFO;
      await this.loadQuoteOptions();
      return;
    }
    await this.startExportForQuote(this.recordId);
  }

  async startExportForQuote(exportQuoteId) {
    this._supersedeStatusRead();
    const exportSessionId = this._exportSessionId + 1;
    this._exportSessionId = exportSessionId;
    window.clearTimeout(this._exportPollTimer);
    this._exportPollTimer = null;
    this.isExportMode = true;
    this.isCreate = false;
    this.quoteId = exportQuoteId;
    this.step = STEP_CONFIRM;
    this.loading = true;
    this.exportPollCount = 0;
    this.exportObservedStage = 0;
    this.exportPollingUnavailable = false;
    this.exportLastCheckedAt = 0;
    this.exportStatusEnteredAt = Date.now();
    this.startExportClock();
    this.exportStatus = null;
    this.applyExportStatus({
      success: true,
      status: "Starting",
      summary: {
        quoteLabel: this.currentQuoteLabel,
        warnings: [],
      },
    });
    try {
      const raw = await startQuoteExport({ quoteId: exportQuoteId });
      if (exportSessionId !== this._exportSessionId) return;
      const status = typeof raw === "string" ? JSON.parse(raw) : raw;
      this.applyExportStatus(
        status || {
          success: false,
          failed: true,
          errorMessage: "Portable Quote Export did not return a status.",
        },
        true,
      );
      if (this.exportStatus?.success && this.exportStatus?.runId) {
        this.scheduleExportStatusPoll();
      }
    } catch (e) {
      if (exportSessionId !== this._exportSessionId) return;
      this.applyExportStatus({
        success: false,
        failed: true,
        errorMessage:
          e.body?.message ||
          e.message ||
          "Portable Quote Export could not be started.",
      });
    } finally {
      if (exportSessionId === this._exportSessionId) {
        this.loading = false;
      }
    }
  }

  startExportClock() {
    window.clearInterval(this._exportClockTimer);
    this.exportClock = Date.now();
    this._exportClockTimer = window.setInterval(() => {
      this.exportClock = Date.now();
    }, 10000);
  }

  applyExportStatus(status, checked = false) {
    if (!status) return;
    const previousStatus = this.exportStatus?.status || "Starting";
    const now = Date.now();
    this.exportStatus = status;
    this.exportClock = now;
    this.exportPollingUnavailable = false;
    if (checked) this.exportLastCheckedAt = now;
    const backendStatus =
      status.status || (status.failed === true || status.success === false
        ? "Failed"
        : "Starting");
    const observedStage = {
      Starting: 0,
      ExportQueued: 2,
      ExportGenerating: 2,
      Completed: 3,
    }[backendStatus];
    if (observedStage != null) {
      this.exportObservedStage = Math.max(
        this.exportObservedStage,
        observedStage,
      );
    }
    if (backendStatus !== previousStatus) {
      this.exportStatusEnteredAt = now;
    }
    if (
      status.completed === true ||
      status.failed === true ||
      status.success === false
    ) {
      window.clearInterval(this._exportClockTimer);
      this._exportClockTimer = null;
    }
  }

  scheduleExportStatusPoll() {
    window.clearTimeout(this._exportPollTimer);
    this._exportPollTimer = null;
    if (
      !this.exportStatus?.runId ||
      this.exportIsComplete ||
      this.exportHasFailed ||
      this.exportPollCount >= EXPORT_MAX_AUTO_POLLS
    ) {
      return;
    }
    this._exportPollTimer = window.setTimeout(() => {
      this.refreshExportStatus(true);
    }, EXPORT_POLL_INTERVAL_MS);
  }

  async refreshExportStatus(isAutomatic = false) {
    if (!this.exportStatus?.runId) return;
    const exportSessionId = this._exportSessionId;
    const runId = this.exportStatus.runId;
    if (this._exportPollInFlightSession === exportSessionId) {
      if (!isAutomatic) this.exportChecking = true;
      return;
    }
    this._exportPollInFlightSession = exportSessionId;
    if (isAutomatic) this.exportPollCount += 1;
    if (!isAutomatic) this.exportChecking = true;
    try {
      const raw = await getQuoteExportStatus({
        runId,
      });
      if (exportSessionId !== this._exportSessionId) return;
      const status = typeof raw === "string" ? JSON.parse(raw) : raw;
      if (status?.success === false && !status?.runId) {
        this.exportPollingUnavailable = true;
        this.exportClock = Date.now();
        this.scheduleExportStatusPoll();
        return;
      }
      this.applyExportStatus(status || this.exportStatus, true);
      this.scheduleExportStatusPoll();
    } catch (e) {
      if (exportSessionId !== this._exportSessionId) return;
      this.exportPollingUnavailable = true;
      this.exportClock = Date.now();
      if (!isAutomatic) {
        this.dispatchEvent(
          new ShowToastEvent({
            title: "Unable to refresh export",
            message:
              e.body?.message ||
              e.message ||
              "Try refreshing the export status again.",
            variant: "error",
          }),
        );
      }
      this.scheduleExportStatusPoll();
    } finally {
      if (this._exportPollInFlightSession === exportSessionId) {
        this._exportPollInFlightSession = null;
      }
      if (exportSessionId === this._exportSessionId) {
        this.exportChecking = false;
      }
    }
  }

  handleRefreshExportStatus() {
    this.refreshExportStatus(false);
  }

  handleRetryExport() {
    this.startExportForQuote(this.quoteId);
  }

  handleExportDone() {
    this.handleClose();
  }

  handleCreateModeChange(event) {
    const mode = event.currentTarget?.dataset?.mode;
    if (!mode) return;
    // Guard against duplicate click interactions on same card.
    if (mode === this.createMode) return;
    this.createMode = mode;
    this.importMethod =
      mode === "CSV" ? "csv" : mode === "SCRATCH" ? "manual" : null;
    // A warning about the previous card's selection does not apply to the new card.
    this.hierarchyValidationError = null;
    this.supersedeRepeatBuyLoad();
    this.repeatBuyLinesLoading = false;
    this.repeatBuySelectedQuoteIds = [];
    this.repeatBuyPayload = [];
    this.repeatBuyAssignments = [];
    this.repeatBuySelectedMasterKey = "";
    this._hierarchyJson = null;
    this._productCountsJson = "{}";
    // A file read on the CSV card must not ride along on another card's run.
    this._clearModifyCsvFileState();
    // A Favorite card forces Large Deal; another card works it out again.
    this.largeDealRequiredByThreshold = false;
    this.largeDeal = false;
    if (mode === "PREVIOUS_QUOTES") {
      this.initRepeatBuyAccount();
    }
    // Prevent accidental click-through to Next after card rerender.
    this.quoteInfoNextLocked = true;
    window.clearTimeout(this._quoteInfoNextLockTimer);
    this._quoteInfoNextLockTimer = window.setTimeout(() => {
      this.quoteInfoNextLocked = false;
      this._quoteInfoNextLockTimer = null;
    }, 350);
  }

  handleFavoriteChange(event) {
    this.favoriteDeveloperName = event.detail?.value || DEFAULT_FAVORITE;
  }

  handlePcmProductSetChange(event) {
    this.pcmProductSetDeveloperName = event.detail?.value || "";
  }

  handleFavoriteCountChange(event) {
    const rawValue = event.detail?.value ?? event.target?.value;
    const value = Number(rawValue);
    this.favoriteCount =
      rawValue === "" || rawValue == null
        ? null
        : Number.isInteger(value)
          ? value
          : null;
    this.largeDealRequiredByThreshold = this.favoriteRequiresLargeDeal;
    this.largeDeal = this.favoriteRequiresLargeDeal || this.skipLargeDealStep;
  }

  async initRepeatBuyAccount() {
    if (
      !this.repeatBuyAccountsLoading &&
      (!this.repeatBuyAccountOptions ||
        this.repeatBuyAccountOptions.length === 0)
    ) {
      await this.loadRepeatBuyAccounts();
    }
    const launchAccount = String(this.actionAccountId || "").slice(0, 15);
    if (!this.repeatBuyAccountId && launchAccount) {
      const match = (this.repeatBuyAccountOptions || []).find(
        (o) => String(o.value || "").slice(0, 15) === launchAccount,
      );
      if (match) {
        this.repeatBuyAccountId = match.value;
        this.handleLoadRepeatBuyQuotes();
      }
    }
  }

  async loadRepeatBuyAccounts() {
    this.repeatBuyAccountsLoading = true;
    this.repeatBuyAccountOptions = [];
    try {
      const rows = await getAccountsForRepeatBuy();
      this.repeatBuyAccountOptions = (rows || []).map((r) => ({
        label: r.label,
        value: r.value,
      }));
    } catch (e) {
      // eslint-disable-next-line no-console
      console.error("RLM_SetUpQuoteWizard: getAccountsForRepeatBuy failed", e);
      this.repeatBuyAccountOptions = [];
      this.repeatBuySourceError =
        e.body?.message || e.message || "Unable to load accounts.";
    }
    this.repeatBuyAccountsLoading = false;
  }

  handleRepeatBuyAccountChange(event) {
    this.repeatBuyAccountId = (event.detail?.value || "").trim();
    // A load for the earlier account's quotes returns to nothing.
    this.supersedeRepeatBuyLoad();
    this.repeatBuyLinesLoading = false;
    this.repeatBuyQuoteOptions = [];
    this.repeatBuySelectedQuoteIds = [];
    if (this.repeatBuyAccountId) {
      this.handleLoadRepeatBuyQuotes();
    }
  }

  async handleLoadRepeatBuyQuotes() {
    if (!this.repeatBuyAccountId) return;
    this.repeatBuyQuotesLoading = true;
    this.repeatBuySourceError = null;
    this.repeatBuyQuoteOptions = [];
    try {
      const rows = await getRecentQuotesForRepeatBuy({
        accountId: this.repeatBuyAccountId,
      });
      this.repeatBuyQuoteOptions = (rows || []).map((r) => ({
        label: r.label,
        value: r.value,
      }));
    } catch (e) {
      // eslint-disable-next-line no-console
      console.error(
        "RLM_SetUpQuoteWizard: getRecentQuotesForRepeatBuy failed",
        e,
      );
      this.repeatBuyQuoteOptions = [];
      this.repeatBuySourceError =
        e.body?.message || e.message || "Unable to load recent quotes.";
    }
    this.repeatBuyQuotesLoading = false;
  }

  handleRepeatBuyQuotesSelect(event) {
    this.repeatBuySelectedQuoteIds = event.detail?.value || [];
    // A load for the earlier selection returns to nothing.
    this.supersedeRepeatBuyLoad();
    this.repeatBuyLinesLoading = false;
  }

  handleRepeatBuyFilterChange(event) {
    this.repeatBuyFilter = event.detail?.value || "";
  }

  // Starts a new count for the repeat-buy load. A load that returns under an
  // older count has been replaced (a later load, Back, or a card change) and
  // changes nothing.
  supersedeRepeatBuyLoad() {
    this._repeatBuyLoadSeq = (this._repeatBuyLoadSeq || 0) + 1;
    return this._repeatBuyLoadSeq;
  }

  async loadRepeatBuyLinesAndSeedHierarchy() {
    if (!this.repeatBuyHasQuoteSelection) return false;
    const seq = this.supersedeRepeatBuyLoad();
    this.repeatBuyLinesLoading = true;
    this.repeatBuySourceError = null;
    this.repeatBuyPayload = [];
    this.repeatBuyAssignments = [];
    this.repeatBuySelectedMasterKey = "";
    try {
      const raw = await getRepeatBuyLines({
        quoteIdsJson: JSON.stringify(this.repeatBuySelectedQuoteIds),
      });
      if (seq !== this._repeatBuyLoadSeq) return false;
      const payload =
        typeof raw === "string" ? JSON.parse(raw || "[]") : raw || [];
      this.repeatBuyPayload = payload;
      this.seedHierarchyAndAssignmentsFromRepeatPayload(payload);
      this.repeatBuyLinesLoading = false;
      return true;
    } catch (e) {
      if (seq !== this._repeatBuyLoadSeq) return false;
      // eslint-disable-next-line no-console
      console.error("RLM_SetUpQuoteWizard: getRepeatBuyLines failed", e);
      this.repeatBuyPayload = [];
      this.repeatBuyAssignments = [];
      this._hierarchyJson = '{"parents":[]}';
      this.repeatBuySourceError =
        e.body?.message ||
        e.message ||
        "Unable to load Repeat Buy lines from the selected source quotes.";
      this.repeatBuyLinesLoading = false;
      return false;
    }
  }

  seedHierarchyAndAssignmentsFromRepeatPayload(payload) {
    // A bulk target names a group of the tree this seeds; the tree it named is gone.
    this.repeatBuyBulkTargetPath = "";
    // So is a warning about the tree the earlier source seeded.
    this.hierarchyValidationError = null;
    const parents = [];
    const assignments = [];
    (payload || []).forEach((q, qi) => {
      const nodeByKey = new Map();
      const normalizePathPart = (value) =>
        String(value || "")
          .trim()
          .toLowerCase()
          .replace(/\s+/g, "");
      const lineGroupSegments = (line) => {
        if (Array.isArray(line.groupPath)) {
          const parts = line.groupPath
            .map((part) => String(part || "").trim())
            .filter(Boolean);
          return parts;
        }
        if (line.groupPathLabel && String(line.groupPathLabel).includes(">")) {
          const parts = String(line.groupPathLabel)
            .split(">")
            .map((part) => part.trim())
            .filter(Boolean);
          if (parts.length) return parts;
        }
        return line.groupName && line.groupName !== "Ungrouped"
          ? [line.groupName]
          : [];
      };
      const ensurePath = (segments) => {
        let siblings = parents;
        let parentPath = "";
        let leafPath = "";
        const keyParts = [];
        segments.forEach((rawName) => {
          const name = String(rawName || "").trim() || "Group";
          keyParts.push(normalizePathPart(name));
          const key = String(qi) + "|" + keyParts.join("|");
          let node = nodeByKey.get(key);
          if (!node) {
            const index = siblings.length;
            node = {
              name,
              path: parentPath ? parentPath + "-" + index : String(index),
              children: [],
            };
            siblings.push(node);
            nodeByKey.set(key, node);
          }
          parentPath = node.path;
          leafPath = node.path;
          siblings = node.children;
        });
        return leafPath;
      };
      let lineIndex = 0;
      (q.lines || []).forEach((line) => {
        const segments = lineGroupSegments(line);
        // A line with no group lands in a group named Ungrouped.
        const lineSegments = segments.length ? segments : ["Ungrouped"];
        const groupPath = ensurePath(lineSegments);
        const groupLabel = lineSegments.join(" > ");
        assignments.push({
          key: `${q.quoteId}-${groupPath}-${lineIndex++}`,
          selected: false,
          sourceQuoteKey: String(qi),
          sourcePath: groupPath,
          targetPath: groupPath,
          groupPathSegments: lineSegments,
          groupPathLabel: groupLabel,
          duplicateToTarget: false,
          removed: false,
          quoteLabel: q.quoteLabel,
          historicalGroupName: groupLabel,
          productName: line.productName,
          productCode: line.productCode,
          quantity:
            line.editableQuantity != null
              ? line.editableQuantity
              : line.historicalQuantity,
          historicalQuantity: line.historicalQuantity,
          historicalUnitPrice: line.historicalUnitPrice,
          historicalNetTotal: line.historicalNetTotal,
          sourcePricebookEntryId: line.sourcePricebookEntryId,
          sourceStartDate: line.sourceStartDate,
          sourceEndDate: line.sourceEndDate,
          expectedQliCost: this.getRepeatBuyRowQliCost(line),
          productIdentifier: line.productCode || line.productName,
          // The run adds the line's own product; the code or name is for a server without it.
          productId: line.productId,
          canBePriced: line.canBePriced,
        });
      });
    });
    this._hierarchyJson = JSON.stringify({ parents: parents || [] });
    this._productCountsJson = "{}";
    this.repeatBuyAssignments = assignments;
    this.repeatBuySelectedMasterKey = assignments.length
      ? `quote:${assignments[0].sourceQuoteKey}`
      : "";
  }

  handleRepeatBuyMasterSelect(event) {
    this.repeatBuySelectedMasterKey =
      event.currentTarget?.dataset?.masterKey || "";
  }

  handleAssignmentQuantityChange(event) {
    const key = event.currentTarget?.dataset?.key;
    const v = parseInt(event.detail?.value, 10);
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.key === key
        ? { ...r, quantity: Number.isFinite(v) && v > 0 ? v : 1 }
        : r,
    );
  }

  handleAssignmentSelectChange(event) {
    const key = event.currentTarget?.dataset?.key;
    const checked = event.detail?.checked === true;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.key === key ? { ...r, selected: checked } : r,
    );
  }

  handleAssignmentTargetChange(event) {
    const key = event.currentTarget?.dataset?.key;
    const targetPath = event.detail?.value;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.key === key ? { ...r, targetPath } : r,
    );
  }

  handleRepeatBuyBulkTargetChange(event) {
    this.repeatBuyBulkTargetPath = event.detail?.value || "";
  }

  handleSelectAllRowsGlobal(event) {
    const checked = event.detail?.checked === true;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) => ({
      ...r,
      selected: checked,
    }));
  }

  handleApplyTargetToSelected() {
    const targetPath = this.repeatBuyBulkTargetPath;
    const namesGroup = (this.assignmentTargetOptions || []).some(
      (o) => o.value === targetPath,
    );
    if (!targetPath || !namesGroup) return;
    const selectedCount = this.repeatBuySelectedCount;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.selected === true ? { ...r, targetPath } : r,
    );
    this.repeatBuyLastActionMessage = `${selectedCount} selected row(s) updated with target group.`;
  }

  handleBulkDuplicateSelected() {
    const selectedCount = this.repeatBuySelectedCount;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.selected === true ? { ...r, duplicateToTarget: true } : r,
    );
    this.repeatBuyLastActionMessage = `${selectedCount} selected row(s) marked as Duplicate to target.`;
  }

  handleBulkRemoveSelected() {
    const selectedCount = this.repeatBuySelectedCount;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.selected === true ? { ...r, removed: true } : r,
    );
    this.repeatBuyLastActionMessage = `${selectedCount} selected row(s) marked as Remove from add.`;
  }

  handleBulkRestoreSelected() {
    const selectedCount = this.repeatBuySelectedCount;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.selected === true ? { ...r, removed: false } : r,
    );
    this.repeatBuyLastActionMessage = `${selectedCount} selected row(s) restored.`;
  }

  handleAssignmentDuplicateChange(event) {
    const key = event.currentTarget?.dataset?.key;
    const checked = event.detail?.checked === true;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.key === key ? { ...r, duplicateToTarget: checked } : r,
    );
  }

  handleAssignmentRemoveChange(event) {
    const key = event.currentTarget?.dataset?.key;
    const checked = event.detail?.checked === true;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.key === key ? { ...r, removed: checked } : r,
    );
  }

  handleAssignmentDuplicateAction(event) {
    const key = event.currentTarget?.dataset?.key;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.key === key
        ? { ...r, duplicateToTarget: !(r.duplicateToTarget === true) }
        : r,
    );
    const row = (this.repeatBuyAssignments || []).find((r) => r.key === key);
    this.repeatBuyLastActionMessage =
      row && row.duplicateToTarget
        ? "1 row marked as duplicate to target."
        : "1 row unmarked from duplicate.";
  }

  handleAssignmentRemoveAction(event) {
    const key = event.currentTarget?.dataset?.key;
    this.repeatBuyAssignments = (this.repeatBuyAssignments || []).map((r) =>
      r.key === key ? { ...r, removed: !(r.removed === true) } : r,
    );
    const row = (this.repeatBuyAssignments || []).find((r) => r.key === key);
    this.repeatBuyLastActionMessage =
      row && row.removed
        ? "1 row marked as remove from add."
        : "1 row restored.";
  }

  async handleModify() {
    this._supersedeStatusRead();
    this.exportQuotePending = false;
    this.isExportMode = false;
    this.isCreate = false;
    this.largeDealRequiredByThreshold = false;
    this.quoteId = this.isQuoteRecordContext ? this.recordId : "";
    this.modifyHierarchyRail = "existing";
    this.modifyProductCountsRail = "existing";
    this.importMethod = "manual";
    this._supersedeCsvRead();
    this.csvImportData = null;
    this.csvFileError = null;
    this.csvSummary = null;
    this.csvFileName = null;
    this.step = STEP_QUOTE_INFO;
    if (this.isQuoteRecordContext && this._quoteContextInitialization) {
      await this._quoteContextInitialization;
    } else if (!this.isQuoteRecordContext) {
      await this.loadQuoteOptions();
    }
    await this.ensureCurrentQuoteOption();
  }

  async loadQuoteOptions() {
    this.quoteOptionsLoading = true;
    this.quoteOptions = [];
    try {
      const list = await getQuotesForModify();
      this.quoteOptions = (list || []).map((o) => ({
        value: o.value,
        label: o.label,
        isLargeDeal: o.isLargeDeal === "true" ? "true" : "false",
      }));
    } catch (e) {
      // eslint-disable-next-line no-console
      console.error("RLM_SetUpQuoteWizard: getQuotesForModify failed", e);
      this.quoteOptions = [];
    }
    this.quoteOptionsLoading = false;
  }

  handleQuoteSelect(event) {
    this._supersedeStatusRead();
    this.quoteId = event.detail.value || "";
    this.detectSelectedQuoteProductSet();
  }

  async detectSelectedQuoteProductSet() {
    if (!this.quoteId) {
      this.productSetMode = PRODUCT_SET_QUANTUMBIT;
      this.quoteProductSetDetectionLoading = false;
      return;
    }
    this.quoteProductSetDetectionLoading = true;
    try {
      const detected = await detectQuoteProductSetMode({
        quoteId: this.quoteId,
      });
      this.productSetMode =
        detected === PRODUCT_SET_SAMPLE
          ? PRODUCT_SET_SAMPLE
          : PRODUCT_SET_QUANTUMBIT;
    } catch (e) {
      // eslint-disable-next-line no-console
      console.error("RLM_SetUpQuoteWizard: detectQuoteProductSetMode failed", e);
      this.productSetMode = PRODUCT_SET_QUANTUMBIT;
    }
    this.quoteProductSetDetectionLoading = false;
  }

  handleNewQuoteNameChange(event) {
    this.newQuoteName = (event.detail?.value || "").trim();
  }

  handleNewQuoteNameInput(event) {
    this.newQuoteName = (event.detail?.value || "").trim();
  }

  handleQuoteNameKeydown(event) {
    if (event.key === "Enter") {
      event.preventDefault();
      event.stopPropagation();
    }
  }

  /** Split CSV text into rows; newlines inside double-quoted fields are not treated as row breaks. */
  _splitCsvLines(str) {
    const result = [];
    let i = 0;
    let inQuote = false;
    let start = 0;
    while (i < str.length) {
      const c = str[i];
      if (c === '"') {
        if (inQuote && i + 1 < str.length && str[i + 1] === '"') {
          i += 2;
          continue;
        }
        inQuote = !inQuote;
        i++;
        continue;
      }
      if (!inQuote && (c === "\n" || c === "\r")) {
        const line = str.slice(start, i).trim();
        if (line.length) result.push(line);
        if (c === "\r" && i + 1 < str.length && str[i + 1] === "\n") i += 2;
        else i += 1;
        start = i;
        continue;
      }
      i++;
    }
    const line = str.slice(start).trim();
    if (line.length) result.push(line);
    return result;
  }

  /** Parse CSV and build hierarchy + line items. Returns { hierarchyJson, csvImportLineItemsJson, summary, error }. */
  parseCsvToImportData(csvText) {
    const out = {
      hierarchyJson: null,
      csvImportLineItemsJson: null,
      summary: { rowCount: 0, groupCount: 0, lineItemCount: 0 },
      error: null,
    };
    if (!csvText || typeof csvText !== "string") {
      out.error = "No file content";
      return out;
    }
    const text = csvText.replace(/^\uFEFF/, "");
    const lines = this._splitCsvLines(text);
    if (lines.length < 2) {
      out.error = "CSV must have header and at least one data row";
      return out;
    }
    const parseRow = (line) => {
      const result = [];
      let i = 0;
      while (i < line.length) {
        if (line[i] === '"') {
          i++;
          let cell = "";
          while (i < line.length) {
            if (line[i] === '"' && line[i + 1] === '"') {
              cell += '"';
              i += 2;
            } else if (line[i] === '"') {
              i++;
              break;
            } else {
              cell += line[i];
              i++;
            }
          }
          result.push(cell);
          if (i < line.length && line[i] === ",") i++;
        } else {
          let cell = "";
          while (i < line.length && line[i] !== ",") cell += line[i++];
          result.push(cell.trim());
          if (i < line.length && line[i] === ",") i++;
        }
      }
      if (line.length > 0 && line[line.length - 1] === ",") result.push("");
      return result;
    };
    const legacyCols = [
      "Group 1",
      "Group 2",
      "Group 3",
      "Group 4",
      "Group 5",
      "Bundle Product",
      "Product",
      "Quantity",
    ];
    const portableCols = [
      "Group 1",
      "Group 2",
      "Group 3",
      "Group 4",
      "Group 5",
      "Bundle Product",
      "Product",
      "Selling Model Type",
      "Pricing Term",
      "Pricing Term Unit",
      "Quantity",
    ];
    // The export adds each line's stored Pricing Term Count as a twelfth column; eleven-column files still import.
    const lengthCols = portableCols.concat("Pricing Term Count");
    const rawFirstLine = lines[0];
    let headerCells = parseRow(rawFirstLine).map((c) => (c || "").trim());
    // Workaround: some CSVs (e.g. Excel with quoted "Bundle Product\t") produce 9 columns with empty [6]; accept and normalize
    let normalizeNineCols = false;
    if (
      headerCells.length === 9 &&
      headerCells[6] === "" &&
      headerCells[7] === "Product" &&
      headerCells[8] === "Quantity"
    ) {
      headerCells = headerCells.slice(0, 6).concat(headerCells.slice(7));
      normalizeNineCols = true;
    }
    const isLegacy =
      headerCells.length === legacyCols.length &&
      !legacyCols.some((name, idx) => headerCells[idx] !== name);
    const hasLength =
      headerCells.length === lengthCols.length &&
      !lengthCols.some((name, idx) => headerCells[idx] !== name);
    const isPortable =
      hasLength ||
      (headerCells.length === portableCols.length &&
        !portableCols.some((name, idx) => headerCells[idx] !== name));
    if (!isLegacy && !isPortable) {
      // User-facing header error (no developer debug dump).
      out.error =
        "Invalid CSV header. Expected either: " +
        legacyCols.join(", ") +
        " — or — " +
        portableCols.join(", ") +
        " — or — " +
        lengthCols.join(", ") +
        ". Got: " +
        headerCells.join(", ") +
        ".";
      return out;
    }
    const portableVersion = hasLength ? 3 : isPortable ? 2 : 1;
    const quantityIndex = isPortable ? 10 : 7;
    if (isPortable) {
      const issues = new Map();
      const addIssue = (message) =>
        issues.set(message, (issues.get(message) || 0) + 1);
      for (let r = 1; r < lines.length; r++) {
        const cells = parseRow(lines[r]);
        if (cells.length !== headerCells.length) {
          addIssue(
            `A row does not contain exactly ${headerCells.length} columns.`,
          );
          continue;
        }
        const groups = cells.slice(0, 5).map((cell) => (cell || "").trim());
        let foundBlank = false;
        groups.forEach((group) => {
          if (!group) foundBlank = true;
          else if (foundBlank)
            addIssue("A group path contains a value after a blank level.");
        });
        const bundleProduct = (cells[5] || "").trim();
        const product = (cells[6] || "").trim();
        const sellingModelType = (cells[7] || "").trim();
        const pricingTerm = (cells[8] || "").trim();
        const pricingTermUnit = (cells[9] || "").trim();
        const quantity = (cells[10] || "").trim();
        const pricingTermCount = hasLength ? (cells[11] || "").trim() : "";
        if (bundleProduct && product) {
          addIssue("A row contains both Bundle Product and Product.");
          continue;
        }
        if (!bundleProduct && !product) {
          if (
            sellingModelType ||
            pricingTerm ||
            pricingTermUnit ||
            quantity ||
            pricingTermCount
          ) {
            addIssue(
              "A group-only row contains selling-model or quantity values.",
            );
          }
          continue;
        }
        if (
          !["OneTime", "Evergreen", "TermDefined"].includes(sellingModelType)
        ) {
          addIssue(
            "Selling Model Type must be OneTime, Evergreen, or TermDefined.",
          );
        }
        if ((pricingTerm && !pricingTermUnit) || (!pricingTerm && pricingTermUnit))
          addIssue("Pricing Term and Pricing Term Unit must be supplied together.");
        if (
          pricingTerm &&
          (!Number.isFinite(Number(pricingTerm)) ||
            !Number.isInteger(Number(pricingTerm)) ||
            Number(pricingTerm) <= 0)
        )
          addIssue("Pricing Term must be a positive whole number when supplied.");
        if (pricingTermCount) {
          if (pricingTermCountText(pricingTermCount) === null)
            addIssue(
              "Pricing Term Count must be a number greater than zero when supplied.",
            );
          else if (sellingModelType !== "TermDefined")
            addIssue("Pricing Term Count applies only to a TermDefined row.");
        }
        const numericQuantity = Number(quantity);
        if (!quantity || !Number.isFinite(numericQuantity) || numericQuantity <= 0)
          addIssue("Quantity must be a positive number.");
      }
      if (issues.size) {
        const messages = Array.from(issues.entries())
          .slice(0, 20)
          .map(
            ([message, count]) =>
              `${message} (${count} row${count === 1 ? "" : "s"})`,
          );
        if (issues.size > messages.length)
          messages.push(
            `Plus ${issues.size - messages.length} additional unique issue(s).`,
          );
        out.error = `Portable CSV validation failed: ${messages.join(" ")}`;
        return out;
      }
    }
    const norm = (s) =>
      (s || "").trim().replace(/\s+/g, "").toLocaleLowerCase();
    // A JSON array keeps each level's bounds, so a "|" inside a group name joins no two levels.
    const pathKeyNorm = (g1, g2, g3, g4, g5) =>
      JSON.stringify([norm(g1), norm(g2), norm(g3), norm(g4), norm(g5)]);
    // A row's five group levels. An expanded file with a blank level between named ones is
    // refused above; an eight-column file skips the blank level under Group 1, as the tree
    // links the levels, so "A,,B" and "A,B" name the same group B.
    const groupLevels = (cells) => {
      const levels = cells.slice(0, 5).map((cell) => (cell || "").trim());
      if (isPortable || !levels[0]) return levels;
      const named = levels.filter(Boolean);
      return named.concat(["", "", "", "", ""]).slice(0, 5);
    };
    const pathOrder = [];
    const pathToPathIndex = new Map();
    /** First spelling seen for each normalized Group 1 — keeps one root label when CSV varies spacing (e.g. Fire Bizz Case vs FireBizz Case). */
    const canonicalG1ByNorm = new Map();
    const lineItems = [];
    let rowCount = 0;
    for (let r = 1; r < lines.length; r++) {
      let cells = parseRow(lines[r]);
      if (normalizeNineCols && cells.length === 9)
        cells = cells.slice(0, 6).concat(cells.slice(7));
      if (cells.length < (isPortable ? 11 : 8)) continue;
      const [g1, g2, g3, g4, g5] = groupLevels(cells);
      const bundleProduct = (cells[5] || "").trim();
      const product = (cells[6] || "").trim();
      if (bundleProduct && product) continue;
      if (g1) {
        const n1 = norm(g1);
        if (!canonicalG1ByNorm.has(n1)) {
          canonicalG1ByNorm.set(n1, g1);
        }
        const key = pathKeyNorm(g1, g2, g3, g4, g5);
        if (!pathToPathIndex.has(key)) {
          pathToPathIndex.set(key, pathOrder.length);
          const g1Stable = canonicalG1ByNorm.get(n1);
          pathOrder.push({ g1: g1Stable || g1, g2, g3, g4, g5 });
        }
      }
      rowCount++;
    }
    const keyToPath = new Map();
    const buildTree = () => {
      const keyToNode = new Map();
      const getOrCreate = (k, name) => {
        if (keyToNode.has(k)) return keyToNode.get(k);
        const node = {
          name: name || JSON.parse(k).find(Boolean) || "Group",
          path: "",
          children: [],
        };
        keyToNode.set(k, node);
        return node;
      };
      pathOrder.forEach((po) => {
        const k1 = pathKeyNorm(po.g1, "", "", "", "");
        const k2 = pathKeyNorm(po.g1, po.g2, "", "", "");
        const k3 = pathKeyNorm(po.g1, po.g2, po.g3, "", "");
        const k4 = pathKeyNorm(po.g1, po.g2, po.g3, po.g4, "");
        const k5 = pathKeyNorm(po.g1, po.g2, po.g3, po.g4, po.g5);
        const name5 =
          [po.g5, po.g4, po.g3, po.g2, po.g1].find(Boolean) || "Group";
        getOrCreate(k1, po.g1 || "Group 1");
        getOrCreate(k2, po.g2 || null);
        getOrCreate(k3, po.g3 || null);
        getOrCreate(k4, po.g4 || null);
        const leaf = getOrCreate(k5, name5);
        const parent4 = po.g4 ? getOrCreate(k4, po.g4) : null;
        const parent3 = po.g3 ? getOrCreate(k3, po.g3) : null;
        const parent2 = po.g2 ? getOrCreate(k2, po.g2) : null;
        const parent1 = getOrCreate(k1, po.g1 || "Group 1");
        if (leaf === parent1) return;
        // Link every named level under the one above it, so a leaf deeper than two levels
        // reaches the root even when its parents have no row of their own.
        const levels = [
          [parent1, po.g1],
          [parent2, po.g2],
          [parent3, po.g3],
          [parent4, po.g4],
          [leaf, po.g5],
        ];
        let above = null;
        levels.forEach(([node, name]) => {
          if (!node || !(name || "").trim()) return;
          if (above && above !== node && above.children.indexOf(node) < 0)
            above.children.push(node);
          above = node;
        });
      });
      const assignPaths = (nodes, prefix) => {
        nodes.forEach((n, i) => {
          n.path = prefix !== "" ? prefix + "-" + i : String(i);
          if (n.children && n.children.length) assignPaths(n.children, n.path);
        });
      };
      const roots = [];
      const seen = new Set();
      pathOrder.forEach((po) => {
        const k1 = pathKeyNorm(po.g1, "", "", "", "");
        if (!seen.has(k1)) {
          seen.add(k1);
          roots.push(keyToNode.get(k1));
        }
      });
      assignPaths(roots, "");
      keyToNode.forEach((node, k) => {
        if (node.children.length === 0 && node.path)
          keyToPath.set(k, node.path);
      });
      return { parents: roots };
    };
    const tree = buildTree();
    // Every group the tree builds, the levels a deeper row implies included.
    const countGroups = (nodes) =>
      (nodes || []).reduce((n, node) => n + 1 + countGroups(node.children), 0);
    const lineItemsWithPath = [];
    const sortOrderByPath = new Map();
    let invalidPlacementCount = 0;
    for (let r = 1; r < lines.length; r++) {
      let cells = parseRow(lines[r]);
      if (normalizeNineCols && cells.length === 9)
        cells = cells.slice(0, 6).concat(cells.slice(7));
      if (cells.length < (isPortable ? 11 : 8)) continue;
      const bundleProduct = (cells[5] || "").trim();
      const product = (cells[6] || "").trim();
      if (bundleProduct && product) continue;
      const productIdentifier = bundleProduct || product;
      if (!productIdentifier) continue;
      const levels = groupLevels(cells);
      let path = null;
      if (levels[0]) {
        const key = pathKeyNorm(...levels);
        path = keyToPath.get(key);
        if (path === undefined) {
          invalidPlacementCount++;
          continue;
        }
      }
      // Rule: if no quantity is provided, treat quantity as 1
      let qty = 1;
      const qtyStr = (cells[quantityIndex] || "").trim();
      if (qtyStr && !isNaN(Number(qtyStr)))
        qty = isPortable
          ? Number(qtyStr)
          : Math.max(1, Math.floor(Number(qtyStr)));
      // A product cell with a trailing ",N" is sent whole: the server takes the part before the
      // comma only when the whole cell names no product, so a product named that way is kept.
      // Keep the file's order inside each group: a batch of a long file restarts nothing.
      const orderKey = path === null ? "" : String(path);
      const sortOrder = (sortOrderByPath.get(orderKey) || 0) + 1;
      sortOrderByPath.set(orderKey, sortOrder);
      const lineItem = { path, productIdentifier, quantity: qty, sortOrder };
      if (isPortable) {
        lineItem.portableVersion = portableVersion;
        lineItem.sellingModelType = (cells[7] || "").trim();
        const pricingTerm = (cells[8] || "").trim();
        lineItem.pricingTerm = pricingTerm ? Number(pricingTerm) : null;
        lineItem.pricingTermUnit = (cells[9] || "").trim() || null;
        const pricingTermCount = hasLength ? (cells[11] || "").trim() : "";
        if (pricingTermCount)
          lineItem.pricingTermCount = pricingTermCountText(pricingTermCount);
        lineItem.rowNumber = r + 1;
      }
      lineItemsWithPath.push(lineItem);
    }
    // Every layout: a product at a group with child groups has no group to go to,
    // and is refused rather than left out of the run, where it would be dropped
    // from the quote without a word.
    if (invalidPlacementCount > 0) {
      out.error =
        (isPortable
          ? "Portable CSV validation failed: "
          : "The CSV cannot be imported: ") +
        "A product row targets a group that also has child groups. " +
        `(${invalidPlacementCount} row${invalidPlacementCount === 1 ? "" : "s"})`;
      return out;
    }
    if (isPortable && lineItemsWithPath.length === 0) {
      out.error =
        "Portable CSV validation failed: The file must contain at least one product row.";
      return out;
    }
    out.hierarchyJson = JSON.stringify(tree);
    out.csvImportLineItemsJson = JSON.stringify(lineItemsWithPath);
    out.summary = {
      rowCount,
      groupCount: countGroups(tree.parents),
      lineItemCount: lineItemsWithPath.length,
      formatVersion: portableVersion,
    };
    return out;
  }

  handleImportMethodChoice(event) {
    this._supersedeStatusRead();
    const choice = event.currentTarget.dataset.choice;
    this.importMethod = choice === "csv" ? "csv" : "manual";
    this._supersedeCsvRead();
    this.csvImportData = null;
    this.csvFileError = null;
    this.csvSummary = null;
    this.csvFileName = null;
  }

  handleCsvFileChange(event) {
    const file = event.target.files && event.target.files[0];
    this.csvFileError = null;
    this.csvSummary = null;
    this._supersedeCsvRead();
    // A read behind Next for the previous file must not run with this one.
    this._supersedeStatusRead();
    this.csvImportData = null;
    this.csvFileName = file ? file.name : null;
    if (!file) return;
    // A later pick, or anything that clears the CSV state, makes this read stale.
    const token = this._csvReadToken;
    const reader = new FileReader();
    reader.onload = async () => {
      if (token !== this._csvReadToken) return;
      const text = reader.result || "";
      const result = this.parseCsvToImportData(text);
      if (result.error) {
        this.csvFileError = result.error;
        return;
      }
      this.loading = true;
      this._csvPreflightToken = token;
      try {
        const rawPreflight = await validatePortableCsvImport({
          csvImportLineItemsJson: result.csvImportLineItemsJson,
          quoteId: this.isCreate ? null : this.quoteId,
          accountId: this.isCreate ? this.actionAccountId : null,
          favoriteDeveloperName: null,
        });
        const preflight =
          typeof rawPreflight === "string"
            ? JSON.parse(rawPreflight)
            : rawPreflight;
        if (token !== this._csvReadToken) return;
        if (!preflight?.success) {
          this.csvFileError =
            preflight?.errorMessage || "The CSV check failed.";
          return;
        }
        this.csvImportData = {
          hierarchyJson: result.hierarchyJson,
          csvImportLineItemsJson: result.csvImportLineItemsJson,
          formatVersion: result.summary?.formatVersion || 1,
          // The cells the server resolves to the sample bundle, which adds more than one line.
          bundleIdentifiers: Array.isArray(preflight.bundleIdentifiers)
            ? preflight.bundleIdentifiers
            : null,
        };
        this.csvSummary = result.summary;
      } catch (error) {
        if (token !== this._csvReadToken) return;
        this.csvFileError =
          error?.body?.message ||
          error?.message ||
          "The CSV check failed.";
      } finally {
        if (this._csvPreflightToken === token) {
          this._csvPreflightToken = null;
          this.loading = false;
        }
      }
    };
    reader.readAsText(file);
  }

  async handleHierarchyNextForCsv() {
    if (!this.csvImportData || !this.csvImportData.hierarchyJson) return;
    this._hierarchyJson = this.csvImportData.hierarchyJson;
    this._productCountsJson = "{}";
    this._csvCurrentLineCount = 0;
    const hasExisting = (this.existingHierarchyFlatList || []).length > 0;
    if (!this.isCreate && hasExisting) {
      this.step = STEP_PRODUCT_COUNTS;
      return;
    }
    if (!this.isCreate && this.skipLargeDealStep) {
      this.largeDeal = true;
      this.step = STEP_CONFIRM;
      return;
    }
    if (!this.isCreate) {
      // No groups, so the Product counts step (and its preview) is skipped:
      // read the quote's current lines to decide on Large Deal here.
      const token = this._statusReadToken;
      try {
        this.hierarchyValidationError = null;
        this.loading = true;
        this._statusReadPending = token;
        this.setupProgressMessage = "Reading current quote status";
        const status = await this.readSetUpQuoteStatus(this.quoteId);
        if (token !== this._statusReadToken) return;
        this._csvCurrentLineCount = status.qliCount || status.lineItemCount || 0;
        this._noteQuoteLineCount(this._csvCurrentLineCount);
      } catch (e) {
        if (token !== this._statusReadToken) return;
        this.hierarchyValidationError =
          e.body?.message || e.message || String(e);
        return;
      } finally {
        if (this._statusReadPending === token) {
          this._statusReadPending = null;
          this.loading = false;
          this.setupProgressMessage = "";
        }
      }
    }
    this.largeDealRequiredByThreshold =
      this.csvDirectEstimatedTotal >= LARGE_DEAL_THRESHOLD;
    this.largeDeal = this.largeDealRequiredByThreshold;
    this.step = STEP_LARGE_DEAL;
  }

  /**
   * A CSV run that skips the Product counts step: the quote's current lines
   * plus the file's lines. Null on every other path.
   */
  get csvDirectEstimatedTotal() {
    const rows = this.csvImportData && this.csvImportData.csvImportLineItemsJson;
    if (!rows) return null;
    if (!this.isCreate && (this.existingHierarchyFlatList || []).length > 0) {
      return null;
    }
    const current = this.isCreate ? 0 : this._csvCurrentLineCount || 0;
    return current + this.getProjectedCsvQliCount(rows);
  }

  async handleQuoteInfoNext() {
    if (this.exportQuotePending) {
      if (!this.quoteId || !this.quoteId.trim()) return;
      this.exportQuotePending = false;
      await this.startExportForQuote(this.quoteId);
      return;
    }
    if (this.isCreate) {
      const el = this.template.querySelector(
        'lightning-input[data-step="quote-name"]',
      );
      if (el) {
        this.newQuoteName = (el.value || "").trim();
      } else {
        this.newQuoteName = (this.newQuoteName || "").trim();
      }
      if (!this.newQuoteName) {
        if (el) {
          el.setCustomValidity("New quote name is required.");
          el.reportValidity();
        }
        return;
      }
      if (el) {
        el.setCustomValidity("");
        el.reportValidity();
      }
      if (this.createMode === "PREVIOUS_QUOTES") {
        const quotesEl = this.template.querySelector(
          'lightning-dual-listbox[name="repeatbuy-quotes"]',
        );
        if (!this.repeatBuyHasQuoteSelection) {
          if (quotesEl) {
            quotesEl.setCustomValidity("Select at least one source quote.");
            quotesEl.reportValidity();
          }
          return;
        }
        if (quotesEl) {
          quotesEl.setCustomValidity("");
          quotesEl.reportValidity();
        }
        const repeatBuyLoaded =
          await this.loadRepeatBuyLinesAndSeedHierarchy();
        if (!repeatBuyLoaded) return;
        if (!this.repeatBuyHasRealGroups) {
          this.step = STEP_ASSIGN_REPEAT;
          return;
        }
      }
      if (this.isFavoriteLikeMode) {
        this.favoriteCurrentLineCount = 0;
        this.favoriteCurrentGroupCount = 0;
        this.largeDealRequiredByThreshold = this.favoriteRequiresLargeDeal;
        this.largeDeal = this.favoriteRequiresLargeDeal;
        this.step = STEP_LARGE_DEAL;
        return;
      }
    } else {
      if (!this.quoteId || !this.quoteId.trim()) return;
      const recipeRail = ["favorite", "productSet"].includes(
        this.modifyHierarchyRail
      )
        ? this.modifyHierarchyRail
        : null;
      this.existingHierarchyLoading = true;
      this.existingHierarchy = null;
      this.groupsToDelete = [];
      this.groupRenames = {};
      this.newSubgroupsUnderExisting = [];
      this._existingGroupCounts = {};
      // The count typed for the previous quote is not the count for this one.
      this.ungroupedProductCount = 0;
      this._knownQuoteLineCount = 0;
      // A preview asked for the previous quote lands neither now nor while this one loads.
      this._retireQuoteLinePreview();
      // A tree read for an earlier Next (another quote) lands on nothing: only the latest read counts.
      const hierarchyRead = (this._hierarchyReadId || 0) + 1;
      this._hierarchyReadId = hierarchyRead;
      let tree;
      try {
        const raw = await getQuoteHierarchy({ quoteId: this.quoteId });
        tree = typeof raw === "string" ? JSON.parse(raw || "{}") : raw || {};
      } catch (e) {
        // eslint-disable-next-line no-console
        console.error("RLM_SetUpQuoteWizard: getQuoteHierarchy failed", e);
        tree = { parents: [] };
      }
      if (hierarchyRead !== this._hierarchyReadId) return;
      this.existingHierarchy = tree;
      this.captureOriginalGroupNamesFromHierarchy();
      this.existingTreeDisplayJson = this.buildExistingGroupsTreeJson();
      this.existingHierarchyLoading = false;
      this.importMethod = recipeRail || "manual";
      this.modifyHierarchyRail = recipeRail || "existing";
      this.modifyProductCountsRail = "existing";
      this._supersedeCsvRead();
      this.csvImportData = null;
      this.csvFileError = null;
      this.csvSummary = null;
      this.csvFileName = null;
    }
    this.step = STEP_HIERARCHY;
  }

  captureOriginalGroupNamesFromHierarchy() {
    this.originalGroupNamesById = {};
    const walk = (nodes) => {
      (nodes || []).forEach((n) => {
        const id = n.id || n.Id;
        if (id) {
          const nm = (n.name || "").trim();
          this.originalGroupNamesById[id] = nm || "Group " + id;
        }
        walk(n.children || []);
      });
    };
    walk((this.existingHierarchy && this.existingHierarchy.parents) || []);
  }

  buildExistingGroupsTreeJson() {
    const parents =
      (this.existingHierarchy && this.existingHierarchy.parents) || [];
    const toDelete = this.groupsToDelete || [];
    const pending = this.newSubgroupsUnderExisting || [];
    const renames = this.groupRenames || {};
    const hideSet = new Set();
    const collectDescendantIds = (nodes) => {
      (nodes || []).forEach((n) => {
        const id = n.id || n.Id;
        if (id) hideSet.add(id);
        collectDescendantIds(n.children || []);
      });
    };
    toDelete.forEach((rootId) => {
      const findAndCollect = (nodes) => {
        if (!nodes) return false;
        for (const n of nodes) {
          if ((n.id || n.Id) === rootId) {
            collectDescendantIds([n]);
            return true;
          }
          if (findAndCollect(n.children)) return true;
        }
        return false;
      };
      findAndCollect(parents);
    });

    const mapPendingSubtree = (parentKey) =>
      pending
        .filter((p) => p.parentGroupId === parentKey)
        .map((p) => ({
          name: p.name,
          tempId: p.tempId,
          lineItemCount: 0,
          children: mapPendingSubtree(p.tempId),
        }));

    const mapServerNode = (n) => {
      const id = n.id || n.Id;
      if (!id || hideSet.has(id)) return null;
      const originalName = n.name || "Group " + id;
      const name = renames[id] !== undefined ? renames[id] : originalName;
      const serverChildren = (n.children || [])
        .map(mapServerNode)
        .filter(Boolean);
      const pendingChildren = mapPendingSubtree(id);
      return {
        name,
        sfId: id,
        lineItemCount: n.lineItemCount != null ? n.lineItemCount : 0,
        children: [...serverChildren, ...pendingChildren],
      };
    };

    const roots = parents.map(mapServerNode).filter(Boolean);
    return JSON.stringify({ parents: roots });
  }

  removePendingSubgroupBranch(tempId) {
    const pending = this.newSubgroupsUnderExisting || [];
    const toRemove = new Set([tempId]);
    let changed = true;
    while (changed) {
      changed = false;
      for (const p of pending) {
        if (toRemove.has(p.parentGroupId) && !toRemove.has(p.tempId)) {
          toRemove.add(p.tempId);
          changed = true;
        }
      }
    }
    this.newSubgroupsUnderExisting = pending.filter(
      (p) => !toRemove.has(p.tempId),
    );
    const counts = { ...(this._existingGroupCounts || {}) };
    toRemove.forEach((key) => delete counts[key]);
    this._existingGroupCounts = counts;
  }

  extractPendingSubgroupsFromTree(nodes) {
    const out = [];
    const walk = (arr, parentKey) => {
      (arr || []).forEach((n) => {
        if (n.tempId && !n.sfId) {
          out.push({
            parentGroupId: parentKey,
            name: n.name,
            tempId: n.tempId,
          });
        }
        walk(n.children || [], n.sfId || n.tempId);
      });
    };
    walk(nodes, null);
    return out;
  }

  applyExistingTreeStateFromJson(jsonStr) {
    if (!jsonStr || typeof jsonStr !== "string") return;
    let tree;
    try {
      tree = JSON.parse(jsonStr);
    } catch {
      return;
    }
    const nextRenames = {};
    const walkR = (nodes) => {
      (nodes || []).forEach((n) => {
        if (n.sfId && this.originalGroupNamesById[n.sfId] !== undefined) {
          const orig = this.originalGroupNamesById[n.sfId];
          const nm = String(n.name || "").trim();
          if (nm && nm !== orig) nextRenames[n.sfId] = nm;
        }
        walkR(n.children || []);
      });
    };
    walkR(tree.parents || []);
    this.groupRenames = nextRenames;
    this.newSubgroupsUnderExisting = this.extractPendingSubgroupsFromTree(
      tree.parents || [],
    );
  }

  syncExistingTreeFromChild() {
    const el = this.template.querySelector(
      'c-rlm-set-up-quote-hierarchy-tree[data-step="existing-hierarchy-tree"]',
    );
    if (!el || this.isCreate) return;
    const json = el.hierarchyJson;
    if (json) this.applyExistingTreeStateFromJson(json);
  }

  handleExistingTreeMutated(event) {
    const json = event.detail && event.detail.hierarchyJson;
    if (json) this.applyExistingTreeStateFromJson(json);
  }

  handleExistingTreeGroupDelete(event) {
    const d = event.detail || {};
    if (d.sfId) {
      const id = d.sfId;
      if (!(this.groupsToDelete || []).includes(id)) {
        this.groupsToDelete = [...(this.groupsToDelete || []), id];
      }
      // A new subgroup under a removed group goes with it, so it is not other work.
      const removed = this.removedGroupIds;
      (this.newSubgroupsUnderExisting || [])
        .filter((p) => removed.has(p.parentGroupId))
        .forEach((p) => this.removePendingSubgroupBranch(p.tempId));
    } else if (d.tempId) {
      this.removePendingSubgroupBranch(d.tempId);
    }
    this.existingTreeDisplayJson = this.buildExistingGroupsTreeJson();
  }

  /** CSV rows go with a run or a preview only from the CSV card or rail. */
  get activeCsvLineItemsJson() {
    return this.importMethod === "csv" &&
      this.csvImportData &&
      this.csvImportData.csvImportLineItemsJson
      ? this.csvImportData.csvImportLineItemsJson
      : null;
  }

  /** The ids of the groups marked for removal and of every group under them. */
  get removedGroupIds() {
    const removed = new Set();
    const marked = new Set(this.groupsToDelete || []);
    const walk = (nodes, underRemoved) => {
      (nodes || []).forEach((n) => {
        const id = n.id || n.Id;
        const gone = underRemoved || marked.has(id);
        if (gone && id) removed.add(id);
        walk(n.children, gone);
      });
    };
    walk(this.existingHierarchy?.parents, false);
    return removed;
  }

  /** Renamed groups that stay, by id, with their new names. */
  groupRenamesToSend() {
    const removed = this.removedGroupIds;
    const out = {};
    const walk = (nodes) => {
      (nodes || []).forEach((n) => {
        const id = n.id || n.Id;
        const orig = n.name || "Group " + id;
        if (
          id &&
          !removed.has(id) &&
          this.groupRenames[id] !== undefined &&
          String(this.groupRenames[id]).trim() !== orig
        )
          out[id] = String(this.groupRenames[id]).trim();
        walk(n.children);
      });
    };
    walk(this.existingHierarchy?.parents);
    return out;
  }

  /**
   * A Run that removes groups does nothing else, so a removal never lands while the rest of the
   * plan is refused. The message when the plan carries other work too; null otherwise.
   */
  get removalRunRefusal() {
    if (this.isCreate || !(this.groupsToDelete || []).length) return null;
    const removed = this.removedGroupIds;
    const counts = this._existingGroupCounts || {};
    const otherWork =
      this.isFavoriteLikeMode ||
      Boolean(this.activeCsvLineItemsJson) ||
      Object.keys(this.groupRenamesToSend()).length > 0 ||
      (this.newSubgroupsUnderExisting || []).length > 0 ||
      this.getProjectedNewGroupCount({ hierarchyJson: this._hierarchyJson }) >
        0 ||
      this.hasPositiveCountsJson(this._productCountsJson) ||
      Number(this.ungroupedProductCount) > 0 ||
      Object.keys(counts).some(
        (key) => !removed.has(key) && Number(counts[key]) > 0,
      );
    return otherWork ? REMOVAL_RUNS_ALONE_MESSAGE : null;
  }

  // Retires any pending CSV read so its result cannot land on a later pick or card.
  _supersedeCsvRead() {
    this._csvReadToken += 1;
    // A preview still in flight, or the one shown, answered for the file just replaced.
    this._retireQuoteLinePreview();
    if (this._csvPreflightToken !== null) {
      this._csvPreflightToken = null;
      this.loading = false;
    }
  }

  // Retires the status read behind Next, and a resumed run's first answer, so
  // neither lands after the seller picked a rail, went Back or changed quote.
  _supersedeStatusRead() {
    this._statusReadToken += 1;
    if (this._statusReadPending !== null) {
      this._statusReadPending = null;
      this.loading = false;
      this.setupProgressMessage = "";
    }
  }

  _clearModifyCsvFileState() {
    this._supersedeCsvRead();
    this.csvImportData = null;
    this.csvFileError = null;
    this.csvSummary = null;
    this.csvFileName = null;
    // A hidden file input keeps its file, so picking it again fires no change.
    const inputs = this.template
      ? this.template.querySelectorAll('input[type="file"]')
      : [];
    inputs.forEach((input) => {
      input.value = "";
    });
  }

  _readHierarchyEditSnapshot() {
    const el = this.template.querySelector(
      'c-rlm-set-up-quote-hierarchy-tree[data-step="hierarchy-edit"]',
    );
    if (!el) {
      return { tree: '{"parents":[]}', counts: "{}" };
    }
    const tree =
      typeof el.getLiveHierarchyJson === "function"
        ? el.getLiveHierarchyJson()
        : el.hierarchyJson || '{"parents":[]}';
    const counts =
      typeof el.getLiveProductCountsJson === "function"
        ? el.getLiveProductCountsJson()
        : el.productCountsJson || "{}";
    return {
      tree: tree != null && tree !== "" ? tree : '{"parents":[]}',
      counts: counts != null && counts !== "" ? counts : "{}",
    };
  }

  handleModifyRailSelect(event) {
    const rail =
      event.currentTarget && event.currentTarget.dataset
        ? event.currentTarget.dataset.rail
        : null;
    if (!rail) return;
    this._supersedeStatusRead();
    const prev = this.modifyHierarchyRail;
    if (rail !== prev) {
      // Each rail's Next works out again whether Large Deal is required.
      this.largeDealRequiredByThreshold = false;
      this.largeDeal = false;
      this.hierarchyValidationError = null;
    }
    if (prev === "manual" && rail !== "manual") {
      const { tree } = this._readHierarchyEditSnapshot();
      this._hierarchyJson = tree;
    }
    if (rail !== prev && (prev === "csv" || rail === "csv")) {
      // A file read on the CSV rail must not ride along on another rail's run.
      this._clearModifyCsvFileState();
    }
    if (rail === "manual") {
      this.importMethod = "manual";
    } else if (rail === "csv") {
      this.importMethod = "csv";
    } else if (rail === "favorite") {
      this.importMethod = "favorite";
    } else if (rail === "productSet") {
      this.importMethod = "productSet";
    } else if (rail === "existing") {
      this.importMethod = "manual";
    }
    this.modifyHierarchyRail = rail;
  }

  async handleHierarchyNext() {
    if (this.isFavoriteLikeMode) {
      if (!this.favoriteCountIsValid) return;
      const token = this._statusReadToken;
      try {
        this.hierarchyValidationError = null;
        this.loading = true;
        this._statusReadPending = token;
        this.setupProgressMessage = "Reading current quote status";
        const status = this.isCreate
          ? { qliCount: 0, groupCount: 0 }
          : await this.readSetUpQuoteStatus(this.quoteId);
        if (token !== this._statusReadToken) return;
        this.favoriteCurrentLineCount =
          status.qliCount || status.lineItemCount || 0;
        if (!this.isCreate) this._noteQuoteLineCount(this.favoriteCurrentLineCount);
        this.favoriteCurrentGroupCount = status.groupCount || 0;
        this.largeDealRequiredByThreshold = this.favoriteRequiresLargeDeal;
        this.largeDeal =
          this.favoriteRequiresLargeDeal || this.skipLargeDealStep;
        this.step = this.skipLargeDealStep
          ? STEP_CONFIRM
          : STEP_LARGE_DEAL;
      } catch (e) {
        if (token !== this._statusReadToken) return;
        this.hierarchyValidationError =
          e.body?.message || e.message || String(e);
      } finally {
        if (this._statusReadPending === token) {
          this._statusReadPending = null;
          this.loading = false;
          this.setupProgressMessage = "";
        }
      }
      return;
    }
    if (!this.isCreate) {
      this.syncExistingTreeFromChild();
    }
    if (this.importMethod === "csv") {
      await this.handleHierarchyNextForCsv();
      return;
    }
    const { tree, counts } = this._readHierarchyEditSnapshot();
    const parents = (() => {
      try {
        return JSON.parse(tree).parents || [];
      } catch {
        return [];
      }
    })();
    if (this.isCreate && !this.isCreatePreviousMode && !parents.length) {
      this.hierarchyValidationError = null;
      this._hierarchyJson = '{"parents":[]}';
      this._productCountsJson = "{}";
      this.step = STEP_PRODUCT_COUNTS;
      return;
    }
    let resolvedTree = tree;
    let mergedAssignments = null;
    if (this.isCreatePreviousMode) {
      // The tree on the page is what is written: the seller's renames and new
      // groups are kept, and Back shows this same tree again.
      if (this.repeatBuyDuplicateResolutionMode === "MERGE") {
        const merged = this.mergeDuplicateTopLevelGroups(resolvedTree);
        resolvedTree = merged.tree;
        mergedAssignments = merged.assignments;
      } else if (this.repeatBuyDuplicateResolutionMode === "RENAME") {
        resolvedTree = this.renameDuplicateGroups(resolvedTree);
      }
    }
    const dup = this.findDuplicateGroupName(resolvedTree);
    if (dup) {
      this.hierarchyValidationError = `Duplicate group name is not allowed: ${dup}`;
      return;
    }
    this.hierarchyValidationError = null;
    // The lines take the merged paths only with the tree they belong to, so a
    // refused Next leaves them matching the tree still on the page.
    if (mergedAssignments) this.repeatBuyAssignments = mergedAssignments;
    // A target chosen on Assign may name a group the merge or rename moved.
    this.repeatBuyBulkTargetPath = "";
    this._hierarchyJson = resolvedTree;
    this._productCountsJson = counts;
    this.step = this.isCreatePreviousMode
      ? STEP_ASSIGN_REPEAT
      : STEP_PRODUCT_COUNTS;
  }

  handleRepeatBuyDuplicateResolutionChange(event) {
    this.repeatBuyDuplicateResolutionMode = event.detail?.value || "MERGE";
  }

  findDuplicateGroupName(treeJson) {
    try {
      const tree =
        typeof treeJson === "string"
          ? JSON.parse(treeJson || "{}")
          : treeJson || {};
      const seen = new Set();
      let dup = null;
      const walk = (nodes) => {
        (nodes || []).forEach((n) => {
          const nm = String(n.name || "")
            .trim()
            .toLowerCase();
          if (nm) {
            if (seen.has(nm) && dup == null) dup = n.name;
            seen.add(nm);
          }
          walk(n.children || []);
        });
      };
      walk(tree.parents || []);
      return dup;
    } catch {
      return null;
    }
  }

  renameDuplicateGroups(treeJson) {
    try {
      const tree =
        typeof treeJson === "string"
          ? JSON.parse(treeJson || "{}")
          : treeJson || {};
      const seen = new Map();
      const walk = (nodes) => {
        (nodes || []).forEach((n) => {
          const raw = String(n.name || "").trim();
          const key = raw.toLowerCase();
          if (key) {
            const c = seen.get(key) || 0;
            if (c > 0) n.name = `${raw} (${c + 1})`;
            seen.set(key, c + 1);
          }
          walk(n.children || []);
        });
      };
      walk(tree.parents || []);
      return JSON.stringify(tree);
    } catch {
      return treeJson;
    }
  }

  /**
   * Takes the tree as a JSON string. Returns the merged tree and the lines
   * with their paths remapped; changes neither.
   */
  mergeDuplicateTopLevelGroups(treeJson) {
    try {
      const tree =
        typeof treeJson === "string"
          ? JSON.parse(treeJson || "{}")
          : treeJson || {};
      const parents = tree.parents || [];
      const merged = [];
      const byName = new Map();
      const remap = new Map();
      parents.forEach((p, idx) => {
        const nm = String(p.name || "").trim();
        const key = nm.toLowerCase();
        if (!byName.has(key)) {
          const clone = { ...p, children: [...(p.children || [])] };
          byName.set(key, merged.length);
          merged.push(clone);
        } else {
          const keepIdx = byName.get(key);
          const keep = merged[keepIdx];
          keep.children = [...(keep.children || []), ...(p.children || [])];
        }
        remap.set(String(p.path ?? idx), String(byName.get(key)));
      });
      // Every group is numbered again by its place, and each old path is mapped
      // to its new one, so a line's path still names its group after the merge.
      const renumber = (nodes, parentPath) =>
        (nodes || []).map((n, i) => {
          const path = parentPath ? parentPath + "-" + i : String(i);
          if (parentPath && n.path != null && n.path !== "") {
            remap.set(String(n.path), path);
          }
          return { ...n, path, children: renumber(n.children, path) };
        });
      tree.parents = renumber(merged, "");
      const remapPath = (path) => {
        const s = String(path || "");
        if (!s) return s;
        return remap.has(s) ? remap.get(s) : s;
      };
      const assignments = (this.repeatBuyAssignments || []).map((r) => ({
        ...r,
        sourcePath: remapPath(r.sourcePath),
        targetPath: remapPath(r.targetPath),
      }));
      return { tree: JSON.stringify(tree), assignments };
    } catch {
      return { tree: treeJson, assignments: null };
    }
  }

  handleModifyProductCountsRailSelect(event) {
    const rail =
      event.currentTarget && event.currentTarget.dataset
        ? event.currentTarget.dataset.rail
        : null;
    if (rail === "existing" || rail === "manual")
      this.modifyProductCountsRail = rail;
    this.scheduleQuoteLinePreviewRefresh();
  }

  get showQuoteLinePreviewBanner() {
    return (
      (this.step === STEP_PRODUCT_COUNTS || this.step === STEP_CONFIRM) &&
      !this.isFavoriteLikeMode &&
      !this.loading
    );
  }

  /** Loading / error only; success uses the four-line simplified summary below. */
  get quoteLinePreviewShowStatusLine() {
    const p = this.quoteLinePreview;
    return !p || !!p.error;
  }

  get quoteLinePreviewStatusLine() {
    const p = this.quoteLinePreview;
    if (!p) {
      return "Calculating quote line estimate…";
    }
    if (p.error) {
      return p.error;
    }
    return "";
  }

  /**
   * The request inputs a reply answers, without the file's rows: the file is compared by
   * identity (csvKey), so a large file is not serialized again on every render.
   */
  _quoteLinePreviewInputsKey(payload) {
    return JSON.stringify({ ...payload, csvImportLineItemsJson: null });
  }

  /**
   * The reply answers the file now chosen and every other input now set (a reply for an earlier
   * file, or for counts, deletes or groups since changed, is not used).
   */
  _previewAnswersCurrentInputs(preview) {
    return (
      !!preview &&
      preview.csvKey === this.activeCsvLineItemsJson &&
      preview.inputsKey ===
        this._quoteLinePreviewInputsKey(this._quoteLinePreviewPayloadFromState())
    );
  }

  get quoteLinePreviewConfigurationWarning() {
    const p = this.quoteLinePreview;
    if (!this._previewAnswersCurrentInputs(p)) return null;
    // Advice only: Run is not held for a failed check, but the seller is told it did not run.
    if (p.error && p.csvKey) {
      return "The file's products could not be checked for a choice with no default, so no advice is shown.";
    }
    return p.configurationWarning || null;
  }

  /**
   * On Confirm, no reply yet for the inputs now set: Run waits for it. That reply carries the
   * advice for a file and, on a modification, the total that decides Large Deal.
   */
  get quoteAdvicePending() {
    return (
      this.step === STEP_CONFIRM &&
      !this.isFavoriteLikeMode &&
      (!!this.activeCsvLineItemsJson || !this.isCreate) &&
      !this._previewAnswersCurrentInputs(this.quoteLinePreview)
    );
  }

  get runDisabled() {
    return !!this.loading || this.quoteAdvicePending;
  }

  get quoteLinePreviewBreakdownVisible() {
    const p = this.quoteLinePreview;
    return !!(p && !p.error);
  }

  get quoteLinePreviewCurrentTotal() {
    const p = this.quoteLinePreview;
    return p && !p.error ? p.currentTotal : 0;
  }

  /**
   * The quote's lines before this run, for a decision made without a preview that answers the
   * inputs: the shown preview's current total when it has no error; otherwise the larger of the
   * last count read for this quote (a preview reply, including one with an error, or a status
   * read) and the lines the hierarchy read counted. Not 0 for a quote that holds lines.
   */
  get existingQuoteLineCountForEstimate() {
    const p = this.quoteLinePreview;
    if (p && !p.error && p.currentTotal != null) return p.currentTotal;
    const known =
      this._knownQuoteLineCountQuoteId === this.quoteId
        ? this._knownQuoteLineCount || 0
        : 0;
    return Math.max(
      known,
      p && p.currentTotal ? p.currentTotal : 0,
      this._existingHierarchyLineCount(),
    );
  }

  /** The quote's lines as the hierarchy read them: those in its groups and those outside any group. */
  _existingHierarchyLineCount() {
    let total = Number(this.existingHierarchy && this.existingHierarchy.ungroupedLineItemCount) || 0;
    const walk = (nodes) => {
      (nodes || []).forEach((node) => {
        total += Number(node.lineItemCount) || 0;
        walk(node.children);
      });
    };
    walk((this.existingHierarchy && this.existingHierarchy.parents) || []);
    return total;
  }

  /** Keeps the last line count read for a quote, with the quote it was read for. */
  _noteQuoteLineCount(count, quoteId = this.quoteId) {
    const n = Number(count);
    if (!Number.isFinite(n) || n < 0) return;
    this._knownQuoteLineCount = n;
    this._knownQuoteLineCountQuoteId = quoteId;
  }

  /** Retires the preview shown and any still in flight, so neither answers what comes next. */
  _retireQuoteLinePreview() {
    this._previewRequestId += 1;
    this._previewPendingJson = null;
    this.quoteLinePreview = null;
  }

  /**
   * A reply is kept only when it answers the latest request and that request's inputs (quote,
   * counts, deletes, groups) are still the ones set; any other is discarded unused.
   */
  _previewReplyIsCurrent(requestId, inputsKey) {
    if (requestId !== this._previewRequestId) return false;
    if (
      inputsKey ===
      this._quoteLinePreviewInputsKey(this._quoteLinePreviewPayloadFromState())
    ) {
      return true;
    }
    // The inputs moved on before any newer ask: the next ask must be sent, not wait on this one.
    this._previewPendingJson = null;
    return false;
  }

  get quoteLinePreviewProjectedTotal() {
    const p = this.quoteLinePreview;
    const total = p && !p.error ? p.projectedTotal : 0;
    if (!this.isCreatePreviousMode) return total;
    return total + this.quoteLinePreviewRepeatAdds;
  }

  get quoteLinePreviewNewGroupsAdds() {
    const p = this.quoteLinePreview;
    return p && !p.error ? p.newLinesFromHierarchy : 0;
  }

  get quoteLinePreviewRepeatAdds() {
    if (!this.isCreatePreviousMode) return 0;
    return this.repeatBuyStats.projectedRowsToAdd;
  }

  /** Sum of demo counts entered on the Existing groups tab (additive view; not net vs on-quote). */
  get quoteLinePreviewExistingAddsSum() {
    return this._sumDemoCountsMap(this._existingGroupCounts);
  }

  _sumDemoCountsMap(obj) {
    if (!obj || typeof obj !== "object") {
      return 0;
    }
    let sum = 0;
    Object.keys(obj).forEach((k) => {
      const v = obj[k];
      const n = typeof v === "number" ? v : parseInt(v, 10);
      if (Number.isFinite(n) && n >= 0) {
        sum += n;
      }
    });
    return sum;
  }

  get quoteLinePreviewSimplifiedFootnote() {
    const p = this.quoteLinePreview;
    let base =
      "Estimated total after Run is the authoritative number. Existing-group entries are additive; explicit group deletes, CSV rows, and new groups are also included. Tree roll-up is not a quote total.";
    if (p && !p.error && p.linesRemovedFromDeletes > 0) {
      base +=
        " About ~" +
        p.linesRemovedFromDeletes +
        " row(s) are removed because groups are marked for delete.";
    }
    return base;
  }

  get quoteLinePreviewBannerClass() {
    const p = this.quoteLinePreview;
    if (p && p.error)
      return "quote-line-preview-banner quote-line-preview-banner_error";
    return "quote-line-preview-banner";
  }

  /** Footer under product-count trees (modify): entire quote, not subtree-only roll-up. */
  get quoteLinePreviewTreeGrandSummary() {
    if (this.isCreate) {
      return undefined;
    }
    if (this.step !== STEP_PRODUCT_COUNTS && this.step !== STEP_CONFIRM) {
      return undefined;
    }
    const p = this.quoteLinePreview;
    if (!p) {
      return "Combined total (entire quote): calculating…";
    }
    if (p.error) {
      return "Combined total (entire quote): " + p.error;
    }
    return (
      "Full quote (same as gray box): " +
      p.currentTotal +
      " rows now → " +
      p.projectedTotal +
      " estimated after Run. Tree roll-up is only for this section’s hierarchy, not total quote lines."
    );
  }

  renderedCallback() {
    this.tryInitializeQuoteRecordContext();
    if (this._lastFocusedStep !== this.step) {
      this._lastFocusedStep = this.step;
      const stepToFocus = this.step;
      const focusCurrentStep = () => {
        if (this.step !== stepToFocus) return;
        const focusTarget =
          this.template.querySelector("[data-initial-focus]") ||
          this.template.querySelector("[data-step-heading]");
        if (focusTarget) focusTarget.focus();
      };
      window.clearTimeout(this._stepFocusTimer);
      focusCurrentStep();
      if (stepToFocus === STEP_CREATE_OR_MODIFY) {
        this._stepFocusTimer = window.setTimeout(focusCurrentStep, 400);
      }
    }
    if (
      !this.isFavoriteLikeMode &&
      (this.step === STEP_PRODUCT_COUNTS || this.step === STEP_CONFIRM)
    ) {
      this.scheduleQuoteLinePreviewRefresh();
    }
  }

  handleModalKeydown(event) {
    if (event.key === "Escape") {
      const ownsEscape = event.target?.closest?.(
        "lightning-combobox, lightning-dual-listbox",
      );
      if (ownsEscape) return;
      event.stopPropagation();
      this.handleClose();
      return;
    }
    if (event.key !== "Tab") return;
    const focusableSelector = [
      "a[href]",
      "button:not([disabled])",
      "input:not([disabled])",
      "select:not([disabled])",
      "textarea:not([disabled])",
      '[tabindex]:not([tabindex="-1"])',
      "lightning-button:not([disabled])",
      "lightning-button-icon:not([disabled])",
      "lightning-input:not([disabled])",
      "lightning-combobox:not([disabled])",
      "lightning-textarea:not([disabled])",
    ].join(", ");
    const focusable = [
      ...this.template.querySelectorAll(focusableSelector),
    ].filter(
      (element) => element.disabled !== true && element.offsetParent !== null,
    );
    if (focusable.length === 0) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    const active = this.template.activeElement;
    if (
      event.shiftKey &&
      (active === first || active?.matches("[data-step-heading]"))
    ) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  }

  async initializeQuoteRecordContext() {
    this.isCreate = false;
    this.quoteId = this.recordId;
    this.importMethod = "manual";
    this.modifyHierarchyRail = "existing";
    this.modifyProductCountsRail = "existing";
    await this.loadQuoteOptions();
    await this.ensureCurrentQuoteOption();
  }

  async ensureCurrentQuoteOption() {
    if (!this.isQuoteRecordContext || !this.recordId) return;
    if (!(this.quoteOptions || []).some((option) => option.value === this.quoteId)) {
      let currentQuoteIsLargeDeal = false;
      try {
        const status = await this.readSetUpQuoteStatus(this.quoteId);
        currentQuoteIsLargeDeal = status?.isLargeDeal === true;
      } catch {
        // The normal Next action reports authoritative quote-status failures.
      }
      this.quoteOptions = [
        {
          value: this.quoteId,
          label: "Current quote",
          isLargeDeal: currentQuoteIsLargeDeal ? "true" : "false",
        },
        ...(this.quoteOptions || []),
      ];
    }
  }

  scheduleQuoteLinePreviewRefresh() {
    if (this.step !== STEP_PRODUCT_COUNTS && this.step !== STEP_CONFIRM) {
      return;
    }
    window.clearTimeout(this._quoteLinePreviewTimer);
    this._quoteLinePreviewTimer = window.setTimeout(() => {
      this._quoteLinePreviewTimer = null;
      this.refreshQuoteLinePreview();
    }, 320);
  }

  handleQuoteLinePreviewSync() {
    this.syncWizardCountsForLinePreview();
    this.scheduleQuoteLinePreviewRefresh();
  }

  handleCreateProductCountChange() {
    this.syncWizardCountsForLinePreview();
    this.scheduleQuoteLinePreviewRefresh();
  }

  handleUngroupedProductCountChange(event) {
    const val = parseInt(event.target.value, 10);
    this.ungroupedProductCount = Number.isFinite(val) && val > 0 ? val : 0;
    this.scheduleQuoteLinePreviewRefresh();
  }

  handleProductSetModeChange(event) {
    this.productSetMode =
      event.detail?.value === PRODUCT_SET_SAMPLE
        ? PRODUCT_SET_SAMPLE
        : PRODUCT_SET_QUANTUMBIT;
    this.scheduleQuoteLinePreviewRefresh();
  }

  syncWizardCountsForLinePreview() {
    if (
      this.step === STEP_PRODUCT_COUNTS &&
      !this.isCreate &&
      this.hasProductCountsStep
    ) {
      const existingEl = this.template.querySelector(
        'c-rlm-set-up-quote-hierarchy-tree[data-step="product-counts-existing"]',
      );
      const newEl = this.template.querySelector(
        'c-rlm-set-up-quote-hierarchy-tree[data-step="product-counts-new-manual"]',
      );
      if (existingEl && existingEl.productCountsJson) {
        try {
          const counts = JSON.parse(existingEl.productCountsJson);
          // Equal counts keep the object: a new one renders the page, which asks again.
          if (
            JSON.stringify(counts) !==
            JSON.stringify(this._existingGroupCounts || {})
          ) {
            this._existingGroupCounts = counts;
          }
        } catch {
          /* keep */
        }
      }
      if (this.importMethod !== "csv" && newEl && newEl.productCountsJson) {
        try {
          this._productCountsJson = newEl.productCountsJson;
        } catch {
          /* keep */
        }
      }
    }
    if (
      this.step === STEP_PRODUCT_COUNTS &&
      this.isCreate &&
      this.hasProductCountsStep
    ) {
      const pathCounts = {};
      this.template
        .querySelectorAll('lightning-input[data-step="product-count"]')
        .forEach((input) => {
          const key = input.dataset.groupKey;
          const keyType = input.dataset.keyType;
          const val = parseInt(input.value, 10);
          const count = isNaN(val) ? 0 : val;
          if (key == null) return;
          if (keyType === "newTree") {
            pathCounts[key] = count;
          }
        });
      this._productCountsJson = JSON.stringify(pathCounts);
    }
  }

  buildQuoteLinePreviewPayload() {
    if (!this.isCreate) {
      this.syncExistingTreeFromChild();
    }
    return this._quoteLinePreviewPayloadFromState();
  }

  /** The preview request for the state as it is, read without syncing from the page. */
  _quoteLinePreviewPayloadFromState() {
    let existingGroupCountsJson = null;
    if (!this.isCreate) {
      const counts = this._existingGroupCounts || {};
      if (Object.keys(counts).length) {
        existingGroupCountsJson = JSON.stringify(counts);
      }
    }
    return {
      isCreate: this.isCreate,
      quoteId: this.isCreate ? null : this.quoteId,
      groupsToDeleteJson:
        this.isCreate || !(this.groupsToDelete && this.groupsToDelete.length)
          ? null
          : JSON.stringify(this.groupsToDelete),
      existingGroupCountsJson,
      hierarchyJson: this._hierarchyJson || null,
      productCountsJson: this._productCountsJson || "{}",
      ungroupedProductCount: this.ungroupedProductCount || 0,
      productSetMode: this.effectiveProductSetMode,
      csvImportLineItemsJson: this.activeCsvLineItemsJson,
    };
  }

  async refreshQuoteLinePreview() {
    if (this.step !== STEP_PRODUCT_COUNTS && this.step !== STEP_CONFIRM) {
      return;
    }
    if (!this.isCreate && (!this.quoteId || !String(this.quoteId).trim())) {
      this.quoteLinePreview = null;
      return;
    }
    let requestId = null;
    const csvKey = this.activeCsvLineItemsJson;
    let inputsKey = null;
    try {
      this.syncWizardCountsForLinePreview();
      const payload = this.buildQuoteLinePreviewPayload();
      inputsKey = this._quoteLinePreviewInputsKey(payload);
      const previewJson = JSON.stringify(payload);
      // The same inputs are already asked about: that reply answers this ask too, so a reply
      // slower than the wait between asks is not retired by an identical one.
      if (previewJson === this._previewPendingJson) return;
      requestId = this._previewRequestId += 1;
      this._previewPendingJson = previewJson;
      const res = await previewQuoteLineCounts({ previewJson });
      if (!this._previewReplyIsCurrent(requestId, inputsKey)) return;
      this._previewPendingJson = null;
      const o = typeof res === "string" ? JSON.parse(res) : res;
      // An error reply can still carry the quote's count; one that could not read it says 0.
      if (!this.isCreate && o.currentTotal != null && (!o.error || o.currentTotal > 0)) {
        this._noteQuoteLineCount(o.currentTotal, payload.quoteId);
      }
      this._keepQuoteLinePreview({
        csvKey,
        inputsKey,
        currentTotal: o.currentTotal != null ? o.currentTotal : 0,
        projectedTotal: o.projectedTotal != null ? o.projectedTotal : 0,
        linesRemovedFromDeletes:
          o.linesRemovedFromDeletes != null ? o.linesRemovedFromDeletes : 0,
        netExistingGroupDelta:
          o.netExistingGroupDelta != null ? o.netExistingGroupDelta : 0,
        newLinesFromHierarchy:
          o.newLinesFromHierarchy != null ? o.newLinesFromHierarchy : 0,
        error: o.error || null,
        configurationWarning: o.configurationWarning || null,
      });
      this._applyPreviewToLargeDealRequirement();
    } catch (e) {
      if (requestId === null) {
        // Building the request failed: retire any reply still pending for older inputs.
        this._previewRequestId += 1;
        // The failure answers the inputs now set, so Run is not held for it.
        if (inputsKey === null) {
          try {
            inputsKey = this._quoteLinePreviewInputsKey(
              this._quoteLinePreviewPayloadFromState(),
            );
          } catch {
            inputsKey = null;
          }
        }
      } else if (!this._previewReplyIsCurrent(requestId, inputsKey)) {
        return;
      }
      this._previewPendingJson = null;
      // eslint-disable-next-line no-console
      console.error("RLM_SetUpQuoteWizard: previewQuoteLineCounts failed", e);
      this._keepQuoteLinePreview({
        csvKey,
        inputsKey,
        currentTotal: 0,
        projectedTotal: 0,
        linesRemovedFromDeletes: 0,
        netExistingGroupDelta: 0,
        newLinesFromHierarchy: 0,
        error:
          e.body && e.body.message
            ? e.body.message
            : e.message || "Quote line preview failed",
      });
      // The failure answers the inputs, so Run is not held: decide Large Deal from the
      // quote's known lines instead.
      this._applyPreviewToLargeDealRequirement();
    }
  }

  /**
   * A modification decides Large Deal on Product counts Next, from this preview only when it
   * answered the inputs then set and from the local estimate otherwise. A later reply for the
   * inputs now set that reaches the threshold makes Large Deal required before Run.
   */
  _applyPreviewToLargeDealRequirement() {
    if (
      this.isCreate ||
      this.isFavoriteLikeMode ||
      (this.step !== STEP_LARGE_DEAL && this.step !== STEP_CONFIRM) ||
      this.csvDirectEstimatedTotal !== null ||
      this.largeDealRequiredByThreshold
    ) {
      return;
    }
    if (this.computeLargeDealRequiredSnapshot()) {
      this.largeDealRequiredByThreshold = true;
      this.largeDeal = true;
    }
  }

  // A reply equal to the one shown changes nothing, so an idle Confirm does not render again
  // and ask again.
  _keepQuoteLinePreview(next) {
    const shown = this.quoteLinePreview;
    const same =
      !!shown &&
      Object.keys(next).every((key) => shown[key] === next[key]) &&
      Object.keys(shown).every((key) => key in next);
    if (!same) this.quoteLinePreview = next;
  }

  handleProductCountsNext() {
    let existingCounts = {};
    let pathCounts = {};
    const ungroupedInput = this.template.querySelector(
      'lightning-input[data-step="ungrouped-product-count"]',
    );
    if (ungroupedInput) {
      const ungroupedValue = parseInt(ungroupedInput.value, 10);
      this.ungroupedProductCount =
        Number.isFinite(ungroupedValue) && ungroupedValue > 0
          ? ungroupedValue
          : 0;
    } else if (
      this.isCreate ||
      this.importMethod === "csv" ||
      this.isCreatePreviousMode
    ) {
      // No box on this step: no count for the quote. On a modification the box
      // is off the page only while the new groups section is shown, and the
      // count typed on the existing groups section is kept.
      this.ungroupedProductCount = 0;
    }
    if (!this.isCreate) {
      const existingEl = this.template.querySelector(
        'c-rlm-set-up-quote-hierarchy-tree[data-step="product-counts-existing"]',
      );
      const newEl = this.template.querySelector(
        'c-rlm-set-up-quote-hierarchy-tree[data-step="product-counts-new-manual"]',
      );
      if (existingEl) {
        try {
          existingCounts = JSON.parse(existingEl.productCountsJson || "{}");
        } catch {
          existingCounts = {};
        }
      } else {
        existingCounts = { ...(this._existingGroupCounts || {}) };
      }
      if (this.importMethod !== "csv" && newEl) {
        try {
          pathCounts = JSON.parse(newEl.productCountsJson || "{}");
        } catch {
          pathCounts = {};
        }
      } else {
        pathCounts = {};
      }
    } else {
      this.template
        .querySelectorAll('lightning-input[data-step="product-count"]')
        .forEach((input) => {
          const key = input.dataset.groupKey;
          const keyType = input.dataset.keyType;
          const val = parseInt(input.value, 10);
          const count = isNaN(val) ? 0 : val;
          if (key == null) return;
          if (keyType === "existing") existingCounts[key] = count;
          else pathCounts[key] = count;
        });
    }
    this._existingGroupCounts = existingCounts;
    this._productCountsJson = JSON.stringify(pathCounts);
    this.largeDealRequiredByThreshold = this.computeLargeDealRequiredSnapshot();
    // >= threshold => force Large Deal selected; below threshold => clear.
    this.largeDeal = this.largeDealRequiredByThreshold;
    if (this.skipLargeDealStep) {
      this.largeDeal = true;
      this.step = STEP_CONFIRM;
    } else {
      this.step = STEP_LARGE_DEAL;
    }
  }

  handleAssignRepeatNext() {
    if (this.repeatBuyUnpricedLines.length) return;
    this.step = STEP_PRODUCT_COUNTS;
  }

  handleLargeDealNext() {
    const el = this.template.querySelector(
      'lightning-input[data-step="large-deal"]',
    );
    this.largeDeal = this.isLargeDealRequired ? true : el ? el.checked : false;
    this.step = STEP_CONFIRM;
  }

  handleBack() {
    this._supersedeStatusRead();
    // Back during a repeat-buy load drops that load's result.
    this.supersedeRepeatBuyLoad();
    this.repeatBuyLinesLoading = false;
    this.exportQuotePending = false;
    if (this.isFavoriteLikeMode && this.step === STEP_CONFIRM) {
      this.step = this.skipLargeDealStep ? STEP_HIERARCHY : STEP_LARGE_DEAL;
      return;
    }
    if (this.isFavoriteLikeMode && this.step === STEP_LARGE_DEAL) {
      this.step = this.isCreate ? STEP_QUOTE_INFO : STEP_HIERARCHY;
      return;
    }
    if (this.step === STEP_CONFIRM) {
      if (this.skipLargeDealStep) {
        this.step = this.skipProductCountsStepEntirely
          ? STEP_HIERARCHY
          : STEP_PRODUCT_COUNTS;
      } else {
        this.step = STEP_LARGE_DEAL;
      }
    } else if (this.step === STEP_LARGE_DEAL) {
      this.step = this.skipProductCountsStepEntirely
        ? STEP_HIERARCHY
        : STEP_PRODUCT_COUNTS;
    } else if (this.step === STEP_PRODUCT_COUNTS) {
      this.step = this.isCreatePreviousMode
        ? STEP_ASSIGN_REPEAT
        : STEP_HIERARCHY;
    } else if (this.step === STEP_ASSIGN_REPEAT) {
      this.step = this.repeatBuyHasRealGroups
        ? STEP_HIERARCHY
        : STEP_QUOTE_INFO;
    } else if (this.step > STEP_CREATE_OR_MODIFY) {
      this.step--;
    }
  }

  handleCancel() {
    this.handleClose();
  }

  resetWizardState() {
    this._exportSessionId += 1;
    window.clearTimeout(this._exportPollTimer);
    window.clearInterval(this._exportClockTimer);
    this._exportPollTimer = null;
    this._exportClockTimer = null;
    this.step = STEP_CREATE_OR_MODIFY;
    this.isCreate = true;
    this.isExportMode = false;
    this.exportQuotePending = false;
    this.newQuoteName = "";
    this.quoteId = "";
    this.largeDeal = false;
    this.largeDealRequiredByThreshold = false;
    this.favoriteDeveloperName = DEFAULT_FAVORITE;
    this.pcmProductSetDeveloperName =
      this.pcmProductSetOptions[0]?.value || "";
    this.favoriteCount = null;
    this.favoriteCurrentLineCount = 0;
    this.favoriteCurrentGroupCount = 0;
    this.result = null;
    this.loading = false;
    this.setupProgressMessage = "";
    this.exportStatus = null;
    this.exportPollCount = 0;
    this.exportStatusEnteredAt = 0;
    this.exportLastCheckedAt = 0;
    this.exportClock = 0;
    this.exportObservedStage = 0;
    this.exportPollingUnavailable = false;
    this.exportChecking = false;
    this._exportPollInFlightSession = null;
    this._hierarchyJson = null;
    this._productCountsJson = "{}";
    this.ungroupedProductCount = 0;
    this._knownQuoteLineCount = 0;
    this.productSetMode = PRODUCT_SET_QUANTUMBIT;
    this.existingHierarchy = null;
    this._hierarchyReadId = (this._hierarchyReadId || 0) + 1;
    this.existingHierarchyLoading = false;
    this.groupsToDelete = [];
    this.groupRenames = {};
    this.newSubgroupsUnderExisting = [];
    this.existingTreeDisplayJson = '{"parents":[]}';
    this.originalGroupNamesById = {};
    this._existingGroupCounts = {};
    this.importMethod = null;
    this._supersedeCsvRead();
    this._supersedeStatusRead();
    this.csvImportData = null;
    this.csvFileError = null;
    this.csvSummary = null;
    this.csvFileName = null;
    this.createMode = "SCRATCH";
    this.repeatBuyAccountId = "";
    this.repeatBuyQuoteOptions = [];
    this.repeatBuyQuotesLoading = false;
    this.repeatBuySelectedQuoteIds = [];
    this.repeatBuyPayload = [];
    this.supersedeRepeatBuyLoad();
    this.repeatBuyLinesLoading = false;
    this.repeatBuyFilter = "";
    this.repeatBuyAssignments = [];
    this.repeatBuySelectedMasterKey = "";
    this.repeatBuyBulkTargetPath = "";
    this.repeatBuyLastActionMessage = "";
    this.repeatBuyDuplicateResolutionMode = "MERGE";
    this.hierarchyValidationError = null;
    this.quoteInfoNextLocked = false;
    this.modifyHierarchyRail = "existing";
    this.modifyProductCountsRail = "existing";
    this.quoteLinePreview = null;
    this.quoteProductSetDetectionLoading = false;
    window.clearTimeout(this._quoteLinePreviewTimer);
    window.clearTimeout(this._quoteInfoNextLockTimer);
    this._quoteInfoNextLockTimer = null;
  }

  getProjectedNewLineCount(payload) {
    if (payload.csvImportLineItemsJson) {
      return this.getProjectedCsvQliCount(payload.csvImportLineItemsJson);
    }
    let total = 0;
    try {
      const counts = JSON.parse(payload.productCountsJson || "{}");
      Object.values(counts || {}).forEach((v) => {
        const n = Number(v);
        if (Number.isFinite(n) && n > 0)
          total += this.getExpectedLinesForProductCount(
            payload.productSetMode,
            n,
          );
      });
    } catch {
      total = 0;
    }
    const ungroupedCount = Number(payload.ungroupedProductCount);
    if (Number.isFinite(ungroupedCount) && ungroupedCount > 0) {
      total += this.getExpectedLinesForProductCount(
        payload.productSetMode,
        ungroupedCount,
      );
    }
    if (payload.repeatBuyAssignmentsJson) {
      try {
        const rows = JSON.parse(payload.repeatBuyAssignmentsJson || "[]");
        (rows || []).forEach((row) => {
          if (!row || row.removed === true) return;
          const expectedQliCost = this.getRepeatBuyRowQliCost(row);
          total += expectedQliCost;
          if (
            row.duplicateToTarget === true &&
            row.sourcePath &&
            row.targetPath &&
            row.sourcePath !== row.targetPath
          )
            total += expectedQliCost;
        });
      } catch {
        /* ignore */
      }
    }
    return total;
  }

  getRepeatBuyRowQliCost(row) {
    const expectedQliCost = Number(row && row.expectedQliCost);
    return Number.isFinite(expectedQliCost) && expectedQliCost > 0
      ? Math.floor(expectedQliCost)
      : 1;
  }

  getProjectedCsvQliCount(csvImportLineItemsJson) {
    try {
      const rows = JSON.parse(csvImportLineItemsJson || "[]");
      if (!Array.isArray(rows)) return 0;
      return rows.reduce(
        (total, row) => total + this.getProjectedCsvRowQliCount(row),
        0,
      );
    } catch {
      return this.csvSummary && this.csvSummary.lineItemCount
        ? this.csvSummary.lineItemCount
        : 0;
    }
  }

  getProjectedCsvRowQliCount(row) {
    const identifier =
      row && row.productIdentifier ? String(row.productIdentifier).trim() : "";
    if (!identifier) return 0;
    // Count what the server adds: a row costs the bundle's lines when the file check resolved its
    // cell to the sample bundle (an eight-column cell such as "BE2:L-BF-1114,2" can). Without that
    // check's answer, only the bundle's own code counts as the bundle.
    const bundleIdentifiers = this.csvImportData?.bundleIdentifiers || [
      SAMPLE_BUNDLE_IDENTIFIER,
    ];
    return bundleIdentifiers.includes(identifier) ? SAMPLE_BUNDLE_QLI_COST : 1;
  }

  getExpectedLinesForProductCount(productSetMode, count) {
    const target = Number(count);
    if (!Number.isFinite(target) || target <= 0) return 0;
    if (productSetMode !== PRODUCT_SET_SAMPLE) return target;
    const bundles =
      target >= 50
        ? Math.min(
            Math.floor(target / 50),
            Math.floor(target / SAMPLE_BUNDLE_QLI_COST),
          )
        : 0;
    return (
      bundles * SAMPLE_BUNDLE_QLI_COST +
      (target - bundles * SAMPLE_BUNDLE_QLI_COST)
    );
  }

  getProjectedNewGroupCount(payload) {
    try {
      const tree = JSON.parse(payload.hierarchyJson || '{"parents":[]}');
      let total = 0;
      const walk = (nodes) => {
        (nodes || []).forEach((node) => {
          total += 1;
          walk(node.children || []);
        });
      };
      walk(tree.parents || []);
      return total;
    } catch {
      return this.csvSummary && this.csvSummary.groupCount
        ? this.csvSummary.groupCount
        : 0;
    }
  }

  shouldUseLargeDealTwoStep(payload) {
    if (!payload.isCreate || payload.largeDeal !== true) return false;
    // Every Large Deal Create first establishes one lightweight quote shell.
    // The durable run then targets that stable quote as a Modify workload, so
    // a transient retry can never create a duplicate quote.
    return true;
  }

  shouldUseLargeDealModifyBatches(payload) {
    if (payload.isCreate || payload.largeDeal !== true || !payload.quoteId)
      return false;
    if (payload.csvImportLineItemsJson || payload.repeatBuyAssignmentsJson)
      return false;
    if (this.hasPositiveCountsJson(payload.productCountsJson)) return false;
    if (payload.newSubgroupsJson) return false;
    return (
      this.getProjectedModifyLineCount(payload) >
      LARGE_DEAL_COMPLEX_BATCH_QLI_LIMIT
    );
  }

  hasPositiveCountsJson(countsJson) {
    try {
      const counts = JSON.parse(countsJson || "{}");
      return Object.values(counts || {}).some((v) => {
        const n = Number(v);
        return Number.isFinite(n) && n > 0;
      });
    } catch {
      return false;
    }
  }

  getProjectedExistingGroupLineCount(payload) {
    let total = 0;
    try {
      const counts = JSON.parse(payload.existingGroupCountsJson || "{}");
      Object.values(counts || {}).forEach((v) => {
        const n = Number(v);
        if (Number.isFinite(n) && n > 0)
          total += this.getExpectedLinesForProductCount(
            payload.productSetMode,
            n,
          );
      });
    } catch {
      total = 0;
    }
    return total;
  }

  getProjectedDeletedLineCount() {
    const selected = new Set(this.groupsToDelete || []);
    if (!selected.size || !this.existingHierarchy) return 0;
    let total = 0;
    const walk = (nodes, ancestorDeleted) => {
      (nodes || []).forEach((node) => {
        const deleted = ancestorDeleted || selected.has(node.id);
        if (deleted) total += Number(node.lineItemCount) || 0;
        walk(node.children || [], deleted);
      });
    };
    walk(this.existingHierarchy.parents || [], false);
    return total;
  }

  getProjectedModifyLineCount(payload) {
    let total = this.getProjectedExistingGroupLineCount(payload);
    const ungroupedCount = Number(payload.ungroupedProductCount);
    if (Number.isFinite(ungroupedCount) && ungroupedCount > 0) {
      total += this.getExpectedLinesForProductCount(
        payload.productSetMode,
        ungroupedCount,
      );
    }
    return total;
  }

  splitCountIntoBatches(
    count,
    productSetMode,
    batchLimit = LARGE_DEAL_COMPLEX_BATCH_QLI_LIMIT,
  ) {
    const batches = [];
    let remaining = Math.floor(Number(count) || 0);
    while (remaining > 0) {
      let batchCount = Math.min(remaining, batchLimit);
      while (
        batchCount > 1 &&
        this.getExpectedLinesForProductCount(productSetMode, batchCount) >
          batchLimit
      ) {
        batchCount -= 1;
      }
      if (batchCount <= 0) batchCount = 1;
      batches.push(batchCount);
      remaining -= batchCount;
    }
    return batches;
  }

  splitExistingGroupCountsIntoBatches(
    countsJson,
    productSetMode,
    batchLimit = LARGE_DEAL_COMPLEX_BATCH_QLI_LIMIT,
  ) {
    // Several groups share a batch up to the batch limit: one batch per group
    // would pass the run's 50-batch limit when lines go to 51 or more groups.
    const counts = JSON.parse(countsJson || "{}");
    const batches = [];
    let current = {};
    let currentLines = 0;
    Object.keys(counts || {}).forEach((key) => {
      const count = Number(counts[key]);
      if (!Number.isFinite(count) || count <= 0) return;
      for (const part of this.splitCountIntoBatches(
        Math.floor(count),
        productSetMode,
        batchLimit,
      )) {
        const lines = this.getExpectedLinesForProductCount(productSetMode, part);
        // Every part of a split group but the last fills a batch, so a group
        // never has two parts in one batch.
        if (currentLines > 0 && currentLines + lines > batchLimit) {
          batches.push(current);
          current = {};
          currentLines = 0;
        }
        current[key] = part;
        currentLines += lines;
      }
    });
    if (currentLines > 0) batches.push(current);
    return batches;
  }

  splitCsvRowsIntoBatches(
    csvImportLineItemsJson,
    batchLimit = LARGE_DEAL_CSV_BATCH_QLI_LIMIT,
  ) {
    const rows = JSON.parse(csvImportLineItemsJson || "[]");
    if (!Array.isArray(rows) || rows.length === 0) return [];

    const batches = [];
    let currentRows = [];
    let currentCost = 0;

    rows.forEach((row) => {
      const rowCost = this.getProjectedCsvRowQliCount(row);
      if (rowCost <= 0) return;

      if (
        currentRows.length &&
        currentCost + rowCost > batchLimit
      ) {
        batches.push({
          csvImportLineItemsJson: JSON.stringify(currentRows),
          expectedLines: currentCost,
        });
        currentRows = [];
        currentCost = 0;
      }

      currentRows.push(row);
      currentCost += rowCost;
    });

    if (currentRows.length) {
      batches.push({
        csvImportLineItemsJson: JSON.stringify(currentRows),
        expectedLines: currentCost,
      });
    }

    return batches;
  }

  sleep(ms) {
    return new Promise((resolve) => {
      window.setTimeout(resolve, ms);
    });
  }

  /** One saved run per user and record: a run on another record cannot replace it. */
  get activeRunStorageKey() {
    return (
      "rlmSetupQuoteActiveRun:" + (USER_ID || "") + ":" + (this.recordId || "")
    );
  }

  /** Clears the saved run only while it still holds this run. */
  forgetSavedRun(key, runId) {
    if (window.localStorage.getItem(key) === runId) {
      window.localStorage.removeItem(key);
    }
  }

  async resumeSavedAsyncRun() {
    const key = this.activeRunStorageKey;
    let runId;
    try {
      // The single slot earlier versions kept for every record.
      window.localStorage.removeItem("rlmSetupQuoteActiveRunId");
      window.localStorage.removeItem("rlmSetupQuoteActiveRunContext");
      runId = window.localStorage.getItem(key);
    } catch {
      return;
    }
    if (!runId) return;
    let watching = false;
    // Once the seller has started on something else, this answer is stale:
    // drop it and keep the saved run to follow on the next opening.
    const token = this._statusReadToken;
    try {
      const raw = await getAsyncRunStatus({ runId });
      if (token !== this._statusReadToken) return;
      const status = typeof raw === "string" ? JSON.parse(raw) : raw;
      if (!status || status.success !== true) {
        this.forgetSavedRun(key, runId);
        return;
      }
      if (status.terminal === true) {
        const result = await this.terminalRunResult(status, runId);
        if (token !== this._statusReadToken) return;
        this.forgetSavedRun(key, runId);
        this.quoteId = status.quoteId || this.quoteId;
        this.result = result;
        this.step = STEP_RESULT;
        return;
      }
      this.activeAsyncRunId = runId;
      this.quoteId = status.quoteId || this.quoteId;
      // The Result step draws the progress message while the run is followed.
      this.result = null;
      this.step = STEP_RESULT;
      this.loading = true;
      this.setupProgressMessage = "Following the run started earlier";
      watching = true;
      const followed = await this.monitorAsyncRun(runId);
      // A builder closed while it followed the run has nothing to show.
      if (token !== this._statusReadToken) return;
      this.result = followed;
      this.loading = false;
      this.setupProgressMessage = "";
      this.step = STEP_RESULT;
    } catch {
      if (token !== this._statusReadToken) return;
      if (!watching) {
        // A stale or inaccessible saved run must not block a new wizard session.
        this.forgetSavedRun(key, runId);
        return;
      }
      // The run goes on without the builder; keep it to follow on reopening.
      this.loading = false;
      this.setupProgressMessage = "";
      this.result = {
        quoteId: this.quoteId || null,
        success: false,
        errorMessage:
          "The builder lost track of the run. It continues in the background; open the builder on this record to follow it.",
        runId,
      };
      this.step = STEP_RESULT;
    }
  }

  async startAsyncPlan(plan) {
    const rawStart = await startAsyncRun({ planJson: JSON.stringify(plan) });
    const started =
      typeof rawStart === "string" ? JSON.parse(rawStart) : rawStart;
    if (!started || started.success !== true || !started.runId) {
      return {
        quoteId: started?.quoteId || plan.quoteId || null,
        success: false,
        errorMessage:
          started?.errorMessage ||
          "Unable to start asynchronous Set Up Quote.",
      };
    }
    this.activeAsyncRunId = started.runId;
    try {
      window.localStorage.setItem(
        this.activeRunStorageKey,
        this.activeAsyncRunId,
      );
    } catch {
      // The run has started; without storage it cannot be followed after a
      // reload, but it is still followed now.
    }
    return {
      quoteId: started.quoteId || plan.quoteId || null,
      success: true,
      errorMessage: null,
      runId: started.runId,
      startedAt: started.startedAt || null,
      processing: true,
    };
  }

  /** The server limits the lines a manual run adds, not the quote's total. */
  manualAddLimitRefusal(added, hasUngrouped, quoteId) {
    const limit = hasUngrouped
      ? MANUAL_UNGROUPED_PROJECTED_TOTAL_LIMIT
      : MANUAL_GROUPED_PROJECTED_TOTAL_LIMIT;
    if (added <= limit) return null;
    return {
      quoteId: quoteId || null,
      success: false,
      errorMessage: hasUngrouped
        ? UNGROUPED_TOTAL_LIMIT_MESSAGE
        : MANUAL_TOTAL_LIMIT_MESSAGE,
    };
  }

  async runAsyncPlan(plan) {
    if (plan?.mode === "MANUAL") {
      const added = (plan.batches || []).reduce(
        (sum, batch) => sum + (Number(batch?.expectedLineDelta) || 0),
        0,
      );
      const refusal = this.manualAddLimitRefusal(
        added,
        this.manualPlanHasUngroupedAdditions(plan),
        plan.quoteId,
      );
      if (refusal) return refusal;
    }
    const started = await this.startAsyncPlan(plan);
    if (!started.success) return started;
    return this.monitorAsyncRun(started.runId);
  }

  manualPlanHasUngroupedAdditions(plan) {
    return (plan?.batches || []).some((batch) => {
      try {
        const input = JSON.parse(batch?.inputJson || "{}");
        return Number(input?.ungroupedProductCount) > 0;
      } catch {
        return false;
      }
    });
  }

  /**
   * The result of a finished run. The run's own saved-line count can trail the lines on the
   * quote by up to about a minute, so the line count shown is read from the quote itself;
   * when that read fails, no count is shown.
   */
  async terminalRunResult(status, runId) {
    const completed = status.status === "Completed";
    let lines = null;
    if (status.quoteId) {
      try {
        const raw = await getSetUpQuoteStatus({
          quoteId: status.quoteId,
          sinceMs: null,
        });
        const read = typeof raw === "string" ? JSON.parse(raw) : raw;
        const count = Number(read?.qliCount);
        if (read?.success === true && Number.isFinite(count) && count >= 0) {
          lines = count;
        }
      } catch {
        // Show no count rather than a stale one.
      }
    }
    const holds =
      lines === null ? "" : " The quote holds " + lines.toLocaleString() + " line(s).";
    return {
      quoteId: status.quoteId || null,
      success: completed,
      errorMessage: completed
        ? null
        : (status.errorMessage || "Set Up Quote failed for this Large Deal.") +
          (lines > 0 ? holds : ""),
      warningMessage: completed
        ? "Large Deal background setup completed." + holds
        : null,
      runId,
    };
  }

  async monitorAsyncRun(runId) {
    let lastStatus = null;
    let consecutiveLockPollErrors = 0;
    const session = this._runSession;
    for (let attempt = 0; attempt < 400; attempt += 1) {
      if (session !== this._runSession) {
        return {
          quoteId: this.quoteId || null,
          success: false,
          errorMessage: RUN_CONTINUES_MESSAGE,
        };
      }
      const raw = await continueAsyncRun({ runId });
      // Closed during the poll: keep the saved run, so the next opening shows
      // its result even when this poll was its last.
      if (session !== this._runSession) {
        return {
          quoteId: this.quoteId || null,
          success: false,
          errorMessage: RUN_CONTINUES_MESSAGE,
        };
      }
      lastStatus = typeof raw === "string" ? JSON.parse(raw) : raw;
      if (!lastStatus || lastStatus.success !== true) {
        const pollError = String(lastStatus?.errorMessage || "").toLowerCase();
        const isLockCollision =
          pollError.includes("unable_to_lock_row") ||
          pollError.includes("record currently unavailable") ||
          pollError.includes("currently being worked on");
        if (isLockCollision && consecutiveLockPollErrors < 3) {
          consecutiveLockPollErrors += 1;
          await this.sleep(LARGE_DEAL_POLL_INTERVAL_MS);
          continue;
        }
        return {
          quoteId: lastStatus?.quoteId || null,
          success: false,
          errorMessage:
            lastStatus?.errorMessage ||
            "Unable to continue asynchronous Set Up Quote.",
        };
      }
      consecutiveLockPollErrors = 0;
      if (lastStatus.quoteId) this.quoteId = lastStatus.quoteId;
      this.setupProgressMessage =
        "Large Deal background run " +
        (lastStatus.currentBatch || 0) +
        " of " +
        (lastStatus.totalBatches || 1) +
        ": " +
        String(lastStatus.status || "Working");
      if (lastStatus.terminal === true) {
        const finished = await this.terminalRunResult(lastStatus, runId);
        // Closed while the line count was read: the result is not shown, so
        // the saved run stays for the next opening.
        if (session !== this._runSession) {
          return {
            quoteId: this.quoteId || null,
            success: false,
            errorMessage: RUN_CONTINUES_MESSAGE,
          };
        }
        this.forgetSavedRun(this.activeRunStorageKey, runId);
        this.activeAsyncRunId = null;
        return finished;
      }
      await this.sleep(LARGE_DEAL_POLL_INTERVAL_MS);
    }
    return {
      quoteId: lastStatus?.quoteId || null,
      success: true,
      errorMessage: null,
      warningMessage:
        "Large Deal processing continues in the background. Reopen Set Up Quote to resume live progress.",
      runId,
      processing: true,
    };
  }

  async runSingleAsyncSetupBatch(
    payload,
    kind,
    startingLineCount,
    expectedLineDelta,
    expectedGroupCount,
  ) {
    return this.runAsyncPlan({
      version: 1,
      mode: payload.csvImportLineItemsJson ? "CSV" : "MANUAL",
      quoteId: payload.quoteId || null,
      startingLineCount: startingLineCount || 0,
      expectedLineCount: (startingLineCount || 0) + expectedLineDelta,
      batches: [
        {
          kind,
          inputJson: JSON.stringify(payload),
          expectedLineDelta,
          expectedGroupCount,
        },
      ],
    });
  }

  async callSetUpQuote(payload) {
    const res = await runSetUpQuoteFromLWC({
      inputJson: JSON.stringify(payload),
    });
    return typeof res === "string" ? JSON.parse(res) : res;
  }

  /**
   * Failed background work counts only when it is newer than the present run, so a quote whose
   * earlier run failed can be run again. A submit opens the window (-1); the first read in it
   * sets its start from the server's clock, with a margin for jobs queued just before. Reads
   * outside a run send no window and never refuse.
   */
  async readSetUpQuoteStatus(quoteId) {
    const raw = await getSetUpQuoteStatus({
      quoteId,
      sinceMs: this._runWindowStartMs ?? null,
    });
    const status = typeof raw === "string" ? JSON.parse(raw) : raw;
    if (!status || status.success !== true) {
      throw new Error(status?.errorMessage || "Unable to read quote status.");
    }
    if (this._runWindowStartMs === -1 && status.serverNowMs) {
      this._runWindowStartMs = Number(status.serverNowMs) - RUN_WINDOW_MARGIN_MS;
    }
    if (
      (status.failedAsyncCount || 0) > 0 ||
      (status.revenueErrorCount || 0) > 0
    ) {
      throw new Error(
        "Large Deal processing failed. Quote " +
          quoteId +
          " has failed async work or revenue transaction errors.",
      );
    }
    return status;
  }

  async waitForSetUpQuoteStatus(
    quoteId,
    expectedGroups,
    expectedLines,
    messagePrefix,
    allowSettledBelowEstimate = true,
  ) {
    let lastStatus = null;
    let prevQli = null;
    let prevGroups = null;
    let stablePolls = 0;
    const maxAttempts =
      LARGE_DEAL_MAX_POLL_ATTEMPTS + LARGE_DEAL_SETTLE_EXTENSION_ATTEMPTS;
    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      lastStatus = await this.readSetUpQuoteStatus(quoteId);
      if (this.isFavoriteLikeMode && lastStatus.favoriteErrorMessage) {
        throw new Error(lastStatus.favoriteErrorMessage);
      }
      const qliCount = lastStatus.qliCount || 0;
      const groupCount = lastStatus.groupCount || 0;
      const groupsReady = groupCount >= expectedGroups;
      const linesReady = qliCount >= expectedLines;
      const calculationSettled =
        !LARGE_DEAL_UNSETTLED_CALCULATION_STATUSES.includes(
          lastStatus.calculationStatus,
        );
      const asyncDone = (lastStatus.pendingAsyncCount || 0) === 0;
      const countProgressing =
        (prevQli !== null && qliCount !== prevQli) ||
        (prevGroups !== null && groupCount !== prevGroups);
      const countsReadyButStillSettling =
        groupsReady && linesReady && (!calculationSettled || !asyncDone);
      const countsBelowEstimateButStillWorking =
        (!groupsReady || !linesReady) &&
        (!asyncDone || countProgressing);
      this.setupProgressMessage =
        messagePrefix +
        " (" +
        groupCount +
        "/" +
        expectedGroups +
        " groups, " +
        qliCount +
        "/" +
        expectedLines +
        " lines, " +
        (lastStatus.pendingAsyncCount || 0) +
        " async pending)" +
        (attempt > LARGE_DEAL_MAX_POLL_ATTEMPTS
          ? countsReadyButStillSettling
            ? " Waiting for final settlement."
            : " Waiting for continued async progress."
          : "");

      // Exact fast path: counts reached/passed the estimate and work has settled.
      if (groupsReady && linesReady && calculationSettled && asyncDone) {
        return lastStatus;
      }

      // Settled-short path: PST hydration can legitimately materialize fewer
      // lines than the client-side estimate (bundle products expanding to fewer
      // QLIs, product resolution, etc.). Once async work has settled (no pending
      // jobs, calculation not in progress — readSetUpQuoteStatus already throws on
      // failed async / revenue-transaction errors) AND the counts stop changing
      // for several consecutive polls, the operation is complete even if below
      // the estimate. Requiring qliCount > 0 (when lines are expected) guards
      // against settling in the brief window before async jobs are enqueued.
      const settledCandidate =
        calculationSettled &&
        asyncDone &&
        (expectedLines === 0 || qliCount > 0) &&
        qliCount === prevQli &&
        groupCount === prevGroups;
      stablePolls = settledCandidate ? stablePolls + 1 : 0;
      if (
        allowSettledBelowEstimate &&
        settledCandidate &&
        stablePolls >= LARGE_DEAL_STABLE_POLLS_REQUIRED
      ) {
        if (qliCount < expectedLines || groupCount < expectedGroups) {
          lastStatus.settledBelowEstimate = true;
          lastStatus.expectedLines = expectedLines;
          lastStatus.expectedGroups = expectedGroups;
        }
        return lastStatus;
      }
      if (
        attempt > LARGE_DEAL_MAX_POLL_ATTEMPTS &&
        !countsReadyButStillSettling &&
        !countsBelowEstimateButStillWorking
      ) {
        break;
      }
      prevQli = qliCount;
      prevGroups = groupCount;
      await this.sleep(LARGE_DEAL_POLL_INTERVAL_MS);
    }
    throw new Error(
      "Timed out waiting for Large Deal processing. Last status: " +
        (lastStatus ? JSON.stringify(lastStatus) : "not available"),
    );
  }

  /**
   * A background CSV run's first write (an empty Large Deal quote, or the run's
   * start) comes before any batch reads the rows, so a plan that adds nothing is
   * refused here. An expanded file is checked again by the server here too, on
   * today's date. A Run that removes groups carries no file (removalRunRefusal).
   * Null when the run may go ahead.
   */
  async csvPlanRefusalBeforeWrite(payload, runSession) {
    const refuse = (errorMessage) => ({
      quoteId: payload.quoteId,
      success: false,
      errorMessage,
    });
    let rows;
    let batches;
    try {
      rows = JSON.parse(payload.csvImportLineItemsJson);
      batches = this.splitCsvRowsIntoBatches(payload.csvImportLineItemsJson);
    } catch (e) {
      return refuse("Invalid CSV import data: " + (e.message || String(e)));
    }
    if (!batches.length) {
      return refuse("No valid CSV rows found for background processing.");
    }
    // A new quote starts empty, so the file alone sets its size.
    if (payload.isCreate) {
      const total = this.getProjectedCsvQliCount(payload.csvImportLineItemsJson);
      if (total > QUOTE_LINE_LIMIT) {
        return refuse(
          "A quote holds up to " +
            QUOTE_LINE_LIMIT.toLocaleString() +
            " lines. This plan would reach " +
            total.toLocaleString() +
            ".",
        );
      }
    }
    const strict = rows.some(
      (row) => row && (row.portableVersion === 2 || row.portableVersion === 3),
    );
    if (!strict) return null;
    this.setupProgressMessage = "Checking the CSV rows";
    let preflight;
    try {
      const raw = await validatePortableCsvImport({
        csvImportLineItemsJson: payload.csvImportLineItemsJson,
        quoteId: payload.isCreate ? null : payload.quoteId,
        accountId: payload.isCreate ? payload.quoteAccountId : null,
        favoriteDeveloperName: null,
      });
      preflight = typeof raw === "string" ? JSON.parse(raw) : raw;
    } catch (e) {
      return refuse(
        e?.body?.message || e?.message || "Portable CSV preflight failed.",
      );
    }
    if (runSession !== this._runSession) {
      return refuse(
        "The builder was closed before the run started. Nothing was changed.",
      );
    }
    if (!preflight?.success) {
      return refuse(preflight?.errorMessage || "Portable CSV preflight failed.");
    }
    return null;
  }

  /**
   * A removal on a quote whose runs go in the background: the background run does not delete
   * groups, so the removal is one direct call, then a wait until the lines are gone.
   */
  async removeGroupsInBackground(payload, runSession = this._runSession) {
    // Read before the first wait: closing the builder clears the selection.
    const deletedLines = this.getProjectedDeletedLineCount();
    const before = await this.readSetUpQuoteStatus(payload.quoteId);
    // Closed during a read before the removal: nothing has been written yet.
    if (runSession !== this._runSession) {
      return {
        quoteId: payload.quoteId,
        success: false,
        errorMessage: RUN_CLOSED_BEFORE_CHANGE_MESSAGE,
      };
    }
    // Another run on the quote: nothing removed yet.
    if (before.activeRun === true) {
      return {
        quoteId: payload.quoteId,
        success: false,
        errorMessage: ACTIVE_RUN_MESSAGE,
      };
    }
    const targetLines = Math.max(
      0,
      (before.qliCount || before.lineItemCount || 0) - deletedLines,
    );
    this.setupProgressMessage = "Removing the selected groups";
    let removed;
    try {
      removed = await this.callSetUpQuote(payload);
    } catch (e) {
      // An error the server returns (a platform limit, say) means the call was
      // rolled back whole. Any other rejection (the connection dropped, say)
      // can come after the server removed the groups, so it says it does not know.
      const serverError = e?.body?.message;
      return {
        quoteId: payload.quoteId,
        success: false,
        errorMessage: serverError
          ? serverError + " No groups were removed."
          : (e?.message || String(e)) +
            " The selected groups may have been removed. Check the quote before running again.",
      };
    }
    if (!removed || removed.success !== true) {
      // A refused removal call is rolled back whole, so nothing was removed.
      return {
        quoteId: payload.quoteId,
        success: false,
        errorMessage:
          (removed?.errorMessage ||
            "The selected groups could not be removed.") +
          " No groups were removed.",
      };
    }
    const maxAttempts =
      LARGE_DEAL_MAX_POLL_ATTEMPTS + LARGE_DEAL_SETTLE_EXTENSION_ATTEMPTS;
    for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
      let status;
      try {
        status = await this.readSetUpQuoteStatus(payload.quoteId);
      } catch (e) {
        // The removal call succeeded, so the groups are gone whatever this read says.
        return {
          quoteId: payload.quoteId,
          success: false,
          errorMessage:
            "The selected groups were removed, but the quote's status could not be read. Check the quote, then run again. (" +
            (e?.body?.message || e?.message || String(e)) +
            ")",
        };
      }
      const settled =
        !LARGE_DEAL_UNSETTLED_CALCULATION_STATUSES.includes(
          status.calculationStatus,
        ) && (status.pendingAsyncCount || 0) === 0;
      if ((status.qliCount || 0) <= targetLines && settled) {
        return {
          quoteId: payload.quoteId,
          success: true,
          errorMessage: null,
          warningMessage: "The selected groups were removed.",
        };
      }
      this.setupProgressMessage =
        "Removing the selected groups (" +
        (status.qliCount || 0) +
        " lines left, " +
        targetLines +
        " expected)";
      await this.sleep(LARGE_DEAL_POLL_INTERVAL_MS);
    }
    return {
      quoteId: payload.quoteId,
      success: false,
      errorMessage:
        "The selected groups were not fully removed in time. Check the quote, then run again.",
    };
  }

  async runLargeDealTwoStep(payload) {
    const expectedGroups = this.getProjectedNewGroupCount(payload);
    const expectedLines = this.getProjectedNewLineCount(payload);
    const step1Payload = {
      ...payload,
      isCreate: true,
      quoteId: null,
      // IsLargeDeal is PST-managed and read-only to Apex DML. Stamp it on the
      // shell's initial PST header before the durable run submits any workload.
      largeDeal: true,
      hierarchyJson: '{"parents":[]}',
      productCountsJson: "{}",
      ungroupedProductCount: 0,
      csvImportLineItemsJson: null,
      repeatBuyAssignmentsJson: null,
      // Checked by this call, added by the next: a row or line the server would
      // refuse is refused before the quote exists.
      planCsvImportLineItemsJson: payload.csvImportLineItemsJson || null,
      planRepeatBuyAssignmentsJson: payload.repeatBuyAssignmentsJson || null,
      transactionType: TRANSACTION_TYPE_SKIP_PRICE_AND_TAX,
      groupsToDeleteJson: null,
      groupRenamesJson: null,
      newSubgroupsJson: null,
      existingGroupCountsJson: null,
    };
    if (
      payload.repeatBuyAssignmentsJson &&
      expectedLines > LARGE_DEAL_COMPLEX_BATCH_QLI_LIMIT
    ) {
      return {
        quoteId: null,
        success: false,
        errorMessage: REPEAT_BUY_LINE_LIMIT_MESSAGE,
      };
    }
    if (
      !payload.csvImportLineItemsJson &&
      !payload.repeatBuyAssignmentsJson &&
      expectedGroups === 0
    ) {
      // The run refuses these totals too, but only after the quote exists.
      const refusal = this.manualAddLimitRefusal(
        expectedLines,
        Number(payload.ungroupedProductCount) > 0,
        null,
      );
      if (refusal) return refusal;
    }
    if (
      !payload.csvImportLineItemsJson &&
      !payload.repeatBuyAssignmentsJson &&
      expectedGroups > 0 &&
      expectedLines > LARGE_DEAL_COMPLEX_BATCH_QLI_LIMIT
    ) {
      // A second batch would create every group again, so a new hierarchy
      // saves at most one batch.
      return {
        quoteId: null,
        success: false,
        errorMessage: HIERARCHY_LINE_LIMIT_MESSAGE,
      };
    }
    this.setupProgressMessage = "Creating empty quote for Large Deal setup";
    const step1 = await this.callSetUpQuote(step1Payload);
    if (!step1 || step1.success !== true || !step1.quoteId) {
      return (
        step1 || {
          success: false,
          errorMessage: "Large Deal quote creation failed.",
        }
      );
    }
    this._createdQuoteId = step1.quoteId;
    // Quote automation can still launch platform trackers. Do not submit the
    // first line work until the shell has settled.
    await this.waitForSetUpQuoteStatus(
      step1.quoteId,
      0,
      0,
      "Waiting for Large Deal quote hydration",
    );

    const step2Payload = {
      ...payload,
      isCreate: false,
      quoteId: step1.quoteId,
      newQuoteName: null,
      largeDeal: true,
    };
    if (step2Payload.csvImportLineItemsJson) {
      return this.runLargeDealCsvBatches(step2Payload);
    }
    if (step2Payload.repeatBuyAssignmentsJson) {
      return this.runRepeatBuyLines(step2Payload, expectedGroups, expectedLines);
    }
    const ungroupedCount = Number(step2Payload.ungroupedProductCount);
    if (
      Number.isFinite(ungroupedCount) &&
      ungroupedCount > LARGE_DEAL_COMPLEX_BATCH_QLI_LIMIT
    ) {
      return this.runLargeDealModifyBatches(step2Payload);
    }
    this.setupProgressMessage =
      "Adding hierarchy and products to Large Deal quote";
    const atomicKind = step2Payload.csvImportLineItemsJson
      ? "SETUP_QUOTE_CSV"
      : expectedGroups > 0
        ? "SETUP_QUOTE_HIERARCHY"
        : "SETUP_QUOTE";
    return this.runSingleAsyncSetupBatch(
      step2Payload,
      atomicKind,
      0,
      expectedLines,
      expectedGroups,
    );
  }

  /**
   * Create from previous quotes saves its lines in one request from the
   * browser (the background run does not take this mode), so it is limited to
   * one batch of lines.
   */
  async runRepeatBuyLines(payload, expectedGroups, expectedLines) {
    if (expectedLines > LARGE_DEAL_COMPLEX_BATCH_QLI_LIMIT) {
      return {
        quoteId: payload.quoteId,
        success: false,
        errorMessage: REPEAT_BUY_LINE_LIMIT_MESSAGE,
      };
    }
    this.setupProgressMessage = "Adding the source lines to the quote";
    const added = await this.callSetUpQuote(payload);
    if (!added || added.success !== true) {
      return (
        added || {
          quoteId: payload.quoteId,
          success: false,
          errorMessage: "Line creation failed.",
        }
      );
    }
    const finalStatus = await this.waitForSetUpQuoteStatus(
      payload.quoteId,
      expectedGroups,
      expectedLines,
      "Waiting for the lines to persist",
    );
    const shortNote = finalStatus.settledBelowEstimate
      ? " Note: created " +
        finalStatus.qliCount +
        " of ~" +
        expectedLines +
        " estimated line item(s)."
      : "";
    return {
      quoteId: payload.quoteId,
      success: true,
      errorMessage: null,
      warningMessage:
        "Setup completed: " +
        finalStatus.groupCount +
        " group(s), " +
        finalStatus.qliCount +
        " line item(s)." +
        shortNote,
    };
  }

  async runLargeDealCsvBatches(payload) {
    const initialStatus = await this.readSetUpQuoteStatus(payload.quoteId);
    const startingLines =
      initialStatus.qliCount || initialStatus.lineItemCount || 0;
    const projectedCsvLines = this.getProjectedCsvQliCount(
      payload.csvImportLineItemsJson,
    );
    const batchLimit =
      startingLines + projectedCsvLines > 10000
        ? LARGE_DEAL_COMPLEX_BATCH_QLI_LIMIT
        : LARGE_DEAL_CSV_BATCH_QLI_LIMIT;
    const existingGroupLines = this.getProjectedExistingGroupLineCount(payload);
    const csvBatchLimit = batchLimit - existingGroupLines;
    if (csvBatchLimit <= 0) {
      return {
        quoteId: payload.quoteId,
        success: false,
        errorMessage: EXISTING_GROUPS_FILL_CSV_BATCH_MESSAGE,
      };
    }
    let csvBatches;
    try {
      csvBatches = this.splitCsvRowsIntoBatches(
        payload.csvImportLineItemsJson,
        csvBatchLimit,
      );
    } catch (e) {
      return {
        quoteId: payload.quoteId,
        success: false,
        errorMessage: "Invalid CSV import data: " + (e.message || String(e)),
      };
    }

    if (!csvBatches.length) {
      return {
        quoteId: payload.quoteId,
        success: false,
        errorMessage: "No valid CSV rows found for background processing.",
      };
    }
    if (csvBatches.length > ASYNC_RUN_MAX_BATCHES) {
      return {
        quoteId: payload.quoteId,
        success: false,
        errorMessage: CSV_BATCH_COUNT_MESSAGE,
      };
    }

    // The server puts rows into the quote's own groups when the names match, so
    // a file can add no group at all. A merge never removes one: the quote's
    // count at the start is the floor.
    const expectedGroups = initialStatus.groupCount || 0;
    let expectedLinesAdded = 0;
    const batches = csvBatches.map((batch, index) => {
      const batchPayload = {
        ...payload,
        csvImportLineItemsJson: batch.csvImportLineItemsJson,
        groupRenamesJson: index === 0 ? payload.groupRenamesJson : null,
        newSubgroupsJson: index === 0 ? payload.newSubgroupsJson : null,
        existingGroupCountsJson:
          index === 0 ? payload.existingGroupCountsJson : null,
      };
      const firstBatchExistingGroupLines =
        index === 0 ? this.getProjectedExistingGroupLineCount(payload) : 0;
      expectedLinesAdded += batch.expectedLines + firstBatchExistingGroupLines;
      return {
        kind: "SETUP_QUOTE_CSV",
        inputJson: JSON.stringify(batchPayload),
        expectedLineDelta: batch.expectedLines + firstBatchExistingGroupLines,
        expectedGroupCount: expectedGroups,
      };
    });
    return this.runAsyncPlan({
      version: 1,
      mode: "CSV",
      quoteId: payload.quoteId,
      startingLineCount: startingLines,
      expectedLineCount: startingLines + expectedLinesAdded,
      preserveStandardQuote: payload.largeDeal !== true,
      batches,
    });
  }

  /** The batches a manual run over the batch limit sends, ungrouped last. */
  manualRunBatches(payload) {
    const batches = this.splitExistingGroupCountsIntoBatches(
      payload.existingGroupCountsJson,
      payload.productSetMode,
    ).map((counts) => ({
      existingGroupCountsJson: JSON.stringify(counts),
      ungroupedProductCount: 0,
    }));
    const ungroupedCount = Number(payload.ungroupedProductCount);
    if (Number.isFinite(ungroupedCount) && ungroupedCount > 0) {
      this.splitCountIntoBatches(
        ungroupedCount,
        payload.productSetMode,
      ).forEach((count) => {
        batches.push({
          existingGroupCountsJson: null,
          ungroupedProductCount: count,
        });
      });
    }
    return batches;
  }

  async runLargeDealModifyBatches(payload) {
    const batches = this.manualRunBatches(payload);
    if (batches.length > ASYNC_RUN_MAX_BATCHES) {
      return {
        quoteId: payload.quoteId,
        success: false,
        errorMessage: MANUAL_BATCH_COUNT_MESSAGE,
      };
    }
    const initialStatus = await this.readSetUpQuoteStatus(payload.quoteId);
    const startingLines =
      initialStatus.qliCount || initialStatus.lineItemCount || 0;
    let expectedLinesAdded = 0;
    const serverBatches = batches.map((batch, index) => {
      const batchExpectedLines = this.getProjectedModifyLineCount({
        ...payload,
        existingGroupCountsJson: batch.existingGroupCountsJson,
        ungroupedProductCount: batch.ungroupedProductCount,
      });
      const batchPayload = {
        ...payload,
        productCountsJson: "{}",
        hierarchyJson: index === 0 ? payload.hierarchyJson : '{"parents":[]}',
        groupRenamesJson: index === 0 ? payload.groupRenamesJson : null,
        newSubgroupsJson: index === 0 ? payload.newSubgroupsJson : null,
        existingGroupCountsJson: batch.existingGroupCountsJson,
        ungroupedProductCount: batch.ungroupedProductCount,
      };
      expectedLinesAdded += batchExpectedLines;
      return {
        kind: "SETUP_QUOTE",
        inputJson: JSON.stringify(batchPayload),
        expectedLineDelta: batchExpectedLines,
        expectedGroupCount: null,
      };
    });
    return this.runAsyncPlan({
      version: 1,
      mode: "MANUAL",
      quoteId: payload.quoteId,
      startingLineCount: startingLines,
      expectedLineCount: startingLines + expectedLinesAdded,
      batches: serverBatches,
    });
  }

  async runLargeDealAtomic(payload) {
    let startingLines = 0;
    let startingGroups = 0;
    if (payload.quoteId) {
      const current = await this.readSetUpQuoteStatus(payload.quoteId);
      startingLines = current.qliCount || current.lineItemCount || 0;
      startingGroups = current.groupCount || 0;
    }
    const expectedLineDelta =
      this.getProjectedNewLineCount(payload) +
      this.getProjectedExistingGroupLineCount(payload);
    const expectedGroups =
      startingGroups + this.getProjectedNewGroupCount(payload);
    let kind = "SETUP_QUOTE";
    if (payload.csvImportLineItemsJson) {
      kind = "SETUP_QUOTE_CSV";
    } else if (this.getProjectedNewGroupCount(payload) > 0) {
      kind = "SETUP_QUOTE_HIERARCHY";
    }
    return this.runSingleAsyncSetupBatch(
      payload,
      kind,
      startingLines,
      expectedLineDelta,
      expectedGroups,
    );
  }

  async runFavoriteFlow() {
    // Closing the builder resets its fields while this run is still going, so
    // read them once here; the run then finishes with what the user chose.
    const isCreate = this.isCreate;
    const recipe = this.selectedRecipeDeveloperName;
    const recipeLabel = this.selectedRecipeLabel;
    const isProductSet = this.isPcmProductSetMode;
    const favoriteCount = this.favoriteCount;
    const effectiveCount = this.effectiveFavoriteCount;
    const largeDeal = this.effectiveLargeDeal;
    const startMessage =
      "Starting " + this.favoriteDisplayName + " " + recipeLabel;
    let quoteId = isCreate ? null : this.quoteId;
    try {
      if (isCreate) {
        this.setupProgressMessage = "Creating quote for Favorite";
        const createResult = await this.callSetUpQuote({
          isCreate: true,
          quoteId: null,
          newQuoteName: this.newQuoteName,
          // IsLargeDeal is PST-managed and read-only to Apex DML. Stamp it on
          // the initial shell so the async Favorite can start without a
          // separate header-upgrade transaction.
          largeDeal,
          hierarchyJson: '{"parents":[]}',
          productCountsJson: "{}",
          ungroupedProductCount: 0,
          productSetMode: PRODUCT_SET_QUANTUMBIT,
          favoriteDeveloperName: recipe,
          transactionType: TRANSACTION_TYPE_SKIP_PRICE_AND_TAX,
          quoteAccountId: this.actionAccountId,
          csvImportLineItemsJson: null,
        });
        if (!createResult || createResult.success !== true || !createResult.quoteId) {
          return (
            createResult || {
              success: false,
              errorMessage: "Quote creation failed before Favorite execution.",
            }
          );
        }
        quoteId = createResult.quoteId;
        this._createdQuoteId = quoteId;
        await this.waitForSetUpQuoteStatus(
          quoteId,
          0,
          0,
          "Waiting for the new quote",
        );
        const rawPrepared = isProductSet
          ? await prepareNewProductSetQuote({
              quoteId,
              productSetDeveloperName: recipe,
            })
          : await prepareNewFavoriteQuote({
              quoteId,
              favoriteDeveloperName: recipe,
            });
        const prepared =
          typeof rawPrepared === "string"
            ? JSON.parse(rawPrepared)
            : rawPrepared;
        if (!prepared || prepared.success !== true) {
          return {
            quoteId,
            success: false,
            errorMessage:
              prepared?.errorMessage ||
              "The new quote could not be prepared for this Favorite.",
          };
        }
        await this.waitForSetUpQuoteStatus(
          quoteId,
          0,
          0,
          "Waiting for the prepared quote",
        );
      }

      const before = await this.readSetUpQuoteStatus(quoteId);
      const startingLines = before.qliCount ?? 0;
      const startingGroups = before.groupCount || 0;
      let requestedLines = effectiveCount;
      if (
        isProductSet &&
        Number(favoriteCount) === 0
      ) {
        requestedLines = Number(
          await resolveProductSetTargetCount({
            productSetDeveloperName: recipe,
            targetCount: favoriteCount,
          }),
        );
        this.favoriteCount = requestedLines;
      }
      const projectedLines = startingLines + requestedLines;
      this.favoriteCurrentLineCount = startingLines;
      this.favoriteCurrentGroupCount = startingGroups;
      if (
        !isCreate &&
        before.isLargeDeal !== true &&
        projectedLines <= FAVORITE_LARGE_DEAL_THRESHOLD &&
        largeDeal !== true
      ) {
        this.setupProgressMessage = startMessage;
        const directArguments = {
          quoteId,
          targetCount: requestedLines,
        };
        const rawDirect = isProductSet
          ? await runProductSet({
              ...directArguments,
              productSetDeveloperName: recipe,
            })
          : await runFavorite({
              ...directArguments,
              favoriteDeveloperName: recipe,
            });
        const direct =
          typeof rawDirect === "string" ? JSON.parse(rawDirect) : rawDirect;
        if (!direct || direct.success !== true) {
          return {
            quoteId,
            success: false,
            errorMessage:
              direct?.errorMessage ||
              "Unable to submit the " + recipeLabel + ".",
          };
        }
        return {
          ...direct,
          quoteId: direct.quoteId || quoteId,
          processing: true,
          submitted: true,
        };
      }
      this.setupProgressMessage = startMessage;
      return this.runAsyncPlan(
        {
          version: 1,
          mode: "FAVORITE",
          quoteId,
          startingLineCount: startingLines,
          expectedLineCount: projectedLines,
          batches: [
            {
              kind: "FAVORITE",
              favoriteDeveloperName: recipe,
              targetCount: requestedLines,
              expectedLineDelta: requestedLines,
              expectedGroupCount: startingGroups,
            },
          ],
        },
      );
    } catch (e) {
      return {
        quoteId,
        success: false,
        errorMessage: e.body?.message || e.message || String(e),
      };
    }
  }

  finishFavoriteSubmission(submission) {
    const quoteId = submission.quoteId || this.quoteId || null;
    const navigateToCreatedQuote = this.isCreate && quoteId;
    const favoriteName = this.favoriteDisplayName;
    const isProductSet = this.isPcmProductSetMode;
    const recipeLabel = this.selectedRecipeLabel;
    const requestedCount = this.effectiveFavoriteCount;
    this.dispatchEvent(
      new ShowToastEvent({
        title: favoriteName + " " + recipeLabel + " submitted",
        message:
          requestedCount.toLocaleString() +
          " quote line(s) are being added in the background.",
        variant: "success",
      }),
    );
    this.resetWizardState();
    if (navigateToCreatedQuote) {
      this[NavigationMixin.Navigate]({
        type: "standard__recordPage",
        attributes: {
          recordId: quoteId,
          objectApiName: "Quote",
          actionName: "view",
        },
      });
      return;
    }
    try {
      window.top.postMessage(
        {
          source: isProductSet
            ? "rlmProductSetSubmitted"
            : "rlmFavoriteSubmitted",
          quoteId,
          submittedAtMs: Date.parse(submission.startedAt) || Date.now(),
        },
        "*",
      );
    } catch {
      // The immediate refresh below remains the fallback.
    }
    this.dispatchEvent(new RefreshEvent());
    this.dispatchEvent(new CloseActionScreenEvent());
  }

  async handleSubmit() {
    // The choice advice for this file has not come back: ask for it and wait, so Run
    // is never pressed ahead of the warning.
    if (this.quoteAdvicePending) {
      this.scheduleQuoteLinePreviewRefresh();
      return;
    }
    this._runWindowStartMs = -1;
    this._createdQuoteId = null;
    try {
      await this.submitRun();
    } finally {
      this._runWindowStartMs = null;
    }
  }

  /**
   * A new quote is created empty, then filled. When the filling fails the quote is still there.
   * Say it is empty (safe to retry or delete) only when the run has ended and the quote holds no
   * lines; when lines may exist or the run may still be going, say to check the quote first.
   */
  async noteCreatedQuoteLeftBehind() {
    const created = this._createdQuoteId;
    this._createdQuoteId = null;
    if (!created || this.result?.success === true || this.result?.processing) {
      return;
    }
    let advice =
      " The new quote was created: check it before running again.";
    if (this.activeAsyncRunId) {
      advice =
        " The new quote was created and its run may still be adding lines: check it before running again.";
    } else {
      try {
        const raw = await getSetUpQuoteStatus({
          quoteId: created,
          sinceMs: null,
        });
        const status = typeof raw === "string" ? JSON.parse(raw) : raw;
        if (status?.success === true) {
          const lines = Number(status.qliCount ?? status.lineItemCount ?? -1);
          const groups = Number(status.groupCount) || 0;
          if (
            lines === 0 &&
            groups === 0 &&
            !(Number(status.pendingAsyncCount) > 0)
          ) {
            advice =
              " The new quote was created before its lines were added and is still there, empty: open it to try again, or delete it.";
          } else if (
            lines > 0 ||
            groups > 0 ||
            Number(status.pendingAsyncCount) > 0
          ) {
            advice =
              " The new quote was created and already holds groups or lines, or its run is not finished: check it before running again.";
          }
        }
      } catch {
        // The read failed: keep the cautious advice.
      }
    }
    this.result = {
      ...this.result,
      quoteId: this.result?.quoteId || created,
      errorMessage: (this.result?.errorMessage || "The run failed.") + advice,
    };
  }

  async submitRun() {
    const runSession = this._runSession;
    // Refused before anything is sent: the Apex step skips a line whose target
    // has no group, so such a line would otherwise vanish without a word.
    const unplaced = this.repeatBuyLinesWithoutGroup();
    if (unplaced.length) {
      // The fix is made on the Hierarchy step (add the group) or on Assign and
      // repeat (choose another), so the seller is returned to a step that
      // shows the refusal and offers a way to act on it.
      this.hierarchyValidationError =
        "The run did not start: " +
        namesWithCount(unplaced) +
        (unplaced.length === 1 ? " has" : " have") +
        " no group on this step. Add a group for " +
        (unplaced.length === 1 ? "it" : "them") +
        " here, or choose another group on Assign and repeat.";
      this.step = STEP_HIERARCHY;
      return;
    }
    if (!this.isCreate) {
      this.syncExistingTreeFromChild();
      // Refused before any call: a Run that removes groups does nothing else.
      const removalRefusal = this.removalRunRefusal;
      if (removalRefusal) {
        this.result = {
          quoteId: this.quoteId,
          success: false,
          errorMessage: removalRefusal,
        };
        this.step = STEP_RESULT;
        return;
      }
    }
    this.loading = true;
    this.setupProgressMessage = "Running Set Up Quote";
    this.result = null;
    try {
      if (this.isFavoriteLikeMode) {
        const session = this._runSession;
        this.result = await this.runFavoriteFlow();
        // A closed builder has nothing to show or navigate to.
        if (session !== this._runSession) return;
        await this.noteCreatedQuoteLeftBehind();
        this.loading = false;
        this.setupProgressMessage = "";
        if (this.result?.success === true && this.result?.submitted === true) {
          this.finishFavoriteSubmission(this.result);
          return;
        }
        this.step = STEP_RESULT;
        return;
      }
      let groupRenamesJson = null;
      let newSubgroupsJson = null;
      let existingGroupCountsJson = null;
      if (!this.isCreate) {
        const renamesToSend = this.groupRenamesToSend();
        if (Object.keys(renamesToSend).length)
          groupRenamesJson = JSON.stringify(renamesToSend);
        if (
          this.newSubgroupsUnderExisting &&
          this.newSubgroupsUnderExisting.length
        ) {
          newSubgroupsJson = JSON.stringify(
            this.newSubgroupsUnderExisting.map((p) => ({
              parentGroupId: p.parentGroupId,
              name: p.name,
              tempId: p.tempId,
            })),
          );
        }
        const counts = this._existingGroupCounts || {};
        if (Object.keys(counts).length)
          existingGroupCountsJson = JSON.stringify(counts);
      }
      const payload = {
        isCreate: this.isCreate,
        quoteId: this.isCreate ? null : this.quoteId,
        newQuoteName: this.isCreate ? this.newQuoteName : null,
        largeDeal: this.effectiveLargeDeal,
        parentGroupNames: null,
        subgroupNamesPerParent: null,
        productCountsPerParent: null,
        hierarchyJson: this._hierarchyJson || null,
        productCountsJson: this._productCountsJson || "{}",
        ungroupedProductCount: this.ungroupedProductCount || 0,
        productSetMode: this.effectiveProductSetMode,
        transactionType: this.transactionType || null,
        quoteAccountId: this.isCreate ? this.actionAccountId : null,
        csvImportLineItemsJson: this.activeCsvLineItemsJson,
        groupsToDeleteJson: this.isCreate
          ? null
          : this.groupsToDelete && this.groupsToDelete.length
            ? JSON.stringify(this.groupsToDelete)
            : null,
        groupRenamesJson: groupRenamesJson || null,
        newSubgroupsJson: newSubgroupsJson || null,
        existingGroupCountsJson: existingGroupCountsJson || null,
        repeatBuyAccountId: this.isCreatePreviousMode
          ? this.repeatBuyAccountId || null
          : null,
        repeatBuyAssignmentsJson:
          this.isCreatePreviousMode &&
          this.repeatBuyAssignments &&
          this.repeatBuyAssignments.length
            ? JSON.stringify(
                this.repeatBuyAssignments.map((r) => ({
                  sourcePath: r.sourcePath,
                  targetPath: r.targetPath,
                  groupPathSegments: r.groupPathSegments,
                  groupPathLabel: r.groupPathLabel,
                  duplicateToTarget: r.duplicateToTarget === true,
                  removed: r.removed === true,
                  productIdentifier: r.productIdentifier,
                  productId: r.productId,
                  quantity: r.quantity,
                  unitPrice: r.historicalUnitPrice,
                  sourcePricebookEntryId: r.sourcePricebookEntryId,
                  sourceStartDate: r.sourceStartDate,
                  sourceEndDate: r.sourceEndDate,
                  expectedQliCost: this.getRepeatBuyRowQliCost(r),
                })),
              )
            : null,
      };
      const runsInBackground =
        this.shouldUseLargeDealTwoStep(payload) ||
        (!payload.isCreate &&
          payload.quoteId &&
          (payload.csvImportLineItemsJson ||
            this.shouldUseLargeDealModifyBatches(payload) ||
            payload.largeDeal === true));
      const csvRefusal =
        runsInBackground && payload.csvImportLineItemsJson
          ? await this.csvPlanRefusalBeforeWrite(payload, runSession)
          : null;
      const manualAddRefusal =
        runsInBackground &&
        !payload.isCreate &&
        payload.largeDeal === true &&
        !payload.csvImportLineItemsJson &&
        !payload.repeatBuyAssignmentsJson
          ? this.manualAddLimitRefusal(
              this.getProjectedNewLineCount(payload) +
                this.getProjectedExistingGroupLineCount(payload),
              Number(payload.ungroupedProductCount) > 0,
              payload.quoteId,
            )
          : null;
      if (payload.groupsToDeleteJson) {
        // The removal alone (anything else was refused above).
        const removal = {
          ...payload,
          hierarchyJson: '{"parents":[]}',
          productCountsJson: "{}",
          ungroupedProductCount: 0,
          csvImportLineItemsJson: null,
          groupRenamesJson: null,
          newSubgroupsJson: null,
          existingGroupCountsJson: null,
          repeatBuyAssignmentsJson: null,
          largeDeal: false,
        };
        this.result = runsInBackground
          ? await this.removeGroupsInBackground(removal, runSession)
          : await this.callSetUpQuote(removal);
        if (
          this.result?.success === true &&
          payload.largeDeal === true &&
          !this.skipLargeDealStep
        ) {
          this.result = {
            ...this.result,
            warningMessage:
              (this.result.warningMessage
                ? this.result.warningMessage + " "
                : "") + REMOVAL_LEAVES_LARGE_DEAL_MESSAGE,
          };
        }
      } else if (csvRefusal) {
        // Refused before the first write: no quote created, no run started.
        this.result = csvRefusal;
      } else if (
        runsInBackground &&
        !payload.isCreate &&
        payload.largeDeal === true &&
        !payload.csvImportLineItemsJson &&
        !payload.repeatBuyAssignmentsJson &&
        !this.shouldUseLargeDealModifyBatches(payload) &&
        this.getProjectedNewLineCount(payload) +
          this.getProjectedExistingGroupLineCount(payload) >
          LARGE_DEAL_COMPLEX_BATCH_QLI_LIMIT
      ) {
        // This work goes as one batch.
        this.result = {
          quoteId: payload.quoteId,
          success: false,
          errorMessage: NEW_GROUP_BATCH_LIMIT_MESSAGE,
        };
      } else if (manualAddRefusal) {
        this.result = manualAddRefusal;
      } else if (this.shouldUseLargeDealTwoStep(payload)) {
        this.result = await this.runLargeDealTwoStep(payload);
      } else if (
        !payload.isCreate &&
        payload.quoteId &&
        payload.csvImportLineItemsJson
      ) {
        this.result = await this.runLargeDealCsvBatches(payload);
      } else if (this.shouldUseLargeDealModifyBatches(payload)) {
        this.result = await this.runLargeDealModifyBatches(payload);
      } else if (payload.largeDeal === true) {
        this.result = await this.runLargeDealAtomic(payload);
      } else {
        this.result = await this.callSetUpQuote(payload);
      }
    } catch (e) {
      this.result = {
        quoteId: null,
        success: false,
        errorMessage: e.body?.message || e.message || String(e),
      };
    }
    // A closed builder has nothing to show or navigate to.
    if (runSession !== this._runSession) return;
    await this.noteCreatedQuoteLeftBehind();
    this.loading = false;
    this.setupProgressMessage = "";
    this.step = STEP_RESULT;
  }

  handleClose() {
    // A run still going sees the new session and stops updating the builder.
    this._runSession += 1;
    this.resetWizardState();
    this.dispatchEvent(new CloseActionScreenEvent());
  }

  handleDone() {
    // After creating a quote, navigate to the new quote record so it appears in the quote viewer
    const quoteId = this.result?.quoteId || null;
    this.resetWizardState();
    if (quoteId) {
      this[NavigationMixin.Navigate]({
        type: "standard__recordPage",
        attributes: {
          recordId: quoteId,
          objectApiName: "Quote",
          actionName: "view",
        },
      });
    } else {
      this[NavigationMixin.Navigate]({
        type: "standard__objectPage",
        attributes: { objectApiName: "Quote", actionName: "list" },
      });
    }
  }

  get isTraditionalResult() {
    return !!this.result;
  }

  get doneButtonLabel() {
    return "Done";
  }
}
