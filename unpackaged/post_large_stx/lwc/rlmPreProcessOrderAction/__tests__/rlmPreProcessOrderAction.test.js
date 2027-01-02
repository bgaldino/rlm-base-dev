// Prepare for Activation: an access refusal from startPreprocess stops at once with its own
// message; a reprice that does not settle is still retried, then reported as not settled; a
// notice from startPreprocess is shown while the run carries on, until the next accepted start or
// Prepare for Activation click.
import { createElement } from "lwc";
import RlmPreProcessOrderAction from "c/rlmPreProcessOrderAction";
import getOrderInfo from "@salesforce/apex/RLM_PreProcessOrderController.getOrderInfo";
import startPreprocess from "@salesforce/apex/RLM_PreProcessOrderController.startPreprocess";
import getPricingStatus from "@salesforce/apex/RLM_PreProcessOrderController.getPricingStatus";

// The sfdx-lwc-jest stubs have no lightning/actions module.
jest.mock(
  "lightning/actions",
  () => ({
    CloseActionScreenEvent: class CloseActionScreenEvent extends CustomEvent {
      constructor() {
        super("closeactionscreen");
      }
    },
  }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_PreProcessOrderController.getOrderInfo",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_PreProcessOrderController.startPreprocess",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_PreProcessOrderController.getStatus",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_PreProcessOrderController.activateOrder",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_PreProcessOrderController.getPricingStatus",
  () => ({ default: jest.fn() }),
  { virtual: true },
);
jest.mock(
  "@salesforce/apex/RLM_PreProcessOrderController.enqueuePreprocess",
  () => ({ default: jest.fn() }),
  { virtual: true },
);

const ORDER_ID = "801000000000001AAA";
const REFUSAL =
  "Preprocess error: You need edit access to this order to prepare it for activation.";

// Lets pending promise callbacks run; fake timers leave microtasks alone.
const flush = async () => {
  for (let i = 0; i < 10; i++) {
    // eslint-disable-next-line no-await-in-loop
    await Promise.resolve();
  }
};

async function mountLargeDraft() {
  getOrderInfo.mockResolvedValue(
    JSON.stringify({
      success: true,
      orderNumber: "00000001",
      status: "Draft",
      isLargeDeal: true,
      preprocessingStatus: null,
      validationComplete: false,
      activated: false,
    }),
  );
  const el = createElement("c-rlm-pre-process-order-action", { is: RlmPreProcessOrderAction });
  el.recordId = ORDER_ID;
  document.body.appendChild(el);
  await flush();
  return el;
}

function messageText(el) {
  const box = el.shadowRoot.querySelector('div[role="status"]');
  return box ? box.textContent.trim() : "";
}

function prepareButton(el) {
  return (
    Array.from(el.shadowRoot.querySelectorAll("lightning-button")).find(
      (b) => b.label === "Prepare for Activation",
    ) || null
  );
}

async function clickPrepare(el) {
  const button = prepareButton(el);
  expect(button).not.toBeNull();
  button.dispatchEvent(new CustomEvent("click"));
  await flush();
}

// Runs the clock past every backoff the bounded retry could wait, one leg at a time:
// each retry's timer is set only after the previous call resolves.
async function runPastRetries() {
  for (let i = 0; i < 5; i++) {
    jest.advanceTimersByTime(30000);
    // eslint-disable-next-line no-await-in-loop
    await flush();
  }
}

describe("c-rlm-pre-process-order-action", () => {
  beforeEach(() => {
    jest.useFakeTimers();
  });

  afterEach(() => {
    while (document.body.firstChild) {
      document.body.removeChild(document.body.firstChild);
    }
    jest.clearAllTimers();
    jest.useRealTimers();
    jest.clearAllMocks();
  });

  it("stops at once on an access refusal, with its own message", async () => {
    startPreprocess.mockResolvedValue(
      JSON.stringify({ success: false, phase: "access_refused", errorMessage: REFUSAL }),
    );
    const el = await mountLargeDraft();
    await clickPrepare(el);
    await runPastRetries();

    expect(startPreprocess).toHaveBeenCalledTimes(1);
    const text = messageText(el);
    expect(text).toContain("You need edit access to this order to prepare it for activation.");
    expect(text).not.toContain("Pricing did not settle");
    expect(text).not.toContain("Preprocess error:");
    expect(el.shadowRoot.querySelector("lightning-spinner")).toBeNull();
    // The action is idle again, so the user can close it or retry after access is granted.
    expect(prepareButton(el)).not.toBeNull();
    expect(prepareButton(el).disabled).toBe(false);
  });

  it("shows a notice from the start and carries on without a retry", async () => {
    const NOTICE = "No order product was given the exclude treatment: stand-in reason.";
    startPreprocess.mockResolvedValue(
      JSON.stringify({ success: true, isLargeDeal: true, phase: "repricing", notice: NOTICE }),
    );
    getPricingStatus.mockResolvedValue(
      JSON.stringify({ success: true, phase: "pricing_in_progress", calculationStatus: "Saving" }),
    );
    const el = await mountLargeDraft();
    await clickPrepare(el);
    jest.advanceTimersByTime(10000);
    await flush();

    expect(startPreprocess).toHaveBeenCalledTimes(1);
    expect(getPricingStatus).toHaveBeenCalled();
    const notice = el.shadowRoot.querySelector('[data-id="notice"]');
    expect(notice).not.toBeNull();
    expect(notice.textContent.trim()).toBe(NOTICE);
    expect(messageText(el)).not.toContain("Pricing did not settle");
  });

  it("drops the notice when a retried start answers without one", async () => {
    const NOTICE = "More than one treatment matched: stand-in reason.";
    startPreprocess
      .mockResolvedValueOnce(
        JSON.stringify({ success: true, isLargeDeal: true, phase: "repricing", notice: NOTICE }),
      )
      .mockResolvedValue(JSON.stringify({ success: true, isLargeDeal: true, phase: "repricing" }));
    getPricingStatus
      .mockResolvedValueOnce(
        JSON.stringify({ success: true, phase: "pricing_failed", calculationStatus: "Failed" }),
      )
      .mockResolvedValue(
        JSON.stringify({ success: true, phase: "pricing_in_progress", calculationStatus: "Saving" }),
      );
    const el = await mountLargeDraft();
    await clickPrepare(el);
    expect(el.shadowRoot.querySelector('[data-id="notice"]')).not.toBeNull();
    // First poll fails the pricing; the retry starts after one backoff interval.
    jest.advanceTimersByTime(2500);
    await flush();
    jest.advanceTimersByTime(2500);
    await flush();

    expect(startPreprocess).toHaveBeenCalledTimes(2);
    expect(el.shadowRoot.querySelector('[data-id="notice"]')).toBeNull();
  });

  it("clears the notice on a new click, even when that start is refused", async () => {
    const NOTICE = "More than one treatment matched: stand-in reason.";
    startPreprocess
      .mockResolvedValueOnce(
        JSON.stringify({ success: true, isLargeDeal: true, phase: "repricing", notice: NOTICE }),
      )
      .mockResolvedValue(
        JSON.stringify({ success: false, phase: "access_refused", errorMessage: REFUSAL }),
      );
    getPricingStatus.mockResolvedValue(
      JSON.stringify({ success: true, phase: "pricing_investigate", calculationStatus: "Stuck" }),
    );
    const el = await mountLargeDraft();
    await clickPrepare(el);
    jest.advanceTimersByTime(2500);
    await flush();
    expect(el.shadowRoot.querySelector('[data-id="notice"]')).not.toBeNull();
    expect(prepareButton(el).disabled).toBe(false);

    await clickPrepare(el);

    expect(startPreprocess).toHaveBeenCalledTimes(2);
    expect(messageText(el)).toContain("You need edit access to this order");
    expect(el.shadowRoot.querySelector('[data-id="notice"]')).toBeNull();
  });

  it("still retries a reprice that does not settle, then reports it", async () => {
    startPreprocess.mockResolvedValue(
      JSON.stringify({ success: false, errorMessage: "Preprocess error: Reprice failed: [stand-in]" }),
    );
    const el = await mountLargeDraft();
    await clickPrepare(el);
    await runPastRetries();

    expect(startPreprocess).toHaveBeenCalledTimes(3);
    expect(messageText(el)).toContain("Pricing did not settle after 3 attempts");
  });
});
