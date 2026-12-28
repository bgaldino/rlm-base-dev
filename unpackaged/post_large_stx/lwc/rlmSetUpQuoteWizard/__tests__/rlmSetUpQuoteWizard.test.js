// The builder is driven here through its real handlers on a plain context object rather than
// through the DOM: the class's prototype methods and read-only getters are bound onto a context
// that holds the state fields a case needs. State fields are LWC accessors that need the engine,
// so the context's own fields shadow them.
import { createElement } from "lwc";
import RlmSetUpQuoteWizard from "c/rlmSetUpQuoteWizard";
import runSetUpQuoteFromLWC from "@salesforce/apex/RLM_SetUpQuoteInvocable.runSetUpQuoteFromLWC";
import getSetUpQuoteStatus from "@salesforce/apex/RLM_SetUpQuoteInvocable.getSetUpQuoteStatus";
import getQuoteHierarchy from "@salesforce/apex/RLM_SetUpQuoteInvocable.getQuoteHierarchy";
import validatePortableCsvImport from "@salesforce/apex/RLM_SetUpQuoteInvocable.validatePortableCsvImport";
import startAsyncRun from "@salesforce/apex/RLM_SetUpQuoteAsyncService.startRun";
import continueAsyncRun from "@salesforce/apex/RLM_SetUpQuoteAsyncService.continueRun";
import getAsyncRunStatus from "@salesforce/apex/RLM_SetUpQuoteAsyncService.getRunStatus";

jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteInvocable.runSetUpQuoteFromLWC",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteInvocable.getSetUpQuoteStatus",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteInvocable.getQuoteHierarchy",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteInvocable.validatePortableCsvImport",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteAsyncService.startRun",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteAsyncService.continueRun",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteAsyncService.getRunStatus",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock("@salesforce/user/Id", () => ({ default: "005USER" }), {
  virtual: true,
});
// Every other Apex import the component declares is unused by these cases.
[
  "RLM_SetUpQuoteInvocable.getQuotesForModify",
  "RLM_SetUpQuoteInvocable.detectQuoteProductSetMode",
  "RLM_SetUpQuoteInvocable.getRecentQuotesForRepeatBuy",
  "RLM_SetUpQuoteInvocable.getAccountsForRepeatBuy",
  "RLM_SetUpQuoteInvocable.getRepeatBuyLines",
  "RLM_SetUpQuoteInvocable.getSetUpQuoteUiConfig",
  "RLM_SetUpQuoteLinePreview.previewQuoteLineCounts",
  "RLM_FavoriteService.getActiveFavorites",
  "RLM_FavoriteService.getActiveProductSets",
  "RLM_FavoriteService.prepareNewFavoriteQuote",
  "RLM_FavoriteService.prepareNewProductSetQuote",
  "RLM_FavoriteService.resolveProductSetTargetCount",
  "RLM_FavoriteService.runFavorite",
  "RLM_FavoriteService.runProductSet",
  "RLM_QuoteExportService.startExport",
  "RLM_QuoteExportService.getExportStatus",
].forEach((name) => {
  jest.mock(`@salesforce/apex/${name}`, () => ({ default: jest.fn() }), {
    virtual: true,
  });
});

jest.mock(
  "lightning/actions",
  () => ({ CloseActionScreenEvent: class CloseActionScreenEvent {} }),
  { virtual: true },
);
jest.mock(
  "lightning/refresh",
  () => ({ RefreshEvent: class RefreshEvent {} }),
  { virtual: true },
);

const QUOTE_ID = "0Q0000000000001";
const GROUP_ID = "0QG000000000001";
const PORTABLE_HEADER =
  "Group 1,Group 2,Group 3,Group 4,Group 5,Bundle Product,Product,Selling Model Type,Pricing Term,Pricing Term Unit,Quantity";

const portableCsv = (product) =>
  `${PORTABLE_HEADER}\nGroup A,,,,,,${product},OneTime,,,1`;

const flush = async () => {
  for (let i = 0; i < 10; i += 1) {
    // eslint-disable-next-line no-await-in-loop
    await Promise.resolve();
  }
};

const deferred = () => {
  let resolve;
  const promise = new Promise((r) => {
    resolve = r;
  });
  return { promise, resolve };
};

// Own state shadows the LWC accessors; everything else comes from the real class.
const DEFAULT_STATE = {
  step: 1,
  isCreate: true,
  newQuoteName: "New quote",
  quoteId: "",
  quoteOptions: [],
  largeDeal: false,
  largeDealRequiredByThreshold: false,
  result: null,
  loading: false,
  setupProgressMessage: "",
  _hierarchyJson: null,
  _productCountsJson: "{}",
  ungroupedProductCount: 0,
  productSetMode: "QUANTUMBIT",
  existingHierarchy: null,
  groupsToDelete: [],
  groupRenames: {},
  newSubgroupsUnderExisting: [],
  _existingGroupCounts: {},
  importMethod: null,
  csvImportData: null,
  csvFileError: null,
  csvSummary: null,
  csvFileName: null,
  createMode: "SCRATCH",
  repeatBuyAccountId: "",
  repeatBuySelectedQuoteIds: [],
  repeatBuyPayload: [],
  repeatBuyAssignments: [],
  repeatBuySelectedMasterKey: "",
  hierarchyValidationError: null,
  quoteInfoNextLocked: false,
  modifyHierarchyRail: "existing",
  modifyProductCountsRail: "existing",
  transactionType: null,
  objectApiName: "Quote",
  recordId: QUOTE_ID,
  favoriteOptions: [],
  pcmProductSetOptions: [],
  _csvReadToken: 0,
  _csvPreflightToken: null,
  _csvCurrentLineCount: 0,
  _groupDeletesApplied: false,
  _runSession: 0,
  _quoteInfoNextLockTimer: null,
};

