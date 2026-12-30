// The builder is driven here through its real handlers on a plain context object rather than
// through the DOM: the class's prototype methods and read-only getters are bound onto a context
// that holds the state fields a case needs. State fields are LWC accessors that need the engine,
// so the context's own fields shadow them.
import { createElement } from "lwc";
import RlmSetUpQuoteWizard from "c/rlmSetUpQuoteWizard";
import runSetUpQuoteFromLWC from "@salesforce/apex/RLM_SetUpQuoteInvocable.runSetUpQuoteFromLWC";
import getRepeatBuyLines from "@salesforce/apex/RLM_SetUpQuoteInvocable.getRepeatBuyLines";
import getSetUpQuoteStatus from "@salesforce/apex/RLM_SetUpQuoteInvocable.getSetUpQuoteStatus";
import getQuoteHierarchy from "@salesforce/apex/RLM_SetUpQuoteInvocable.getQuoteHierarchy";
import validatePortableCsvImport from "@salesforce/apex/RLM_SetUpQuoteInvocable.validatePortableCsvImport";
import previewQuoteLineCounts from "@salesforce/apex/RLM_SetUpQuoteLinePreview.previewQuoteLineCounts";
import getActiveFavorites from "@salesforce/apex/RLM_FavoriteService.getActiveFavorites";
import startAsyncRun from "@salesforce/apex/RLM_SetUpQuoteAsyncService.startRun";
import continueAsyncRun from "@salesforce/apex/RLM_SetUpQuoteAsyncService.continueRun";
import getAsyncRunStatus from "@salesforce/apex/RLM_SetUpQuoteAsyncService.getRunStatus";
import { readFileSync } from "fs";
import { join } from "path";

/* global __dirname */

jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteInvocable.getRepeatBuyLines",
  () => ({ default: jest.fn() }),
  { virtual: true }
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteInvocable.runSetUpQuoteFromLWC",
  () => ({ default: jest.fn() }),
  { virtual: true }
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteInvocable.getSetUpQuoteStatus",
  () => ({ default: jest.fn() }),
  { virtual: true }
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteInvocable.getQuoteHierarchy",
  () => ({ default: jest.fn() }),
  { virtual: true }
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteInvocable.validatePortableCsvImport",
  () => ({ default: jest.fn() }),
  { virtual: true }
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteLinePreview.previewQuoteLineCounts",
  () => ({ default: jest.fn() }),
  { virtual: true }
);
jest.mock(
  "@salesforce/apex/RLM_FavoriteService.getActiveFavorites",
  () => ({ default: jest.fn() }),
  { virtual: true }
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteAsyncService.startRun",
  () => ({ default: jest.fn() }),
  { virtual: true }
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteAsyncService.continueRun",
  () => ({ default: jest.fn() }),
  { virtual: true }
);
jest.mock(
  "@salesforce/apex/RLM_SetUpQuoteAsyncService.getRunStatus",
  () => ({ default: jest.fn() }),
  { virtual: true }
);
jest.mock("@salesforce/user/Id", () => ({ default: "005USER" }), {
  virtual: true
});
// Every other Apex import the component declares is unused by these cases.
[
  "RLM_SetUpQuoteInvocable.getQuotesForModify",
  "RLM_SetUpQuoteInvocable.detectQuoteProductSetMode",
  "RLM_SetUpQuoteInvocable.getRecentQuotesForRepeatBuy",
  "RLM_SetUpQuoteInvocable.getAccountsForRepeatBuy",
  "RLM_SetUpQuoteInvocable.getSetUpQuoteUiConfig",
  "RLM_FavoriteService.getActiveProductSets",
  "RLM_FavoriteService.prepareNewFavoriteQuote",
  "RLM_FavoriteService.prepareNewProductSetQuote",
  "RLM_FavoriteService.resolveProductSetTargetCount",
  "RLM_FavoriteService.runFavorite",
  "RLM_FavoriteService.runProductSet",
  "RLM_QuoteExportService.startExport",
  "RLM_QuoteExportService.getExportStatus"
].forEach((name) => {
  jest.mock(`@salesforce/apex/${name}`, () => ({ default: jest.fn() }), {
    virtual: true
  });
});

jest.mock(
  "lightning/actions",
  () => ({ CloseActionScreenEvent: class CloseActionScreenEvent {} }),
  { virtual: true }
);
jest.mock(
  "lightning/refresh",
  () => ({ RefreshEvent: class RefreshEvent {} }),
  { virtual: true }
);

const QUOTE_ID = "0Q0000000000001";
const GROUP_ID = "0QG000000000001";
const PORTABLE_HEADER =
  "Group 1,Group 2,Group 3,Group 4,Group 5,Bundle Product,Product,Selling Model Type,Pricing Term,Pricing Term Unit,Quantity";

const portableCsv = (product) =>
  `${PORTABLE_HEADER}\nGroup A,,,,,,${product},OneTime,,,1`;

const LEGACY_HEADER =
  "Group 1,Group 2,Group 3,Group 4,Group 5,Bundle Product,Product,Quantity";
const legacyCsv = (product) =>
  `${LEGACY_HEADER}\nGroup A,,,,,,${product},1`;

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
  _statusReadToken: 0,
  _statusReadPending: null,
  _runSession: 0,
  _quoteInfoNextLockTimer: null
};

function makeWizard(state = {}) {
  const ctx = {};
  const proto = RlmSetUpQuoteWizard.prototype;
  const seen = new Set(Object.keys(DEFAULT_STATE));
  for (
    let p = proto;
    p && p !== Object.prototype;
    p = Object.getPrototypeOf(p)
  ) {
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
          configurable: true
        });
      }
    });
  }
  Object.assign(ctx, JSON.parse(JSON.stringify(DEFAULT_STATE)), state);
  // The engine's own accessors (template, dispatchEvent) are replaced, not inherited.
  Object.defineProperty(ctx, "template", {
    value: { querySelector: () => null, querySelectorAll: () => [] }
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
  target: { files: [{ name, content }] }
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
      modifyHierarchyRail: "csv"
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
    ["New groups (manual)", "manual", "manual"]
  ])(
    "existing quote: the %s rail clicked before the check returns",
    async (_label, railName, method) => {
      const wiz = existingQuoteOnCsvRail();
      const { check, read } = await pickWhileChecking(
        wiz,
        portableCsv("PROD-A")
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
    }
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
    ["Create from previous quotes", "PREVIOUS_QUOTES", null]
  ])(
    "new quote: the %s card chosen before the check returns",
    async (_label, cardMode, method) => {
      const wiz = makeWizard({
        isCreate: true,
        createMode: "CSV",
        importMethod: "csv"
      });
      const { check, read } = await pickWhileChecking(
        wiz,
        portableCsv("PROD-A")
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
    }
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
          { path: null, productIdentifier: "PROD-A", quantity: 1 }
        ]),
        formatVersion: 1
      }
    });
    expect(wiz.activeCsvLineItemsJson).toBeNull();
    await wiz.handleSubmit();
    expect(csvPayloads()).toHaveLength(1);
    expect(csvPayloads()[0].csvImportLineItemsJson).toBeNull();
  });

  test("the same data with importMethod csv is sent (control)", () => {
    const rows = JSON.stringify([
      { path: null, productIdentifier: "PROD-A", quantity: 1 }
    ]);
    const wiz = makeWizard({
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: rows }
    });
    expect(wiz.activeCsvLineItemsJson).toBe(rows);
  });
});

describe("a reset while a CSV check is pending", () => {
  test("the late result does not land and loading is false", async () => {
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv"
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
    quoteId: QUOTE_ID
  };
  const completed = {
    success: true,
    terminal: true,
    status: "Completed",
    quoteId: QUOTE_ID,
    persistedLineCount: 7
  };

  test("the key holds the user id and the record id", () => {
    expect(makeWizard({ recordId: QUOTE_ID }).activeRunStorageKey).toBe(KEY);
    expect(
      makeWizard({ recordId: "0Q0000000000002" }).activeRunStorageKey
    ).toBe(OTHER_KEY);
  });

  test("starting a run saves its id under that key", async () => {
    startAsyncRun.mockResolvedValue({
      success: true,
      runId: "RUN1",
      quoteId: QUOTE_ID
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
      window.localStorage.getItem("rlmSetupQuoteActiveRunContext")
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
      persistedLineCount: 0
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
        "Pricing failed. The quote holds 1,200 line(s)."
      );
    });
  });
});

describe("a CSV into an existing quote never expects more groups than the quote holds at the start", () => {
  // The server puts rows into the quote's own groups when the names match
  // (without case or spaces) and never removes a group, so the floor each batch
  // is sent is the quote's group count when the run starts.
  const OTHER_ID = "0QG000000000002";
  const row = (groups, product = "PROD-A") => {
    const cols = [...groups, "", "", "", "", ""].slice(0, 5);
    return `${cols.join(",")},,${product},OneTime,,,1`;
  };
  const csv = (rows) => [PORTABLE_HEADER, ...rows].join("\n");
  const quoteTree = (...names) => ({
    parents: names.map((name, i) => ({
      id: i === 0 ? GROUP_ID : OTHER_ID,
      name,
      lineItemCount: 5,
      children: []
    }))
  });

  const floorsFor = async ({ content, groups, tree, state = {} }) => {
    getSetUpQuoteStatus.mockImplementation(async () => ({
      success: true,
      qliCount: 10,
      groupCount: groups,
      calculationStatus: "Completed",
      pendingAsyncCount: 0
    }));
    validatePortableCsvImport.mockResolvedValue({ success: true });
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv",
      largeDeal: true,
      existingHierarchy: tree,
      ...state
    });
    wiz.handleCsvFileChange(filePick(content));
    await readers[readers.length - 1].fire();
    expect(wiz.csvFileError).toBeNull();
    wiz._hierarchyJson = wiz.csvImportData.hierarchyJson;
    wiz.runAsyncPlan = jest.fn(async () => ({
      quoteId: QUOTE_ID,
      success: true
    }));
    await wiz.handleSubmit();
    expect(wiz.runAsyncPlan).toHaveBeenCalledTimes(1);
    return wiz.runAsyncPlan.mock.calls[0][0].batches.map(
      (b) => b.expectedGroupCount
    );
  };

  test.each([
    [
      "wholly into existing groups",
      [row(["Group A", "Sub"])],
      2,
      quoteTree("Group A")
    ],
    [
      "the same group in other case and spacing",
      [row([" group  a "])],
      1,
      quoteTree("Group A")
    ],
    [
      "partly into existing groups",
      [row(["Group A"]), row(["Group B"])],
      1,
      quoteTree("Group A")
    ],
    [
      "a new child under an existing parent",
      [row(["Group A", "New"])],
      1,
      quoteTree("Group A")
    ],
    [
      "wholly new groups",
      [row(["Group B"]), row(["Group C"])],
      1,
      quoteTree("Group A")
    ],
    ["a quote with no groups", [row(["Group A"])], 0, { parents: [] }],
    ["rows with no group", [row([])], 1, quoteTree("Group A")]
  ])(
    "%s: every batch expects the start count",
    async (_label, rows, groups, tree) => {
      const floors = await floorsFor({ content: csv(rows), groups, tree });
      expect(floors).toEqual([groups]);
    }
  );

  test("a group renamed in the builder to a name in the file", async () => {
    const floors = await floorsFor({
      content: csv([row(["Group A"])]),
      groups: 1,
      tree: quoteTree("Old"),
      state: { groupRenames: { [GROUP_ID]: "Group A" } }
    });
    expect(floors).toEqual([1]);
  });

  test("9,000 rows into existing groups: all three batches expect the start count", async () => {
    const rows = Array.from({ length: 9000 }, (_v, i) =>
      row(["Group A"], `PROD-${i}`)
    );
    const floors = await floorsFor({
      content: csv(rows),
      groups: 3,
      tree: quoteTree("Group A")
    });
    expect(floors).toEqual([3, 3, 3]);
  });
});

