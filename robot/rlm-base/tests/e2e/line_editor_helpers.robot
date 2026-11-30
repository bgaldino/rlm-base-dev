*** Settings ***
Documentation     Live checks for the line editor helpers in E2ECommon.robot: quick add
...               (Add Product Via Quick Add) and creating a group ramp schedule
...               (Create Group Ramp Schedule).
...
...               Each test makes its own Opportunity and Quote on the test Account through
...               the API, on the standard price book, so it needs no account reset and
...               leaves the quote-to-order suite's records alone.
...
...               Requires a provisioned org with qb=true (the products come from the
...               QuantumBit catalog).
...
...               Run via CCI:
...                 cci task run robot_e2e --org beta -o suite robot/rlm-base/tests/e2e/line_editor_helpers.robot
Resource          ../../resources/E2ECommon.robot
Resource          ../../variables/E2EVariables.robot
Suite Setup       Setup Line Editor Helper Tests
Suite Teardown    Run Keyword And Ignore Error    Close Browser For E2E

*** Variables ***
${ORG_ALIAS}            ${EMPTY}
${ACCOUNT_ID}           ${EMPTY}
${STANDARD_PRICEBOOK}   ${EMPTY}
# A standalone product, so quick add stages one line with no configuration.
${QUICK_ADD_PRODUCT}    ${TEST_BUNDLE_OPTION_NAME}

*** Test Cases ***

Quick Add Product
    [Documentation]    Adds a product to a new quote with the line editor's quick add, twice,
    ...    and checks each QuoteLineItem was saved. The first add uses the search box an empty
    ...    quote already shows; the second needs Add Product Row, since the quote then has a line.
    [Tags]    e2e    requires_qb    line_editor
    Skip If    "${QB}" == "false"    Requires qb=true for QuantumBit product catalog
    ${quote_id}=    Create Helper Test Quote    Quick Add
    ${first}=    Add Product Via Quick Add    ${quote_id}    ${QUICK_ADD_PRODUCT}
    ${second}=    Add Product Via Quick Add    ${quote_id}    ${QUICK_ADD_PRODUCT}
    Should Not Be Equal    ${first}    ${second}    msg=The second quick add didn't save a new line.

Create Group Ramp Schedule
    [Documentation]    Creates a 36-month Annual group ramp schedule with no trial on a new
    ...    quote and checks its parent group and three ramped yearly segments were saved.
    [Tags]    e2e    requires_qb    line_editor    ramp
    Skip If    "${QB}" == "false"    Requires qb=true for QuantumBit product catalog
    ${quote_id}=    Create Helper Test Quote    Group Ramp
    Create Group Ramp Schedule    ${quote_id}    36

*** Keywords ***

Setup Line Editor Helper Tests
    Open Browser For E2E
    Lookup Test Account
    ${books}=    SalesforceAPI.Query Records    SELECT Id FROM Pricebook2 WHERE IsStandard = true LIMIT 1
    Should Not Be Empty    ${books}    msg=The org has no standard price book.
    Set Suite Variable    ${STANDARD_PRICEBOOK}    ${books}[0][Id]

Create Helper Test Quote
    [Documentation]    A new Opportunity and Quote on the test Account, on the standard price book.
    [Arguments]    ${label}
    ${stamp}=    Get Time    epoch
    ${opp_id}=    SalesforceAPI.Create Opportunity Via API    E2E ${label} ${stamp}    ${ACCOUNT_ID}
    ${quote_id}=    SalesforceAPI.Create Quote Via API    E2E ${label} ${stamp}    ${opp_id}    ${STANDARD_PRICEBOOK}
    Log    ${label}: opportunity ${opp_id}, quote ${quote_id}
    RETURN    ${quote_id}