function makeWizard(state = {}) {
  const ctx = {};
  const proto = RlmSetUpQuoteWizard.prototype;
  const seen = new Set(Object.keys(DEFAULT_STATE));
  for (let p = proto; p && p !== Object.prototype; p = Object.getPrototypeOf(p)) {
    Object.getOwnPropertyNames(p).forEach((name) => {
      if (name === "constructor" || seen.has(name)) return;
      const desc = Object.getOwnPropertyDescriptor(p, name);
      if (typeof desc.value === "function") {
        seen.add(name);
        ctx[name] = desc.value.bind(ctx);
      } else if (desc.get && !desc.set) {
        seen.add(name);
        Object.defineProperty(ctx, name, {
          get: desc.get.bind(ctx),
          configurable: true,
        });
      }
    });
  }
  Object.assign(ctx, JSON.parse(JSON.stringify(DEFAULT_STATE)), state);
  // The engine's own accessors (template, dispatchEvent) are replaced, not inherited.
  Object.defineProperty(ctx, "template", {
    value: { querySelector: () => null, querySelectorAll: () => [] },
  });
  Object.defineProperty(ctx, "dispatchEvent", { value: jest.fn() });
  ctx.sleep = jest.fn(() => Promise.resolve());
  ctx.initRepeatBuyAccount = jest.fn();
  return ctx;
}

let readers;
class FakeFileReader {
  constructor() {
    this.result = null;
    readers.push(this);
  }

  readAsText(file) {
    this.result = file.content;
  }

  // The read finishing; resolves when the handler's async work does.
  fire() {
    return this.onload();
  }
}

const filePick = (content, name = "lines.csv") => ({
  target: { files: [{ name, content }] },
});
const rail = (value) => ({ currentTarget: { dataset: { rail: value } } });
const mode = (value) => ({ currentTarget: { dataset: { mode: value } } });

const csvPayloads = () =>
  runSetUpQuoteFromLWC.mock.calls.map((c) => JSON.parse(c[0].inputJson));

beforeEach(() => {
  readers = [];
  global.FileReader = FakeFileReader;
  jest.clearAllMocks();
  window.localStorage.clear();
  runSetUpQuoteFromLWC.mockResolvedValue({ quoteId: QUOTE_ID, success: true });
});