describe("the empty quote a Favorite or Product Set is added to", () => {
  test.each([
    [
      "Favorite",
      { createMode: "FAVORITE", favoriteDeveloperName: "Gold" },
      "Gold"
    ],
    [
      "Product Set",
      { createMode: "PRODUCT_SET", pcmProductSetDeveloperName: "Set_One" },
      "Set_One"
    ]
  ])(
    "%s: the create sends the recipe and no CSV, as the Apex shell accepts",
    async (_label, state, recipe) => {
      runSetUpQuoteFromLWC.mockResolvedValue({
        success: false,
        errorMessage: "stop here"
      });
      const wiz = makeWizard({
        isCreate: true,
        quoteId: "",
        recordId: "001000000000001",
        objectApiName: "Account",
        newQuoteName: "From a recipe",
        ...state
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
    }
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
    persistedLineCount: 3
  };

  // The real component, so recordId runs its own accessor as the platform sets it.
  const mount = () => {
    const el = createElement("c-rlm-set-up-quote-wizard", {
      is: RlmSetUpQuoteWizard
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
      is: RlmSetUpQuoteWizard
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
      getItem.mock.calls.filter((c) =>
        String(c[0]).startsWith("rlmSetupQuoteActiveRun:")
      )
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
    "utf8"
  );
  const html = fs.readFileSync(
    path.join(__dirname, "..", "rlmSetUpQuoteWizard.html"),
    "utf8"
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
    ...extra
  });

  test("a read outside a run asks for no failure window", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status());
    const wiz = makeWizard({ _runWindowStartMs: null });
    await wiz.readSetUpQuoteStatus(QUOTE_ID);
    expect(getSetUpQuoteStatus).toHaveBeenCalledWith({
      quoteId: QUOTE_ID,
      sinceMs: null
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
      /processing failed/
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
      pendingAsyncCount
    });

  test("a run that ended with no lines saved leaves an empty quote, and says so", async () => {
    read(0);
    const wiz = makeWizard({
      _createdQuoteId: QUOTE_ID,
      activeAsyncRunId: null,
      result: { ...fail }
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
      result: { ...fail }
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
      result: { ...fail }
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
      result: { ...fail }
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
      result: { ...fail }
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.errorMessage).not.toMatch(/empty|delete|try again/);
  });

  test("a status read that fails keeps the cautious advice", async () => {
    getSetUpQuoteStatus.mockRejectedValue(new Error("read failed"));
    const wiz = makeWizard({
      _createdQuoteId: QUOTE_ID,
      activeAsyncRunId: null,
      result: { ...fail }
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.errorMessage).not.toMatch(/empty|delete|try again/);
    expect(wiz.result.quoteId).toBe(QUOTE_ID);
  });

  test("a success is left as it is", async () => {
    const wiz = makeWizard({
      _createdQuoteId: QUOTE_ID,
      result: { success: true, quoteId: QUOTE_ID }
    });
    await wiz.noteCreatedQuoteLeftBehind();
    expect(wiz.result.errorMessage).toBeUndefined();
    expect(getSetUpQuoteStatus).not.toHaveBeenCalled();
  });

  test("a failure with no quote created gets no note", async () => {
    const wiz = makeWizard({
      _createdQuoteId: null,
      result: { success: false, errorMessage: "Nope." }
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
      serverNowMs: 1000000
    });
    const wiz = makeWizard({ _runWindowStartMs: -1 });
    await expect(wiz.readSetUpQuoteStatus(QUOTE_ID)).rejects.toThrow(
      /failed async work/
    );
    expect(getSetUpQuoteStatus.mock.calls[0][0].sinceMs).toBe(-1);
  });
});

describe("a status answer behind Next does not land after the seller moved on", () => {
  const csvNoGroups = () =>
    makeWizard({
      step: 3,
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv",
      existingHierarchy: { parents: [] },
      csvImportData: {
        hierarchyJson: '{"parents":[]}',
        csvImportLineItemsJson: JSON.stringify([
          { path: null, productIdentifier: "PROD-A", quantity: 1 }
        ])
      }
    });

  test.each([
    ["a rail pick", (wiz) => wiz.handleModifyRailSelect(rail("existing"))],
    ["Back", (wiz) => wiz.handleBack()],
    ["Create", (wiz) => wiz.handleCreate()],
    ["Modify", (wiz) => wiz.handleModify().catch(() => {})],
    [
      "a quote choice",
      (wiz) => wiz.handleQuoteSelect({ detail: { value: "0Q0000000000002" } })
    ],
    [
      "a card choice",
      (wiz) =>
        wiz.handleImportMethodChoice({
          currentTarget: { dataset: { choice: "manual" } }
        })
    ],
    ["a reset", (wiz) => wiz.resetWizardState()]
  ])(
    "CSV Next: %s before the read returns keeps the answer out",
    async (_label, act) => {
      const read = deferred();
      getSetUpQuoteStatus.mockReturnValueOnce(read.promise);
      const wiz = csvNoGroups();
      const next = wiz.handleHierarchyNextForCsv();
      await flush();
      expect(wiz.loading).toBe(true);
      await act(wiz);
      expect(wiz.loading).toBe(false);
      read.resolve({ success: true, qliCount: 9000 });
      await next;
      expect(wiz._csvCurrentLineCount).toBe(0);
      expect(wiz.step).not.toBe(6);
      expect(wiz.loading).toBe(false);
    }
  );

  describe("CSV Next: a second file picked before the read returns", () => {
    const fileWithGroup = (group) =>
      `${PORTABLE_HEADER}\n${group},,,,,,PROD-A,OneTime,,,1`;
    const pickedDuringRead = async (fileFirst) => {
      validatePortableCsvImport.mockResolvedValue({ success: true });
      const wiz = makeWizard({
        step: 3,
        isCreate: false,
        quoteId: QUOTE_ID,
        importMethod: "csv",
        modifyHierarchyRail: "csv",
        existingHierarchy: { parents: [] }
      });
      wiz.handleCsvFileChange(filePick(fileWithGroup("Group A"), "a.csv"));
      await readers[0].fire();
      const read = deferred();
      getSetUpQuoteStatus.mockReturnValueOnce(read.promise);
      const next = wiz.handleHierarchyNextForCsv();
      await flush();
      wiz.handleCsvFileChange(filePick(fileWithGroup("Group B"), "b.csv"));
      if (fileFirst) await readers[1].fire();
      read.resolve({ success: true, qliCount: 10 });
      await next;
      if (!fileFirst) await readers[1].fire();
      return wiz;
    };
    test.each([
      ["the file read first", true],
      ["the status read first", false]
    ])(
      "%s: the builder stays, and Next goes on with the second file's groups",
      async (_label, fileFirst) => {
        const wiz = await pickedDuringRead(fileFirst);
        expect(wiz.step).toBe(3);
        expect(wiz.loading).toBe(false);
        getSetUpQuoteStatus.mockResolvedValue({ success: true, qliCount: 10 });
        await wiz.handleHierarchyNextForCsv();
        expect(wiz.step).toBe(6);
        expect(wiz._hierarchyJson).toContain("Group B");
        expect(wiz._hierarchyJson).not.toContain("Group A");
      }
    );
  });

  test("CSV Next: a read that fails after Back shows no error", async () => {
    const read = deferred();
    getSetUpQuoteStatus.mockReturnValueOnce(
      read.promise.then(() => Promise.reject(new Error("gone")))
    );
    const wiz = csvNoGroups();
    const next = wiz.handleHierarchyNextForCsv();
    await flush();
    wiz.handleBack();
    read.resolve();
    await next;
    expect(wiz.hierarchyValidationError).toBeNull();
    expect(wiz.loading).toBe(false);
  });

  test("CSV Next: the answer lands when the seller waits (control)", async () => {
    getSetUpQuoteStatus.mockResolvedValue({ success: true, qliCount: 9000 });
    const wiz = csvNoGroups();
    await wiz.handleHierarchyNextForCsv();
    expect(wiz._csvCurrentLineCount).toBe(9000);
    expect(wiz.step).toBe(6);
  });

  const favoriteOnQuote = () => {
    const wiz = makeWizard({
      step: 3,
      isCreate: false,
      quoteId: QUOTE_ID,
      modifyHierarchyRail: "favorite",
      importMethod: "favorite"
    });
    Object.defineProperty(wiz, "favoriteCountIsValid", { value: true });
    return wiz;
  };

  test("Favorite Next: Back before the read returns keeps the answer out", async () => {
    const read = deferred();
    getSetUpQuoteStatus.mockReturnValueOnce(read.promise);
    const wiz = favoriteOnQuote();
    const next = wiz.handleHierarchyNext();
    await flush();
    expect(wiz.loading).toBe(true);
    wiz.handleBack();
    const stepAfterBack = wiz.step;
    read.resolve({ success: true, qliCount: 9000, groupCount: 4 });
    await next;
    expect(wiz.favoriteCurrentLineCount || 0).toBe(0);
    expect(wiz.step).toBe(stepAfterBack);
    expect(wiz.loading).toBe(false);
  });

  test("Favorite Next: the answer lands when the seller waits (control)", async () => {
    getSetUpQuoteStatus.mockResolvedValue({
      success: true,
      qliCount: 9000,
      groupCount: 4
    });
    const wiz = favoriteOnQuote();
    await wiz.handleHierarchyNext();
    expect(wiz.favoriteCurrentLineCount).toBe(9000);
    expect(wiz.favoriteCurrentGroupCount).toBe(4);
  });
});

describe("a resumed run", () => {
  const KEY = `rlmSetupQuoteActiveRun:005USER:${QUOTE_ID}`;
  const running = {
    success: true,
    terminal: false,
    status: "Running",
    quoteId: QUOTE_ID
  };
  const completed = {
    success: true,
    terminal: true,
    status: "Completed",
    quoteId: QUOTE_ID,
    persistedLineCount: 7
  };

  test.each([
    ["still going", running],
    ["finished", completed]
  ])(
    "%s: an answer after the seller chose Create is dropped and the run is kept",
    async (_label, answer) => {
      window.localStorage.setItem(KEY, "RUN1");
      const read = deferred();
      getAsyncRunStatus.mockReturnValueOnce(read.promise);
      const wiz = makeWizard({ recordId: QUOTE_ID });
      const resumed = wiz.resumeSavedAsyncRun();
      await flush();
      wiz.handleCreate();
      const stepAfterCreate = wiz.step;
      read.resolve(answer);
      await resumed;
      expect(continueAsyncRun).not.toHaveBeenCalled();
      expect(wiz.step).toBe(stepAfterCreate);
      expect(wiz.result).toBeNull();
      expect(wiz.loading).toBe(false);
      expect(window.localStorage.getItem(KEY)).toBe("RUN1");
    }
  );

  test("finished: a change during the read of its line count keeps the result out", async () => {
    window.localStorage.setItem(KEY, "RUN1");
    getAsyncRunStatus.mockResolvedValue(completed);
    const lines = deferred();
    getSetUpQuoteStatus.mockReturnValueOnce(lines.promise);
    const wiz = makeWizard({ recordId: QUOTE_ID });
    const resumed = wiz.resumeSavedAsyncRun();
    await flush();
    expect(getSetUpQuoteStatus).toHaveBeenCalled();
    wiz.handleCreate();
    const stepAfterCreate = wiz.step;
    lines.resolve({ success: true, qliCount: 7 });
    await resumed;
    expect(wiz.step).toBe(stepAfterCreate);
    expect(wiz.result).toBeNull();
    // Kept, so the next opening shows it.
    expect(window.localStorage.getItem(KEY)).toBe("RUN1");
  });

  test("finished: the builder removed during the read of its line count keeps the run", async () => {
    window.localStorage.setItem(KEY, "RUN1");
    getAsyncRunStatus.mockResolvedValue(completed);
    const lines = deferred();
    getSetUpQuoteStatus.mockReturnValueOnce(lines.promise);
    const wiz = makeWizard({ recordId: QUOTE_ID });
    const resumed = wiz.resumeSavedAsyncRun();
    await flush();
    wiz.disconnectedCallback();
    const stepAfter = wiz.step;
    lines.resolve({ success: true, qliCount: 7 });
    await resumed;
    expect(wiz.step).toBe(stepAfter);
    expect(wiz.result).toBeNull();
    expect(window.localStorage.getItem(KEY)).toBe("RUN1");
  });

  test("still going: Close during the read of the last poll's line count keeps the run", async () => {
    window.localStorage.setItem(KEY, "RUN1");
    getAsyncRunStatus.mockResolvedValue(running);
    const lines = deferred();
    getSetUpQuoteStatus.mockReturnValueOnce(lines.promise);
    continueAsyncRun.mockResolvedValueOnce(completed);
    const wiz = makeWizard({ recordId: QUOTE_ID });
    wiz.dispatchEvent = jest.fn();
    const resumed = wiz.resumeSavedAsyncRun();
    await flush();
    await flush();
    wiz.handleClose();
    lines.resolve({ success: true, qliCount: 7 });
    await resumed;
    expect(wiz.result).toBeNull();
    expect(window.localStorage.getItem(KEY)).toBe("RUN1");
  });

  const ACCOUNT_ID = "001000000000001";
  test.each([
    ["from the Quote page", QUOTE_ID, (wiz) => wiz.handleExportIntent()],
    ["from the Account", ACCOUNT_ID, (wiz) => wiz.handleExportIntent()],
    [
      "for a quote chosen from the Account",
      ACCOUNT_ID,
      (wiz) => wiz.startExportForQuote(QUOTE_ID)
    ]
  ])(
    "an Export %s before the answer keeps the run's answer out",
    async (_label, recordId, act) => {
      const key = `rlmSetupQuoteActiveRun:005USER:${recordId}`;
      window.localStorage.setItem(key, "RUN1");
      const read = deferred();
      getAsyncRunStatus.mockReturnValueOnce(read.promise);
      const wiz = makeWizard({
        recordId,
        objectApiName: recordId === QUOTE_ID ? "Quote" : "Account"
      });
      const resumed = wiz.resumeSavedAsyncRun();
      await flush();
      expect(getAsyncRunStatus).toHaveBeenCalled();
      const exported = Promise.resolve(act(wiz)).catch(() => {});
      read.resolve(running);
      await resumed;
      await exported;
      expect(continueAsyncRun).not.toHaveBeenCalled();
      expect(wiz.step).not.toBe(8);
      expect(wiz.isExportMode || wiz.exportQuotePending).toBe(true);
      expect(window.localStorage.getItem(key)).toBe("RUN1");
    }
  );

  test("still going: Close while it is followed leaves the closed builder alone and keeps the run", async () => {
    window.localStorage.setItem(KEY, "RUN1");
    getAsyncRunStatus.mockResolvedValue(running);
    getSetUpQuoteStatus.mockResolvedValue({ success: true, qliCount: 7 });
    const poll = deferred();
    continueAsyncRun.mockReturnValueOnce(poll.promise);
    const wiz = makeWizard({ recordId: QUOTE_ID });
    wiz.dispatchEvent = jest.fn();
    const resumed = wiz.resumeSavedAsyncRun();
    await flush();
    expect(wiz.step).toBe(8);
    wiz.handleClose();
    const stepAfterClose = wiz.step;
    poll.resolve(completed);
    await resumed;
    expect(wiz.step).toBe(stepAfterClose);
    expect(wiz.result).toBeNull();
    expect(wiz.loading).toBe(false);
    // The poll that was in flight at Close finished the run; the record stays for the next opening.
    expect(window.localStorage.getItem(KEY)).toBe("RUN1");
  });

  test("still going: the Result step shows progress while it is followed, with no Done", async () => {
    window.localStorage.setItem(KEY, "RUN1");
    getAsyncRunStatus.mockResolvedValue(running);
    getSetUpQuoteStatus.mockResolvedValue({ success: true, qliCount: 7 });
    const poll = deferred();
    continueAsyncRun.mockReturnValueOnce(poll.promise);
    const wiz = makeWizard({ recordId: QUOTE_ID });
    const resumed = wiz.resumeSavedAsyncRun();
    await flush();
    expect(wiz.step).toBe(8);
    expect(wiz.loading).toBe(true);
    expect(wiz.setupProgressMessage).not.toBe("");
    expect(wiz.showDone).toBe(false);
    poll.resolve(completed);
    await resumed;
    expect(wiz.loading).toBe(false);
    expect(wiz.showDone).toBe(true);
    expect(wiz.result.success).toBe(true);
  });

  test("the Result step draws the progress message while loading", () => {
    const html = require("fs").readFileSync(
      require("path").join(__dirname, "..", "rlmSetUpQuoteWizard.html"),
      "utf8"
    );
    const step8 = html.slice(html.indexOf("<!-- Step 8: Result -->"));
    expect(step8).toMatch(
      /<template if:true=\{loading\}>[\s\S]*?\{setupProgressMessage\}/
    );
  });
});

describe("a started run whose id cannot be saved", () => {
  test("is still reported as started and processing", async () => {
    startAsyncRun.mockResolvedValue({
      success: true,
      runId: "RUN1",
      quoteId: QUOTE_ID
    });
    const setItem = jest
      .spyOn(Storage.prototype, "setItem")
      .mockImplementation(() => {
        throw new Error("QuotaExceededError");
      });
    const wiz = makeWizard({ recordId: QUOTE_ID });
    const started = await wiz.startAsyncPlan({ quoteId: QUOTE_ID });
    setItem.mockRestore();
    expect(started.success).toBe(true);
    expect(started.processing).toBe(true);
    expect(wiz.activeAsyncRunId).toBe("RUN1");
  });
});

describe("guards on the paths that send or delete", () => {
  const status = (qliCount, extra = {}) => ({
    success: true,
    qliCount,
    groupCount: 1,
    calculationStatus: "Completed",
    pendingAsyncCount: 0,
    ...extra
  });
  const csvRows = (n) =>
    JSON.stringify(
      Array.from({ length: n }, (_v, i) => ({
        path: "0",
        productIdentifier: `P-${i}`,
        quantity: 1
      }))
    );
  const deletes = () => csvPayloads().filter((p) => p.groupsToDeleteJson);
  const withDelete = (state) =>
    makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      groupsToDelete: [GROUP_ID],
      existingHierarchy: {
        parents: [{ id: GROUP_ID, name: "G", lineItemCount: 40, children: [] }]
      },
      ...state
    });
  const removalThenStatus = (before, after) => {
    let removed = false;
    runSetUpQuoteFromLWC.mockImplementation(async () => {
      removed = true;
      return { quoteId: QUOTE_ID, success: true };
    });
    getSetUpQuoteStatus.mockImplementation(async () =>
      status(removed ? after : before)
    );
  };
  const stubRuns = (wiz) => {
    const ok = jest.fn(async () => ({ quoteId: QUOTE_ID, success: true }));
    wiz.runLargeDealAtomic = ok;
    wiz.runLargeDealModifyBatches = ok;
    wiz.runLargeDealCsvBatches = ok;
    return ok;
  };

  describe("a CSV of more than 50 batches", () => {
    // 4,960 + 6,000 is over 10,000, so a batch takes 2,000 lines; 1,950 of them
    // go to existing groups, which leaves 50 per batch for the file: 120 batches.
    const big = {
      largeDeal: true,
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: csvRows(6000) },
      _existingGroupCounts: { other: 1950 }
    };

    test("is refused before the run starts when no group is removed", async () => {
      getSetUpQuoteStatus.mockResolvedValue(status(5000));
      const wiz = withDelete({ ...big, groupsToDelete: [] });
      wiz.runAsyncPlan = jest.fn();
      await wiz.handleSubmit();
      expect(wiz.result.success).toBe(false);
      expect(wiz.result.errorMessage).toMatch(/more than 50 batches/);
      expect(wiz.runAsyncPlan).not.toHaveBeenCalled();
    });
  });

  test("another run active on the quote: refused before any group is removed", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status(100, { activeRun: true }));
    const wiz = withDelete({ largeDeal: true, importMethod: "manual" });
    const runs = stubRuns(wiz);
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toBe(
      "Another run on this quote is still in progress. Wait for it to finish, then start again."
    );
    expect(deletes()).toHaveLength(0);
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
    expect(startAsyncRun).not.toHaveBeenCalled();
    expect(runs).not.toHaveBeenCalled();
  });

  test("the removal's own read finds a run on the quote: the removal is not sent", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status(100, { activeRun: true }));
    const wiz = withDelete({ largeDeal: true, importMethod: "manual" });
    const result = await wiz.removeGroupsInBackground({
      quoteId: QUOTE_ID,
      groupsToDeleteJson: JSON.stringify([GROUP_ID])
    });
    expect(getSetUpQuoteStatus).toHaveBeenCalledTimes(1);
    expect(result.success).toBe(false);
    expect(result.errorMessage).toBe(
      "Another run on this quote is still in progress. Wait for it to finish, then start again."
    );
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
  });

  test("the removal's own read comes before the removal", async () => {
    removalThenStatus(100, 60);
    const wiz = withDelete({ largeDeal: true, importMethod: "manual" });
    const result = await wiz.removeGroupsInBackground({
      quoteId: QUOTE_ID,
      groupsToDeleteJson: JSON.stringify([GROUP_ID])
    });
    expect(result.success).toBe(true);
    expect(runSetUpQuoteFromLWC).toHaveBeenCalledTimes(1);
    expect(getSetUpQuoteStatus.mock.invocationCallOrder[0]).toBeLessThan(
      runSetUpQuoteFromLWC.mock.invocationCallOrder[0]
    );
  });

  test("a status read that fails after the removal says the groups were removed", async () => {
    let reads = 0;
    getSetUpQuoteStatus.mockImplementation(async () => {
      reads += 1;
      if (reads > 1) throw new Error("read failed");
      return status(100);
    });
    runSetUpQuoteFromLWC.mockResolvedValue({ quoteId: QUOTE_ID, success: true });
    const wiz = withDelete({ largeDeal: true, importMethod: "manual" });
    const result = await wiz.removeGroupsInBackground({
      quoteId: QUOTE_ID,
      groupsToDeleteJson: JSON.stringify([GROUP_ID])
    });
    expect(runSetUpQuoteFromLWC).toHaveBeenCalledTimes(1);
    expect(result.success).toBe(false);
    expect(result.errorMessage).toMatch(/^The selected groups were removed/);
    expect(result.errorMessage).toMatch(/read failed/);
  });

  test("the builder closed during the read before a removal: no removal is sent", async () => {
    let wiz;
    getSetUpQuoteStatus.mockImplementation(async () => {
      // As Close does: a new session.
      wiz._runSession += 1;
      return status(100);
    });
    wiz = withDelete({ largeDeal: true, importMethod: "manual" });
    const runs = stubRuns(wiz);
    await wiz.handleSubmit();
    expect(deletes()).toHaveLength(0);
    expect(runs).not.toHaveBeenCalled();
  });

  describe("manual lines to many existing groups", () => {
    const groups = (n, each) =>
      Object.fromEntries(Array.from({ length: n }, (_v, i) => [`G${i}`, each]));
    const manualRun = (counts, state = {}) => {
      getSetUpQuoteStatus.mockResolvedValue(status(100));
      const wiz = withDelete({
        largeDeal: true,
        importMethod: "manual",
        groupsToDelete: [],
        _existingGroupCounts: counts,
        ...state
      });
      wiz.runAsyncPlan = jest.fn(async () => ({
        quoteId: QUOTE_ID,
        success: true
      }));
      return wiz;
    };
    const sentCounts = (wiz) =>
      wiz.runAsyncPlan.mock.calls[0][0].batches.map((b) =>
        JSON.parse(JSON.parse(b.inputJson).existingGroupCountsJson || "{}")
      );

    test("60 groups of 50 lines: two batches", async () => {
      const wiz = manualRun(groups(60, 50));
      await wiz.handleSubmit();
      const sent = sentCounts(wiz);
      expect(sent).toHaveLength(2);
      expect(Object.keys(sent[0])).toHaveLength(40);
      expect(Object.keys(sent[1])).toHaveLength(20);
    });

    test("a group over the batch limit is split, its parts in order, one per batch", () => {
      const wiz = makeWizard();
      expect(
        wiz.splitExistingGroupCountsIntoBatches(
          JSON.stringify({ a: 1500, big: 2500, c: 100 }),
          "QUANTUMBIT"
        )
      ).toEqual([{ a: 1500 }, { big: 2000 }, { big: 500, c: 100 }]);
    });

    test("2,000 lines fit one batch; 2,001 take two", () => {
      const wiz = makeWizard();
      const split = (counts) =>
        wiz.splitExistingGroupCountsIntoBatches(
          JSON.stringify(counts),
          "QUANTUMBIT"
        );
      expect(split(groups(40, 50))).toHaveLength(1);
      expect(split({ ...groups(40, 50), extra: 1 })).toEqual([
        groups(40, 50),
        { extra: 1 }
      ]);
    });

    // Packing keeps a manual run of up to 5,000 lines far under 50 batches;
    // the count is still checked, as a net, before any run.
    const batchesOf = (wiz, n) => {
      wiz.splitExistingGroupCountsIntoBatches = () =>
        Array.from({ length: n }, (_v, i) => ({ [`G${i}`]: 60 }));
    };

    test("51 batches with no group removed: refused before the run", async () => {
      const wiz = manualRun(groups(51, 60));
      batchesOf(wiz, 51);
      await wiz.handleSubmit();
      expect(wiz.result.errorMessage).toMatch(/more than 50 batches/);
      expect(wiz.runAsyncPlan).not.toHaveBeenCalled();
    });

    test("ungrouped batches count toward the 50", async () => {
      const wiz = manualRun(groups(49, 60), { ungroupedProductCount: 2001 });
      batchesOf(wiz, 49);
      await wiz.handleSubmit();
      expect(wiz.result.errorMessage).toMatch(/more than 50 batches/);
      expect(wiz.runAsyncPlan).not.toHaveBeenCalled();
    });

    test("exactly 50 batches run", async () => {
      const wiz = manualRun(groups(50, 60));
      batchesOf(wiz, 50);
      await wiz.handleSubmit();
      expect(wiz.runAsyncPlan.mock.calls[0][0].batches).toHaveLength(50);
    });
  });

  describe("CSV batch size", () => {
    const linesPerBatch = async (qliCount, rows) => {
      getSetUpQuoteStatus.mockResolvedValue(status(qliCount));
      validatePortableCsvImport.mockResolvedValue({ success: true });
      const wiz = makeWizard({
        isCreate: false,
        quoteId: QUOTE_ID,
        importMethod: "csv",
        modifyHierarchyRail: "csv",
        largeDeal: true,
        existingHierarchy: { parents: [] }
      });
      const content = [
        PORTABLE_HEADER,
        ...Array.from(
          { length: rows },
          (_v, i) => `Group A,,,,,,P-${i},OneTime,,,1`
        )
      ].join("\n");
      wiz.handleCsvFileChange(filePick(content));
      await readers[readers.length - 1].fire();
      wiz._hierarchyJson = wiz.csvImportData.hierarchyJson;
      wiz.runAsyncPlan = jest.fn(async () => ({
        quoteId: QUOTE_ID,
        success: true
      }));
      await wiz.handleSubmit();
      return wiz.runAsyncPlan.mock.calls[0][0].batches.map(
        (b) => b.expectedLineDelta
      );
    };

    test("over 10,000 lines in all: 2,000 a batch", async () => {
      expect(await linesPerBatch(7001, 3000)).toEqual([2000, 1000]);
    });

    test("10,000 lines in all: 4,000 a batch (control)", async () => {
      expect(await linesPerBatch(7000, 3000)).toEqual([3000]);
    });
  });

  describe("CSV rows go to the projection and the preview only from the CSV card or rail", () => {
    const rows = csvRows(3);
    test.each([
      ["manual", null],
      ["csv", rows]
    ])("importMethod %s", (method, expected) => {
      const wiz = makeWizard({
        isCreate: true,
        importMethod: method,
        csvImportData: { csvImportLineItemsJson: rows }
      });
      expect(
        wiz._buildProjectionPayloadFromState().csvImportLineItemsJson
      ).toBe(expected);
      expect(wiz.buildQuoteLinePreviewPayload().csvImportLineItemsJson).toBe(
        expected
      );
    });
  });

  describe("a pending CSV check is dropped by", () => {
    const pending = async (state = {}) => {
      const check = deferred();
      validatePortableCsvImport.mockReturnValueOnce(check.promise);
      const wiz = makeWizard({
        isCreate: false,
        quoteId: QUOTE_ID,
        importMethod: "csv",
        modifyHierarchyRail: "csv",
        ...state
      });
      wiz.handleCsvFileChange(filePick(portableCsv("PROD-A")));
      const read = readers[readers.length - 1].fire();
      await flush();
      expect(wiz.loading).toBe(true);
      return { wiz, check, read };
    };
    test.each([
      ["Create", {}, (wiz) => wiz.handleCreate()],
      ["Modify", {}, (wiz) => wiz.handleModify().catch(() => {})],
      [
        "an import method choice",
        {},
        (wiz) =>
          wiz.handleImportMethodChoice({
            currentTarget: { dataset: { choice: "csv" } }
          })
      ],
      // getQuoteHierarchy is the stub, which answers with nothing.
      [
        "Next after a quote choice",
        { step: 2 },
        (wiz) => wiz.handleQuoteInfoNext()
      ]
    ])("%s", async (_label, state, act) => {
      const { wiz, check, read } = await pending(state);
      await act(wiz);
      check.resolve({ success: true });
      await read;
      expect(wiz.csvImportData).toBeNull();
      expect(wiz.loading).toBe(false);
    });
  });

  test("a file read that finishes after a later pick does not land", async () => {
    validatePortableCsvImport.mockResolvedValue({ success: true });
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv"
    });
    wiz.handleCsvFileChange(filePick(portableCsv("PROD-A"), "a.csv"));
    wiz.handleCsvFileChange(filePick(portableCsv("PROD-B"), "b.csv"));
    await readers[1].fire();
    await readers[0].fire();
    expect(wiz.csvImportData.csvImportLineItemsJson).toContain("PROD-B");
    expect(wiz.csvImportData.csvImportLineItemsJson).not.toContain("PROD-A");
  });

  test("an older-layout file read that finishes after a later pick does not land", async () => {
    validatePortableCsvImport.mockResolvedValue({ success: true });
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv"
    });
    const older = (product) =>
      `Group 1,Group 2,Group 3,Group 4,Group 5,Bundle Product,Product,Quantity\nGroup A,,,,,,${product},1`;
    wiz.handleCsvFileChange(filePick(older("PROD-A"), "a.csv"));
    wiz.handleCsvFileChange(filePick(older("PROD-B"), "b.csv"));
    await readers[1].fire();
    await readers[0].fire();
    expect(wiz.csvImportData.csvImportLineItemsJson).toContain("PROD-B");
    expect(wiz.csvImportData.csvImportLineItemsJson).not.toContain("PROD-A");
  });

  test("a check that fails after the seller moved on shows no error", async () => {
    const check = deferred();
    validatePortableCsvImport.mockReturnValueOnce(
      check.promise.then(() => Promise.reject(new Error("refused")))
    );
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv"
    });
    wiz.handleCsvFileChange(filePick(portableCsv("PROD-A")));
    const read = readers[0].fire();
    await flush();
    wiz.handleModifyRailSelect(rail("existing"));
    check.resolve();
    await read;
    expect(wiz.csvFileError).toBeNull();
    expect(wiz.loading).toBe(false);
  });

  describe("after a manual run", () => {
    const manual = () =>
      makeWizard({
        isCreate: false,
        quoteId: QUOTE_ID,
        importMethod: "manual"
      });

    test("the result is checked for a quote left behind", async () => {
      const wiz = manual();
      wiz.noteCreatedQuoteLeftBehind = jest.fn(async () => {});
      await wiz.handleSubmit();
      expect(wiz.noteCreatedQuoteLeftBehind).toHaveBeenCalledTimes(1);
      expect(wiz.step).toBe(8);
    });

    test("a builder closed during the run is left alone", async () => {
      const wiz = manual();
      wiz.noteCreatedQuoteLeftBehind = jest.fn(async () => {});
      runSetUpQuoteFromLWC.mockImplementation(async () => {
        wiz._runSession += 1;
        return { quoteId: QUOTE_ID, success: false, errorMessage: "late" };
      });
      await wiz.handleSubmit();
      expect(wiz.noteCreatedQuoteLeftBehind).not.toHaveBeenCalled();
      expect(wiz.step).not.toBe(8);
    });
  });
});

