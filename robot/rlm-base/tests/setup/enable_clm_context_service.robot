*** Settings ***
Documentation     Turn on Setup > Contract Lifecycle Management > General Settings > Context Service
...               for Salesforce Contracts (org preference CLMContextServiceOrgPref). The Metadata API
...               has no field for it. While it is off the base ContractsContextDefinition__stdctx is
...               hidden, so extend_context_contracts cannot create RLM_ContractsContext (todo 536).
...               The page needs Salesforce Contracts (IndustriesSettings enableContractMgmtPref) and
...               Context Definitions (IndustriesContextSettings enableContextDefinitions) on; both are
...               in unpackaged/pre. Once on, contracts created from opportunities, quotes and orders
...               use Context Service instead of field mapping.
Resource          ../../resources/SetupToggles.robot
Suite Setup       Open Browser For Setup
Suite Teardown    Close Browser After Setup

*** Variables ***
${ORG_ALIAS}                      ${EMPTY}
${CLM_GENERAL_SETTINGS_PATH}      /lightning/setup/ClmGeneralSettings/home
# A lightning-input toggle (role="switch") inside the setup_industries_clm-preference-toggle card;
# its name is the org preference, which is steadier than the card's label text.
${CLM_CONTEXT_SERVICE_INPUT}      input[name="CLMContextServiceOrgPref"]

*** Test Cases ***
Enable Context Service For Salesforce Contracts
    [Documentation]    Clicks the toggle once if it is off, then reopens the page and waits for it to
    ...    read on, so the suite passes only when the setting was saved. Already on: no click.
    Open Setup Page    ${CLM_GENERAL_SETTINGS_PATH}
    Wait Until Keyword Succeeds    30s    2s    _Read Context Service State
    # The toggle can render unchecked before the saved value loads.
    Sleep    5s    reason=Allow the saved value to load into the toggle
    ${result}=    _Click Context Service Toggle If Off
    IF    "${result}" == "already_on"
        Log    Context Service for Salesforce Contracts is already on. No change needed.
    ELSE
        Should Be Equal    ${result}    clicked
        ...    msg=Context Service for Salesforce Contracts could not be turned on (got: ${result}). It is disabled until Salesforce Contracts and Context Definitions are on.
        Sleep    3s    reason=Allow the change to reach the server
        Open Setup Page    ${CLM_GENERAL_SETTINGS_PATH}
        Wait Until Keyword Succeeds    30s    3s    _Context Service Should Be On
        Log    Context Service for Salesforce Contracts turned on and confirmed after a reload.
    END

*** Keywords ***
_Read Context Service State
    [Documentation]    Returns on or off; fails while the toggle has not rendered (drives the retry).
    ${state}=    Execute JavaScript
    ...    ${_JS_FIND_EL}
    ...    return (function(sel) {
    ...        var i = findEl(document, sel, 0);
    ...        if (!i) return 'not_found';
    ...        return i.checked ? 'on' : 'off';
    ...    })(arguments[0])
    ...    ARGUMENTS    ${CLM_CONTEXT_SERVICE_INPUT}
    Should Not Be Equal    ${state}    not_found
    ...    msg=${CLM_CONTEXT_SERVICE_INPUT} not rendered yet; retrying...
    RETURN    ${state}

_Context Service Should Be On
    ${state}=    _Read Context Service State
    Should Be Equal    ${state}    on
    ...    msg=Context Service for Salesforce Contracts reads ${state} after the reload

_Click Context Service Toggle If Off
    [Documentation]    Returns already_on, disabled or clicked. Clicks the wrapping label, as the
    ...    other lightning-input toggles in SetupToggles.robot do.
    ${result}=    Execute JavaScript
    ...    ${_JS_FIND_EL}
    ...    return (function(sel) {
    ...        var i = findEl(document, sel, 0);
    ...        if (!i) return 'not_found';
    ...        if (i.checked) return 'already_on';
    ...        if (i.disabled) return 'disabled';
    ...        (i.closest('label') || i).click();
    ...        return 'clicked';
    ...    })(arguments[0])
    ...    ARGUMENTS    ${CLM_CONTEXT_SERVICE_INPUT}
    Log    Context Service toggle: ${result}
    RETURN    ${result}