describe("a late CSV check does not land after the seller moved on", () => {
  const existingQuoteOnCsvRail = () =>
    makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv",
    });

  const pickWhileChecking = async (wiz, content) => {
    const check = deferred();
    validatePortableCsvImport.mockReturnValueOnce(check.promise);
    wiz.handleCsvFileChange(filePick(content));
    const read = readers[readers.length - 1].fire();
    await flush();
    expect(wiz.loading).toBe(true);
    return { check, read };
  };

  test.each([
    ["Existing groups", "existing", "manual"],
    ["New groups (manual)", "manual", "manual"],
  ])(
    "existing quote: the %s rail clicked before the check returns",
    async (_label, railName, method) => {
      const wiz = existingQuoteOnCsvRail();
      const { check, read } = await pickWhileChecking(
        wiz,
        portableCsv("PROD-A"),
      );

      wiz.handleModifyRailSelect(rail(railName));
      expect(wiz.loading).toBe(false);
      check.resolve({ success: true });
      await read;

      expect(wiz.importMethod).toBe(method);
      expect(wiz.csvImportData).toBeNull();
      expect(wiz.csvSummary).toBeNull();
      expect(wiz.loading).toBe(false);
      expect(wiz.activeCsvLineItemsJson).toBeNull();

      await wiz.handleSubmit();
      expect(csvPayloads()).toHaveLength(1);
      expect(csvPayloads()[0].csvImportLineItemsJson).toBeNull();
    },
  );

  test("file A then file B, A's check resolving last: B's data is kept", async () => {
    const wiz = existingQuoteOnCsvRail();
    const checkA = deferred();
    const checkB = deferred();
    validatePortableCsvImport
      .mockReturnValueOnce(checkA.promise)
      .mockReturnValueOnce(checkB.promise);

    wiz.handleCsvFileChange(filePick(portableCsv("PROD-A"), "a.csv"));
    const readA = readers[0].fire();
    await flush();
    wiz.handleCsvFileChange(filePick(portableCsv("PROD-B"), "b.csv"));
    const readB = readers[1].fire();
    await flush();

    checkB.resolve({ success: true });
    await readB;
    expect(wiz.csvImportData.csvImportLineItemsJson).toContain("PROD-B");
    expect(wiz.loading).toBe(false);

    checkA.resolve({ success: true });
    await readA;
    expect(wiz.csvImportData.csvImportLineItemsJson).toContain("PROD-B");
    expect(wiz.csvImportData.csvImportLineItemsJson).not.toContain("PROD-A");
    expect(wiz.csvFileName).toBe("b.csv");
    expect(wiz.loading).toBe(false);
    expect(wiz.activeCsvLineItemsJson).toContain("PROD-B");
  });

  test.each([
    ["Create from scratch", "SCRATCH", "manual"],
    ["Create from previous quotes", "PREVIOUS_QUOTES", null],
  ])(
    "new quote: the %s card chosen before the check returns",
    async (_label, cardMode, method) => {
      const wiz = makeWizard({
        isCreate: true,
        createMode: "CSV",
        importMethod: "csv",
      });
      const { check, read } = await pickWhileChecking(
        wiz,
        portableCsv("PROD-A"),
      );

      wiz.handleCreateModeChange(mode(cardMode));
      expect(wiz.loading).toBe(false);
      check.resolve({ success: true });
      await read;

      expect(wiz.importMethod).toBe(method);
      expect(wiz.csvImportData).toBeNull();
      expect(wiz.csvSummary).toBeNull();
      expect(wiz.loading).toBe(false);
      expect(wiz.activeCsvLineItemsJson).toBeNull();

      await wiz.handleSubmit();
      expect(csvPayloads()).toHaveLength(1);
      expect(csvPayloads()[0].csvImportLineItemsJson).toBeNull();
    },
  );

  test("a check that returns on the CSV rail still lands (control)", async () => {
    const wiz = existingQuoteOnCsvRail();
    const { check, read } = await pickWhileChecking(wiz, portableCsv("PROD-A"));
    check.resolve({ success: true });
    await read;
    expect(wiz.csvImportData.csvImportLineItemsJson).toContain("PROD-A");
    expect(wiz.loading).toBe(false);
    expect(wiz.activeCsvLineItemsJson).toContain("PROD-A");
  });

  test("csvImportData set but importMethod manual: no CSV rows are active or sent", async () => {
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "manual",
      csvImportData: {
        hierarchyJson: '{"parents":[]}',
        csvImportLineItemsJson: JSON.stringify([
          { path: null, productIdentifier: "PROD-A", quantity: 1 },
        ]),
        formatVersion: 1,
      },
    });
    expect(wiz.activeCsvLineItemsJson).toBeNull();
    await wiz.handleSubmit();
    expect(csvPayloads()).toHaveLength(1);
    expect(csvPayloads()[0].csvImportLineItemsJson).toBeNull();
  });

  test("the same data with importMethod csv is sent (control)", () => {
    const rows = JSON.stringify([
      { path: null, productIdentifier: "PROD-A", quantity: 1 },
    ]);
    const wiz = makeWizard({
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: rows },
    });
    expect(wiz.activeCsvLineItemsJson).toBe(rows);
  });
});