describe("where products counted for the quote land, as the page and Confirm say", () => {
  const ONE_GROUP = {
    parents: [{ id: GROUP_ID, name: "G", lineItemCount: 40, children: [] }]
  };
  const IN_A_GROUP_NOTE =
    "The quote has quote line groups, so these products are added to one of its groups, not directly to the quote.";
  const AT_QUOTE_LEVEL_NOTE =
    "These products will be added directly to the quote without a quote line group.";
  const modifyWith = (state) =>
    makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      ungroupedProductCount: 5,
      ...state
    });

  it("a quote with a group: the lines go to one of its groups", () => {
    const wiz = modifyWith({ existingHierarchy: ONE_GROUP });
    expect(wiz.showUngroupedProductCountInput).toBe(true);
    expect(wiz.ungroupedProductCountNote).toBe(IN_A_GROUP_NOTE);
    expect(wiz.confirmUngroupedProductLabel).toBe(
      "5 product(s), added to one of the quote's groups"
    );
  });

  it("a quote with no group: the lines go directly to the quote", () => {
    const wiz = modifyWith({ existingHierarchy: { parents: [] } });
    expect(wiz.ungroupedProductCountNote).toBe(AT_QUOTE_LEVEL_NOTE);
    expect(wiz.confirmUngroupedProductLabel).toBe("5 ungrouped product(s)");
  });

  it("a quote whose only group is marked for removal: no group is left for the lines", () => {
    const wiz = modifyWith({
      groupsToDelete: [GROUP_ID],
      existingHierarchy: ONE_GROUP
    });
    expect(wiz.confirmUngroupedProductLabel).toBe("5 ungrouped product(s)");
  });

  it("a quote with no group that this run gives a new group: the lines go to one of its groups", () => {
    const wiz = modifyWith({
      existingHierarchy: { parents: [] },
      _hierarchyJson: JSON.stringify({ parents: [{ name: "New" }] })
    });
    expect(wiz.ungroupedProductCountNote).toBe(IN_A_GROUP_NOTE);
  });

  it("a new quote with no groups keeps the quote-level wording", () => {
    const wiz = makeWizard({
      ungroupedProductCount: 3,
      existingHierarchy: ONE_GROUP,
      _hierarchyJson: JSON.stringify({ parents: [{ name: "New" }] })
    });
    expect(wiz.confirmUngroupedProductLabel).toBe("3 ungrouped product(s)");
  });

  it("the page and Confirm show the wording from these getters", () => {
    const html = readFileSync(
      join(__dirname, "..", "rlmSetUpQuoteWizard.html"),
      "utf8"
    );
    expect(html).toContain("{ungroupedProductCountNote}");
    expect(html).toContain("{confirmUngroupedProductLabel}");
    expect(html).not.toContain("ungrouped product(s)");
  });
});

