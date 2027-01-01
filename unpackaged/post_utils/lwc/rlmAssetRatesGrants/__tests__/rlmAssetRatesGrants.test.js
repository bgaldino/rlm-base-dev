import { createElement } from 'lwc'
import RlmAssetRatesGrants from 'c/rlmAssetRatesGrants'
import getRatesForAsset from '@salesforce/apex/RLM_UsageUploaderController.getRatesForAsset'
import getGrantsForAsset from '@salesforce/apex/RLM_UsageUploaderController.getGrantsForAsset'

jest.mock(
    '@salesforce/apex/RLM_UsageUploaderController.getRatesForAsset',
    () => {
        const { createApexTestWireAdapter } = require('@salesforce/sfdx-lwc-jest')
        return { default: createApexTestWireAdapter(jest.fn()) }
    },
    { virtual: true }
)
jest.mock(
    '@salesforce/apex/RLM_UsageUploaderController.getGrantsForAsset',
    () => {
        const { createApexTestWireAdapter } = require('@salesforce/sfdx-lwc-jest')
        return { default: createApexTestWireAdapter(jest.fn()) }
    },
    { virtual: true }
)

const RESOURCE_ID = '0Tz000000000001AAA'

// A grant whose current bucket is the monthly one, mid-period. totalConsumedEntitlement is the
// term-cumulative figure (todo 301) and must never be shown as "Used".
const WITH_BUCKET = {
    entitlementId: '1Ue000000000001AAA',
    usageResourceId: RESOURCE_ID,
    usageResourceName: 'Tokens',
    usageModelType: 'Anchor',
    entitlementQuantity: 10000,
    hasCurrentBucket: true,
    bucketBalance: 7000,
    consumedEntitlement: 3000,
    totalConsumedEntitlement: 9000
}

// A grant with no bucket covering today (a backdated asset past its first period).
const WITHOUT_BUCKET = {
    entitlementId: '1Ue000000000002AAA',
    usageResourceId: RESOURCE_ID,
    usageResourceName: 'Tokens',
    usageModelType: 'Anchor',
    entitlementQuantity: 10000,
    hasCurrentBucket: false
}

const RATE = {
    rateCardEntryId: '1RE000000000001AAA',
    rateCardName: 'Base Rates',
    usageResourceId: RESOURCE_ID,
    usageResourceName: 'Tokens',
    baseRate: 5,
    rateUomName: 'USD'
}

// Two rows of one object for the same rate card entry, each with its own negotiated rate.
const TIER = { lowerBound: 0, upperBound: 100, adjustmentType: 'Override', adjustmentValue: 2, rateUomName: 'USD' }
const SAME_ENTRY_ROWS = [
    { ...RATE, negotiatedRate: 4, tiers: [TIER] },
    { ...RATE, negotiatedRate: 3, tiers: [TIER] }
]

const NO_RATES_TEXT = 'No rate cards are visible for this selection.'
const OWN_BALANCE_TEXT = 'Balances are for this asset only, not the total of a wallet it shares with other assets.'
const NO_DATA_TEXT = 'No rate cards or entitlement grants found for this asset.'

function create(usageResourceId) {
    const element = createElement('c-rlm-asset-rates-grants', { is: RlmAssetRatesGrants })
    element.recordId = '02i000000000001AAA'
    element.usageResourceId = usageResourceId
    document.body.appendChild(element)
    return element
}

async function mount(grants, rates = [], usageResourceId = undefined) {
    const element = create(usageResourceId)
    getRatesForAsset.emit(rates)
    getGrantsForAsset.emit(grants)
    await Promise.resolve()
    return element
}

function texts(element) {
    return [...element.shadowRoot.querySelectorAll('span, p')].map((n) => n.textContent.trim())
}

function shownRates(element) {
    return [...element.shadowRoot.querySelectorAll('strong')].map((n) => n.textContent.trim())
}