describe("a plan the run would refuse is refused before any group is deleted", () => {
  const status = (qliCount) => ({
    success: true,
    qliCount,
    groupCount: 1,
    calculationStatus: "Completed",
    pendingAsyncCount: 0,
  });

  const csvRows = (n) =>
    JSON.stringify(
      Array.from({ length: n }, (_v, i) => ({
        path: "0",
        productIdentifier: `P-${i}`,
        quantity: 1,
      })),
    );

  const modifyWithDelete = (state) =>
    makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      groupsToDelete: [GROUP_ID],
      existingHierarchy: {
        parents: [{ id: GROUP_ID, name: "G", lineItemCount: 40, children: [] }],
      },
      ...state,
    });

  const expectNoDelete = () => {
    const deletes = runSetUpQuoteFromLWC.mock.calls.filter(
      (c) => JSON.parse(c[0].inputJson).groupsToDeleteJson,
    );
    expect(deletes).toHaveLength(0);
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
    expect(startAsyncRun).not.toHaveBeenCalled();
  };

  test("projected total over 15,000", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status(14000));
    const wiz = modifyWithDelete({
      largeDeal: true,
      importMethod: "manual",
      // The 40 lines of the deleted group do not bring 14,000 + 1,900 under the limit.
      _existingGroupCounts: { other: 1900 },
    });
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toBe(
      "A quote holds up to 15,000 lines. This plan would reach 15,860.",
    );
    expectNoDelete();
  });

  test("existing-group additions that fill the CSV batch", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status(100));
    const wiz = modifyWithDelete({
      largeDeal: true,
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: csvRows(10) },
      _existingGroupCounts: { other: 4000 },
    });
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toMatch(/fill the certified CSV batch/);
    expectNoDelete();
  });

  test("CSV landing at exactly 500 lines on a standard quote", async () => {
    // 40 current - 40 in the deleted group + 500 CSV lines = 500.
    getSetUpQuoteStatus.mockResolvedValue(status(40));
    const wiz = modifyWithDelete({
      largeDeal: false,
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: csvRows(500) },
    });
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toBe(
      "A CSV that keeps the quote standard holds fewer than 500 lines. Mark the quote Large Deal for more.",
    );
    expectNoDelete();
  });

  test("CSV landing at 499 lines on a standard quote is not refused by that rule", async () => {
    let removed = false;
    runSetUpQuoteFromLWC.mockImplementation(async () => {
      removed = true;
      return { quoteId: QUOTE_ID, success: true };
    });
    getSetUpQuoteStatus.mockImplementation(async () =>
      status(removed ? 0 : 40),
    );
    const wiz = modifyWithDelete({
      largeDeal: false,
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: csvRows(499) },
    });
    wiz.runLargeDealCsvBatches = jest.fn(async () => ({
      quoteId: QUOTE_ID,
      success: true,
    }));
    await wiz.handleSubmit();
    expect(csvPayloads().filter((p) => p.groupsToDeleteJson)).toHaveLength(1);
    expect(wiz.runLargeDealCsvBatches).toHaveBeenCalledTimes(1);
    expect(wiz.result.success).toBe(true);
  });

  test("control: a plan under every limit removes the groups", async () => {
    let removed = false;
    runSetUpQuoteFromLWC.mockImplementation(async () => {
      removed = true;
      return { quoteId: QUOTE_ID, success: true };
    });
    getSetUpQuoteStatus.mockImplementation(async () =>
      status(removed ? 60 : 100),
    );
    const wiz = modifyWithDelete({
      largeDeal: true,
      importMethod: "manual",
      _existingGroupCounts: { other: 50 },
    });
    wiz.runLargeDealAtomic = jest.fn(async () => ({
      quoteId: QUOTE_ID,
      success: true,
    }));
    await wiz.handleSubmit();

    const deletes = csvPayloads().filter((p) => p.groupsToDeleteJson);
    expect(deletes).toHaveLength(1);
    expect(JSON.parse(deletes[0].groupsToDeleteJson)).toEqual([GROUP_ID]);
    expect(wiz.runLargeDealAtomic).toHaveBeenCalledTimes(1);
    expect(wiz.runLargeDealAtomic.mock.calls[0][0].groupsToDeleteJson).toBeNull();
    expect(wiz.result.success).toBe(true);
  });
});

describe("a reset while a CSV check is pending", () => {
  test("the late result does not land and loading is false", async () => {
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv",
    });
    const check = deferred();
    validatePortableCsvImport.mockReturnValueOnce(check.promise);
    wiz.handleCsvFileChange(filePick(portableCsv("PROD-A")));
    const read = readers[0].fire();
    await flush();
    expect(wiz.loading).toBe(true);

    wiz.resetWizardState();
    expect(wiz.loading).toBe(false);
    check.resolve({ success: true });
    await read;

    expect(wiz.csvImportData).toBeNull();
    expect(wiz.csvSummary).toBeNull();
    expect(wiz.loading).toBe(false);
    expect(wiz.activeCsvLineItemsJson).toBeNull();
  });
});