describe("create from previous quotes: the tree on the Hierarchy step is the tree written", () => {
  const line = (productCode, groupPath) => ({
    productName: productCode,
    productCode,
    groupPath,
    historicalQuantity: 1
  });
  const seeded = (payload) => {
    // MERGE is the component's default resolution of duplicate group names.
    const wiz = makeWizard({
      createMode: "PREVIOUS_QUOTES",
      step: 3,
      repeatBuyDuplicateResolutionMode: "MERGE"
    });
    wiz.seedHierarchyAndAssignmentsFromRepeatPayload(payload);
    // The editor sits on the Hierarchy step only and reads csvHierarchyForTree
    // when it is created, so on each visit it shows that until the seller
    // changes it.
    wiz._readHierarchyEditSnapshot = () => ({
      tree: wiz.csvHierarchyForTree,
      counts: "{}"
    });
    return wiz;
  };
  const groups = (wiz) => {
    const out = [];
    const walk = (nodes) =>
      (nodes || []).forEach((n) => {
        out.push(n.path + "=" + n.name);
        walk(n.children);
      });
    walk(JSON.parse(wiz._hierarchyJson).parents);
    return out;
  };
  const rowPaths = (wiz) =>
    Object.fromEntries(
      wiz.repeatBuyAssignments.map((r) => [
        r.productCode,
        r.sourcePath + ">" + r.targetPath
      ])
    );
  // Moves one line the way the page does: select it, choose the target, apply.
  const moveLine = (wiz, productCode, targetPath) => {
    wiz.repeatBuyAssignments = wiz.repeatBuyAssignments.map((r) => ({
      ...r,
      selected: r.productCode === productCode
    }));
    wiz.repeatBuyBulkTargetPath = targetPath;
    wiz.handleApplyTargetToSelected();
  };
  const backThenNext = async (wiz) => {
    wiz.step = 3;
    await wiz.handleHierarchyNext();
  };
  const ONE_QUOTE = [
    { quoteId: "q0", quoteLabel: "Q0", lines: [line("W1", ["Group A"])] }
  ];

  describe("a repeat-buy load that is replaced is dropped", () => {
    const S1 = [{ quoteId: "S1", quoteLabel: "S1", lines: [line("A1", ["Only"])] }];
    const S2 = [
      {
        quoteId: "S2",
        quoteLabel: "S2",
        lines: [line("B1", ["G1"]), line("B2", ["G2"]), line("B3", ["G3"])]
      }
    ];

    test("the Next button stays disabled while the lines load", () => {
      const wiz = makeWizard({
        createMode: "PREVIOUS_QUOTES",
        step: 2,
        repeatBuyLinesLoading: true
      });
      expect(wiz.step2NextDisabled).toBe(true);
      wiz.repeatBuyLinesLoading = false;
      expect(wiz.step2NextDisabled).toBeFalsy();
    });

    test("an earlier load that returns after a later one does not overwrite it", async () => {
      const wiz = makeWizard({ createMode: "PREVIOUS_QUOTES", step: 2 });
      const first = deferred();
      const second = deferred();
      getRepeatBuyLines
        .mockReturnValueOnce(first.promise)
        .mockReturnValueOnce(second.promise);
      wiz.repeatBuySelectedQuoteIds = ["S1"];
      const p1 = wiz.loadRepeatBuyLinesAndSeedHierarchy();
      wiz.repeatBuySelectedQuoteIds = ["S2"];
      const p2 = wiz.loadRepeatBuyLinesAndSeedHierarchy();
      second.resolve(S2);
      expect(await p2).toBe(true);
      first.resolve(S1);
      expect(await p1).toBe(false);
      expect(wiz.repeatBuyPayload).toEqual(S2);
      expect(wiz.repeatBuyAssignments.map((r) => r.productCode)).toEqual([
        "B1",
        "B2",
        "B3"
      ]);
      expect(groups(wiz)).toEqual(["0=G1", "1=G2", "2=G3"]);
      expect(wiz.repeatBuyLinesLoading).toBe(false);
    });

    test("a load that returns after Back is dropped, and Back clears the loading flag", async () => {
      const wiz = makeWizard({ createMode: "PREVIOUS_QUOTES", step: 2 });
      const pending = deferred();
      getRepeatBuyLines.mockReturnValueOnce(pending.promise);
      wiz.repeatBuySelectedQuoteIds = ["S1"];
      const p = wiz.loadRepeatBuyLinesAndSeedHierarchy();
      expect(wiz.repeatBuyLinesLoading).toBe(true);
      wiz.handleBack();
      expect(wiz.repeatBuyLinesLoading).toBe(false);
      pending.resolve(S1);
      expect(await p).toBe(false);
      expect(wiz.repeatBuyAssignments).toEqual([]);
      expect(wiz.repeatBuyLinesLoading).toBe(false);
    });

    test("an earlier load that fails after a later one loaded leaves the later lines and shows no error", async () => {
      const wiz = makeWizard({ createMode: "PREVIOUS_QUOTES", step: 2 });
      let rejectFirst;
      const first = new Promise((_r, rej) => {
        rejectFirst = rej;
      });
      const second = deferred();
      getRepeatBuyLines
        .mockReturnValueOnce(first)
        .mockReturnValueOnce(second.promise);
      wiz.repeatBuySelectedQuoteIds = ["S1"];
      const p1 = wiz.loadRepeatBuyLinesAndSeedHierarchy();
      wiz.repeatBuySelectedQuoteIds = ["S2"];
      const p2 = wiz.loadRepeatBuyLinesAndSeedHierarchy();
      second.resolve(S2);
      expect(await p2).toBe(true);
      rejectFirst(new Error("old load failed"));
      expect(await p1).toBe(false);
      expect(wiz.repeatBuySourceError).toBeNull();
      expect(wiz.repeatBuyAssignments.map((r) => r.productCode)).toEqual([
        "B1",
        "B2",
        "B3"
      ]);
      expect(groups(wiz)).toEqual(["0=G1", "1=G2", "2=G3"]);
    });
  });

  test("a line whose target names no group stops the run before anything is sent", async () => {
    const wiz = seeded(ONE_QUOTE);
    wiz.repeatBuyAssignments = wiz.repeatBuyAssignments.map((r) => ({
      ...r,
      targetPath: "7"
    }));
    runSetUpQuoteFromLWC.mockClear();
    await wiz.submitRun();
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
    // The seller fixes it on the Hierarchy step, so the message is shown there,
    // not on a result page that offers nothing to change.
    expect(wiz.step).toBe(3);
    expect(wiz.hierarchyValidationError).toContain("W1");
    expect(wiz.result).toBeNull();
  });

  test("the refusal names a few lines and a count of the rest", async () => {
    const wiz = seeded([
      {
        quoteId: "q0",
        quoteLabel: "Q0",
        lines: ["L1", "L2", "L3", "L4", "L5", "L6", "L7"].map((c) =>
          line(c, ["Group A"])
        )
      }
    ]);
    wiz.repeatBuyAssignments = wiz.repeatBuyAssignments.map((r) => ({
      ...r,
      targetPath: "7"
    }));
    await wiz.submitRun();
    expect(wiz.hierarchyValidationError).toContain("L1, L2, L3, L4, L5");
    expect(wiz.hierarchyValidationError).toContain("and 2 more");
    expect(wiz.hierarchyValidationError).not.toContain("L6");
  });

  test("a merged group's lines are not refused: the run goes on", async () => {
    const wiz = seeded([
      { quoteId: "q0", quoteLabel: "Q0", lines: [line("W1", ["Group A"])] },
      { quoteId: "q1", quoteLabel: "Q1", lines: [line("W2", ["Group A"])] }
    ]);
    // The Hierarchy step's Next merges the duplicate name and remaps the lines.
    await backThenNext(wiz);
    expect(groups(wiz)).toEqual(["0=Group A"]);
    expect(rowPaths(wiz)).toEqual({ W1: "0>0", W2: "0>0" });
    runSetUpQuoteFromLWC.mockClear();
    await wiz.submitRun();
    expect(runSetUpQuoteFromLWC).toHaveBeenCalledTimes(1);
  });

  test("a removed line whose target names no group does not stop the run", async () => {
    const wiz = seeded(ONE_QUOTE);
    wiz.repeatBuyAssignments = wiz.repeatBuyAssignments.map((r) => ({
      ...r,
      targetPath: "7",
      removed: true
    }));
    runSetUpQuoteFromLWC.mockClear();
    await wiz.submitRun();
    expect(runSetUpQuoteFromLWC).toHaveBeenCalledTimes(1);
  });

  test("a renamed group and a new group stay, and the new group is a target", async () => {
    const wiz = seeded(ONE_QUOTE);
    const edited = JSON.stringify({
      parents: [
        { name: "Renamed A", path: "0", children: [] },
        { name: "New Group", path: "1", children: [] }
      ]
    });
    wiz._readHierarchyEditSnapshot = () => ({ tree: edited, counts: "{}" });
    await wiz.handleHierarchyNext();
    expect(wiz.hierarchyValidationError).toBeNull();
    expect(groups(wiz)).toEqual(["0=Renamed A", "1=New Group"]);
    expect(wiz.assignmentTargetOptions.map((o) => o.label)).toEqual([
      "Renamed A",
      "New Group"
    ]);
    expect(rowPaths(wiz)).toEqual({ W1: "0>0" });
  });

  test("Back then Next again keeps the edits and a line moved to the new group", async () => {
    const wiz = seeded(ONE_QUOTE);
    const edited = JSON.stringify({
      parents: [
        { name: "Renamed A", path: "0", children: [] },
        { name: "New Group", path: "1", children: [] }
      ]
    });
    wiz._readHierarchyEditSnapshot = () => ({ tree: edited, counts: "{}" });
    await wiz.handleHierarchyNext();
    moveLine(wiz, "W1", "1");
    // Back: the editor shows what was written, and the seller changes nothing.
    wiz._readHierarchyEditSnapshot = () => ({
      tree: wiz.csvHierarchyForTree,
      counts: "{}"
    });
    await backThenNext(wiz);
    expect(groups(wiz)).toEqual(["0=Renamed A", "1=New Group"]);
    expect(rowPaths(wiz)).toEqual({ W1: "0>1" });
  });

  test("a tree left as shown is written as shown, with duplicate groups merged", async () => {
    const wiz = seeded([
      { quoteId: "q0", quoteLabel: "Q0", lines: [line("W1", ["Group A"])] },
      {
        quoteId: "q1",
        quoteLabel: "Q1",
        lines: [line("W2", ["Group A"]), line("W3", ["Group B"])]
      }
    ]);
    await wiz.handleHierarchyNext();
    expect(wiz.hierarchyValidationError).toBeNull();
    // Group B's line still names Group B after the merge.
    expect(groups(wiz)).toEqual(["0=Group A", "1=Group B"]);
    expect(rowPaths(wiz)).toEqual({ W1: "0>0", W2: "0>0", W3: "1>1" });

    moveLine(wiz, "W1", "1");
    await backThenNext(wiz);
    expect(groups(wiz)).toEqual(["0=Group A", "1=Group B"]);
    expect(rowPaths(wiz)).toEqual({ W1: "0>1", W2: "0>0", W3: "1>1" });
  });

  test("subgroups of merged groups keep their lines", async () => {
    const wiz = seeded([
      {
        quoteId: "q0",
        quoteLabel: "Q0",
        lines: [line("W1", ["Group A", "X"])]
      },
      {
        quoteId: "q1",
        quoteLabel: "Q1",
        lines: [line("W2", ["Group A", "Y"]), line("W3", ["Group B"])]
      }
    ]);
    await wiz.handleHierarchyNext();
    expect(wiz.hierarchyValidationError).toBeNull();
    expect(groups(wiz)).toEqual(["0=Group A", "0-0=X", "0-1=Y", "1=Group B"]);
    expect(rowPaths(wiz)).toEqual({ W1: "0-0>0-0", W2: "0-1>0-1", W3: "1>1" });
    await backThenNext(wiz);
    expect(groups(wiz)).toEqual(["0=Group A", "0-0=X", "0-1=Y", "1=Group B"]);
    expect(rowPaths(wiz)).toEqual({ W1: "0-0>0-0", W2: "0-1>0-1", W3: "1>1" });
  });

  // Both quotes have Group A > X: merged, X appears twice and Next is refused.
  const SAME_SUBGROUP = [
    { quoteId: "q0", quoteLabel: "Q0", lines: [line("W1", ["Group A", "X"])] },
    {
      quoteId: "q1",
      quoteLabel: "Q1",
      lines: [line("W2", ["Group A", "X"]), line("W3", ["Group B"])]
    }
  ];
  const SEEDED_PATHS = { W1: "0-0>0-0", W2: "1-0>1-0", W3: "2>2" };

  test("a refused merge leaves the lines on the tree still on the page", async () => {
    const wiz = seeded(SAME_SUBGROUP);
    await wiz.handleHierarchyNext();
    expect(wiz.hierarchyValidationError).toBe(
      "Duplicate group name is not allowed: X"
    );
    expect(wiz.step).toBe(3);
    expect(rowPaths(wiz)).toEqual(SEEDED_PATHS);
  });

  test("after a refused merge, renaming the second X and Next files every line", async () => {
    const wiz = seeded(SAME_SUBGROUP);
    await wiz.handleHierarchyNext();
    const renamed = JSON.parse(wiz._hierarchyJson);
    renamed.parents[1].children[0].name = "Z";
    wiz._readHierarchyEditSnapshot = () => ({
      tree: JSON.stringify(renamed),
      counts: "{}"
    });
    await wiz.handleHierarchyNext();
    expect(wiz.hierarchyValidationError).toBeNull();
    expect(groups(wiz)).toEqual(["0=Group A", "0-0=X", "0-1=Z", "1=Group B"]);
    expect(rowPaths(wiz)).toEqual({ W1: "0-0>0-0", W2: "0-1>0-1", W3: "1>1" });
  });

  test("after a refused merge, choosing Rename and Next files every line", async () => {
    const wiz = seeded(SAME_SUBGROUP);
    await wiz.handleHierarchyNext();
    wiz.handleRepeatBuyDuplicateResolutionChange({ detail: { value: "RENAME" } });
    await wiz.handleHierarchyNext();
    expect(wiz.hierarchyValidationError).toBeNull();
    expect(groups(wiz)).toEqual([
      "0=Group A",
      "0-0=X",
      "1=Group A (2)",
      "1-0=X (2)",
      "2=Group B"
    ]);
    expect(rowPaths(wiz)).toEqual(SEEDED_PATHS);
  });

  test("a bulk target chosen before a merge does not name a group after it", async () => {
    const wiz = seeded([
      { quoteId: "q0", quoteLabel: "Q0", lines: [line("W1", ["Group A"])] },
      { quoteId: "q1", quoteLabel: "Q1", lines: [line("W2", ["Group B"])] },
      { quoteId: "q2", quoteLabel: "Q2", lines: [line("W3", ["Group C"])] }
    ]);
    // Group C is chosen as the bulk target on Assign: "2".
    wiz.repeatBuyBulkTargetPath = "2";
    // Back, rename B to A: B merges into A and C moves to position 1.
    const renamed = JSON.stringify({
      parents: [
        { name: "Group A", path: "0", children: [] },
        { name: "Group A", path: "1", children: [] },
        { name: "Group C", path: "2", children: [] }
      ]
    });
    wiz._readHierarchyEditSnapshot = () => ({ tree: renamed, counts: "{}" });
    await wiz.handleHierarchyNext();
    expect(wiz.hierarchyValidationError).toBeNull();
    expect(groups(wiz)).toEqual(["0=Group A", "1=Group C"]);
    expect(rowPaths(wiz)).toEqual({ W1: "0>0", W2: "0>0", W3: "1>1" });
    // Apply without choosing again: W3 must not take "2", which names no group.
    wiz.repeatBuyAssignments = wiz.repeatBuyAssignments.map((r) => ({
      ...r,
      selected: r.productCode === "W3"
    }));
    wiz.handleApplyTargetToSelected();
    expect(rowPaths(wiz)).toEqual({ W1: "0>0", W2: "0>0", W3: "1>1" });
  });

  test("a bulk target chosen before a merge is cleared by the merge", async () => {
    const wiz = seeded([
      { quoteId: "q0", quoteLabel: "Q0", lines: [line("W1", ["Group A"])] },
      { quoteId: "q1", quoteLabel: "Q1", lines: [line("W2", ["Group B"])] },
      { quoteId: "q2", quoteLabel: "Q2", lines: [line("W3", ["Group C"])] },
      { quoteId: "q3", quoteLabel: "Q3", lines: [line("W4", ["Group D"])] }
    ]);
    // Group C is chosen as the bulk target: "2".
    wiz.repeatBuyBulkTargetPath = "2";
    // Back, rename B to A: after the merge "2" is Group D, which is not the target chosen.
    const renamed = JSON.stringify({
      parents: [
        { name: "Group A", path: "0", children: [] },
        { name: "Group A", path: "1", children: [] },
        { name: "Group C", path: "2", children: [] },
        { name: "Group D", path: "3", children: [] }
      ]
    });
    wiz._readHierarchyEditSnapshot = () => ({ tree: renamed, counts: "{}" });
    await wiz.handleHierarchyNext();
    expect(groups(wiz)).toEqual(["0=Group A", "1=Group C", "2=Group D"]);
    wiz.repeatBuyAssignments = wiz.repeatBuyAssignments.map((r) => ({
      ...r,
      selected: r.productCode === "W3"
    }));
    wiz.handleApplyTargetToSelected();
    expect(rowPaths(wiz).W3).toBe("1>1");
  });

  test("a bulk target is cleared when the lines are seeded again", () => {
    const wiz = seeded(ONE_QUOTE);
    wiz.repeatBuyBulkTargetPath = "0";
    wiz.seedHierarchyAndAssignmentsFromRepeatPayload([
      { quoteId: "q9", quoteLabel: "Q9", lines: [line("W9", ["Group X"])] }
    ]);
    expect(wiz.repeatBuyBulkTargetPath).toBe("");
  });

  test("Apply does nothing when the bulk target names no current group", () => {
    const wiz = seeded(ONE_QUOTE);
    wiz.repeatBuyBulkTargetPath = "7";
    wiz.repeatBuyAssignments = wiz.repeatBuyAssignments.map((r) => ({
      ...r,
      selected: true
    }));
    wiz.handleApplyTargetToSelected();
    expect(rowPaths(wiz)).toEqual({ W1: "0>0" });
  });
});

describe("modifying a quote: the typed count for the quote on Product count per group", () => {
  // One group, Keep, holding 1 line; 5 typed for the quote, 3 for Keep, 2 for a new group.
  const modifyWizard = (rail, ungroupedBox) => {
    const wiz = makeWizard({
      isCreate: false,
      quoteId: "0Q0000000000001",
      step: 5,
      modifyProductCountsRail: rail,
      ungroupedProductCount: 5,
      existingHierarchy: {
        parents: [{ id: "g1", name: "Keep", lineCount: 1, children: [] }]
      }
    });
    const existingEl = { productCountsJson: JSON.stringify({ g1: 3 }) };
    const newEl = { productCountsJson: JSON.stringify({ 0: 2 }) };
    Object.defineProperty(wiz, "template", {
      value: {
        querySelector: (sel) => {
          if (sel.includes('data-step="ungrouped-product-count"')) {
            return ungroupedBox;
          }
          if (sel.includes('data-step="product-counts-existing"')) {
            return existingEl;
          }
          if (sel.includes('data-step="product-counts-new-manual"')) {
            return newEl;
          }
          return null;
        },
        querySelectorAll: () => []
      }
    });
    return wiz;
  };

  test("Next from the new groups section keeps the count typed for the quote", () => {
    // The box is on the page only on the existing groups section.
    const wiz = modifyWizard("manual", null);
    wiz.handleProductCountsNext();
    expect(wiz.ungroupedProductCount).toBe(5);
    expect(wiz._buildProjectionPayloadFromState().ungroupedProductCount).toBe(5);
    expect(wiz.confirmUngroupedProductCount).toBe(5);
    expect(wiz._existingGroupCounts).toEqual({ g1: 3 });
    expect(JSON.parse(wiz._productCountsJson)).toEqual({ 0: 2 });
  });

  test("Next from the existing groups section reads the box", () => {
    const wiz = modifyWizard("existing", { value: "7" });
    wiz.handleProductCountsNext();
    expect(wiz.ungroupedProductCount).toBe(7);
  });

  test("a CSV import on a modification has no count for the quote", () => {
    const wiz = modifyWizard("manual", null);
    wiz.importMethod = "csv";
    wiz.handleProductCountsNext();
    expect(wiz.ungroupedProductCount).toBe(0);
  });

  test("a cleared box on the page is no count for the quote", () => {
    const wiz = modifyWizard("existing", { value: "" });
    wiz.handleProductCountsNext();
    expect(wiz.ungroupedProductCount).toBe(0);
    expect(wiz.confirmUngroupedProductCount).toBe(0);
  });

  test("a count typed for one quote is not carried to the next quote chosen", async () => {
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      step: 2,
      ungroupedProductCount: 5
    });
    await wiz.handleQuoteInfoNext();
    expect(wiz.ungroupedProductCount).toBe(0);
    expect(wiz.confirmUngroupedProductCount).toBe(0);
  });
});

