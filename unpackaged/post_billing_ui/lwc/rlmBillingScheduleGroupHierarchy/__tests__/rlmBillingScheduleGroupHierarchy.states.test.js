// An Order page lists the order's own groups, an Account page the account's. Refused reads and record changes:
// the read is loading until its own reply, then ready or unavailable; a refused read shows only its fixed
// sentence, never the platform's text; a record change starts over and drops every reply for an earlier request.
import { createElement } from 'lwc';
import RlmBillingScheduleGroupHierarchy from 'c/rlmBillingScheduleGroupHierarchy';
import getBillingScheduleGroups from '@salesforce/apex/RLM_BillingScheduleGroupController.getBillingScheduleGroups';
import getOrderBillingScheduleGroups from '@salesforce/apex/RLM_BillingScheduleGroupController.getOrderBillingScheduleGroups';

jest.mock(
    '@salesforce/apex/RLM_BillingScheduleGroupController.getBillingScheduleGroups',
    () => ({ default: jest.fn() }),
    { virtual: true }
);
jest.mock(
    '@salesforce/apex/RLM_BillingScheduleGroupController.getOrderBillingScheduleGroups',
    () => ({ default: jest.fn() }),
    { virtual: true }
);

const GROUPS_SENTENCE = 'Unable to show the billing schedule groups. Contact your administrator.';
const RAW = 'Insufficient access rights on cross-reference id';
const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

const group = (name, currency = 'USD') => ({ bsg: {
    Id: '1Bg000000000001AAA', ProductName: name, BillingTermUnit: 'Month', BillingMethod: 'Recurring',
    StartDate: '2026-01-01', EndDate: '2026-12-31', TotalBilledAmount: 0, TotalPendingAmount: 100, CurrencyIsoCode: currency
}, relationships: [] });

// Each groups request held until the test answers it, in call order.
function holdGroups(read = getBillingScheduleGroups) {
    const pending = [];
    read.mockImplementation(() => new Promise((resolve, reject) => pending.push({ resolve, reject })));
    return pending;
}

function mount(objectApiName, recordId) {
    const el = createElement('c-rlm-billing-schedule-group-hierarchy', { is: RlmBillingScheduleGroupHierarchy });
    el.recordId = recordId;
    el.objectApiName = objectApiName;
    document.body.appendChild(el);
    return el;
}

const alertText = (el) => el.shadowRoot.querySelector('.slds-alert_error h2')?.textContent;
const names = (el) => [...el.shadowRoot.querySelectorAll('.bsg-name')].map((n) => n.textContent.trim());
const spinner = (el) => !!el.shadowRoot.querySelector('lightning-spinner');
const text = (el) => el.shadowRoot.textContent;
const summary = (el) => el.shadowRoot.querySelector('.header-summary').textContent;

