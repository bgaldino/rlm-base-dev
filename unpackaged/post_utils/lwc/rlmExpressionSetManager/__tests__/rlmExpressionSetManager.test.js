import { createElement } from 'lwc'
import RlmExpressionSetManager from 'c/rlmExpressionSetManager'
import getContextDefinitions from '@salesforce/apex/RLM_ExpressionSetManagerController.getContextDefinitions'
import getLinkedExpressionSets from '@salesforce/apex/RLM_ExpressionSetManagerController.getLinkedExpressionSets'
import activateExpressionSets from '@salesforce/apex/RLM_ExpressionSetManagerController.activateExpressionSets'

jest.mock(
    '@salesforce/apex/RLM_ExpressionSetManagerController.getContextDefinitions',
    () => {
        const { createApexTestWireAdapter } = jest.requireActual('@salesforce/sfdx-lwc-jest')
        return { default: createApexTestWireAdapter(jest.fn()) }
    },
    { virtual: true }
)
jest.mock(
    '@salesforce/apex/RLM_ExpressionSetManagerController.getLinkedExpressionSets',
    () => ({ default: jest.fn() }),
    { virtual: true }
)
jest.mock('@salesforce/apex/RLM_ExpressionSetManagerController.getJobStatus', () => ({ default: jest.fn() }), {
    virtual: true
})
jest.mock(
    '@salesforce/apex/RLM_ExpressionSetManagerController.deactivateExpressionSets',
    () => ({ default: jest.fn() }),
    { virtual: true }
)
jest.mock(
    '@salesforce/apex/RLM_ExpressionSetManagerController.getDeactivateStatus',
    () => ({ default: jest.fn() }),
    { virtual: true }
)
jest.mock(
    '@salesforce/apex/RLM_ExpressionSetManagerController.activateExpressionSets',
    () => ({ default: jest.fn() }),
    { virtual: true }
)
jest.mock(
    '@salesforce/apex/RLM_ExpressionSetManagerController.getActivateStatus',
    () => ({ default: jest.fn() }),
    { virtual: true }
)

const CONTEXT_ID = '11O000000000001AAA'

// Two inactive versions, none active: activation must ask which one.
const MULTI = {
    definitionId: '11N000000000001AAA',
    expressionSetId: '9QL000000000001AAA',
    developerName: 'Multi_Set',
    label: 'Multi Set',
    usageType: 'Pricing',
    hasActiveVersion: false,
    isLinked: true,
    latestVersionId: '9QM000000000002AAA',
    latestVersionNumber: 2,
    activeVersionNumbers: [],
    inactiveVersions: [
        { versionId: '9QM000000000001AAA', versionNumber: 1 },
        { versionId: '9QM000000000002AAA', versionNumber: 2 }
    ]
}

// One inactive version, none active: no choice needed.
const SINGLE = {
    definitionId: '11N000000000002AAA',
    expressionSetId: '9QL000000000002AAA',
    developerName: 'Single_Set',
    label: 'Single Set',
    usageType: 'Pricing',
    hasActiveVersion: false,
    isLinked: true,
    latestVersionId: '9QM000000000003AAA',
    latestVersionNumber: 3,
    activeVersionNumbers: [],
    inactiveVersions: [{ versionId: '9QM000000000003AAA', versionNumber: 3 }]
}

// Active v1 with an inactive v2 draft.
const ACTIVE = {
    definitionId: '11N000000000003AAA',
    expressionSetId: '9QL000000000003AAA',
    developerName: 'Active_Set',
    label: 'Active Set',
    usageType: 'Pricing',
    hasActiveVersion: true,
    isLinked: true,
    latestVersionId: '9QM000000000005AAA',
    latestVersionNumber: 2,
    activeVersionNumbers: [1],
    activeVersionNumber: 1,
    activeVersionId: '9QM000000000004AAA',
    inactiveVersions: [{ versionId: '9QM000000000005AAA', versionNumber: 2 }]
}

// Apex mocks and re-renders settle over a few task turns.
const tick = () => new Promise(resolve => setTimeout(resolve, 0))
const flushPromises = async () => {
    await tick()
    await tick()
    await tick()
    await tick()
}

async function mountWithRows(rows) {
    getLinkedExpressionSets.mockResolvedValue(rows)
    const element = createElement('c-rlm-expression-set-manager', { is: RlmExpressionSetManager })
    document.body.appendChild(element)
    getContextDefinitions.emit([
        { id: CONTEXT_ID, developerName: 'Ctx', label: 'Ctx', expressionSetCount: rows.length }
    ])
    await flushPromises()
    const combobox = element.shadowRoot.querySelector('lightning-combobox')
    combobox.dispatchEvent(new CustomEvent('change', { detail: { value: CONTEXT_ID } }))
    await flushPromises()
    return element
}

async function select(element, rows) {
    const table = element.shadowRoot.querySelector('lightning-datatable')
    table.dispatchEvent(new CustomEvent('rowselection', { detail: { selectedRows: rows } }))
    await flushPromises()
}