describe("a 12-column CSV carries each term-defined line's Pricing Term Count", () => {
  const LENGTH_HEADER = `${PORTABLE_HEADER},Pricing Term Count`;
  const read = async (content, state = {}) => {
    validatePortableCsvImport.mockResolvedValue({ success: true });
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv",
      ...state
    });
    wiz.handleCsvFileChange(filePick(content));
    await readers[readers.length - 1].fire();
    return wiz;
  };
  const rowsOf = (wiz) => JSON.parse(wiz.csvImportData.csvImportLineItemsJson);

  test("the count is carried as the text the file gives, and the file is marked version 3", async () => {
    const wiz = await read(
      `${LENGTH_HEADER}\nGroup A,,,,,,PROD-A,TermDefined,1,Annual,2,1.5`
    );
    expect(wiz.csvFileError).toBeNull();
    const [row] = rowsOf(wiz);
    expect(row.portableVersion).toBe(3);
    expect(row.pricingTermCount).toBe("1.5");
    expect(row.pricingTerm).toBe(1);
  });

  test("a blank count is accepted and sends no count", async () => {
    const wiz = await read(
      `${LENGTH_HEADER}\nGroup A,,,,,,PROD-A,OneTime,,,2,\nGroup A,,,,,,PROD-B,TermDefined,1,Annual,1,`
    );
    expect(wiz.csvFileError).toBeNull();
    const rows = rowsOf(wiz);
    expect(rows.map((r) => r.portableVersion)).toEqual([3, 3]);
    expect(rows.every((r) => r.pricingTermCount === undefined)).toBe(true);
  });

  test("a count is kept exactly as written", async () => {
    const wiz = await read(
      `${LENGTH_HEADER}\nGroup A,,,,,,PROD-A,TermDefined,1,Months,1,2.392857142857143`
    );
    expect(rowsOf(wiz)[0].pricingTermCount).toBe("2.392857142857143");
  });

  test.each([
    ["not a number", "abc"],
    ["zero", "0"],
    ["negative", "-2"]
  ])("a count that is %s is refused before anything is saved", async (_l, count) => {
    const wiz = await read(
      `${LENGTH_HEADER}\nGroup A,,,,,,PROD-A,TermDefined,1,Annual,1,${count}`
    );
    expect(wiz.csvFileError).toMatch(/Pricing Term Count/);
    expect(wiz.csvImportData).toBeFalsy();
  });

  test.each(["OneTime", "Evergreen"])(
    "a count on a %s row is refused by name",
    async (type) => {
      const wiz = await read(
        `${LENGTH_HEADER}\nGroup A,,,,,,PROD-A,${type},,,1,3`
      );
      expect(wiz.csvFileError).toMatch(/Pricing Term Count/);
    }
  );

  test("a group-only row may not carry a count", async () => {
    const wiz = await read(`${LENGTH_HEADER}\nGroup A,,,,,,,,,,,2`);
    expect(wiz.csvFileError).toMatch(/group-only row/);
  });

  test("an 11-column file still reads as version 2, with no count", async () => {
    const wiz = await read(portableCsv("PROD-A"));
    expect(wiz.csvFileError).toBeNull();
    const [row] = rowsOf(wiz);
    expect(row.portableVersion).toBe(2);
    expect(row.pricingTermCount).toBeUndefined();
  });

  test("a row with the wrong number of cells for a 12-column header is refused", async () => {
    const wiz = await read(`${LENGTH_HEADER}\nGroup A,,,,,,PROD-A,OneTime,,,1`);
    expect(wiz.csvFileError).toMatch(/exactly 12 columns/);
  });

  test("the check against the org runs for a version 3 file", async () => {
    await read(
      `${LENGTH_HEADER}\nGroup A,,,,,,PROD-A,TermDefined,1,Annual,1,1.5`
    );
    expect(validatePortableCsvImport).toHaveBeenCalledTimes(1);
  });
});

describe("a count a JavaScript number cannot hold keeps its text", () => {
  const LENGTH_HEADER = `${PORTABLE_HEADER},Pricing Term Count`;
  const read = async (content) => {
    validatePortableCsvImport.mockResolvedValue({ success: true });
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv"
    });
    wiz.handleCsvFileChange(filePick(content));
    await readers[readers.length - 1].fire();
    return wiz;
  };
  const row = (count) =>
    `${LENGTH_HEADER}\nGroup A,,,,,,PROD-A,TermDefined,1,Weekly,1,${count}`;

  test.each([
    "1.4999999999999999",
    "0.99999999999999999",
    "10000.0000000000001"
  ])("%s reaches the check and the run as written", async (count) => {
    const wiz = await read(row(count));
    expect(wiz.csvFileError).toBeNull();
    const sent = JSON.parse(
      validatePortableCsvImport.mock.calls[0][0].csvImportLineItemsJson
    );
    expect(sent[0].pricingTermCount).toBe(count);
    expect(
      JSON.parse(wiz.csvImportData.csvImportLineItemsJson)[0].pricingTermCount
    ).toBe(count);
  });

  test.each(["0x10", "0b11", "0o10", "1e3", "Infinity", "1_0", "1,5", "-1"])(
    "%s is not a decimal count and is refused",
    async (count) => {
      const wiz = await read(
        count.includes(",") ? row(`"${count}"`) : row(count)
      );
      expect(wiz.csvFileError).toMatch(/Pricing Term Count/);
      expect(wiz.csvImportData).toBeFalsy();
    }
  );

  test("a count written .5 is read as 0.5", async () => {
    const wiz = await read(row(".5"));
    expect(wiz.csvFileError).toBeNull();
    expect(
      JSON.parse(wiz.csvImportData.csvImportLineItemsJson)[0].pricingTermCount
    ).toBe("0.5");
  });

  test("a count of zero in any written form is refused", async () => {
    for (const zero of ["0", "0.0", "0.000"]) {
      // eslint-disable-next-line no-await-in-loop
      const wiz = await read(row(zero));
      expect(wiz.csvFileError).toMatch(/Pricing Term Count/);
    }
  });
});

describe("a removal call that fails or does not settle says what it did", () => {
  const status = (qliCount) => ({
    success: true,
    qliCount,
    groupCount: 1,
    calculationStatus: "Completed",
    pendingAsyncCount: 0
  });
  const wizard = () =>
    makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      largeDeal: true,
      groupsToDelete: [GROUP_ID],
      existingHierarchy: {
        parents: [{ id: GROUP_ID, name: "G", lineItemCount: 3, children: [] }]
      }
    });

  test("a removal call the server rejects says no groups were removed", async () => {
    runSetUpQuoteFromLWC.mockRejectedValue({
      body: { message: "Apex CPU time limit exceeded" }
    });
    getSetUpQuoteStatus.mockResolvedValue(status(3));
    const wiz = wizard();
    wiz.runLargeDealCsvBatches = jest.fn();
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toMatch(/CPU time limit/);
    expect(wiz.result.errorMessage).toMatch(/No groups were removed/);
    expect(wiz.result.errorMessage).not.toMatch(/already removed/);
    expect(wiz.runLargeDealCsvBatches).not.toHaveBeenCalled();
  });

  test("a removal call rejected without a server error says the groups may have been removed", async () => {
    runSetUpQuoteFromLWC.mockRejectedValue(new Error("Failed to fetch"));
    getSetUpQuoteStatus.mockResolvedValue(status(3));
    const wiz = wizard();
    wiz.runLargeDealCsvBatches = jest.fn();
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toMatch(/Failed to fetch/);
    expect(wiz.result.errorMessage).toMatch(/may have been removed/);
    expect(wiz.result.errorMessage).not.toMatch(/No groups were removed/);
    expect(wiz.runLargeDealCsvBatches).not.toHaveBeenCalled();
  });

  test("a removal whose quote does not settle in time says the groups were not fully removed", async () => {
    runSetUpQuoteFromLWC.mockResolvedValue({ quoteId: QUOTE_ID, success: true });
    // The lines never fall to the count the removal leaves.
    getSetUpQuoteStatus.mockResolvedValue(status(3));
    const wiz = wizard();
    wiz.runLargeDealCsvBatches = jest.fn();
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toBe(
      "The selected groups were not fully removed in time. Check the quote, then run again."
    );
    expect(wiz.runLargeDealCsvBatches).not.toHaveBeenCalled();
  });
});

describe("a leaf group three to five levels deep is placed by its whole path", () => {
  const LENGTH_HEADER = `${PORTABLE_HEADER},Pricing Term Count`;
  const read = async (content) => {
    validatePortableCsvImport.mockResolvedValue({ success: true });
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv"
    });
    wiz.handleCsvFileChange(filePick(content));
    await readers[readers.length - 1].fire();
    return wiz;
  };

  test.each([
    ["A,B,C,,,,PROD,OneTime,,,1,", "0-0-0", 3],
    ["A,B,C,D,,,PROD,OneTime,,,1,", "0-0-0-0", 4],
    ["A,B,C,D,E,,PROD,OneTime,,,1,", "0-0-0-0-0", 5]
  ])("%s", async (row, expectedPath, depth) => {
    const wiz = await read(`${LENGTH_HEADER}\n${row}`);
    expect(wiz.csvFileError).toBeNull();
    const rows = JSON.parse(wiz.csvImportData.csvImportLineItemsJson);
    expect(rows[0].path).toBe(expectedPath);
    let node = JSON.parse(wiz.csvImportData.hierarchyJson).parents[0];
    for (let level = 1; level < depth; level += 1) {
      expect(node.children).toHaveLength(1);
      [node] = node.children;
    }
    expect(node.children).toHaveLength(0);
  });

  test("a leaf row at a group that a deeper row also passes through is refused as a group with child groups", async () => {
    const wiz = await read(
      `${LENGTH_HEADER}\nA,B,C,,,,PROD-1,OneTime,,,1,\nA,B,,,,,PROD-2,OneTime,,,1,`
    );
    expect(wiz.csvFileError).toMatch(/group that also has child groups/);
  });
});

describe("a file is refused before any quote is created or any run starts when it would add nothing it names", () => {
  const LEGACY_HEADER =
    "Group 1,Group 2,Group 3,Group 4,Group 5,Bundle Product,Product,Quantity";
  const LENGTH_HEADER = `${PORTABLE_HEADER},Pricing Term Count`;
  const read = async (content) => {
    validatePortableCsvImport.mockResolvedValue({ success: true });
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv"
    });
    wiz.handleCsvFileChange(filePick(content));
    await readers[readers.length - 1].fire();
    return wiz;
  };
  const status = (qliCount) => ({
    success: true,
    qliCount,
    groupCount: 1,
    calculationStatus: "Completed",
    pendingAsyncCount: 0
  });

  test.each([
    ["a deeper group-only row", "A,,,,,,P1,1\nA,B,C,,,,,"],
    ["a deeper product row", "A,,,,,,GONE,1\nA,B,,,,,OK,1"]
  ])(
    "an eight-column product row at a group that %s passes through is refused",
    async (_label, rows) => {
      const wiz = await read(`${LEGACY_HEADER}\n${rows}`);
      expect(wiz.csvFileError).toMatch(/group that also has child groups/);
      expect(wiz.csvImportData).toBeFalsy();
    }
  );

  test("an eight-column blank level is skipped, so a gapped path names the same group as the path without the gap", async () => {
    const wiz = await read(`${LEGACY_HEADER}\nA,B,,,,,P1,1\nA,,B,,,,P2,1`);
    expect(wiz.csvFileError).toBeNull();
    const rows = JSON.parse(wiz.csvImportData.csvImportLineItemsJson);
    expect(rows.map((row) => row.path)).toEqual(["0-0", "0-0"]);
    const [root] = JSON.parse(wiz.csvImportData.hierarchyJson).parents;
    expect(root.children.map((child) => child.name)).toEqual(["B"]);
  });

  test("an eight-column product row at a group that a gapped deeper path passes through is refused", async () => {
    const wiz = await read(`${LEGACY_HEADER}\nA,B,,,,,P1,1\nA,,B,C,,,P2,1`);
    expect(wiz.csvFileError).toMatch(/group that also has child groups/);
    expect(wiz.csvImportData).toBeFalsy();
  });

  test("a plan of no rows starts no run on an existing quote", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status(3));
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      largeDeal: true,
      existingHierarchy: {
        parents: [{ id: GROUP_ID, name: "G", lineItemCount: 3, children: [] }]
      },
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: "[]" }
    });
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toMatch(/No valid CSV rows/);
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
    expect(startAsyncRun).not.toHaveBeenCalled();
  });

  test("a plan of no rows creates no Large Deal quote", async () => {
    const wiz = makeWizard({
      isCreate: true,
      largeDeal: true,
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: "[]" }
    });
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toMatch(/No valid CSV rows/);
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
  });

  test("a file over 15,000 lines creates no Large Deal quote", async () => {
    const rows = JSON.stringify(
      Array.from({ length: 15001 }, (_v, i) => ({
        path: null,
        productIdentifier: `P${i}`,
        quantity: 1
      }))
    );
    const wiz = makeWizard({
      isCreate: true,
      largeDeal: true,
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: rows }
    });
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toMatch(/would reach 15,001/);
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
  });

  test("two paths whose names hold the separator stay two groups", async () => {
    const wiz = await read(
      `${LENGTH_HEADER}\nA,"B|C",D,,,,P1,OneTime,,,1,\nA,B,"C|D",,,,P2,OneTime,,,1,`
    );
    expect(wiz.csvFileError).toBeNull();
    const rows = JSON.parse(wiz.csvImportData.csvImportLineItemsJson);
    expect(rows.map((r) => r.path)).toEqual(["0-0-0", "0-1-0"]);
    const [root] = JSON.parse(wiz.csvImportData.hierarchyJson).parents;
    expect(root.children.map((c) => c.name)).toEqual(["B|C", "B"]);
  });

  test("the group count shown includes the groups a deeper row implies", async () => {
    const one = await read(`${LENGTH_HEADER}\nA,B,C,,,,P1,OneTime,,,1,`);
    expect(one.csvSummary.groupCount).toBe(3);
    const two = await read(
      `${LENGTH_HEADER}\nA,B,C,,,,P1,OneTime,,,1,\nA,B,D,,,,P2,OneTime,,,1,`
    );
    expect(two.csvSummary.groupCount).toBe(4);
  });
});

describe("an expanded file is checked again at Submit before the first write", () => {
  const rows = JSON.stringify([
    {
      path: null,
      productIdentifier: "A",
      quantity: 1,
      portableVersion: 3,
      sellingModelType: "TermDefined",
      pricingTerm: 1,
      pricingTermUnit: "Months",
      pricingTermCount: "0.0165"
    }
  ]);
  const refused = {
    success: false,
    errorMessage: "The CSV cannot be imported: shorter than one day."
  };

  test("a modification: refused before the run starts", async () => {
    getSetUpQuoteStatus.mockResolvedValue({
      success: true,
      qliCount: 0,
      groupCount: 0,
      calculationStatus: "Completed",
      pendingAsyncCount: 0
    });
    validatePortableCsvImport.mockResolvedValue(refused);
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      largeDeal: true,
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: rows, formatVersion: 3 }
    });
    wiz.runAsyncPlan = jest.fn();
    await wiz.handleSubmit();
    expect(validatePortableCsvImport).toHaveBeenCalledWith(
      expect.objectContaining({ csvImportLineItemsJson: rows, quoteId: QUOTE_ID })
    );
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toMatch(/shorter than one day/);
    expect(wiz.runAsyncPlan).not.toHaveBeenCalled();
    expect(startAsyncRun).not.toHaveBeenCalled();
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
  });

  test("a new Large Deal quote: refused before the empty quote is created", async () => {
    validatePortableCsvImport.mockResolvedValue(refused);
    const wiz = makeWizard({
      isCreate: true,
      largeDeal: true,
      objectApiName: "Account",
      recordId: "001000000000001",
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: rows, formatVersion: 3 }
    });
    await wiz.handleSubmit();
    expect(validatePortableCsvImport).toHaveBeenCalledWith(
      expect.objectContaining({ quoteId: null, accountId: "001000000000001" })
    );
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toMatch(/shorter than one day/);
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
  });

  test("a file the check accepts goes on to the run", async () => {
    validatePortableCsvImport.mockResolvedValue({ success: true });
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      largeDeal: true,
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: rows, formatVersion: 3 }
    });
    wiz.runLargeDealCsvBatches = jest.fn(async () => ({
      quoteId: QUOTE_ID,
      success: true
    }));
    await wiz.handleSubmit();
    expect(wiz.runLargeDealCsvBatches).toHaveBeenCalledTimes(1);
    expect(wiz.result.success).toBe(true);
  });
});