describe("the saved background run", () => {
  const KEY = `rlmSetupQuoteActiveRun:005USER:${QUOTE_ID}`;
  const OTHER_KEY = "rlmSetupQuoteActiveRun:005USER:0Q0000000000002";
  const running = {
    success: true,
    terminal: false,
    status: "Running",
    quoteId: QUOTE_ID,
  };
  const completed = {
    success: true,
    terminal: true,
    status: "Completed",
    quoteId: QUOTE_ID,
    persistedLineCount: 7,
  };

  test("the key holds the user id and the record id", () => {
    expect(makeWizard({ recordId: QUOTE_ID }).activeRunStorageKey).toBe(KEY);
    expect(makeWizard({ recordId: "0Q0000000000002" }).activeRunStorageKey).toBe(
      OTHER_KEY,
    );
  });

  test("starting a run saves its id under that key", async () => {
    startAsyncRun.mockResolvedValue({
      success: true,
      runId: "RUN1",
      quoteId: QUOTE_ID,
    });
    const wiz = makeWizard({ recordId: QUOTE_ID });
    await wiz.startAsyncPlan({ quoteId: QUOTE_ID });
    expect(window.localStorage.getItem(KEY)).toBe("RUN1");
  });

  test("resuming removes the legacy single-slot keys", async () => {
    window.localStorage.setItem("rlmSetupQuoteActiveRunId", "OLD");
    window.localStorage.setItem("rlmSetupQuoteActiveRunContext", "{}");
    await makeWizard({ recordId: QUOTE_ID }).resumeSavedAsyncRun();
    expect(window.localStorage.getItem("rlmSetupQuoteActiveRunId")).toBeNull();
    expect(
      window.localStorage.getItem("rlmSetupQuoteActiveRunContext"),
    ).toBeNull();
    expect(getAsyncRunStatus).not.toHaveBeenCalled();
  });

  test("a run saved under record A is not resumed on record B", async () => {
    window.localStorage.setItem(KEY, "RUN1");
    const wiz = makeWizard({ recordId: "0Q0000000000002" });
    await wiz.resumeSavedAsyncRun();
    expect(getAsyncRunStatus).not.toHaveBeenCalled();
    expect(wiz.result).toBeNull();
    expect(window.localStorage.getItem(KEY)).toBe("RUN1");
  });

  test("a saved terminal run on its own record shows the result and clears the key", async () => {
    window.localStorage.setItem(KEY, "RUN1");
    getAsyncRunStatus.mockResolvedValue(completed);
    const wiz = makeWizard({ recordId: QUOTE_ID });
    await wiz.resumeSavedAsyncRun();
    expect(getAsyncRunStatus).toHaveBeenCalledWith({ runId: "RUN1" });
    expect(wiz.result.success).toBe(true);
    expect(wiz.step).toBe(8);
    expect(window.localStorage.getItem(KEY)).toBeNull();
  });

  test("following a resumed run fails: the run is reported as continuing and the key is kept", async () => {
    window.localStorage.setItem(KEY, "RUN1");
    getAsyncRunStatus.mockResolvedValue(running);
    continueAsyncRun.mockRejectedValue(new Error("network"));
    const wiz = makeWizard({ recordId: QUOTE_ID });
    await wiz.resumeSavedAsyncRun();
    expect(continueAsyncRun).toHaveBeenCalled();
    expect(wiz.loading).toBe(false);
    expect(wiz.step).toBe(8);
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toMatch(/continues in the background/);
    expect(wiz.result.runId).toBe("RUN1");
    expect(window.localStorage.getItem(KEY)).toBe("RUN1");
  });

  test("a status read that fails before watching starts clears the key (control)", async () => {
    window.localStorage.setItem(KEY, "RUN1");
    getAsyncRunStatus.mockRejectedValue(new Error("gone"));
    const wiz = makeWizard({ recordId: QUOTE_ID });
    await wiz.resumeSavedAsyncRun();
    expect(window.localStorage.getItem(KEY)).toBeNull();
    expect(wiz.result).toBeNull();
  });

  test("a terminal run removes the key only when it still holds that run id", async () => {
    continueAsyncRun.mockResolvedValue(completed);
    const wiz = makeWizard({ recordId: QUOTE_ID });

    window.localStorage.setItem(KEY, "RUN2");
    const other = await wiz.monitorAsyncRun("RUN1");
    expect(other.success).toBe(true);
    expect(window.localStorage.getItem(KEY)).toBe("RUN2");

    await wiz.monitorAsyncRun("RUN2");
    expect(window.localStorage.getItem(KEY)).toBeNull();
  });

  describe("a finished run's line count comes from the quote, not the run row", () => {
    const readOf = (qliCount) => ({ success: true, qliCount });
    // The run row's saved count trails the stored lines by up to about a minute.
    const staleDone = { ...completed, persistedLineCount: 0 };
    const staleFailed = {
      success: true,
      terminal: true,
      status: "Failed",
      quoteId: QUOTE_ID,
      errorMessage: "Pricing failed.",
      persistedLineCount: 0,
    };

    beforeEach(() => {
      getSetUpQuoteStatus.mockReset();
    });

    test("a completed run reports the quote's count when the row says 0", async () => {
      getSetUpQuoteStatus.mockResolvedValue(readOf(5200));
      continueAsyncRun.mockResolvedValue(staleDone);
      const wiz = makeWizard({ recordId: QUOTE_ID });
      const result = await wiz.monitorAsyncRun("RUN1");
      expect(getSetUpQuoteStatus.mock.calls[0][0].quoteId).toBe(QUOTE_ID);
      expect(result.success).toBe(true);
      expect(result.warningMessage).toContain("holds 5,200 line(s)");
      expect(result.warningMessage).not.toMatch(/with 0 total/);
    });

    test("a resumed run reports the quote's count the same way", async () => {
      window.localStorage.setItem(KEY, "RUN1");
      getAsyncRunStatus.mockResolvedValue(staleDone);
      getSetUpQuoteStatus.mockResolvedValue(readOf(600));
      const wiz = makeWizard({ recordId: QUOTE_ID });
      await wiz.resumeSavedAsyncRun();
      expect(wiz.result.success).toBe(true);
      expect(wiz.result.warningMessage).toContain("holds 600 line(s)");
    });

    test("a count read that fails shows no count", async () => {
      getSetUpQuoteStatus.mockRejectedValue(new Error("gone"));
      continueAsyncRun.mockResolvedValue(staleDone);
      const wiz = makeWizard({ recordId: QUOTE_ID });
      const result = await wiz.monitorAsyncRun("RUN1");
      expect(result.success).toBe(true);
      expect(result.warningMessage).not.toMatch(/holds|\d line/);

      getSetUpQuoteStatus.mockResolvedValue({ success: false });
      const refused = await wiz.monitorAsyncRun("RUN1");
      expect(refused.warningMessage).not.toMatch(/holds/);
    });

    test("the count is read from the string the Apex method returns", async () => {
      getSetUpQuoteStatus.mockResolvedValue(JSON.stringify(readOf(4999)));
      continueAsyncRun.mockResolvedValue(staleDone);
      const wiz = makeWizard({ recordId: QUOTE_ID });
      const result = await wiz.monitorAsyncRun("RUN1");
      expect(result.warningMessage).toContain("holds 4,999 line(s)");
    });

    test("a failed run whose count read fails shows no count", async () => {
      getSetUpQuoteStatus.mockRejectedValue(new Error("gone"));
      continueAsyncRun.mockResolvedValue(staleFailed);
      const wiz = makeWizard({ recordId: QUOTE_ID });
      const result = await wiz.monitorAsyncRun("RUN1");
      expect(result.errorMessage).toBe("Pricing failed.");
    });

    test("a failed run adds the count only when the quote holds lines", async () => {
      continueAsyncRun.mockResolvedValue(staleFailed);
      const wiz = makeWizard({ recordId: QUOTE_ID });

      getSetUpQuoteStatus.mockResolvedValue(readOf(0));
      const empty = await wiz.monitorAsyncRun("RUN1");
      expect(empty.success).toBe(false);
      expect(empty.errorMessage).toBe("Pricing failed.");

      getSetUpQuoteStatus.mockResolvedValue(readOf(1200));
      const partial = await wiz.monitorAsyncRun("RUN1");
      expect(partial.errorMessage).toBe(
        "Pricing failed. The quote holds 1,200 line(s).",
      );
    });
  });
});

