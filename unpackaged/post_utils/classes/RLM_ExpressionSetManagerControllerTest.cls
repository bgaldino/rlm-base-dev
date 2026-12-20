@IsTest
private with sharing class RLM_ExpressionSetManagerControllerTest {

    // Fake Ids for read-only paths that should return empty results without
    // matching any platform records. RLM Setup-object records (ContextDefinition,
    // ExpressionSetDefinition, etc.) cannot be inserted via Apex DML, so all
    // coverage uses no-results data paths plus mocked HTTP responses for the
    // queueables.
    private static final Id FAKE_CONTEXT_ID = '11O000000000000AAA';
    private static final Id FAKE_DEF_ID = '11N000000000000AAA';
    private static final Id FAKE_JOB_ID = '707000000000000AAA';

    @IsTest
    static void getContextDefinitions_returnsList() {
        List<RLM_ExpressionSetManagerController.ContextDefinitionWrapper> results =
            RLM_ExpressionSetManagerController.getContextDefinitions();
        System.assertNotEquals(null, results, 'Should return a non-null list');
    }

    @IsTest
    static void getLinkedExpressionSets_unknownContext_returnsNonNull() {
        // An unknown context returns no linked rows, but the method also surfaces
        // unlinked Constraint ExpressionSets — count varies by org, so we only
        // assert the call succeeds and every row is flagged isLinked = false.
        List<RLM_ExpressionSetManagerController.ExpressionSetInfo> results =
            RLM_ExpressionSetManagerController.getLinkedExpressionSets(FAKE_CONTEXT_ID);
        System.assertNotEquals(null, results, 'Should return a non-null list');
        for (RLM_ExpressionSetManagerController.ExpressionSetInfo info : results) {
            System.assertEquals(false, info.isLinked,
                'Unknown context cannot have any linked rows');
        }
    }

    @IsTest
    static void getJobStatus_unknownJob_returnsUnknown() {
        RLM_ExpressionSetManagerController.JobStatus status =
            RLM_ExpressionSetManagerController.getJobStatus(FAKE_JOB_ID);
        System.assertEquals('unknown', status.state, 'Unknown job id should not be treated as running');
        System.assertNotEquals(null, status.message, 'Unknown status should explain the missing job');
    }

    @IsTest
    static void getJobStatus_nullJob_returnsUnknown() {
        RLM_ExpressionSetManagerController.JobStatus status =
            RLM_ExpressionSetManagerController.getJobStatus(null);
        System.assertEquals('unknown', status.state, 'Null job id should not be treated as running');
        System.assertNotEquals(null, status.message, 'Unknown status should explain the missing job');
    }

    @IsTest
    static void getDeactivateStatus_noVersions_returnsComplete() {
        String status = RLM_ExpressionSetManagerController.getDeactivateStatus(
            FAKE_CONTEXT_ID, new List<Id>{ FAKE_DEF_ID }
        );
        System.assertEquals('complete', status, 'No active versions and no junctions implies complete');
    }

    @IsTest
    static void getActivateStatus_noJunctions_returnsInProgress() {
        String status = RLM_ExpressionSetManagerController.getActivateStatus(
            FAKE_CONTEXT_ID, new List<Id>{ FAKE_DEF_ID }
        );
        System.assertEquals('in_progress', status, 'Missing junctions should report in_progress');
    }

    @IsTest
    static void deactivateExpressionSets_unscopedDefinition_rejected() {
        try {
            RLM_ExpressionSetManagerController.deactivateExpressionSets(
                FAKE_CONTEXT_ID, new List<Id>{ FAKE_DEF_ID }
            );
            System.assert(false, 'Unscoped definition ids should be rejected before enqueue');
        } catch (AuraHandledException e) {
            System.assertNotEquals(null, e, 'Expected deactivate scope rejection');
        }
    }

    @IsTest
    static void activateExpressionSets_unscopedDefinition_rejected() {
        try {
            RLM_ExpressionSetManagerController.activateExpressionSets(
                FAKE_CONTEXT_ID, new List<Id>{ FAKE_DEF_ID }, null
            );
            System.assert(false, 'Unscoped definition ids should be rejected before enqueue');
        } catch (AuraHandledException e) {
            System.assertNotEquals(null, e, 'Expected activate scope rejection');
        }
        Assert.areEqual(0, Limits.getQueueableJobs(), 'A rejected request must not enqueue a job');
    }

    @IsTest
    static void normalizeDefinitionIds_rejectsEmptySelection() {
        try {
            RLM_ExpressionSetManagerController.normalizeDefinitionIds(new List<Id>());
            System.assert(false, 'Empty selections should be rejected');
        } catch (AuraHandledException e) {
            System.assertNotEquals(null, e, 'Expected empty-selection rejection');
        }
    }

    @IsTest
    static void normalizeDefinitionIds_dedupesSelection() {
        List<Id> normalized = RLM_ExpressionSetManagerController.normalizeDefinitionIds(
            new List<Id>{ FAKE_DEF_ID, FAKE_DEF_ID }
        );
        System.assertEquals(1, normalized.size(), 'Duplicate ids should be removed');
        System.assertEquals(FAKE_DEF_ID, normalized[0], 'The selected id should be preserved');
    }

    @IsTest
    static void dtoConstructors_mapFields() {
        ExpressionSetDefinition def = new ExpressionSetDefinition(
            DeveloperName = 'Test_Definition',
            MasterLabel = 'Test Definition'
        );
        ExpressionSetVersion version = new ExpressionSetVersion(
            VersionNumber = 2,
            IsActive = true,
            Rank = 1
        );

        RLM_ExpressionSetManagerController.ExpressionSetInfo info =
            new RLM_ExpressionSetManagerController.ExpressionSetInfo(
                def,
                null,
                'Constraint',
                version,
                true,
                true
            );

        System.assertEquals(null, info.definitionId, 'Unset in-memory ids should map through as null');
        System.assertEquals('Test_Definition', info.developerName, 'Developer name should map through');
        System.assertEquals(2, info.latestVersionNumber, 'Latest version number should map through');
        System.assertEquals(1, info.versions.size(), 'Compatibility version list should include latest version');
        System.assertEquals(2, info.versions[0].versionNumber, 'Compatibility version number should map through');
    }

    @IsTest
    static void buildVersionPatch_activate_setsIsActiveTrueAndDefaultRank() {
        Id versionId = '9QM000000000000AAA';
        Map<String, Object> sub = RLM_ExpressionSetManagerController.buildVersionPatch(
            versionId, true, null, 3
        );
        System.assertEquals('PATCH', sub.get('method'), 'Version toggle should be a PATCH');
        System.assertEquals('activate_3', sub.get('referenceId'), 'Activate referenceId should be prefixed and indexed');
        System.assert(String.valueOf(sub.get('url')).endsWith('/sobjects/ExpressionSetVersion/' + versionId),
            'URL should target the specific ExpressionSetVersion: ' + sub.get('url'));
        Map<String, Object> body = (Map<String, Object>) sub.get('body');
        System.assertEquals(true, body.get('IsActive'), 'Activation payload must set IsActive = true');
        System.assertEquals(1, body.get('Rank'), 'A rankless activation should default Rank to 1');
    }

    @IsTest
    static void buildVersionPatch_activate_preservesExistingRank() {
        Map<String, Object> sub = RLM_ExpressionSetManagerController.buildVersionPatch(
            '9QM000000000000AAA', true, 5, 0
        );
        Map<String, Object> body = (Map<String, Object>) sub.get('body');
        System.assertEquals(true, body.get('IsActive'), 'Activation payload must set IsActive = true');
        System.assertEquals(false, body.containsKey('Rank'),
            'An existing rank should not be overwritten with the default');
    }

    @IsTest
    static void buildVersionPatch_deactivate_setsIsActiveFalse() {
        Map<String, Object> sub = RLM_ExpressionSetManagerController.buildVersionPatch(
            '9QM000000000000AAA', false, null, 7
        );
        System.assertEquals('PATCH', sub.get('method'), 'Version toggle should be a PATCH');
        System.assertEquals('deactivate_7', sub.get('referenceId'), 'Deactivate referenceId should be prefixed and indexed');
        Map<String, Object> body = (Map<String, Object>) sub.get('body');
        System.assertEquals(false, body.get('IsActive'), 'Deactivation payload must set IsActive = false');
        System.assertEquals(false, body.containsKey('Rank'), 'Deactivation should not send Rank');
    }

    @IsTest
    static void deactivateQueueable_noData_runsWithoutCallout() {
        Test.setMock(HttpCalloutMock.class, new CompositeMock());
        new RLM_ExpressionSetManagerController.DeactivateQueueable(
            FAKE_CONTEXT_ID,
            new List<Id>{ FAKE_DEF_ID },
            new Set<Id>(),
            'fake-session-id'
        ).execute(null);
        // No ExpressionSet records for the fake def → queueable exits cleanly without callouts.
    }

    @IsTest
    static void activateQueueable_noData_runsWithoutCallout() {
        RecordingHttpMock mock = new RecordingHttpMock();
        Test.setMock(HttpCalloutMock.class, mock);
        new RLM_ExpressionSetManagerController.ActivateQueueable(
            FAKE_CONTEXT_ID,
            new Set<Id>(),
            new Map<Id, String>(),
            'fake-session-id'
        ).execute(null);
        Assert.areEqual(0, mock.requests.size(), 'Nothing to link or activate means no callout');
    }

    @IsTest
    static void activateQueueable_missingJunction_sendsCompositeCallout() {
        RecordingHttpMock mock = new RecordingHttpMock();
        Test.setMock(HttpCalloutMock.class, mock);
        new RLM_ExpressionSetManagerController.ActivateQueueable(
            FAKE_CONTEXT_ID,
            new Set<Id>{ FAKE_DEF_ID },
            new Map<Id, String>(),
            'fake-session-id'
        ).execute(null);

        // Assert the junction POST actually went out and carried the right ids —
        // otherwise the test would pass even if the callout were removed.
        System.assertEquals(1, mock.requests.size(),
            'Expected exactly one composite callout for the junction POST');
        HttpRequest captured = mock.requests[0];
        System.assert(captured.getEndpoint().endsWith('/composite'),
            'Callout should target the Composite REST endpoint: ' + captured.getEndpoint());
        System.assertEquals('POST', captured.getMethod(), 'Composite request should be a POST');
        String body = captured.getBody();
        System.assert(body.contains('ExpressionSetDefinitionContextDefinition'),
            'Composite body should POST the context-definition junction: ' + body);
        System.assert(body.contains(String.valueOf(FAKE_DEF_ID)),
            'Composite body should carry the Expression Set Definition id');
        System.assert(body.contains(String.valueOf(FAKE_CONTEXT_ID)),
            'Composite body should carry the Context Definition id');
    }

    @IsTest
    static void compositeSubrequestFailure_throws() {
        try {
            RLM_ExpressionSetManagerController.assertNoCompositeSubrequestFailures(
                '{"compositeResponse":[{"httpStatusCode":400,"body":[{"message":"bad request"}]}]}'
            );
            System.assert(false, 'Failed composite subrequests should throw');
        } catch (CalloutException e) {
            System.assert(e.getMessage().contains('Composite subrequest'),
                'Expected composite subrequest failure: ' + e.getMessage());
        }
    }

    @IsTest
    static void compositeSubrequestSuccess_doesNotThrow() {
        RLM_ExpressionSetManagerController.assertNoCompositeSubrequestFailures(
            '{"compositeResponse":[{"httpStatusCode":204}]}'
        );
    }

    private static List<Object> patchSubrequests(Integer count) {
        List<Object> subrequests = new List<Object>();
        for (Integer i = 0; i < count; i++) {
            subrequests.add(new Map<String, Object>{
                'method' => 'PATCH',
                'url' => '/services/data/v68.0/sobjects/ExpressionSetVersion/a00000000000000AAA',
                'referenceId' => 'patch_' + i,
                'body' => new Map<String, Object>{ 'IsActive' => true }
            });
        }
        return subrequests;
    }

    @IsTest
    static void sendCompositeAtomic_overLimit_refusedWithoutCallout() {
        RecordingHttpMock mock = new RecordingHttpMock();
        Test.setMock(HttpCalloutMock.class, mock);
        try {
            RLM_ExpressionSetManagerController.sendCompositeAtomic(
                'https://example.my.salesforce.com', 'fake-session-id', patchSubrequests(26)
            );
            Assert.fail('26 subrequests must be refused, not split into separately committed requests');
        } catch (RLM_ExpressionSetManagerController.OperationRefusedException e) {
            Assert.isTrue(e.getMessage().startsWith('Nothing was changed.'), e.getMessage());
            Assert.isTrue(e.getMessage().contains('26'), 'The refusal should say how many changes: ' + e.getMessage());
        }
        Assert.areEqual(0, mock.requests.size(), 'Nothing may be sent for a refused operation');
    }

    @IsTest
    static void sendCompositeAtomic_atLimit_sendsOneRequest() {
        RecordingHttpMock mock = new RecordingHttpMock();
        Test.setMock(HttpCalloutMock.class, mock);
        RLM_ExpressionSetManagerController.sendCompositeAtomic(
            'https://example.my.salesforce.com', 'fake-session-id', patchSubrequests(25)
        );
        Assert.areEqual(1, mock.requests.size(), '25 subrequests go out as one Composite request');
        Assert.areEqual(25, subrequestCount(mock.requests[0]), 'All 25 subrequests in the one request');
        Map<String, Object> body = (Map<String, Object>) JSON.deserializeUntyped(mock.requests[0].getBody());
        Assert.areEqual(true, body.get('allOrNone'), 'The one request must be allOrNone');
    }

    private static Integer subrequestCount(HttpRequest req) {
        Map<String, Object> body = (Map<String, Object>) JSON.deserializeUntyped(req.getBody());
        return ((List<Object>) body.get('compositeRequest')).size();
    }

    @IsTest
    static void sendCompositeAtomic_httpFailure_throws() {
        Test.setMock(HttpCalloutMock.class, new HttpFailureMock());
        try {
            RLM_ExpressionSetManagerController.sendCompositeAtomic(
                'https://example.my.salesforce.com',
                'fake-session-id',
                new List<Object>{ new Map<String, Object>{ 'method' => 'PATCH', 'url' => '/services/data/v68.0/sobjects/ExpressionSetVersion/a00000000000000AAA' } }
            );
            System.assert(false, 'HTTP failures should throw');
        } catch (CalloutException e) {
            System.assert(e.getMessage().contains('Composite request failed'),
                'Expected HTTP-level composite failure: ' + e.getMessage());
        }
    }

    @IsTest
    static void buildJunctionDelete_isADeleteOnTheJunctionRecord() {
        Map<String, Object> sub = RLM_ExpressionSetManagerController.buildJunctionDelete('a00000000000000AAA', 2);
        Assert.areEqual('DELETE', sub.get('method'));
        Assert.isTrue(((String) sub.get('url')).endsWith('/sobjects/ExpressionSetDefinitionContextDefinition/a00000000000000AAA'),
            'The delete must target the junction record: ' + sub.get('url'));
        Assert.areEqual('unlink_2', sub.get('referenceId'));
        Assert.isFalse(sub.containsKey('body'), 'A DELETE subrequest carries no body');
    }

    @IsTest
    static void buildDeactivateSubrequests_versionPatchesThenJunctionDeletes() {
        List<Object> subs = RLM_ExpressionSetManagerController.buildDeactivateSubrequests(
            new List<Id>{ 'a00000000000001AAA', 'a00000000000002AAA' },
            new List<Id>{ 'a00000000000003AAA' }
        );
        Assert.areEqual(3, subs.size(), 'One subrequest per version and per junction, in one list');
        Assert.areEqual('PATCH', ((Map<String, Object>) subs[0]).get('method'));
        Assert.areEqual('PATCH', ((Map<String, Object>) subs[1]).get('method'));
        Assert.areEqual('DELETE', ((Map<String, Object>) subs[2]).get('method'), 'Junction deletes follow the version changes');
        Set<Object> refs = new Set<Object>();
        for (Object o : subs) {
            refs.add(((Map<String, Object>) o).get('referenceId'));
        }
        Assert.areEqual(3, refs.size(), 'Composite reference ids must be unique');
    }

    @IsTest
    static void buildDeactivateSubrequests_nothingToDo_isEmpty() {
        Assert.areEqual(0, RLM_ExpressionSetManagerController.buildDeactivateSubrequests(new List<Id>(), new List<Id>()).size());
    }

    @IsTest
    static void deactivate_failedJunctionDelete_reportsTheFailure() {
        // allOrNone: the platform rolls the version PATCH back and marks it PROCESSING_HALTED.
        try {
            RLM_ExpressionSetManagerController.assertNoCompositeSubrequestFailures(
                '{"compositeResponse":['
                + '{"httpStatusCode":400,"referenceId":"deactivate_0","body":[{"errorCode":"PROCESSING_HALTED","message":"The transaction was rolled back since another operation in the same transaction failed."}]},'
                + '{"httpStatusCode":400,"referenceId":"unlink_0","body":[{"errorCode":"DELETE_FAILED","message":"link in use"}]}]}'
            );
            Assert.fail('A failed junction delete must fail the operation');
        } catch (CalloutException e) {
            Assert.isTrue(e.getMessage().contains('link in use'), e.getMessage());
        }
    }

    // --- Constraint versions go through the constraint-version resource ---

    @IsTest
    static void setConstraintVersionStatus_sendsStatusToTheConstraintResource() {
        RecordingHttpMock mock = new RecordingHttpMock();
        mock.body = '{"success":true}';
        Test.setMock(HttpCalloutMock.class, mock);
        RLM_ExpressionSetManagerController.setConstraintVersionStatus(
            'https://example.my.salesforce.com', 'fake-session-id', 'a00000000000001AAA', 'a00000000000002AAA', false
        );
        Assert.areEqual(1, mock.requests.size());
        HttpRequest req = mock.requests[0];
        Assert.areEqual('PATCH', req.getMethod());
        Assert.isTrue(req.getEndpoint().endsWith('/industries/constraints/a00000000000001AAA/versions/a00000000000002AAA'),
            'Not the constraint-version resource: ' + req.getEndpoint());
        Assert.isFalse(req.getEndpoint().contains('/sobjects/'), 'A constraint model must not be switched by a record update');
        Map<String, Object> body = (Map<String, Object>) JSON.deserializeUntyped(req.getBody());
        Assert.areEqual('Inactive', body.get('status'));
        Assert.isFalse(body.containsKey('IsActive'));
    }

    @IsTest
    static void setConstraintVersionStatus_activate_sendsActive() {
        RecordingHttpMock mock = new RecordingHttpMock();
        mock.body = '{"success":true}';
        Test.setMock(HttpCalloutMock.class, mock);
        RLM_ExpressionSetManagerController.setConstraintVersionStatus(
            'https://example.my.salesforce.com', 'fake-session-id', 'a00000000000001AAA', 'a00000000000002AAA', true
        );
        Map<String, Object> body = (Map<String, Object>) JSON.deserializeUntyped(mock.requests[0].getBody());
        Assert.areEqual('Active', body.get('status'));
    }

    @IsTest
    static void setConstraintVersionStatus_200WithSuccessFalse_throws() {
        RecordingHttpMock mock = new RecordingHttpMock();
        mock.body = '{"success":false,"errors":[{"message":"Model did not compile\\n\\tat some.Stack(Trace.java:1)"}]}';
        Test.setMock(HttpCalloutMock.class, mock);
        try {
            RLM_ExpressionSetManagerController.setConstraintVersionStatus(
                'https://example.my.salesforce.com', 'fake-session-id', 'a00000000000001AAA', 'a00000000000002AAA', true
            );
            Assert.fail('HTTP 200 with success false is a failed deploy');
        } catch (CalloutException e) {
            Assert.isTrue(e.getMessage().contains('Model did not compile'), e.getMessage());
            Assert.isFalse(e.getMessage().contains('Trace.java'), 'The stack trace must not reach the screen: ' + e.getMessage());
        }
    }

    @IsTest
    static void setConstraintVersionStatus_httpFailure_throws() {
        Test.setMock(HttpCalloutMock.class, new HttpFailureMock());
        try {
            RLM_ExpressionSetManagerController.setConstraintVersionStatus(
                'https://example.my.salesforce.com', 'fake-session-id', 'a00000000000001AAA', 'a00000000000002AAA', true
            );
            Assert.fail('HTTP failures should throw');
        } catch (CalloutException e) {
            Assert.isTrue(e.getMessage().startsWith('Constraint model status update failed: HTTP'), e.getMessage());
        }
    }

    @IsTest
    static void assertConstraintStatusSucceeded_acceptsSuccessAndEmptyBody() {
        RLM_ExpressionSetManagerController.assertConstraintStatusSucceeded('{"success":true}');
        RLM_ExpressionSetManagerController.assertConstraintStatusSucceeded('');
    }

    @IsTest
    static void assertConstraintStatusSucceeded_rejectsMissingSuccessAndNonJson() {
        for (String body : new List<String>{ '{}', '{"success":"true"}', '[]', '<html>' }) {
            try {
                RLM_ExpressionSetManagerController.assertConstraintStatusSucceeded(body);
                Assert.fail('Must not be read as success: ' + body);
            } catch (CalloutException e) {
                Assert.isTrue(e.getMessage().startsWith('Constraint model status update'), e.getMessage());
            }
        }
    }

    @IsTest
    static void constraintErrorFromBody_keepsFirstLineOfEachMessage() {
        Assert.areEqual('first; second', RLM_ExpressionSetManagerController.constraintErrorFromBody(
            '{"errors":[{"errorCode":"X","message":"first\\ncommon.exception.ApiException"},{"message":"second"}]}'
        ));
        Assert.isNull(RLM_ExpressionSetManagerController.constraintErrorFromBody('<html>'));
    }

    @IsTest
    static void assertWithinConstraintLimit_refusesEleven() {
        RLM_ExpressionSetManagerController.assertWithinConstraintLimit(10);
        try {
            RLM_ExpressionSetManagerController.assertWithinConstraintLimit(11);
            Assert.fail('11 constraint versions must be refused');
        } catch (AuraHandledException e) {
            Assert.isNotNull(e, 'Refused before anything is queued');
        }
        RLM_ExpressionSetManagerController.assertWithinConstraintLimit(0);
    }

    @IsTest
    static void assertSendable_refusesEitherLimit() {
        RLM_ExpressionSetManagerController.assertSendable(25, 10);
        for (List<Integer> counts : new List<List<Integer>>{ new List<Integer>{ 26, 0 }, new List<Integer>{ 0, 11 } }) {
            try {
                RLM_ExpressionSetManagerController.assertSendable(counts[0], counts[1]);
                Assert.fail('Over a limit must be refused: ' + counts);
            } catch (RLM_ExpressionSetManagerController.OperationRefusedException e) {
                Assert.isTrue(e.getMessage().startsWith('Nothing was changed.'), e.getMessage());
            }
        }
    }

    @IsTest
    static void partialMessage_saysHowManyAndKeepsTheCause() {
        String msg = RLM_ExpressionSetManagerController.partialMessage(
            2, 'deactivated', 'nothing else changed.', new CalloutException('boom')
        );
        Assert.isTrue(msg.startsWith('Partially applied: 2 constraint model version(s) deactivated; '), msg);
        Assert.isTrue(msg.endsWith('boom'), msg);
        Assert.isTrue(msg.length() - 'boom'.length() < 120, 'The fixed part must leave room for the cause in 255 characters: ' + msg);
    }

    // --- Version choice (issue 305) ---
    //
    // ExpressionSetVersion rows cannot be inserted in a unit test, so the decision
    // logic is exercised through resolveVersionsToActivate / findIneligibleChoices,
    // which take the values activateExpressionSets and ActivateQueueable read.

    private static final Id DEF_A = '11N000000000001';
    private static final Id DEF_B = '11N000000000002';
    private static final Id SET_A = '9QL000000000001';
    private static final Id SET_B = '9QL000000000002';
    private static final Id A_V1 = '9QM000000000001';
    private static final Id A_V2 = '9QM000000000002';
    private static final Id B_V1 = '9QM000000000003';
    private static final Id B_V2 = '9QM000000000004';

    private static Map<Id, Id> setIdByDefId() {
        return new Map<Id, Id>{ DEF_A => SET_A, DEF_B => SET_B };
    }

    private static Map<Id, String> labels() {
        return new Map<Id, String>{ DEF_A => 'Set A', DEF_B => 'Set B' };
    }

    // Set A: v1 and v2 inactive. Set B: v1 inactive, v2 per bActive.
    private static Map<Id, Id> setIdByVersionId() {
        return new Map<Id, Id>{ A_V1 => SET_A, A_V2 => SET_A, B_V1 => SET_B, B_V2 => SET_B };
    }

    private static String handledMessage(AuraHandledException e) {
        // RLM_UtilsAuraErrors.handled sets the message so getMessage returns it.
        return e.getMessage();
    }

    @IsTest
    static void resolveVersions_twoInactiveNoChoice_refusedNamingTheSet() {
        try {
            RLM_ExpressionSetManagerController.resolveVersionsToActivate(
                new List<Id>{ DEF_A }, setIdByDefId(), labels(), setIdByVersionId(),
                new Set<Id>(), new Map<Id, Id>()
            );
            Assert.fail('Two inactive versions and no choice must be refused');
        } catch (AuraHandledException e) {
            Assert.areEqual('Choose which version of Set A to activate.', handledMessage(e));
        }
        Assert.areEqual(0, Limits.getQueueableJobs(), 'Refused before any job is enqueued');
    }

    @IsTest
    static void resolveVersions_validChoice_usesExactlyThatVersion() {
        Map<Id, Id> resolved = RLM_ExpressionSetManagerController.resolveVersionsToActivate(
            new List<Id>{ DEF_A }, setIdByDefId(), labels(), setIdByVersionId(),
            new Set<Id>(), new Map<Id, Id>{ DEF_A => A_V1 }
        );
        Assert.areEqual(1, resolved.size(), 'One set, one version');
        Assert.areEqual(A_V1, resolved.get(DEF_A), 'The chosen (lower-numbered) version, not the highest');
    }

    @IsTest
    static void validChoice_compositeBodyPatchesExactlyTheChosenVersion() {
        Map<Id, Id> resolved = RLM_ExpressionSetManagerController.resolveVersionsToActivate(
            new List<Id>{ DEF_A }, setIdByDefId(), labels(), setIdByVersionId(),
            new Set<Id>(), new Map<Id, Id>{ DEF_A => A_V1 }
        );
        List<Object> subrequests = RLM_ExpressionSetManagerController.buildActivateSubrequests(
            FAKE_CONTEXT_ID, new Set<Id>(), resolved.values(), new Map<Id, Integer>{ A_V1 => 2 }
        );
        Assert.areEqual(1, subrequests.size(), 'Exactly one version PATCH');
        Map<String, Object> sub = (Map<String, Object>) subrequests[0];
        Assert.areEqual('PATCH', sub.get('method'));
        Assert.isTrue(String.valueOf(sub.get('url')).endsWith('/sobjects/ExpressionSetVersion/' + A_V1),
            'PATCH must target the chosen version: ' + sub.get('url'));
        String body = JSON.serialize(subrequests);
        Assert.isFalse(body.contains(String.valueOf(A_V2)), 'The other inactive version must not be touched');
    }

    @IsTest
    static void buildActivateSubrequests_junctionsThenVersions() {
        List<Object> subrequests = RLM_ExpressionSetManagerController.buildActivateSubrequests(
            FAKE_CONTEXT_ID, new Set<Id>{ DEF_A }, new List<Id>{ A_V1, B_V1 }, new Map<Id, Integer>()
        );
        Assert.areEqual(3, subrequests.size(), 'One junction POST plus two version PATCHes');
        Assert.areEqual('POST', ((Map<String, Object>) subrequests[0]).get('method'), 'Junction first');
        Assert.areEqual('activate_1', ((Map<String, Object>) subrequests[1]).get('referenceId'));
        Assert.areEqual('activate_2', ((Map<String, Object>) subrequests[2]).get('referenceId'));
    }

    @IsTest
    static void resolveVersions_choiceFromAnotherSet_refused() {
        try {
            RLM_ExpressionSetManagerController.resolveVersionsToActivate(
                new List<Id>{ DEF_A }, setIdByDefId(), labels(), setIdByVersionId(),
                new Set<Id>(), new Map<Id, Id>{ DEF_A => B_V1 }
            );
            Assert.fail('A version of another set must be refused');
        } catch (AuraHandledException e) {
            Assert.areEqual('The version chosen for Set A is not one of its inactive versions. Refresh and choose again.',
                handledMessage(e));
        }
    }

    @IsTest
    static void resolveVersions_choiceAlreadyActiveInAnotherSet_refused() {
        // B_V2 is active, so set B has an active version; choosing it for set A
        // (no active version) is refused as not one of A's inactive versions.
        try {
            RLM_ExpressionSetManagerController.resolveVersionsToActivate(
                new List<Id>{ DEF_A }, setIdByDefId(), labels(), setIdByVersionId(),
                new Set<Id>{ B_V2 }, new Map<Id, Id>{ DEF_A => B_V2 }
            );
            Assert.fail('An active version must be refused as a choice');
        } catch (AuraHandledException e) {
            Assert.isTrue(handledMessage(e).startsWith('The version chosen for Set A'), handledMessage(e));
        }
    }

    @IsTest
    static void resolveVersions_choiceUnknownVersion_refused() {
        // A version that was not read (deleted, or not visible to the user).
        try {
            RLM_ExpressionSetManagerController.resolveVersionsToActivate(
                new List<Id>{ DEF_A }, setIdByDefId(), labels(), setIdByVersionId(),
                new Set<Id>(), new Map<Id, Id>{ DEF_A => '9QM000000000099' }
            );
            Assert.fail('An unknown version must be refused');
        } catch (AuraHandledException e) {
            Assert.isTrue(handledMessage(e).startsWith('The version chosen for Set A'), handledMessage(e));
        }
    }

    @IsTest
    static void resolveVersions_singleInactive_usedWithoutChoice() {
        // Set B has only v1 (v2 is not in its version list here).
        Map<Id, Id> resolved = RLM_ExpressionSetManagerController.resolveVersionsToActivate(
            new List<Id>{ DEF_B }, setIdByDefId(), labels(),
            new Map<Id, Id>{ B_V1 => SET_B }, new Set<Id>(), null
        );
        Assert.areEqual(B_V1, resolved.get(DEF_B), 'The only inactive version is used without a choice');
    }

    @IsTest
    static void resolveVersions_setWithActiveVersion_linkOnlyChoiceIgnored() {
        // Set B has v2 active: it is linked only; its inactive v1 is not promoted,
        // even when named, and its own active version as a choice is ignored too.
        Map<Id, Id> resolved = RLM_ExpressionSetManagerController.resolveVersionsToActivate(
            new List<Id>{ DEF_B }, setIdByDefId(), labels(), setIdByVersionId(),
            new Set<Id>{ B_V2 }, new Map<Id, Id>{ DEF_B => B_V1 }
        );
        Assert.isTrue(resolved.isEmpty(), 'A set with an active version gets no version PATCH');
        resolved = RLM_ExpressionSetManagerController.resolveVersionsToActivate(
            new List<Id>{ DEF_B }, setIdByDefId(), labels(), setIdByVersionId(),
            new Set<Id>{ B_V2 }, new Map<Id, Id>{ DEF_B => B_V2 }
        );
        Assert.isTrue(resolved.isEmpty(), 'Naming the already-active version changes nothing');
    }

    @IsTest
    static void resolveVersions_noInactiveVersions_noPatch() {
        Map<Id, Id> resolved = RLM_ExpressionSetManagerController.resolveVersionsToActivate(
            new List<Id>{ DEF_A }, setIdByDefId(), labels(), new Map<Id, Id>(), new Set<Id>(), null
        );
        Assert.isTrue(resolved.isEmpty(), 'A set with no versions gets no version PATCH, as before');
    }

    @IsTest
    static void resolveVersions_mixedSelection_oneMissingChoice_refusesWhole() {
        try {
            RLM_ExpressionSetManagerController.resolveVersionsToActivate(
                new List<Id>{ DEF_B, DEF_A }, setIdByDefId(), labels(),
                new Map<Id, Id>{ B_V1 => SET_B, A_V1 => SET_A, A_V2 => SET_A }, new Set<Id>(), null
            );
            Assert.fail('A selection with one unresolved set must be refused as a whole');
        } catch (AuraHandledException e) {
            Assert.areEqual('Choose which version of Set A to activate.', handledMessage(e));
        }
    }

    @IsTest
    static void parseVersionChoices_parsesAndSkipsBlank() {
        Map<Id, Id> parsed = RLM_ExpressionSetManagerController.parseVersionChoices(
            new Map<String, String>{ String.valueOf(DEF_A) => String.valueOf(A_V1), String.valueOf(DEF_B) => '' }
        );
        Assert.areEqual(1, parsed.size(), 'Blank choices are no choice');
        Assert.areEqual(A_V1, parsed.get(DEF_A));
        Assert.isTrue(RLM_ExpressionSetManagerController.parseVersionChoices(null).isEmpty(), 'Null is no choices');
    }

    @IsTest
    static void parseVersionChoices_invalidId_refused() {
        try {
            RLM_ExpressionSetManagerController.parseVersionChoices(
                new Map<String, String>{ String.valueOf(DEF_A) => 'not-an-id' }
            );
            Assert.fail('A malformed id must be refused');
        } catch (AuraHandledException e) {
            Assert.areEqual('The version choices contain an invalid id. Refresh and choose again.', handledMessage(e));
        }
    }

    @IsTest
    static void compositeLimit_26Refused_25Accepted() {
        RLM_ExpressionSetManagerController.assertWithinCompositeLimit(25);
        try {
            RLM_ExpressionSetManagerController.assertWithinCompositeLimit(26);
            Assert.fail('26 subrequests must be refused');
        } catch (AuraHandledException e) {
            Assert.areEqual('This selection needs 26 changes, and one operation can make at most 25. Select fewer Expression Sets.',
                handledMessage(e));
        }
    }

    @IsTest
    static void activationCount_junctionsPlusVersions_matchesWhatTheJobSends() {
        // 13 junction POSTs + 12 version PATCHes = 25: one request, accepted.
        Set<Id> junctions = new Set<Id>();
        List<Id> versions = new List<Id>();
        for (Integer i = 0; i < 13; i++) {
            junctions.add(Id.valueOf('11N0000000001' + String.valueOf(i).leftPad(2, '0')));
        }
        for (Integer i = 0; i < 12; i++) {
            versions.add(Id.valueOf('9QM0000000001' + String.valueOf(i).leftPad(2, '0')));
        }
        List<Object> subrequests = RLM_ExpressionSetManagerController.buildActivateSubrequests(
            FAKE_CONTEXT_ID, junctions, versions, new Map<Id, Integer>()
        );
        Assert.areEqual(junctions.size() + versions.size(), subrequests.size(),
            'The count activateExpressionSets checks is exactly what the job sends');
        RLM_ExpressionSetManagerController.assertWithinCompositeLimit(subrequests.size());
        versions.add('9QM000000000199');
        try {
            RLM_ExpressionSetManagerController.assertWithinCompositeLimit(junctions.size() + versions.size());
            Assert.fail('26 must be refused');
        } catch (AuraHandledException e) {
            Assert.isTrue(handledMessage(e).contains('26'), handledMessage(e));
        }
    }

    @IsTest
    static void findIneligibleChoices_flagsChangedVersions() {
        Map<Id, String> labelByVersionId = new Map<Id, String>{ A_V1 => 'Set A', B_V1 => 'Set B' };
        // All still eligible.
        Assert.isTrue(RLM_ExpressionSetManagerController.findIneligibleChoices(
            labelByVersionId, new Map<Id, Id>{ A_V1 => SET_A, B_V1 => SET_B }, new Set<Id>(), new Set<Id>()
        ).isEmpty(), 'Unchanged choices are eligible');
        // Chosen version itself was activated meanwhile.
        Assert.areEqual(new List<String>{ 'Set A' }, RLM_ExpressionSetManagerController.findIneligibleChoices(
            labelByVersionId, new Map<Id, Id>{ A_V1 => SET_A, B_V1 => SET_B }, new Set<Id>{ A_V1 }, new Set<Id>{ SET_A }
        ));
        // Another version of set B was activated meanwhile.
        Assert.areEqual(new List<String>{ 'Set B' }, RLM_ExpressionSetManagerController.findIneligibleChoices(
            labelByVersionId, new Map<Id, Id>{ A_V1 => SET_A, B_V1 => SET_B }, new Set<Id>(), new Set<Id>{ SET_B }
        ));
        // Chosen version no longer found (deleted).
        Assert.areEqual(new List<String>{ 'Set A' }, RLM_ExpressionSetManagerController.findIneligibleChoices(
            labelByVersionId, new Map<Id, Id>{ B_V1 => SET_B }, new Set<Id>(), new Set<Id>()
        ));
    }

    @IsTest
    static void activateQueueable_chosenVersionNoLongerEligible_changesNothing() {
        // The version id is not in the org (as if deleted after the request), so the
        // run-time re-check refuses the whole operation: not even the junction POST
        // goes out, and no other version is activated in its place.
        RecordingHttpMock mock = new RecordingHttpMock();
        Test.setMock(HttpCalloutMock.class, mock);
        try {
            new RLM_ExpressionSetManagerController.ActivateQueueable(
                FAKE_CONTEXT_ID,
                new Set<Id>{ FAKE_DEF_ID },
                new Map<Id, String>{ '9QM000000000099' => 'Set A' },
                'fake-session-id'
            ).execute(null);
            Assert.fail('An ineligible chosen version must stop the job');
        } catch (RLM_ExpressionSetManagerController.OperationRefusedException e) {
            Assert.isTrue(e.getMessage().startsWith('Nothing was changed.'), e.getMessage());
            Assert.isTrue(e.getMessage().contains('Set A'), 'The refusal names the set: ' + e.getMessage());
        }
        Assert.areEqual(0, mock.requests.size(), 'Nothing may be sent when the re-check fails');
    }

    @IsTest
    static void expressionSetInfo_versionDetail_listsInactiveAscendingAndActive() {
        ExpressionSetDefinition def = new ExpressionSetDefinition(DeveloperName = 'D', MasterLabel = 'D');
        List<ExpressionSetVersion> versions = new List<ExpressionSetVersion>{
            new ExpressionSetVersion(VersionNumber = 1, IsActive = true),
            new ExpressionSetVersion(VersionNumber = 2, IsActive = false),
            new ExpressionSetVersion(VersionNumber = 3, IsActive = false)
        };
        RLM_ExpressionSetManagerController.ExpressionSetInfo info =
            new RLM_ExpressionSetManagerController.ExpressionSetInfo(def, null, 'Pricing', versions[2], true, true);
        info.addVersionDetail(versions);
        Assert.areEqual(1, info.activeVersionNumber, 'Active version number');
        Assert.areEqual(new List<Integer>{ 1 }, info.activeVersionNumbers);
        Assert.areEqual(2, info.inactiveVersions.size(), 'Both inactive versions');
        Assert.areEqual(2, info.inactiveVersions[0].versionNumber, 'Ascending by number');
        Assert.areEqual(3, info.inactiveVersions[1].versionNumber, 'Ascending by number');
        Assert.areEqual(3, info.latestVersionNumber, 'Latest version still reported');
    }

    @IsTest
    static void expressionSetInfo_noActiveVersion_activeFieldsEmpty() {
        ExpressionSetDefinition def = new ExpressionSetDefinition(DeveloperName = 'D', MasterLabel = 'D');
        RLM_ExpressionSetManagerController.ExpressionSetInfo info =
            new RLM_ExpressionSetManagerController.ExpressionSetInfo(def, null, 'Pricing', null, false, true);
        info.addVersionDetail(new List<ExpressionSetVersion>());
        Assert.isNull(info.activeVersionNumber, 'No active version');
        Assert.isTrue(info.activeVersionNumbers.isEmpty());
        Assert.isTrue(info.inactiveVersions.isEmpty());
    }

    /**
     * Returns a successful Composite REST response shape so any callout
     * triggered by the queueables (none expected with empty seed data, but
     * defensive) does not throw.
     */
    private class CompositeMock implements HttpCalloutMock {
        public HttpResponse respond(HttpRequest req) {
            HttpResponse res = new HttpResponse();
            res.setHeader('Content-Type', 'application/json');
            res.setStatusCode(200);
            res.setBody('{"compositeResponse":[]}');
            return res;
        }
    }

    /**
     * Records each HttpRequest so a test can assert a callout occurred and
     * inspect its method, endpoint, and body. Returns a successful composite
     * response so the queueable does not throw.
     */
    private class RecordingHttpMock implements HttpCalloutMock {
        public List<HttpRequest> requests = new List<HttpRequest>();
        public String body = '{"compositeResponse":[{"httpStatusCode":201,"referenceId":"junction_0"}]}';
        public HttpResponse respond(HttpRequest req) {
            requests.add(req);
            HttpResponse res = new HttpResponse();
            res.setHeader('Content-Type', 'application/json');
            res.setStatusCode(200);
            res.setBody(body);
            return res;
        }
    }

    private class HttpFailureMock implements HttpCalloutMock {
        public HttpResponse respond(HttpRequest req) {
            HttpResponse res = new HttpResponse();
            res.setHeader('Content-Type', 'application/json');
            res.setStatusCode(500);
            res.setBody('{"message":"server error"}');
            return res;
        }
    }
}