describe("create from previous quotes: lines that cannot be priced", () => {
  const line = (productCode, canBePriced) => ({
    productName: productCode,
    productCode,
    groupPath: ["Group A"],
    historicalQuantity: 1,
    canBePriced
  });
  const seeded = (lines) => {
    const wiz = makeWizard({ createMode: "PREVIOUS_QUOTES", step: 4 });
    wiz.seedHierarchyAndAssignmentsFromRepeatPayload([
      { quoteId: "q0", quoteLabel: "Q0", lines }
    ]);
    return wiz;
  };

  test("a line the server says cannot be priced is named, and Next is held", () => {
    const wiz = seeded([line("OK-1", true), line("GONE-1", false)]);
    expect(wiz.repeatBuyUnpricedLines).toEqual(["GONE-1"]);
    expect(wiz.repeatBuyUnpricedMessage).toContain("GONE-1");
    expect(wiz.repeatBuyUnpricedMessage).not.toContain("OK-1");
    expect(wiz.assignRepeatNextDisabled).toBe(true);
  });

  test("removing the line clears the message and releases Next", () => {
    const wiz = seeded([line("OK-1", true), line("GONE-1", false)]);
    wiz.repeatBuyAssignments = wiz.repeatBuyAssignments.map((r) => ({
      ...r,
      removed: r.productCode === "GONE-1"
    }));
    expect(wiz.repeatBuyUnpricedLines).toEqual([]);
    expect(wiz.repeatBuyUnpricedMessage).toBe("");
    expect(wiz.assignRepeatNextDisabled).toBe(false);
  });

  test("a payload with no flag (an older server) holds nothing back", () => {
    const wiz = seeded([line("OK-1", undefined)]);
    expect(wiz.repeatBuyUnpricedLines).toEqual([]);
    expect(wiz.assignRepeatNextDisabled).toBe(false);
  });

  test("Next does not move on while such a line stays", () => {
    const wiz = seeded([line("GONE-1", false)]);
    wiz.handleAssignRepeatNext();
    expect(wiz.step).toBe(4);
    expect(wiz.repeatBuyUnpricedMessage).toContain("GONE-1");
  });

  test("the message names a few lines and a count of the rest", () => {
    const wiz = seeded(
      ["A", "B", "C", "D", "E", "F", "G"].map((c) => line(c, false))
    );
    expect(wiz.repeatBuyUnpricedMessage).toContain("A, B, C, D, E");
    expect(wiz.repeatBuyUnpricedMessage).toContain("and 2 more");
  });

  test("the page shows the message and holds Next from these getters", () => {
    const html = readFileSync(
      join(__dirname, "..", "rlmSetUpQuoteWizard.html"),
      "utf8"
    );
    expect(html).toContain("{repeatBuyUnpricedMessage}");
    expect(html).toContain("disabled={assignRepeatNextDisabled}");
  });
});

describe("create from previous quotes: the account or quotes change during a load", () => {
  test("changing the account drops a load still in flight", async () => {
    const wiz = makeWizard({ createMode: "PREVIOUS_QUOTES", step: 2 });
    const pending = deferred();
    getRepeatBuyLines.mockReturnValueOnce(pending.promise);
    wiz.repeatBuySelectedQuoteIds = ["S1"];
    const load = wiz.loadRepeatBuyLinesAndSeedHierarchy();
    wiz.handleRepeatBuyAccountChange({ detail: { value: "" } });
    expect(wiz.repeatBuyLinesLoading).toBe(false);
    pending.resolve([
      { quoteId: "S1", quoteLabel: "S1", lines: [{ productCode: "A1", groupPath: ["G"], historicalQuantity: 1 }] }
    ]);
    expect(await load).toBe(false);
    expect(wiz.repeatBuyAssignments).toEqual([]);
  });

  test("changing the selected quotes drops a load still in flight", async () => {
    const wiz = makeWizard({ createMode: "PREVIOUS_QUOTES", step: 2 });
    const pending = deferred();
    getRepeatBuyLines.mockReturnValueOnce(pending.promise);
    wiz.repeatBuySelectedQuoteIds = ["S1"];
    const load = wiz.loadRepeatBuyLinesAndSeedHierarchy();
    wiz.handleRepeatBuyQuotesSelect({ detail: { value: ["S2"] } });
    expect(wiz.repeatBuyLinesLoading).toBe(false);
    pending.resolve([
      { quoteId: "S1", quoteLabel: "S1", lines: [{ productCode: "A1", groupPath: ["G"], historicalQuantity: 1 }] }
    ]);
    expect(await load).toBe(false);
    expect(wiz.repeatBuyAssignments).toEqual([]);
    expect(wiz.repeatBuySelectedQuoteIds).toEqual(["S2"]);
  });
});

describe("a CSV in the original 8-column format is checked when it is picked", () => {
  const existingQuoteOnCsvRail = () =>
    makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv"
    });

  test("the file goes through the same check, and a refusal is shown", async () => {
    const wiz = existingQuoteOnCsvRail();
    validatePortableCsvImport.mockResolvedValueOnce({
      success: false,
      errorMessage: "The CSV cannot be imported: GONE-1 has no active product."
    });
    wiz.handleCsvFileChange(filePick(legacyCsv("GONE-1")));
    await readers[readers.length - 1].fire();
    expect(validatePortableCsvImport).toHaveBeenCalledTimes(1);
    expect(wiz.csvFileError).toContain("GONE-1");
    expect(wiz.csvImportData).toBeNull();
  });

  test("a file the check accepts is kept", async () => {
    const wiz = existingQuoteOnCsvRail();
    validatePortableCsvImport.mockResolvedValueOnce({ success: true });
    wiz.handleCsvFileChange(filePick(legacyCsv("OK-1")));
    await readers[readers.length - 1].fire();
    expect(wiz.csvFileError).toBeFalsy();
    expect(wiz.csvImportData.csvImportLineItemsJson).toContain("OK-1");
    expect(wiz.csvImportData.formatVersion).toBe(1);
  });
});

describe("a Run that removes groups does nothing else", () => {
  const SEPARATE =
    "A Run that removes groups does nothing else. Run the removal on its own first, then run the rest.";
  const OTHER_ID = "0QG000000000002";
  const status = (qliCount) => ({
    success: true,
    qliCount,
    groupCount: 1,
    calculationStatus: "Completed",
    pendingAsyncCount: 0
  });
  const rows = JSON.stringify([
    { path: null, productIdentifier: "PROD-A", quantity: 1 }
  ]);
  const markingAGroup = (state = {}) =>
    makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      groupsToDelete: [GROUP_ID],
      existingHierarchy: {
        parents: [
          { id: GROUP_ID, name: "G", lineItemCount: 40, children: [] },
          { id: OTHER_ID, name: "Keep", lineItemCount: 5, children: [] }
        ]
      },
      importMethod: "manual",
      ...state
    });
  const expectNoServerCall = () => {
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
    expect(getSetUpQuoteStatus).not.toHaveBeenCalled();
    expect(startAsyncRun).not.toHaveBeenCalled();
    expect(validatePortableCsvImport).not.toHaveBeenCalled();
  };

  const otherWork = [
    [
      "a file import",
      { importMethod: "csv", csvImportData: { csvImportLineItemsJson: rows } }
    ],
    ["a rename", { groupRenames: { [OTHER_ID]: "Renamed" } }],
    [
      "a new subgroup",
      {
        newSubgroupsUnderExisting: [
          { parentGroupId: OTHER_ID, name: "Sub", tempId: "t1" }
        ]
      }
    ],
    [
      "lines added to a group that stays",
      { _existingGroupCounts: { [OTHER_ID]: 3 } }
    ],
    ["ungrouped lines", { ungroupedProductCount: 2 }],
    [
      "a new group",
      {
        _hierarchyJson: JSON.stringify({
          parents: [{ name: "New", path: "0", children: [] }]
        })
      }
    ],
    ["a Favorite", { modifyHierarchyRail: "favorite" }]
  ];

  describe.each([
    ["inline", false],
    ["in the background", true]
  ])("run %s", (_label, largeDeal) => {
    test.each(otherWork)(
      "with %s: refused before any server call",
      async (_what, state) => {
        const wiz = markingAGroup({ largeDeal, ...state });
        await wiz.handleSubmit();
        expect(wiz.result).toEqual({
          quoteId: QUOTE_ID,
          success: false,
          errorMessage: SEPARATE
        });
        expect(wiz.step).toBe(8);
        expectNoServerCall();
      }
    );
  });

  test("the confirm step shows the refusal before Run", () => {
    expect(
      markingAGroup({ groupRenames: { [OTHER_ID]: "Renamed" } })
        .removalRunRefusal
    ).toBe(SEPARATE);
    expect(markingAGroup().removalRunRefusal).toBeNull();
    expect(
      markingAGroup({
        groupsToDelete: [],
        groupRenames: { [OTHER_ID]: "Renamed" }
      }).removalRunRefusal
    ).toBeNull();
    const html = readFileSync(
      join(__dirname, "..", "rlmSetUpQuoteWizard.html"),
      "utf8"
    );
    expect(html).toMatch(
      /lwc:if=\{removalRunRefusal\}[\s\S]*?role="alert">\{removalRunRefusal\}/
    );
  });

  test("a new subgroup under a group being removed goes with it", () => {
    const wiz = markingAGroup({
      groupsToDelete: [],
      newSubgroupsUnderExisting: [
        { tempId: "tmp-1", name: "New", parentGroupId: GROUP_ID },
        { tempId: "tmp-2", name: "Under new", parentGroupId: "tmp-1" },
        { tempId: "tmp-3", name: "Kept", parentGroupId: OTHER_ID }
      ],
      _existingGroupCounts: { "tmp-1": 3, "tmp-2": 2, "tmp-3": 1 }
    });
    wiz.handleExistingTreeGroupDelete({ detail: { sfId: GROUP_ID } });
    expect(wiz.groupsToDelete).toEqual([GROUP_ID]);
    expect(wiz.newSubgroupsUnderExisting.map((p) => p.tempId)).toEqual([
      "tmp-3"
    ]);
    expect(wiz._existingGroupCounts).toEqual({ "tmp-3": 1 });
    // The kept subgroup is still other work.
    expect(wiz.removalRunRefusal).not.toBeNull();
    wiz.handleExistingTreeGroupDelete({ detail: { tempId: "tmp-3" } });
    expect(wiz._existingGroupCounts).toEqual({});
    expect(wiz.removalRunRefusal).toBeNull();
  });

  test("a rename or count on a group being removed is not other work", () => {
    const wiz = markingAGroup({
      groupRenames: { [GROUP_ID]: "Gone anyway" },
      _existingGroupCounts: { [GROUP_ID]: 4 }
    });
    expect(wiz.removalRunRefusal).toBeNull();
  });

  test("inline: one call that removes the groups and carries nothing else", async () => {
    const wiz = markingAGroup({
      largeDeal: false,
      groupRenames: { [GROUP_ID]: "Gone anyway" },
      _existingGroupCounts: { [GROUP_ID]: 4 }
    });
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(true);
    expect(runSetUpQuoteFromLWC).toHaveBeenCalledTimes(1);
    const sent = csvPayloads()[0];
    expect(JSON.parse(sent.groupsToDeleteJson)).toEqual([GROUP_ID]);
    expect(sent).toMatchObject({
      hierarchyJson: '{"parents":[]}',
      productCountsJson: "{}",
      ungroupedProductCount: 0,
      csvImportLineItemsJson: null,
      groupRenamesJson: null,
      newSubgroupsJson: null,
      existingGroupCountsJson: null,
      repeatBuyAssignmentsJson: null
    });
    expect(sent.planCsvImportLineItemsJson).toBeUndefined();
    expect(startAsyncRun).not.toHaveBeenCalled();
  });

  test("in the background: the removal call, then a wait until the lines are gone", async () => {
    let removed = false;
    runSetUpQuoteFromLWC.mockImplementation(async () => {
      removed = true;
      return { quoteId: QUOTE_ID, success: true };
    });
    getSetUpQuoteStatus.mockImplementation(async () =>
      status(removed ? 5 : 45)
    );
    const wiz = markingAGroup({ largeDeal: true });
    await wiz.handleSubmit();
    expect(wiz.result).toEqual({
      quoteId: QUOTE_ID,
      success: true,
      errorMessage: null,
      warningMessage:
        "The selected groups were removed. The removal does not change the quote's Large Deal mark. To mark it Large Deal, choose Large Deal on a later Run."
    });
    expect(runSetUpQuoteFromLWC).toHaveBeenCalledTimes(1);
    expect(JSON.parse(csvPayloads()[0].groupsToDeleteJson)).toEqual([GROUP_ID]);
    // The removal writes nothing else: the next Run sets the Large Deal mark.
    expect(csvPayloads()[0].largeDeal).toBe(false);
    expect(startAsyncRun).not.toHaveBeenCalled();
  });

  test("in the background: a quote already marked Large Deal gets no note about the mark", async () => {
    let removed = false;
    runSetUpQuoteFromLWC.mockImplementation(async () => {
      removed = true;
      return { quoteId: QUOTE_ID, success: true };
    });
    getSetUpQuoteStatus.mockImplementation(async () =>
      status(removed ? 5 : 45)
    );
    const wiz = markingAGroup({
      largeDeal: true,
      quoteOptions: [{ value: QUOTE_ID, label: "Q", isLargeDeal: "true" }]
    });
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(true);
    expect(wiz.result.warningMessage).toBe("The selected groups were removed.");
  });

  test("in the background: a refused removal says nothing was removed", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status(45));
    runSetUpQuoteFromLWC.mockResolvedValue({
      quoteId: null,
      success: false,
      errorMessage: "Refused."
    });
    const wiz = markingAGroup({ largeDeal: true });
    await wiz.handleSubmit();
    expect(wiz.result.success).toBe(false);
    expect(wiz.result.errorMessage).toBe("Refused. No groups were removed.");
  });

  test("in the background: lines still there after the wait", async () => {
    getSetUpQuoteStatus.mockResolvedValue(status(45));
    const wiz = markingAGroup({ largeDeal: true });
    await wiz.handleSubmit();
    expect(wiz.result.errorMessage).toBe(
      "The selected groups were not fully removed in time. Check the quote, then run again."
    );
  });
});

describe("a file's bundle cells count as the lines the server adds", () => {
  const BUNDLE_CELL = "BE2:L-BF-1114,2";
  // 490 lines now, 3 rows: 493 counted one line a row, 502 counted as the bundle's 4.
  const estimateFor = async (bundleIdentifiers) => {
    getSetUpQuoteStatus.mockResolvedValue({
      success: true,
      qliCount: 490,
      groupCount: 0
    });
    validatePortableCsvImport.mockResolvedValue({
      success: true,
      bundleIdentifiers
    });
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      importMethod: "csv",
      modifyHierarchyRail: "csv",
      existingHierarchy: { parents: [] }
    });
    const content = [
      LEGACY_HEADER,
      ...Array.from({ length: 3 }, () => `Group A,,,,,"${BUNDLE_CELL}",,1`)
    ].join("\n");
    wiz.handleCsvFileChange(filePick(content));
    await readers[readers.length - 1].fire();
    expect(wiz.csvFileError).toBeFalsy();
    await wiz.handleHierarchyNextForCsv();
    return wiz;
  };

  test("a cell the server resolves to the bundle takes the quote to Large Deal", async () => {
    const wiz = await estimateFor([BUNDLE_CELL]);
    expect(wiz.csvDirectEstimatedTotal).toBe(502);
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
  });

  test("the same cell resolved to another product counts one line", async () => {
    const wiz = await estimateFor([]);
    expect(wiz.csvDirectEstimatedTotal).toBe(493);
    expect(wiz.largeDealRequiredByThreshold).toBe(false);
  });
});

describe("an old-layout CSV row that cannot be placed is refused, not dropped", () => {
  const LEGACY = `${LEGACY_HEADER}\n`;

  test("a row whose group cannot be placed in the tree is refused", () => {
    const wiz = makeWizard({});
    const result = wiz.parseCsvToImportData(
      `${LEGACY}West,,,,,,GONE,1\nWest,Team,Desk,,,,OK,1`
    );
    expect(result.error).toBe(
      "The CSV cannot be imported: A product row targets a group that also has child groups. (1 row)",
    );
    expect(result.csvImportLineItemsJson).toBeNull();
  });

  test("a file with one placeable and one unplaceable row is refused as a whole", () => {
    const wiz = makeWizard({});
    const result = wiz.parseCsvToImportData(
      `${LEGACY}West,,,,,,GONE,1\nWest,Team,,,,,OK,1\nEast,,,,,,OK,1`
    );
    expect(result.error).toBeTruthy();
    expect(result.csvImportLineItemsJson).toBeNull();
  });

  test("a file whose rows are all placeable is read", () => {
    const wiz = makeWizard({});
    const result = wiz.parseCsvToImportData(`${LEGACY}East,,,,,,OK,1`);
    expect(result.error).toBeFalsy();
    expect(JSON.parse(result.csvImportLineItemsJson)).toHaveLength(1);
  });
});