describe("a CSV into an existing quote expects only the groups the quote lacks", () => {
  const node = (name, children = [], id) => ({ id, name, children });
  const rows = JSON.stringify([
    { path: "0", productIdentifier: "P-1", quantity: 1 },
  ]);

  // A rejected read set by one case must not reach the next.
  beforeEach(() => getQuoteHierarchy.mockReset());
  afterAll(() => getQuoteHierarchy.mockReset());

  // The group count the run is told to reach, for a quote holding `groups`
  // groups whose tree is `quoteTree`, importing a file whose tree is `fileTree`.
  const floorFor = async ({ groups, quoteTree, fileTree, renames, fails }) => {
    getSetUpQuoteStatus.mockResolvedValue({
      success: true,
      qliCount: 10,
      groupCount: groups,
    });
    if (fails) getQuoteHierarchy.mockRejectedValue(new Error("no access"));
    else
      getQuoteHierarchy.mockResolvedValue(
        JSON.stringify({ parents: quoteTree }),
      );
    const wiz = makeWizard({ isCreate: false, quoteId: QUOTE_ID });
    wiz.runAsyncPlan = jest.fn(async () => ({ success: true }));
    await wiz.runLargeDealCsvBatches({
      quoteId: QUOTE_ID,
      largeDeal: true,
      csvImportLineItemsJson: rows,
      hierarchyJson: JSON.stringify({ parents: fileTree }),
      groupRenamesJson: renames ? JSON.stringify(renames) : null,
    });
    expect(getQuoteHierarchy).toHaveBeenCalledWith({ quoteId: QUOTE_ID });
    return wiz.runAsyncPlan.mock.calls[0][0].batches[0].expectedGroupCount;
  };

  test("a file wholly into groups the quote has expects no new group", async () => {
    const floor = await floorFor({
      groups: 2,
      quoteTree: [node("Group A", [node("Sub")])],
      // The server matches paths without case or spaces.
      fileTree: [node(" group a ", [node("S ub")])],
    });
    expect(floor).toBe(2);
  });

  test("a file partly into groups the quote has expects only the others", async () => {
    const floor = await floorFor({
      groups: 2,
      quoteTree: [node("Group A", [node("Sub")])],
      fileTree: [node("Group A", [node("Sub"), node("New")]), node("Group B")],
    });
    expect(floor).toBe(4);
  });

  test("a wholly new file on a quote without groups expects every group once", async () => {
    const floor = await floorFor({
      groups: 0,
      quoteTree: [],
      // The parser already joins "A" and "a"; the count joins them too if a tree has both.
      fileTree: [node("A", [node("Child")]), node("a"), node("B")],
    });
    expect(floor).toBe(3);
  });

  test("a group renamed in the same run is matched by its new name", async () => {
    const floor = await floorFor({
      groups: 1,
      quoteTree: [node("Old", [], GROUP_ID)],
      fileTree: [node("Group A")],
      renames: { [GROUP_ID]: "Group A" },
    });
    expect(floor).toBe(1);
  });

  test("when the quote's groups cannot be read, no new group is expected", async () => {
    const floor = await floorFor({
      groups: 3,
      fails: true,
      fileTree: [node("Group A"), node("Group B")],
    });
    expect(floor).toBe(3);
  });
});