describe('rlmBillingScheduleGroupHierarchy refused reads and record changes', () => {
    beforeEach(() => jest.spyOn(console, 'error').mockImplementation(() => {}));
    afterEach(() => {
        while (document.body.firstChild) document.body.removeChild(document.body.firstChild);
        jest.clearAllMocks();
    });

    it('shows the fixed sentence, not the platform text, when the groups read is refused', async () => {
        const pending = holdGroups();
        const el = mount('Account', '001000000000001AAA');
        await flush();
        pending[0].reject({ body: { message: RAW } });
        await flush();
        expect(alertText(el)).toBe(GROUPS_SENTENCE);
        expect(text(el)).not.toContain(RAW);
        expect(summary(el)).toBe('');
    });

    it('shows the fixed sentence, not the error text, when the groups cannot be processed', async () => {
        const pending = holdGroups();
        const el = mount('Account', '001000000000001AAA');
        await flush();
        pending[0].resolve({ notAList: true });
        await flush();
        expect(alertText(el)).toBe(GROUPS_SENTENCE);
        expect(text(el)).not.toContain('forEach');
    });

    it("reads an Order page's groups by the order, never by its account", async () => {
        const pending = holdGroups(getOrderBillingScheduleGroups);
        const el = mount('Order', '801000000000001AAA');
        await flush();
        expect(getOrderBillingScheduleGroups.mock.calls).toEqual([[{ orderId: '801000000000001AAA' }]]);
        expect(getBillingScheduleGroups).not.toHaveBeenCalled();
        pending[0].resolve([group('Widget')]);
        await flush();
        expect(names(el)).toEqual(['Widget']);
    });

    it('shows each of two orders of one account its own groups only, and a group that both hold on both', async () => {
        const byOrder = { '801000000000001AAA': ['Machine', 'Service'], '801000000000002AAA': ['Service'] };
        getOrderBillingScheduleGroups.mockImplementation(async ({ orderId }) =>
            byOrder[orderId].map((name, i) => { const g = group(name); g.bsg.Id = `1Bg00000000000${i}AAA`; return g; }));
        const el = mount('Order', '801000000000001AAA');
        await flush();
        expect(names(el)).toEqual(['Machine', 'Service']);
        el.recordId = '801000000000002AAA';
        await flush();
        expect(names(el)).toEqual(['Service']);
        expect(getBillingScheduleGroups).not.toHaveBeenCalled();
    });

    it("reads an Account page's groups by the account", async () => {
        holdGroups();
        mount('Account', '001000000000001AAA');
        await flush();
        expect(getBillingScheduleGroups.mock.calls).toEqual([[{ accountId: '001000000000001AAA' }]]);
        expect(getOrderBillingScheduleGroups).not.toHaveBeenCalled();
    });

    it.each([['Order', 'order', getOrderBillingScheduleGroups], ['Account', 'account', getBillingScheduleGroups]])(
        'says that this record has no groups on an %s page',
        async (objectApiName, word, read) => {
            const pending = holdGroups(read);
            const el = mount(objectApiName, '801000000000001AAA');
            await flush();
            pending[0].resolve([]);
            await flush();
            expect(text(el)).toContain(`No Billing Schedule Groups found for this ${word}.`);
        }
    );

    it('shows the fixed sentence, not the platform text, when the order\'s groups are refused', async () => {
        const pending = holdGroups(getOrderBillingScheduleGroups);
        const el = mount('Order', '801000000000001AAA');
        await flush();
        pending[0].reject({ body: { message: RAW } });
        await flush();
        expect(alertText(el)).toBe(GROUPS_SENTENCE);
        expect(text(el)).not.toContain(RAW);
        expect(text(el)).not.toContain('No Billing Schedule Groups');
    });

    it('reads the new account after an account change, with the spinner only', async () => {
        const pending = holdGroups();
        const el = mount('Account', '001000000000001AAA');
        await flush();
        pending[0].resolve([group('Old')]);
        await flush();
        expect(names(el)).toEqual(['Old']);
        el.recordId = '001000000000002AAA';
        await flush();
        expect(getBillingScheduleGroups).toHaveBeenLastCalledWith({ accountId: '001000000000002AAA' });
        expect(names(el)).toEqual([]);
        expect(el.shadowRoot.querySelector('.charge-type-tabs')).toBeNull();
        expect(spinner(el)).toBe(true);
    });

    it('clears the previous account\'s sentence on an account change', async () => {
        const pending = holdGroups();
        const el = mount('Account', '001000000000001AAA');
        await flush();
        pending[0].reject({ body: { message: RAW } });
        await flush();
        expect(alertText(el)).toBe(GROUPS_SENTENCE);
        el.recordId = '001000000000002AAA';
        await flush();
        expect(alertText(el)).toBeUndefined();
    });

    it('drops a success or a failure for the previous account', async () => {
        const pending = holdGroups();
        const el = mount('Account', '001000000000001AAA');
        await flush();
        el.recordId = '001000000000002AAA';
        await flush();
        pending[1].resolve([group('New')]);
        await flush();
        pending[0].resolve([group('Old')]);
        await flush();
        expect(names(el)).toEqual(['New']);
        pending[0].reject({ body: { message: RAW } });
        await flush();
        expect(alertText(el)).toBeUndefined();
    });

    it('drops a failure for the previous order', async () => {
        const pending = holdGroups(getOrderBillingScheduleGroups);
        const el = mount('Order', '801000000000001AAA');
        await flush();
        el.recordId = '801000000000002AAA';
        await flush();
        expect(getOrderBillingScheduleGroups).toHaveBeenLastCalledWith({ orderId: '801000000000002AAA' });
        pending[1].resolve([group('New')]);
        await flush();
        pending[0].reject({ body: { message: RAW } });
        await flush();
        expect(alertText(el)).toBeUndefined();
        expect(names(el)).toEqual(['New']);
    });

    it('shows the spinner, not "No Billing Schedule Groups", after an order change', async () => {
        const pending = holdGroups(getOrderBillingScheduleGroups);
        const el = mount('Order', '801000000000001AAA');
        await flush();
        pending[0].resolve([group('Done')]);
        await flush();
        el.recordId = '801000000000002AAA';
        await flush();
        expect(text(el)).not.toContain('No Billing Schedule Groups');
        expect(names(el)).toEqual([]);
        expect(spinner(el)).toBe(true);
    });

    it("shows the new account's currency after an account change", async () => {
        const pending = holdGroups();
        const el = mount('Account', '001000000000001AAA');
        await flush();
        pending[0].resolve([group('Euro', 'EUR')]);
        await flush();
        expect(summary(el)).toContain('€');
        el.recordId = '001000000000002AAA';
        await flush();
        pending[1].resolve([group('Dollar', 'USD')]);
        await flush();
        expect(summary(el)).toContain('$');
        expect(summary(el)).not.toContain('€');
    });
});
