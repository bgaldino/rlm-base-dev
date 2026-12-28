import { createElement } from 'lwc';
import RlmBillingScheduleGroupHierarchy from 'c/rlmBillingScheduleGroupHierarchy';
import getBillingScheduleGroups from '@salesforce/apex/RLM_BillingScheduleGroupController.getBillingScheduleGroups';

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

const REFERENCE_ID = '802000000000001AAA';
// jsdom has no layout, so no ResizeObserver.
global.ResizeObserver = class { observe() {} disconnect() {} };

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

async function load(productName) {
    getBillingScheduleGroups.mockResolvedValue([{
        bsg: {
            Id: '1Bg000000000001AAA', ProductName: productName, ReferenceEntityId: REFERENCE_ID,
            BillingTermUnit: 'Month', BillingMethod: 'Recurring', StartDate: '2026-01-01', EndDate: '2999-12-31',
            TotalBilledAmount: 0, TotalPendingAmount: 100, CurrencyIsoCode: 'USD'
        },
        relationships: []
    }]);
    const el = createElement('c-rlm-billing-schedule-group-hierarchy', { is: RlmBillingScheduleGroupHierarchy });
    el.recordId = '001000000000001AAA';
    el.objectApiName = 'Account';
    document.body.appendChild(el);
    await flush();
    return el;
}

const names = (el) => [...el.shadowRoot.querySelectorAll('.bsg-name')].map((n) => n.textContent.trim());

describe('rlmBillingScheduleGroupHierarchy names', () => {
    afterEach(() => {
        while (document.body.firstChild) document.body.removeChild(document.body.firstChild);
        jest.clearAllMocks();
    });

    it('names a group by its product', async () => {
        const el = await load('Widget');
        expect(names(el)).toEqual(['Widget']);
    });

    // Pack 452: a missing product name shows a dash, never the referenced record's Id.
    it('names a group with a dash, not the referenced record Id, when the product name is missing', async () => {
        const el = await load(null);
        expect(names(el)).toEqual(['—']);
    });
});

describe('rlmBillingScheduleGroupHierarchy filter', () => {
    afterEach(() => {
        while (document.body.firstChild) document.body.removeChild(document.body.firstChild);
        jest.clearAllMocks();
    });

    const row = (n, ProductName, EndDate, childIds = []) => ({
        bsg: { Id: `1Bg00000000000${n}AAA`, ProductName, BillingTermUnit: EndDate < '2100' ? 'OneTime' : 'Year',
            BillingMethod: 'Recurring', StartDate: '2020-01-01', EndDate, TotalBilledAmount: 0, TotalPendingAmount: 0,
            CurrencyIsoCode: 'USD' },
        relationships: childIds.map((c) => ({ MainBsgId: `1Bg00000000000${n}AAA`, AssociatedBsgId: `1Bg00000000000${c}AAA` }))
    });
    async function show(rows) {
        getBillingScheduleGroups.mockResolvedValue(rows);
        const el = createElement('c-rlm-billing-schedule-group-hierarchy', { is: RlmBillingScheduleGroupHierarchy });
        el.recordId = '001000000000001AAA';
        el.objectApiName = 'Account';
        document.body.appendChild(el);
        await flush();
        return el;
    }
    const indents = (el) => [...el.shadowRoot.querySelectorAll('.bsg-list > div')].map((d) => d.className);
    const NO_MATCH = 'No Billing Schedule Groups match the current filter.';

    it('lists an active group whose parent is expired, in the place of the parent', async () => {
        const el = await show([row(1, 'Machine', '2020-01-01', [2, 3]), row(2, 'Warranty', '2999-01-01'), row(3, 'Bucket', '2020-01-01')]);
        expect(names(el)).toEqual(['Warranty']);
        expect(indents(el)).toEqual(['indent-level-0']);
        // The Total card shows the expired groups too, and the child goes back under its parent.
        el.shadowRoot.querySelector('[data-filter="all"]').click();
        await flush();
        expect(names(el)).toEqual(['Machine', 'Warranty', 'Bucket']);
        expect(indents(el)).toEqual(['indent-level-0', 'indent-level-1', 'indent-level-1']);
        expect(el.shadowRoot.textContent).not.toContain(NO_MATCH);
    });

    it.each([
        ['startDate', ['Late', 'Early']], ['endDate', ['Early', 'Late']], ['nextBillingDate', ['Early', 'Late']]
    ])('sorts by %s: the newest start first, the nearest end or billing date first', async (field, order) => {
        const early = row(1, 'Early', '2998-01-01');
        const late = row(2, 'Late', '2999-01-01');
        Object.assign(early.bsg, { StartDate: '2020-01-01', EffectiveNextBillingDate: '2998-01-01' });
        Object.assign(late.bsg, { StartDate: '2021-01-01', EffectiveNextBillingDate: '2999-01-01' });
        const el = await show([early, late]);
        const sort = [...el.shadowRoot.querySelectorAll('*')].find((e) => e.options && e.options.length === 3);
        sort.value = field;
        sort.dispatchEvent(new CustomEvent('change'));
        await flush();
        expect(names(el)).toEqual(order);
    });

    it('counts a usage group as Usage and shows its next billing date', async () => {
        const usage = row(1, 'Data Storage', '2999-01-01');
        Object.assign(usage.bsg, { BillingTermUnit: 'Month', BillingMethod: 'Usage', EffectiveNextBillingDate: '2998-02-03' });
        const el = await show([usage]);
        const text = el.shadowRoot.textContent.replace(/\s+/g, ' ');
        expect(text).toMatch(/Recurring ?0/);
        expect(text).toMatch(/Usage ?1/);
        expect(text).toContain('2998-02-03');
    });

    it('says that nothing matches when every group is expired', async () => {
        const el = await show([row(1, 'Machine', '2020-01-01')]);
        expect(names(el)).toEqual([]);
        expect(el.shadowRoot.textContent).toContain(NO_MATCH);
    });
});