describe("the empty quote a Favorite or Product Set is added to", () => {
  test.each([
    ["Favorite", { createMode: "FAVORITE", favoriteDeveloperName: "Gold" }, "Gold"],
    [
      "Product Set",
      { createMode: "PRODUCT_SET", pcmProductSetDeveloperName: "Set_One" },
      "Set_One",
    ],
  ])(
    "%s: the create sends the recipe and no CSV, as the Apex shell accepts",
    async (_label, state, recipe) => {
      runSetUpQuoteFromLWC.mockResolvedValue({
        success: false,
        errorMessage: "stop here",
      });
      const wiz = makeWizard({
        isCreate: true,
        quoteId: "",
        recordId: "001000000000001",
        objectApiName: "Account",
        newQuoteName: "From a recipe",
        ...state,
      });
      const result = await wiz.runFavoriteFlow();
      expect(result.success).toBe(false);
      expect(csvPayloads()).toHaveLength(1);
      const sent = csvPayloads()[0];
      expect(sent.isCreate).toBe(true);
      expect(sent.favoriteDeveloperName).toBe(recipe);
      expect(sent.csvImportLineItemsJson).toBeNull();
      expect(sent.hierarchyJson).toBe('{"parents":[]}');
      expect(sent.productCountsJson).toBe("{}");
      expect(sent.ungroupedProductCount).toBe(0);
    },
  );
});

describe("reopening the builder resumes the saved run once the record id is there", () => {
  const KEY = `rlmSetupQuoteActiveRun:005USER:${QUOTE_ID}`;
  const OTHER_KEY = "rlmSetupQuoteActiveRun:005USER:0Q0000000000002";
  const done = {
    success: true,
    terminal: true,
    status: "Completed",
    quoteId: QUOTE_ID,
    persistedLineCount: 3,
  };

  // The real component, so recordId runs its own accessor as the platform sets it.
  const mount = () => {
    const el = createElement("c-rlm-set-up-quote-wizard", {
      is: RlmSetUpQuoteWizard,
    });
    document.body.appendChild(el);
    return el;
  };

  beforeEach(() => {
    window.localStorage.setItem(KEY, "RUN1");
    window.localStorage.setItem(OTHER_KEY, "RUN2");
    getAsyncRunStatus.mockResolvedValue(done);
  });

  afterEach(() => {
    while (document.body.firstChild) {
      document.body.removeChild(document.body.firstChild);
    }
  });

  test("recordId set after connectedCallback resumes, once", async () => {
    const el = mount();
    await flush();
    expect(getAsyncRunStatus).not.toHaveBeenCalled();
    el.recordId = QUOTE_ID;
    await flush();
    expect(getAsyncRunStatus).toHaveBeenCalledTimes(1);
    expect(getAsyncRunStatus.mock.calls[0][0].runId).toBe("RUN1");
    el.recordId = "0Q0000000000002";
    await flush();
    expect(getAsyncRunStatus).toHaveBeenCalledTimes(1);
  });

  test("recordId set before connectedCallback resumes once", async () => {
    const el = createElement("c-rlm-set-up-quote-wizard", {
      is: RlmSetUpQuoteWizard,
    });
    el.recordId = QUOTE_ID;
    document.body.appendChild(el);
    await flush();
    expect(getAsyncRunStatus).toHaveBeenCalledTimes(1);
    expect(getAsyncRunStatus.mock.calls[0][0].runId).toBe("RUN1");
    el.recordId = QUOTE_ID;
    await flush();
    expect(getAsyncRunStatus).toHaveBeenCalledTimes(1);
  });

  test("a recordId that never arrives does not resume or read a saved key", async () => {
    const getItem = jest.spyOn(Storage.prototype, "getItem");
    mount();
    await flush();
    expect(getAsyncRunStatus).not.toHaveBeenCalled();
    expect(
      getItem.mock.calls.filter((c) => String(c[0]).startsWith("rlmSetupQuoteActiveRun:")),
    ).toHaveLength(0);
    getItem.mockRestore();
  });
});

describe("Close stays clickable during a run", () => {
  // Jest has no layout engine, so this pins the rule that puts Close above the spinner.
  const fs = require("fs");
  const path = require("path");
  const css = fs.readFileSync(
    path.join(__dirname, "..", "rlmSetUpQuoteWizard.css"),
    "utf8",
  );
  const html = fs.readFileSync(
    path.join(__dirname, "..", "rlmSetUpQuoteWizard.html"),
    "utf8",
  );

  test("the header Close button is positioned above the spinner's z-index", () => {
    expect(html).toMatch(/alternative-text="Close"[^>]*class="close-btn"/);
    const rule = css.match(/(?:^|\n)\.close-btn\s*\{([^}]*)\}/)[1];
    expect(rule).toMatch(/position:\s*relative/);
    expect(Number(rule.match(/z-index:\s*(\d+)/)[1])).toBeGreaterThan(9051);
  });
});