describe("a product held at Assign and repeat is named once", () => {
  test("several lines of one unpriced product name it once", () => {
    const wiz = makeWizard({ createMode: "PREVIOUS_QUOTES", step: 4 });
    wiz.seedHierarchyAndAssignmentsFromRepeatPayload([
      {
        quoteId: "q0",
        quoteLabel: "Q0",
        lines: [1, 2, 3].map(() => ({
          productName: "Support",
          productCode: "BB",
          groupPath: ["G"],
          historicalQuantity: 1,
          canBePriced: false,
        })),
      },
    ]);
    expect(wiz.repeatBuyUnpricedMessage.match(/Support \(BB\)/g)).toHaveLength(1);
    expect(wiz.repeatBuyUnpricedMessage).toContain("Remove its lines to go on.");
    expect(wiz.assignRepeatNextDisabled).toBe(true);
  });
});

describe("a previous line is named so that two of one name can be told apart", () => {
  test("two lines named alike are named with their codes", () => {
    const wiz = makeWizard({ createMode: "PREVIOUS_QUOTES", step: 4 });
    wiz.seedHierarchyAndAssignmentsFromRepeatPayload([
      {
        quoteId: "q0",
        quoteLabel: "Q0",
        lines: [
          { productName: "Support", productCode: "AA", groupPath: ["G"], historicalQuantity: 1, canBePriced: true },
          { productName: "Support", productCode: "BB", groupPath: ["G"], historicalQuantity: 1, canBePriced: false }
        ]
      }
    ]);
    expect(wiz.repeatBuyUnpricedMessage).toContain("BB");
    expect(wiz.repeatBuyUnpricedMessage).not.toContain("AA");
  });
});

describe("a warning about the lines of an earlier source does not outlive them", () => {
  test("seeding the tree from a new source clears the hierarchy warning", () => {
    const wiz = makeWizard({
      createMode: "PREVIOUS_QUOTES",
      step: 4,
      hierarchyValidationError: "The run did not start: OLD has no group on this step."
    });
    wiz.seedHierarchyAndAssignmentsFromRepeatPayload([
      { quoteId: "q1", quoteLabel: "Q1", lines: [{ productCode: "NEW", groupPath: ["G"], historicalQuantity: 1 }] }
    ]);
    expect(wiz.hierarchyValidationError).toBeNull();
  });
});

describe("a Large Deal repeat-buy run has its lines checked before the quote is created", () => {
  test("the first call carries the lines to check and none to add", async () => {
    const wiz = makeWizard({ createMode: "PREVIOUS_QUOTES", step: 4 });
    runSetUpQuoteFromLWC.mockResolvedValueOnce({
      quoteId: null,
      success: false,
      errorMessage: "Lines from the previous quotes cannot be added: GONE-1"
    });
    const lines = JSON.stringify([
      { productIdentifier: "GONE-1", targetPath: "0", quantity: 1 }
    ]);
    const result = await wiz.runLargeDealTwoStep({
      isCreate: true,
      quoteId: null,
      newQuoteName: "N",
      largeDeal: true,
      hierarchyJson: '{"parents":[{"name":"G","path":"0"}]}',
      productCountsJson: "{}",
      ungroupedProductCount: 0,
      repeatBuyAssignmentsJson: lines
    });
    expect(result.success).toBe(false);
    const first = csvPayloads()[0];
    expect(first.repeatBuyAssignmentsJson).toBeNull();
    expect(first.planRepeatBuyAssignmentsJson).toBe(lines);
  });

  test("the first call carries the file's rows to check and none to add", async () => {
    const wiz = makeWizard({ createMode: "CSV", step: 4 });
    runSetUpQuoteFromLWC.mockResolvedValueOnce({
      quoteId: null,
      success: false,
      errorMessage: "The product GONE-1 has no active price book entry."
    });
    const rows = JSON.stringify([
      { productIdentifier: "GONE-1", sellingModelType: "OneTime", quantity: "1" }
    ]);
    const result = await wiz.runLargeDealTwoStep({
      isCreate: true,
      quoteId: null,
      newQuoteName: "N",
      largeDeal: true,
      hierarchyJson: '{"parents":[]}',
      productCountsJson: "{}",
      ungroupedProductCount: 0,
      csvImportLineItemsJson: rows
    });
    expect(result.success).toBe(false);
    expect(runSetUpQuoteFromLWC).toHaveBeenCalledTimes(1);
    const first = csvPayloads()[0];
    expect(first.csvImportLineItemsJson).toBeNull();
    expect(first.planCsvImportLineItemsJson).toBe(rows);
  });
});

describe("a run adds the product a previous line names", () => {
  test("each line carries its own product's Id to the run", async () => {
    const wiz = makeWizard({
      createMode: "PREVIOUS_QUOTES",
      step: 3,
      repeatBuyDuplicateResolutionMode: "MERGE"
    });
    wiz.seedHierarchyAndAssignmentsFromRepeatPayload([
      {
        quoteId: "q0",
        quoteLabel: "Q0",
        lines: [
          { productName: "Base Plus", productCode: "BASE,Plus", productId: "01tPLUS", groupPath: ["G"], historicalQuantity: 1, canBePriced: true }
        ]
      }
    ]);
    wiz._readHierarchyEditSnapshot = () => ({
      tree: JSON.stringify({ parents: [{ name: "G", path: "0", children: [] }] }),
      counts: "{}"
    });
    runSetUpQuoteFromLWC.mockClear();
    await wiz.submitRun();
    const sent = csvPayloads().find((p) => p.repeatBuyAssignmentsJson || p.planRepeatBuyAssignmentsJson);
    const rows = JSON.parse(sent.repeatBuyAssignmentsJson || sent.planRepeatBuyAssignmentsJson);
    expect(rows[0].productId).toBe("01tPLUS");
    expect(rows[0].productIdentifier).toBe("BASE,Plus");
  });
});

describe("a product cell of the earlier layout is sent as it is written", () => {
  test("a cell ending in a comma and a number is not cut", () => {
    const wiz = makeWizard({});
    const result = wiz.parseCsvToImportData(legacyCsv('"Service,2"'));
    expect(result.error).toBeFalsy();
    expect(JSON.parse(result.csvImportLineItemsJson)[0].productIdentifier).toBe("Service,2");
  });
});

describe("a warning about one card's selection does not carry to another card", () => {
  test("choosing another card clears the hierarchy warning", () => {
    const wiz = makeWizard({
      isCreate: true,
      createMode: "PREVIOUS_QUOTES",
      hierarchyValidationError: "The run did not start: OLD has no group on this step."
    });
    wiz.handleCreateModeChange(mode("CSV"));
    expect(wiz.hierarchyValidationError).toBeNull();
  });
});

describe("the choice warning on Confirm belongs to the file being run", () => {
  const CONFIRM = 7;
  const FILE_A = JSON.stringify([{ productIdentifier: "A" }]);
  const FILE_B = JSON.stringify([{ productIdentifier: "B" }]);
  const reply = (warning, total = 1) =>
    JSON.stringify({
      currentTotal: 0,
      projectedTotal: total,
      newLinesFromHierarchy: total,
      configurationWarning: warning
    });

  const onConfirm = (file) =>
    makeWizard({
      step: CONFIRM,
      isCreate: true,
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: file },
      quoteLinePreview: null,
      _previewRequestId: 0
    });
  const pickFile = (wiz, file) => {
    wiz._supersedeCsvRead();
    wiz.csvImportData = { csvImportLineItemsJson: file };
  };

  test("a warning for the earlier file is not shown for the next one, and Run waits", async () => {
    const wiz = onConfirm(FILE_A);
    previewQuoteLineCounts.mockResolvedValueOnce(reply("A needs a choice"));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreviewConfigurationWarning).toBe("A needs a choice");
    expect(wiz.quoteAdvicePending).toBe(false);

    pickFile(wiz, FILE_B);
    expect(wiz.quoteLinePreviewConfigurationWarning).toBeNull();
    expect(wiz.quoteAdvicePending).toBe(true);

    previewQuoteLineCounts.mockResolvedValueOnce(reply(null));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreviewConfigurationWarning).toBeNull();
    expect(wiz.quoteAdvicePending).toBe(false);
  });

  test("a late reply for the earlier file does not replace the newer one", async () => {
    const wiz = onConfirm(FILE_A);
    const late = deferred();
    previewQuoteLineCounts.mockReturnValueOnce(late.promise);
    const requestA = wiz.refreshQuoteLinePreview();

    pickFile(wiz, FILE_B);
    previewQuoteLineCounts.mockResolvedValueOnce(reply("B needs a choice", 2));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreviewConfigurationWarning).toBe("B needs a choice");

    late.resolve(reply(null, 1));
    await requestA;
    expect(wiz.quoteLinePreviewConfigurationWarning).toBe("B needs a choice");
    expect(wiz.quoteLinePreview.projectedTotal).toBe(2);
  });

  test("a late failure for the earlier file does not replace the newer reply", async () => {
    const wiz = onConfirm(FILE_A);
    const late = deferred();
    previewQuoteLineCounts.mockReturnValueOnce(
      late.promise.then(() => {
        throw new Error("late failure");
      })
    );
    const requestA = wiz.refreshQuoteLinePreview();

    pickFile(wiz, FILE_B);
    previewQuoteLineCounts.mockResolvedValueOnce(reply("B needs a choice"));
    await wiz.refreshQuoteLinePreview();
    late.resolve();
    await requestA;
    expect(wiz.quoteLinePreview.error).toBeFalsy();
    expect(wiz.quoteLinePreviewConfigurationWarning).toBe("B needs a choice");
  });

  test("Run before the first preview reply asks for the preview and does not submit", async () => {
    const wiz = onConfirm(FILE_A);
    expect(wiz.quoteAdvicePending).toBe(true);
    await wiz.handleSubmit();
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();

    previewQuoteLineCounts.mockResolvedValueOnce(reply("A needs a choice"));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteAdvicePending).toBe(false);
    await wiz.handleSubmit();
    expect(runSetUpQuoteFromLWC).toHaveBeenCalledTimes(1);
  });

  test("a failed preview for the earlier file does not answer for a new file with the same lines", async () => {
    const wiz = onConfirm(FILE_A);
    previewQuoteLineCounts.mockRejectedValueOnce(new Error("down"));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteAdvicePending).toBe(false);

    // Another file whose rows serialize the same (its groups differ).
    pickFile(wiz, FILE_A);
    expect(wiz.quoteAdvicePending).toBe(true);
    expect(wiz.runDisabled).toBe(true);
    expect(wiz.quoteLinePreviewStatusLine).toBe("Calculating quote line estimate…");
    await wiz.handleSubmit();
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
  });

  test("a preview that failed is an answer: Run is not held for it", async () => {
    const wiz = onConfirm(FILE_A);
    previewQuoteLineCounts.mockRejectedValueOnce(new Error("down"));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteAdvicePending).toBe(false);
  });

  test("the Run button is disabled by the getter that waits for the preview", () => {
    const html = readFileSync(
      join(__dirname, "..", "rlmSetUpQuoteWizard.html"),
      "utf8"
    );
    expect(html).toMatch(/label="Run"[^>]*disabled=\{runDisabled\}/);
    expect(onConfirm(FILE_A).runDisabled).toBe(true);
    expect(makeWizard({ step: CONFIRM }).runDisabled).toBe(false);
  });

  test("no file in play: Run is never held", () => {
    const wiz = makeWizard({ step: CONFIRM, importMethod: "manual" });
    expect(wiz.quoteAdvicePending).toBe(false);
  });

  test("an unchanged reply keeps the preview object, so an idle Confirm stops re-rendering", async () => {
    const wiz = onConfirm(FILE_A);
    previewQuoteLineCounts.mockResolvedValue(reply("A needs a choice"));
    await wiz.refreshQuoteLinePreview();
    const first = wiz.quoteLinePreview;
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreview).toBe(first);
    previewQuoteLineCounts.mockResolvedValue(reply("A needs a choice", 5));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreview).not.toBe(first);
    expect(wiz.quoteLinePreview.projectedTotal).toBe(5);
  });
});

describe("a preview slower than the wait between asks still answers Product counts", () => {
  const PRODUCT_COUNTS = 5;
  const REPLY_MS = 480;

  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  // Models the engine: a new value in a tracked field renders the page, and every render on
  // Product counts asks for a preview (renderedCallback).
  const renderOnChange = (wiz, fields) => {
    fields.forEach((field) => {
      let value = wiz[field];
      Object.defineProperty(wiz, field, {
        configurable: true,
        get: () => value,
        set: (next) => {
          const changed = next !== value;
          value = next;
          if (changed) wiz.scheduleQuoteLinePreviewRefresh();
        }
      });
    });
  };

  const modifyOnProductCounts = () => {
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      step: PRODUCT_COUNTS,
      importMethod: "manual",
      modifyProductCountsRail: "existing",
      existingHierarchy: {
        parents: [{ id: GROUP_ID, name: "Keep", lineCount: 499, children: [] }]
      },
      _previewRequestId: 0
    });
    const existingEl = { productCountsJson: JSON.stringify({ [GROUP_ID]: 0 }) };
    Object.defineProperty(wiz, "template", {
      value: {
        querySelector: (sel) =>
          (sel.includes('data-step="product-counts-existing"') ? existingEl : null),
        querySelectorAll: () => []
      }
    });
    renderOnChange(wiz, ["_existingGroupCounts", "quoteLinePreview"]);
    return wiz;
  };

  test("the reply lands, and Next makes Large Deal required at 500 lines", async () => {
    previewQuoteLineCounts.mockImplementation(
      () =>
        new Promise((resolve) => {
          setTimeout(
            () =>
              resolve(
                JSON.stringify({ currentTotal: 499, projectedTotal: 500, newLinesFromHierarchy: 1 })
              ),
            REPLY_MS
          );
        })
    );
    const wiz = modifyOnProductCounts();
    wiz.scheduleQuoteLinePreviewRefresh();
    await jest.advanceTimersByTimeAsync(4 * REPLY_MS);

    expect(wiz.quoteLinePreview).not.toBeNull();
    expect(wiz.quoteLinePreview.projectedTotal).toBe(500);
    // The reply renders once and asks once more; an equal answer then leaves the page idle.
    const asked = previewQuoteLineCounts.mock.calls.length;
    expect(asked).toBeLessThanOrEqual(2);
    await jest.advanceTimersByTimeAsync(10 * REPLY_MS);
    expect(previewQuoteLineCounts).toHaveBeenCalledTimes(asked);

    wiz.handleProductCountsNext();
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
    expect(wiz.largeDeal).toBe(true);
  });

  test("counts read again from an unchanged tree keep the same object, so they do not render", () => {
    const wiz = modifyOnProductCounts();
    wiz.syncWizardCountsForLinePreview();
    const first = wiz._existingGroupCounts;
    wiz.syncWizardCountsForLinePreview();
    expect(wiz._existingGroupCounts).toBe(first);
  });

  test("an ask for the same inputs while a reply is pending waits for that reply", async () => {
    const slow = deferred();
    previewQuoteLineCounts.mockReturnValueOnce(slow.promise);
    const wiz = modifyOnProductCounts();
    const requestA = wiz.refreshQuoteLinePreview();
    const requestB = wiz.refreshQuoteLinePreview();
    expect(previewQuoteLineCounts).toHaveBeenCalledTimes(1);

    slow.resolve(JSON.stringify({ currentTotal: 499, projectedTotal: 500 }));
    await Promise.all([requestA, requestB]);
    expect(wiz.quoteLinePreview.projectedTotal).toBe(500);
  });

  test("a changed input while a reply is pending asks again, and only the newer reply is kept", async () => {
    const first = deferred();
    const second = deferred();
    previewQuoteLineCounts
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise);
    const wiz = modifyOnProductCounts();
    const requestA = wiz.refreshQuoteLinePreview();
    wiz.ungroupedProductCount = 3;
    const requestB = wiz.refreshQuoteLinePreview();
    expect(previewQuoteLineCounts).toHaveBeenCalledTimes(2);

    second.resolve(JSON.stringify({ currentTotal: 499, projectedTotal: 502 }));
    await requestB;
    first.resolve(JSON.stringify({ currentTotal: 499, projectedTotal: 499 }));
    await requestA;
    expect(wiz.quoteLinePreview.projectedTotal).toBe(502);
  });
});

