*** Settings ***
Documentation     Read the org's default pricing procedure from the Revenue Settings page. Selects and saves nothing there.
...               On a scratch org whose user must set a new password, the shared sign-in sets one first.
...               No settings file or other metadata names it [Measured: 2026-12-30, 264, Enterprise scratch org],
...               so the page is the only place to read it.
...
...               Writes the procedure's label to \${OUTPUT DIR}/default-pricing-procedure.txt; the file is empty when
...               the page has none selected. Fails, and writes no file, when the page does not show the field.
...               The field is found as in configure_revenue_settings.robot: a pill in the step's <li> when a
...               procedure is selected, a combobox after a click on the title when none is.
Resource          ../../resources/SetupToggles.robot
Library           OperatingSystem
Suite Setup       Open Browser For Setup
Suite Teardown    Close Browser After Setup

*** Variables ***
${ORG_ALIAS}                            ${EMPTY}
${REVENUE_SETTINGS_URL}                 ${EMPTY}
${MANUAL_LOGIN_WAIT}                    90s
${TITLE}                                xpath=//span[contains(normalize-space(text()), 'Set Up Salesforce Pricing')]
${STEP}                                 xpath=//li[.//span[contains(normalize-space(text()), 'Set Up Salesforce Pricing')]]
${PILL}                                 ${STEP}//span[contains(@class, 'slds-pill__label')]
${PICKER}                               ${STEP}//*[self::select or @role='combobox']

*** Test Cases ***
Read Default Pricing Procedure
    Set Window Size    1920    1080
    Open Revenue Settings Page
    ${loaded}=    Run Keyword And Return Status    Wait Until Page Contains Element    ${TITLE}    timeout=60s
    IF    not ${loaded}
        # As in configure_revenue_settings.robot: the Setup content frame can stay blank after a load.
        Capture Page Screenshot
        Log    The Revenue Settings page did not show its pricing step after 60s; reopening it once.    WARN
        Open Revenue Settings Page
        Wait Until Page Contains Element    ${TITLE}    timeout=60s
    END
    ${selected}=    Run Keyword And Return Status    Wait Until Element Is Visible    ${PILL}    timeout=15s
    IF    not ${selected}
        # A click shows the content of a step with nothing selected; it can also collapse a step that is just late.
        Click Element    ${TITLE}
        Wait Until Element Is Visible    ${PICKER}    timeout=15s
        ${selected}=    Run Keyword And Return Status    Wait Until Element Is Visible    ${PILL}    timeout=5s
    END
    ${label}=    Set Variable    ${EMPTY}
    IF    ${selected}
        ${label}=    Get Text    ${PILL}
        Should Not Be Empty    ${label.strip()}    msg=The selected pricing procedure has no name on the page
    END
    Capture Page Screenshot
    Create File    ${OUTPUT DIR}/default-pricing-procedure.txt    ${label.strip()}