describe("an earlier failed run does not refuse a later one", () => {
  const status = (extra = {}) => ({
    success: true,
    qliCount: 4000,
    groupCount: 1,
    failedAsyncCount: 0,
    revenueErrorCount: 0,
    serverNowMs: 1000000,
    ...extra,
  });

  test("a read outside a run asks for no failure window", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status());
    const wiz = makeWizard({ _runWindowStartMs: null });
    await wiz.readSetUpQuoteStatus(QUOTE_ID);
    expect(getSetUpQuoteStatus).toHaveBeenCalledWith({
      quoteId: QUOTE_ID,
      sinceMs: null,
    });
  });

  test("a run's first read opens its window from the server clock", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status());
    const wiz = makeWizard({ _runWindowStartMs: -1 });
    await wiz.readSetUpQuoteStatus(QUOTE_ID);
    expect(getSetUpQuoteStatus.mock.calls[0][0].sinceMs).toBe(-1);
    await wiz.readSetUpQuoteStatus(QUOTE_ID);
    expect(getSetUpQuoteStatus.mock.calls[1][0].sinceMs).toBe(990000);
  });

  test("a failure counted for the present run still stops it", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status({ failedAsyncCount: 1 }));
    const wiz = makeWizard({ _runWindowStartMs: 990000 });
    await expect(wiz.readSetUpQuoteStatus(QUOTE_ID)).rejects.toThrow(
      /processing failed/,
    );
  });

  test("a submit opens the window and closes it when the run ends", async () => {
    const wiz = makeWizard();
    const seen = [];
    wiz.submitRun = jest.fn(async () => {
      seen.push(wiz._runWindowStartMs);
    });
    await wiz.handleSubmit();
    expect(seen).toEqual([-1]);
    expect(wiz._runWindowStartMs).toBeNull();
  });
});

describe("a failed create says what it left behind", () => {
  const fail = { success: false, errorMessage: "Lines could not be added." };
  const read = (qliCount, pendingAsyncCount = 0, groupCount = 0) =>
    getSetUpQuoteStatus.mockResolvedValue({
      success: true,
      qliCount,
      groupCount,
      pendingAsyncCount,
    });

  test("a run that ended with no lines saved leaves an empty quote, and says so", async () => {
    read(0);
    const wiz = makeWizard({
      _createdQuoteId: QUOTE_ID,
      activeAsyncRunId: null,
      result: { ...fail },
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.quoteId).toBe(QUOTE_ID);
    expect(wiz.result.errorMessage).toContain("Lines could not be added.");
    expect(wiz.result.errorMessage).toContain("is still there, empty");
    expect(wiz._createdQuoteId).toBeNull();
  });

  test("a run that failed with lines saved is not called empty and is not to be retried blind", async () => {
    read(2000);
    const wiz = makeWizard({
      _createdQuoteId: QUOTE_ID,
      activeAsyncRunId: null,
      result: { ...fail },
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.errorMessage).not.toMatch(/empty|delete|try again/);
    expect(wiz.result.errorMessage).toContain("check it before running again");
  });

  test("a run the poll gave up on may still be going: no empty, delete or retry wording", async () => {
    read(0);
    const wiz = makeWizard({
      _createdQuoteId: QUOTE_ID,
      activeAsyncRunId: "0AJ000000000001",
      result: { ...fail },
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.errorMessage).not.toMatch(/empty|delete|try again/);
    expect(wiz.result.errorMessage).toContain("may still be adding lines");
    expect(getSetUpQuoteStatus).not.toHaveBeenCalled();
  });

  test("groups saved with no lines is not called empty", async () => {
    read(0, 0, 3);
    const wiz = makeWizard({
      _createdQuoteId: QUOTE_ID,
      activeAsyncRunId: null,
      result: { ...fail },
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.errorMessage).not.toMatch(/empty|delete|try again/);
    expect(wiz.result.errorMessage).toContain("check it before running again");
  });

  test("work still pending on the quote is not called empty", async () => {
    read(0, 1);
    const wiz = makeWizard({
      _createdQuoteId: QUOTE_ID,
      activeAsyncRunId: null,
      result: { ...fail },
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.errorMessage).not.toMatch(/empty|delete|try again/);
  });

  test("a status read that fails keeps the cautious advice", async () => {
    getSetUpQuoteStatus.mockRejectedValue(new Error("read failed"));
    const wiz = makeWizard({
      _createdQuoteId: QUOTE_ID,
      activeAsyncRunId: null,
      result: { ...fail },
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.errorMessage).not.toMatch(/empty|delete|try again/);
    expect(wiz.result.quoteId).toBe(QUOTE_ID);
  });

  test("a success is left as it is", async () => {
    const wiz = makeWizard({
      _createdQuoteId: QUOTE_ID,
      result: { success: true, quoteId: QUOTE_ID },
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.errorMessage).toBeUndefined();
    expect(getSetUpQuoteStatus).not.toHaveBeenCalled();
  });

  test("a failure with no quote created gets no note", async () => {
    const wiz = makeWizard({
      _createdQuoteId: null,
      result: { success: false, errorMessage: "Nope." },
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.errorMessage).toBe("Nope.");
  });
});

describe("a run's first status read can refuse", () => {
  test("a failure counted on the first read of a run stops it", async () => {
    getSetUpQuoteStatus.mockResolvedValue({
      success: true,
      qliCount: 0,
      groupCount: 0,
      failedAsyncCount: 1,
      revenueErrorCount: 0,
      serverNowMs: 1000000,
    });
    const wiz = makeWizard({ _runWindowStartMs: -1 });
    await expect(wiz.readSetUpQuoteStatus(QUOTE_ID)).rejects.toThrow(
      /failed async work/,
    );
    expect(getSetUpQuoteStatus.mock.calls[0][0].sinceMs).toBe(-1);
  });
});