describe("the preview answers only the inputs it was asked about", () => {
  const PRODUCT_COUNTS = 5;
  const CONFIRM = 7;
  const reply = (projectedTotal) =>
    JSON.stringify({ currentTotal: 499, projectedTotal, newLinesFromHierarchy: 0 });

  const modifyWithCounts = (step) => {
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      step,
      importMethod: "manual",
      modifyProductCountsRail: "existing",
      existingHierarchy: {
        parents: [{ id: GROUP_ID, name: "Keep", lineCount: 499, children: [] }]
      },
      _previewRequestId: 0
    });
    const existingEl = { productCountsJson: JSON.stringify({ [GROUP_ID]: 0 }) };
    Object.defineProperty(wiz, "template", {
      value: {
        querySelector: (sel) =>
          (sel.includes('data-step="product-counts-existing"') ? existingEl : null),
        querySelectorAll: () => []
      }
    });
    return { wiz, existingEl };
  };

  test("a count changed before the next reply is not decided by the earlier total", async () => {
    const { wiz, existingEl } = modifyWithCounts(PRODUCT_COUNTS);
    previewQuoteLineCounts.mockResolvedValueOnce(reply(499));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreview.projectedTotal).toBe(499);

    // The seller adds a line and presses Next inside the wait before the next ask.
    existingEl.productCountsJson = JSON.stringify({ [GROUP_ID]: 1 });
    wiz.handleQuoteLinePreviewSync();
    wiz.handleProductCountsNext();
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
    expect(wiz.estimatedProjectedTotalForLargeDealRequirement).toBeGreaterThanOrEqual(500);
  });

  test("on a modification Run waits for the reply to the inputs now set", async () => {
    const { wiz } = modifyWithCounts(CONFIRM);
    previewQuoteLineCounts.mockResolvedValueOnce(reply(499));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteAdvicePending).toBe(false);

    wiz.groupsToDelete = [GROUP_ID];
    expect(wiz.quoteAdvicePending).toBe(true);
    expect(wiz.runDisabled).toBe(true);
    await wiz.handleSubmit();
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();

    previewQuoteLineCounts.mockResolvedValueOnce(reply(0));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteAdvicePending).toBe(false);
  });

  test("a reply for the inputs now set that reaches the threshold makes Large Deal required", async () => {
    const { wiz } = modifyWithCounts(CONFIRM);
    wiz.largeDealRequiredByThreshold = false;
    wiz.largeDeal = false;
    previewQuoteLineCounts.mockResolvedValueOnce(reply(500));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
    expect(wiz.effectiveLargeDeal).toBe(true);
  });

  test("a request that could not be built answers the inputs now set, so Run is not held", async () => {
    const { wiz } = modifyWithCounts(CONFIRM);
    wiz.syncWizardCountsForLinePreview = () => {
      throw new Error("page not ready");
    };
    await wiz.refreshQuoteLinePreview();
    expect(previewQuoteLineCounts).not.toHaveBeenCalled();
    expect(wiz.quoteLinePreview.error).toBe("page not ready");
    expect(wiz.quoteAdvicePending).toBe(false);
  });

  test("a failed preview with a file in play says the choice check could not run, and Run is not held", async () => {
    const wiz = makeWizard({
      step: CONFIRM,
      isCreate: true,
      importMethod: "csv",
      csvImportData: { csvImportLineItemsJson: JSON.stringify([{ productIdentifier: "A" }]) },
      quoteLinePreview: null,
      _previewRequestId: 0
    });
    previewQuoteLineCounts.mockRejectedValueOnce(new Error("down"));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteAdvicePending).toBe(false);
    expect(wiz.quoteLinePreviewConfigurationWarning).toMatch(/could not be checked/);

    previewQuoteLineCounts.mockResolvedValueOnce(
      JSON.stringify({ currentTotal: 0, projectedTotal: 0, error: "Invalid quote Id" })
    );
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreviewConfigurationWarning).toMatch(/could not be checked/);
  });
});

describe("a modification whose preview gives no current total counts the quote's lines", () => {
  const PRODUCT_COUNTS = 5;
  // 450 lines on the quote; the seller adds 100 to its one group.
  const modifyNearThreshold = () => {
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      step: PRODUCT_COUNTS,
      importMethod: "manual",
      modifyProductCountsRail: "existing",
      existingHierarchy: {
        parents: [{ id: GROUP_ID, name: "Keep", lineItemCount: 450, children: [] }]
      },
      quoteLinePreview: null,
      _previewRequestId: 0
    });
    const existingEl = { productCountsJson: JSON.stringify({ [GROUP_ID]: 100 }) };
    Object.defineProperty(wiz, "template", {
      value: {
        querySelector: (sel) =>
          (sel.includes('data-step="product-counts-existing"') ? existingEl : null),
        querySelectorAll: () => []
      }
    });
    return wiz;
  };

  test("a preview call that fails leaves Large Deal required at Next", async () => {
    const wiz = modifyNearThreshold();
    previewQuoteLineCounts.mockRejectedValueOnce(new Error("down"));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreview.error).toBe("down");
    wiz.handleProductCountsNext();
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
    expect(wiz.largeDeal).toBe(true);
    expect(wiz.estimatedProjectedTotalForLargeDealRequirement).toBeGreaterThanOrEqual(550);
  });

  test("a preview that replies with an error leaves Large Deal required at Next", async () => {
    const wiz = modifyNearThreshold();
    previewQuoteLineCounts.mockResolvedValueOnce(
      JSON.stringify({ currentTotal: 0, projectedTotal: 0, error: "Invalid quote Id" })
    );
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreview.error).toBe("Invalid quote Id");
    wiz.handleProductCountsNext();
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
    expect(wiz.largeDeal).toBe(true);
  });

  test("an error reply that carries the quote's count is counted, with ungrouped lines", async () => {
    const wiz = modifyNearThreshold();
    wiz.existingHierarchy = {
      parents: [{ id: GROUP_ID, name: "Keep", lineItemCount: 300, children: [] }]
    };
    previewQuoteLineCounts.mockResolvedValueOnce(
      JSON.stringify({ currentTotal: 450, projectedTotal: 450, error: "Could not read" })
    );
    await wiz.refreshQuoteLinePreview();
    wiz.handleProductCountsNext();
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
  });

  test("a failed preview counts the lines outside any group the hierarchy read", async () => {
    const wiz = modifyNearThreshold();
    wiz.existingHierarchy = {
      parents: [{ id: GROUP_ID, name: "Keep", lineItemCount: 0, children: [] }],
      ungroupedLineItemCount: 450
    };
    previewQuoteLineCounts.mockRejectedValueOnce(new Error("down"));
    await wiz.refreshQuoteLinePreview();
    wiz.handleProductCountsNext();
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
    expect(wiz.largeDeal).toBe(true);
  });

  test("Next before the first reply counts the quote's existing lines", () => {
    const wiz = modifyNearThreshold();
    previewQuoteLineCounts.mockReturnValueOnce(deferred().promise);
    wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreview).toBeNull();
    wiz.handleProductCountsNext();
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
    expect(wiz.largeDeal).toBe(true);
  });

  test("a failed preview still does not hold Run", async () => {
    const wiz = modifyNearThreshold();
    wiz.step = 7;
    wiz._existingGroupCounts = { [GROUP_ID]: 100 };
    previewQuoteLineCounts.mockRejectedValueOnce(new Error("down"));
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteAdvicePending).toBe(false);
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
  });
});

describe("a Favorite whose configuration needs a choice shows its warning", () => {
  test("the warning the list carries is the one shown for the selected Favorite", async () => {
    const wiz = makeWizard({ createMode: "FAVORITE", favoriteDeveloperName: "FAV_B" });
    getActiveFavorites.mockResolvedValueOnce([
      { value: "FAV_A", label: "A", configurationWarning: null },
      { value: "FAV_B", label: "B", configurationWarning: "B names a product that needs a choice" }
    ]);
    await wiz.loadActiveFavorites();
    expect(wiz.selectedRecipeConfigurationWarning).toBe("B names a product that needs a choice");
    wiz.favoriteDeveloperName = "FAV_A";
    expect(wiz.selectedRecipeConfigurationWarning).toBeNull();
  });
});

describe("a Product Counts reply answers only the quote and inputs it was asked for", () => {
  const PRODUCT_COUNTS = 5;
  const CONFIRM = 7;
  const DEBOUNCE_MS = 320;
  const QUOTE_B = "0Q0000000000002";
  const KEEP_ID = "0QG000000000002";
  const reply = (currentTotal, projectedTotal, extra = {}) =>
    JSON.stringify({ currentTotal, projectedTotal, newLinesFromHierarchy: 0, ...extra });

  beforeEach(() => {
    jest.useFakeTimers();
    previewQuoteLineCounts.mockReset();
    getSetUpQuoteStatus.mockReset();
    startAsyncRun.mockReset();
  });
  afterEach(() => jest.useRealTimers());

  // The page as the handlers read it: the existing groups' counts and the box for lines
  // outside any group.
  const withPage = (wiz, page) => {
    Object.defineProperty(wiz, "template", {
      value: {
        querySelector: (sel) => {
          if (sel.includes('data-step="product-counts-existing"')) return page.existing;
          if (sel.includes('data-step="ungrouped-product-count"')) return page.ungrouped || null;
          return null;
        },
        querySelectorAll: () => []
      }
    });
    return wiz;
  };

  test("a removal with an added product, Next before the first reply and that reply refused: Run is refused before any call", async () => {
    const SEPARATE =
      "A Run that removes groups does nothing else. Run the removal on its own first, then run the rest.";
    // Groups of 10 and 489 lines; the first is marked for removal and one product is added.
    const page = { existing: { productCountsJson: JSON.stringify({ [KEEP_ID]: 1 }) } };
    const wiz = withPage(
      makeWizard({
        isCreate: false,
        quoteId: QUOTE_ID,
        step: PRODUCT_COUNTS,
        importMethod: "manual",
        modifyProductCountsRail: "existing",
        groupsToDelete: [GROUP_ID],
        existingHierarchy: {
          parents: [
            { id: GROUP_ID, name: "Gone", lineItemCount: 10, children: [] },
            { id: KEEP_ID, name: "Keep", lineItemCount: 489, children: [] }
          ]
        },
        _previewRequestId: 0
      }),
      page
    );
    const first = deferred();
    let rejectFirst;
    previewQuoteLineCounts
      .mockReturnValueOnce(
        new Promise((resolve, reject) => {
          rejectFirst = reject;
          first.promise.then(resolve);
        })
      )
      .mockResolvedValueOnce(reply(499, 490, { linesRemovedFromDeletes: 10 }));
    wiz.handleQuoteLinePreviewSync();
    await jest.advanceTimersByTimeAsync(DEBOUNCE_MS);
    expect(previewQuoteLineCounts).toHaveBeenCalledTimes(1);

    // Next beats the first reply: the estimate without it forces Large Deal (the background path).
    wiz.handleProductCountsNext();
    expect(wiz.largeDealRequiredByThreshold).toBe(true);
    rejectFirst(new Error("down"));
    await jest.advanceTimersByTimeAsync(0);
    wiz.handleLargeDealNext();
    expect(wiz.step).toBe(CONFIRM);
    expect(wiz.effectiveLargeDeal).toBe(true);

    // Confirm asks again and gets 490.
    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreview.projectedTotal).toBe(490);
    expect(wiz.quoteAdvicePending).toBe(false);
    expect(wiz.removalRunRefusal).toBe(SEPARATE);

    await wiz.handleSubmit();
    expect(wiz.result).toEqual({ quoteId: QUOTE_ID, success: false, errorMessage: SEPARATE });
    expect(wiz.step).toBe(8);
    expect(runSetUpQuoteFromLWC).not.toHaveBeenCalled();
    expect(startAsyncRun).not.toHaveBeenCalled();
    expect(getSetUpQuoteStatus).not.toHaveBeenCalled();
  });

  describe.each([
    ["answers", (d) => d.resolve(reply(498, 500))],
    ["fails", (d) => d.reject(new Error("down"))]
  ])("count 1, 2, then 1 again inside the wait: the reply for 2 %s after Next", (_label, land) => {
    test("it is discarded and Run sends one standard call", async () => {
      const page = { existing: { productCountsJson: JSON.stringify({ [GROUP_ID]: 1 }) } };
      const wiz = withPage(
        makeWizard({
          isCreate: false,
          quoteId: QUOTE_ID,
          step: PRODUCT_COUNTS,
          importMethod: "manual",
          modifyProductCountsRail: "existing",
          existingHierarchy: {
            parents: [{ id: GROUP_ID, name: "Keep", lineItemCount: 498, children: [] }]
          },
          _previewRequestId: 0
        }),
        page
      );
      let stale;
      previewQuoteLineCounts
        .mockResolvedValueOnce(reply(498, 499))
        .mockReturnValueOnce(
          new Promise((resolve, reject) => {
            stale = { resolve, reject };
          })
        );
      wiz.handleQuoteLinePreviewSync();
      await jest.advanceTimersByTimeAsync(DEBOUNCE_MS);
      expect(wiz.quoteLinePreview.projectedTotal).toBe(499);

      page.existing.productCountsJson = JSON.stringify({ [GROUP_ID]: 2 });
      wiz.handleQuoteLinePreviewSync();
      await jest.advanceTimersByTimeAsync(DEBOUNCE_MS);
      expect(previewQuoteLineCounts).toHaveBeenCalledTimes(2);

      // Back to 1 and Next inside the wait: no newer ask has been sent.
      page.existing.productCountsJson = JSON.stringify({ [GROUP_ID]: 1 });
      wiz.handleQuoteLinePreviewSync();
      wiz.handleProductCountsNext();
      expect(wiz.largeDealRequiredByThreshold).toBe(false);
      wiz.handleLargeDealNext();
      expect(wiz.step).toBe(CONFIRM);

      land(stale);
      await jest.advanceTimersByTimeAsync(0);
      expect(wiz.quoteLinePreview.projectedTotal).toBe(499);
      expect(wiz.quoteAdvicePending).toBe(false);
      expect(wiz.largeDealRequiredByThreshold).toBe(false);

      await wiz.handleSubmit();
      expect(runSetUpQuoteFromLWC).toHaveBeenCalledTimes(1);
      expect(csvPayloads()[0].quoteId).toBe(QUOTE_ID);
      expect(csvPayloads()[0].largeDeal).toBeFalsy();
      expect(startAsyncRun).not.toHaveBeenCalled();
    });
  });

  test("quote A's late 499 reply after switching to quote B does not count for B", async () => {
    const page = { existing: { productCountsJson: JSON.stringify({ [GROUP_ID]: 0 }) } };
    const wiz = withPage(
      makeWizard({
        isCreate: false,
        quoteId: QUOTE_ID,
        step: PRODUCT_COUNTS,
        importMethod: "manual",
        modifyProductCountsRail: "existing",
        existingHierarchy: {
          parents: [{ id: GROUP_ID, name: "A", lineItemCount: 499, children: [] }]
        },
        _previewRequestId: 0
      }),
      page
    );
    const lateA = deferred();
    const hierarchyB = deferred();
    previewQuoteLineCounts
      .mockReturnValueOnce(lateA.promise)
      .mockResolvedValueOnce(reply(0, 1));
    getQuoteHierarchy.mockReturnValueOnce(hierarchyB.promise);
    wiz.handleQuoteLinePreviewSync();
    await jest.advanceTimersByTimeAsync(DEBOUNCE_MS);
    expect(previewQuoteLineCounts).toHaveBeenCalledTimes(1);

    // Back twice, choose B; A answers while B's hierarchy loads.
    wiz.handleBack();
    wiz.handleBack();
    expect(wiz.step).toBe(2);
    wiz.quoteId = QUOTE_B;
    const loading = wiz.handleQuoteInfoNext();
    lateA.resolve(reply(499, 499));
    await jest.advanceTimersByTimeAsync(0);
    hierarchyB.resolve({ parents: [] });
    await loading;
    expect(wiz.step).toBe(3);

    // One line outside any group on B, Next before B's reply.
    wiz.step = PRODUCT_COUNTS;
    page.existing.productCountsJson = "{}";
    page.ungrouped = { value: "1" };
    wiz.handleProductCountsNext();
    expect(wiz.estimatedProjectedTotalForLargeDealRequirement).toBe(1);
    expect(wiz.largeDealRequiredByThreshold).toBe(false);
    wiz.handleLargeDealNext();

    await wiz.refreshQuoteLinePreview();
    expect(wiz.quoteLinePreview.projectedTotal).toBe(1);
    expect(wiz.largeDealRequiredByThreshold).toBe(false);
    await wiz.handleSubmit();
    expect(runSetUpQuoteFromLWC).toHaveBeenCalledTimes(1);
    expect(csvPayloads()[0].quoteId).toBe(QUOTE_B);
    expect(csvPayloads()[0].largeDeal).toBeFalsy();
    expect(startAsyncRun).not.toHaveBeenCalled();
  });

  test("quote A's tree read landing after quote B's does not count for B", async () => {
    const wiz = makeWizard({
      isCreate: false,
      quoteId: QUOTE_ID,
      step: 2,
      importMethod: "manual"
    });
    const treeA = deferred();
    const treeB = deferred();
    getQuoteHierarchy
      .mockReturnValueOnce(treeA.promise)
      .mockReturnValueOnce(treeB.promise);
    const loadingA = wiz.handleQuoteInfoNext();
    wiz.quoteId = QUOTE_B;
    const loadingB = wiz.handleQuoteInfoNext();
    treeB.resolve({ parents: [] });
    await loadingB;
    treeA.resolve({
      parents: [{ id: GROUP_ID, name: "A", lineItemCount: 499, children: [] }]
    });
    await loadingA;
    expect(wiz.existingHierarchy).toEqual({ parents: [] });
    expect(wiz.existingHierarchyLoading).toBe(false);
  });
});