function button(element, label) {
    return Array.from(element.shadowRoot.querySelectorAll('lightning-button')).find(b => b.label === label)
}

async function clickActivate(element) {
    button(element, 'Activate').click()
    await flushPromises()
}

function choicePanel(element) {
    return element.shadowRoot.querySelector('[data-version-choice]')
}

describe('c-rlm-expression-set-manager version choice', () => {
    beforeEach(() => {
        activateExpressionSets.mockResolvedValue('707000000000001AAA')
    })

    afterEach(() => {
        while (document.body.firstChild) {
            document.body.removeChild(document.body.firstChild)
        }
        jest.resetAllMocks()
        jest.useRealTimers()
    })

    it('asks for a version, with none preselected, before sending a multi-version activation', async () => {
        const element = await mountWithRows([MULTI, SINGLE])
        await select(element, [MULTI, SINGLE])
        await clickActivate(element)

        expect(activateExpressionSets).not.toHaveBeenCalled()
        const panel = choicePanel(element)
        expect(panel).not.toBeNull()
        const choice = panel.querySelector('lightning-combobox')
        expect(choice.dataset.definitionId).toBe(MULTI.definitionId)
        expect(choice.value).toBeFalsy()
        expect(choice.options.map(o => o.value)).toEqual(['9QM000000000001AAA', '9QM000000000002AAA'])
        expect(button(element, 'Activate Versions').disabled).toBe(true)
        // The single-version set shows which version it will get.
        expect(panel.querySelector('[data-single-version]').textContent).toContain('version 3 will be activated')
    })

    it('sends exactly the chosen version, and the single set its only version', async () => {
        const element = await mountWithRows([MULTI, SINGLE])
        await select(element, [MULTI, SINGLE])
        await clickActivate(element)

        const choice = choicePanel(element).querySelector('lightning-combobox')
        choice.dispatchEvent(new CustomEvent('change', { detail: { value: '9QM000000000001AAA' } }))
        await flushPromises()
        expect(button(element, 'Activate Versions').disabled).toBe(false)

        button(element, 'Activate Versions').click()
        await flushPromises()

        expect(activateExpressionSets).toHaveBeenCalledTimes(1)
        expect(activateExpressionSets.mock.calls[0][0]).toEqual({
            contextDefinitionId: CONTEXT_ID,
            definitionIds: [MULTI.definitionId, SINGLE.definitionId],
            versionChoices: {
                [MULTI.definitionId]: '9QM000000000001AAA',
                [SINGLE.definitionId]: '9QM000000000003AAA'
            }
        })
        expect(choicePanel(element)).toBeNull()
    })

    it('sends a single-version activation at once, naming its only version', async () => {
        const element = await mountWithRows([SINGLE])
        await select(element, [SINGLE])
        await clickActivate(element)

        expect(choicePanel(element)).toBeNull()
        expect(activateExpressionSets).toHaveBeenCalledWith({
            contextDefinitionId: CONTEXT_ID,
            definitionIds: [SINGLE.definitionId],
            versionChoices: { [SINGLE.definitionId]: '9QM000000000003AAA' }
        })
    })

    it('cancel sends nothing and closes the choice', async () => {
        const element = await mountWithRows([MULTI])
        await select(element, [MULTI])
        await clickActivate(element)

        button(element, 'Cancel').click()
        await flushPromises()

        expect(choicePanel(element)).toBeNull()
        expect(activateExpressionSets).not.toHaveBeenCalled()
    })

    it('a new selection closes an open choice without sending', async () => {
        const element = await mountWithRows([MULTI, SINGLE])
        await select(element, [MULTI])
        await clickActivate(element)
        expect(choicePanel(element)).not.toBeNull()

        await select(element, [SINGLE])

        expect(choicePanel(element)).toBeNull()
        expect(activateExpressionSets).not.toHaveBeenCalled()
    })

    it('does not ask for a version for a set that already has an active version', async () => {
        const element = await mountWithRows([ACTIVE])
        await select(element, [ACTIVE])
        await clickActivate(element)

        // Linked and active: nothing to activate, as before.
        expect(choicePanel(element)).toBeNull()
        expect(activateExpressionSets).not.toHaveBeenCalled()
    })

    it('shows the active version, the inactive versions and the latest version in the table', async () => {
        const element = await mountWithRows([ACTIVE])
        const table = element.shadowRoot.querySelector('lightning-datatable')
        const labels = table.columns.map(c => c.label)
        expect(labels).toEqual(expect.arrayContaining(['Active Version', 'Inactive Versions', 'Latest Version']))
        const row = table.data[0]
        expect(row.activeVersionLabel).toBe('v1')
        expect(row.inactiveVersionsText).toBe('v2')
        expect(row.latestVersionLabel).toBe('v2')
        expect(row.activeVersionUrl).toContain('9QM000000000004AAA')
    })
})