describe('c-rlm-asset-rates-grants', () => {
    afterEach(() => {
        jest.restoreAllMocks()
        while (document.body.firstChild) {
            document.body.removeChild(document.body.firstChild)
        }
    })

    it('shows the current bucket balance and its own consumption, not the term-cumulative total', async () => {
        const element = await mount([WITH_BUCKET])
        const shown = texts(element)
        expect(shown).toContain('7000 remaining')
        expect(shown).toContain('Used: 3000')
        expect(shown).not.toContain('Used: 9000')
        expect(element.shadowRoot.querySelector('lightning-progress-ring').value).toBe(30)
        expect(element.shadowRoot.querySelector('[data-id="no-current-bucket"]')).toBeNull()
    })

    it('shows an explicit none state, not the entitlement quantity as a balance, when no bucket covers today', async () => {
        const element = await mount([WITHOUT_BUCKET])
        const shown = texts(element)
        expect(element.shadowRoot.querySelector('[data-id="no-current-bucket"]')).not.toBeNull()
        expect(shown).not.toContain('10000 remaining')
        expect(shown.some((t) => t.startsWith('Used:'))).toBe(false)
        expect(element.shadowRoot.querySelector('lightning-progress-ring')).toBeNull()
    })

    it('says once, above the grants, that the balances are this asset\'s own, and not at all without a grant', async () => {
        const shown = texts(await mount([WITH_BUCKET, WITHOUT_BUCKET], [RATE]))
        expect(shown.filter((t) => t === OWN_BALANCE_TEXT)).toHaveLength(1)
        expect(shown.indexOf(OWN_BALANCE_TEXT)).toBeLessThan(shown.indexOf('7000 remaining'))
        expect(texts(await mount([], [RATE]))).not.toContain(OWN_BALANCE_TEXT)
    })

    describe('when no rate is visible', () => {
        it('says so once, above the grants, when grants are visible', async () => {
            const shown = texts(await mount([WITH_BUCKET]))
            expect(shown.filter((t) => t === NO_RATES_TEXT)).toHaveLength(1)
            expect(shown.indexOf(NO_RATES_TEXT)).toBeLessThan(shown.indexOf('7000 remaining'))
            expect(shown.filter((t) => t === OWN_BALANCE_TEXT)).toHaveLength(1)
            expect(shown).not.toContain(NO_DATA_TEXT)
        })

        it('says so when the asset has rates, but none for the selected resource', async () => {
            const otherRate = { ...RATE, usageResourceId: '0Tz000000000002AAA' }
            const shown = texts(await mount([WITH_BUCKET], [otherRate], RESOURCE_ID))
            expect(shown).toContain(NO_RATES_TEXT)
            expect(shown).toContain('7000 remaining')
        })

        it('keeps the combined empty state alone when no grant is visible either', async () => {
            const shown = texts(await mount([]))
            expect(shown).toEqual([NO_DATA_TEXT])
        })

        it.each([
            ['grants', () => getGrantsForAsset.emit([WITH_BUCKET]), () => getRatesForAsset.emit([])],
            ['rates', () => getRatesForAsset.emit([]), () => getGrantsForAsset.emit([WITH_BUCKET])]
        ])('waits for both reads when the %s arrive first', async (_first, emitFirst, emitSecond) => {
            const element = create()
            emitFirst()
            await Promise.resolve()
            expect(element.shadowRoot.querySelector('lightning-spinner')).not.toBeNull()
            expect(texts(element)).not.toContain(NO_RATES_TEXT)
            emitSecond()
            await Promise.resolve()
            expect(element.shadowRoot.querySelector('lightning-spinner')).toBeNull()
            expect(texts(element)).toContain(NO_RATES_TEXT)
        })
    })

    it.each([
        ['with grants', [WITH_BUCKET]],
        ['without grants', []]
    ])('shows neither empty message when a rate is visible, %s', async (_case, grants) => {
        const element = await mount(grants, [RATE])
        const shown = texts(element)
        expect(shown).toContain('5 USD')
        expect(shown).not.toContain(NO_RATES_TEXT)
        expect(shown).not.toContain(NO_DATA_TEXT)
    })

    // Keys are not in the DOM. LWC logs an error when two items of one list share one, so no error
    // means distinct keys.
    describe('when two rows are for the same rate card entry', () => {
        let logged

        beforeEach(() => {
            logged = jest.spyOn(console, 'error').mockImplementation(() => {})
        })

        it('shows a card for each row, in order, with distinct keys', async () => {
            const element = await mount([], SAME_ENTRY_ROWS)
            expect(shownRates(element)).toEqual(['4 USD', '3 USD'])
            expect(element.shadowRoot.querySelectorAll('tbody tr')).toHaveLength(2)
            expect(logged).not.toHaveBeenCalled()
        })

        it('keeps the keys distinct when a third row is for another entry', async () => {
            const other = { ...RATE, rateCardEntryId: '1RE000000000002AAA', negotiatedRate: 9 }
            const element = await mount([], [SAME_ENTRY_ROWS[0], other, SAME_ENTRY_ROWS[1]])
            expect(shownRates(element)).toEqual(['4 USD', '9 USD', '3 USD'])
            expect(logged).not.toHaveBeenCalled()
        })

        it('shows each row as it is now after the rows are reordered, and after one is gone', async () => {
            const element = await mount([], SAME_ENTRY_ROWS)
            getRatesForAsset.emit([SAME_ENTRY_ROWS[1], SAME_ENTRY_ROWS[0]])
            await Promise.resolve()
            expect(shownRates(element)).toEqual(['3 USD', '4 USD'])
            getRatesForAsset.emit([SAME_ENTRY_ROWS[1]])
            await Promise.resolve()
            expect(shownRates(element)).toEqual(['3 USD'])
            expect(logged).not.toHaveBeenCalled()
        })
    })

    // A failed read counts as an empty one, as before: the panel never says that a read failed.
    describe('when a read fails', () => {
        async function mountWithErrors(emitRates, emitGrants) {
            const element = create()
            emitRates()
            emitGrants()
            await Promise.resolve()
            return texts(element)
        }

        it('treats failed rates as none visible', async () => {
            const withGrants = await mountWithErrors(
                () => getRatesForAsset.error(),
                () => getGrantsForAsset.emit([WITH_BUCKET])
            )
            expect(withGrants).toContain(NO_RATES_TEXT)
            expect(withGrants).toContain('7000 remaining')
        })

        it('keeps the combined empty state when both fail', async () => {
            const shown = await mountWithErrors(
                () => getRatesForAsset.error(),
                () => getGrantsForAsset.error()
            )
            expect(shown).toEqual([NO_DATA_TEXT])
        })

        it('keeps the rates when only the grants fail', async () => {
            const shown = await mountWithErrors(
                () => getRatesForAsset.emit([RATE]),
                () => getGrantsForAsset.error()
            )
            expect(shown).toContain('5 USD')
            expect(shown).not.toContain(NO_RATES_TEXT)
            expect(shown).not.toContain(NO_DATA_TEXT)
        })
    })
})
