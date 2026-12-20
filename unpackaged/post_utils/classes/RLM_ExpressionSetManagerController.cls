/**
 * RLM_ExpressionSetManagerController
 *
 * Apex controller for the rlmExpressionSetManager Lightning Web Component.
 * Manages Expression Sets linked to a Context Definition: lists linked
 * (and unlinked Constraint) Expression Sets, and bulk activates / deactivates
 * Expression Set Versions plus Constraint context-definition junctions.
 *
 * Activation/deactivation work runs in Queueables that callout to the
 * Composite REST API, authenticated via the RLM_SessionId Visualforce page.
 * Composite subrequest failures throw so the AsyncApexJob is marked Failed
 * and the LWC poll loop terminates with a surfaced error.
 *
 * Error text: every failure's own text reaches the screen, not only fixed sentences. A failed
 * Queueable's exception message becomes AsyncApexJob.ExtendedStatus, getJobStatus returns it,
 * and the component shows it in its error banner (setPreviousError). That covers the
 * Composite messages built from the response ("HTTP <code>" plus the REST error text, which can
 * name objects, fields and record ids). The synchronous methods let a user-mode query's
 * exception through as well, and that text names the object or field the caller cannot read.
 * This is kept on purpose: the component is an administrator tool. Its permission set carries
 * ApiEnabled for the session loopback, and the build deliberately does not give it to the sales
 * representative persona, so the people who see the text are the ones who can act on it. Do not
 * assign the permission set to end users without first replacing that text with fixed sentences.
 * Owner decision (todo 433, 2026-11-25): confirmed as raw text by design; it holds only while the set stays admin-only.
 *
 * Version choice: activation never picks a version on its own. For each requested set that has
 * no active version, activateExpressionSets resolves the version to activate before any job is
 * queued: the set's only inactive version, or, when it has more than one, the version the caller
 * named (an inactive version of that same set); with several and no valid choice it refuses with
 * a fixed sentence. ActivateQueueable re-reads each resolved version at run time and changes
 * nothing if one is no longer inactive or its set has gained an active version.
 *
 * Atomicity: every Composite request is sent with allOrNone=true, and an operation is never
 * split across Composite requests. activateExpressionSets and deactivateExpressionSets count
 * the subrequests the job will send (activate: junction POSTs plus version PATCHes; deactivate:
 * version PATCHes plus, for Constraint sets, junction DELETEs) and refuse a selection that needs
 * more than the Composite limit of 25 before anything is queued; sendCompositeAtomic refuses
 * again at send time rather than chunk. So an activation or a deactivation applies completely or
 * not at all for everything that Composite request carries.
 *
 * Constraint models are the exception. A Constraint set's version is never switched by an
 * IsActive update: that flips the record without compiling, validating or deploying the model,
 * and the solver can keep running a model the record shows as inactive. Its version goes through
 * the constraint-version resource (/industries/constraints/{setId}/versions/{versionId}), which
 * the Composite API does not accept, so each is its own callout and is not part of the
 * transaction. Deactivation switches the Constraint versions off first and then sends the
 * Composite request (other versions, junction DELETEs); activation sends the Composite request
 * (junction POSTs, other versions) first and then switches the Constraint versions on. When a
 * later step fails after an earlier one took effect, the job's message says what was applied.
 * One operation may switch at most CONSTRAINT_VERSION_LIMIT Constraint versions.
 */
public with sharing class RLM_ExpressionSetManagerController {

    private static final String API_VERSION = 'v68.0';
    private static final String OPERATION_MAKE_ACTIVE = 'make_active';
    private static final String OPERATION_MAKE_INACTIVE = 'make_inactive';
    private static final Set<String> RUNNING_JOB_STATUSES = new Set<String>{ 'Queued', 'Preparing', 'Processing', 'Holding' };
    private static final Set<String> FAILED_JOB_STATUSES = new Set<String>{ 'Failed', 'Aborted' };
    // Composite REST API maximum subrequests per request. One operation is one request.
    @TestVisible
    private static final Integer COMPOSITE_SUBREQUEST_LIMIT = 25;
    // Each Constraint version is its own callout (and a solver deploy); the job's callouts share
    // one 120-second budget.
    private static final Integer CONSTRAINT_VERSION_LIMIT = 10;
    private static final String USAGE_TYPE_CONSTRAINT = 'Constraint';

    @AuraEnabled(cacheable=true)
    public static List<ContextDefinitionWrapper> getContextDefinitions() {
        List<ContextDefinition> defs = [
            SELECT Id, DeveloperName, MasterLabel
            FROM ContextDefinition
            WITH USER_MODE
            ORDER BY MasterLabel
        ];

        Map<Id, Integer> countsByContext = new Map<Id, Integer>();
        for (AggregateResult ar : [
            SELECT ContextDefinitionId, COUNT_DISTINCT(ExpressionSetDefinitionId) cnt
            FROM ExpressionSetDefinitionContextDefinition
            WHERE ContextDefinitionId IN :defs
            WITH USER_MODE
            GROUP BY ContextDefinitionId
        ]) {
            countsByContext.put((Id) ar.get('ContextDefinitionId'), (Integer) ar.get('cnt'));
        }

        List<ContextDefinitionWrapper> results = new List<ContextDefinitionWrapper>();
        for (ContextDefinition cd : defs) {
            Integer count = countsByContext.containsKey(cd.Id) ? countsByContext.get(cd.Id) : 0;
            results.add(new ContextDefinitionWrapper(cd.Id, cd.DeveloperName, cd.MasterLabel, count));
        }
        return results;
    }

    @AuraEnabled
    public static List<ExpressionSetInfo> getLinkedExpressionSets(Id contextDefinitionId) {
        Set<Id> linkedDefIds = new Set<Id>();
        for (ExpressionSetDefinitionContextDefinition j : [
            SELECT ExpressionSetDefinitionId
            FROM ExpressionSetDefinitionContextDefinition
            WHERE ContextDefinitionId = :contextDefinitionId
            WITH USER_MODE
        ]) {
            linkedDefIds.add(j.ExpressionSetDefinitionId);
        }

        Set<Id> unlinkedConstraintDefIds = new Set<Id>();
        for (ExpressionSet es : [
            SELECT ExpressionSetDefinitionId
            FROM ExpressionSet
            WHERE UsageType = 'Constraint'
            AND ExpressionSetDefinitionId NOT IN :linkedDefIds
            WITH USER_MODE
        ]) {
            unlinkedConstraintDefIds.add(es.ExpressionSetDefinitionId);
        }

        Set<Id> allDefIds = new Set<Id>();
        allDefIds.addAll(linkedDefIds);
        allDefIds.addAll(unlinkedConstraintDefIds);

        if (allDefIds.isEmpty()) {
            return new List<ExpressionSetInfo>();
        }

        Map<Id, ExpressionSetDefinition> defs = new Map<Id, ExpressionSetDefinition>([
            SELECT Id, DeveloperName, MasterLabel
            FROM ExpressionSetDefinition
            WHERE Id IN :allDefIds
            WITH USER_MODE
            ORDER BY MasterLabel
        ]);

        List<ExpressionSet> sets = [
            SELECT Id, ExpressionSetDefinitionId, UsageType
            FROM ExpressionSet
            WHERE ExpressionSetDefinitionId IN :allDefIds
            WITH USER_MODE
        ];

        Map<Id, ExpressionSet> setByDefId = new Map<Id, ExpressionSet>();
        Set<Id> setIds = new Set<Id>();
        for (ExpressionSet es : sets) {
            setIds.add(es.Id);
            setByDefId.put(es.ExpressionSetDefinitionId, es);
        }

        // Every version of every listed set, ascending by number: the row needs the
        // latest version, the active version(s) and the inactive versions the caller
        // can choose from when activating.
        Map<Id, List<ExpressionSetVersion>> versionsBySetId = new Map<Id, List<ExpressionSetVersion>>();
        for (ExpressionSetVersion v : [
            SELECT Id, ExpressionSetId, VersionNumber, IsActive
            FROM ExpressionSetVersion
            WHERE ExpressionSetId IN :setIds
            WITH USER_MODE
            ORDER BY ExpressionSetId, VersionNumber ASC
        ]) {
            if (!versionsBySetId.containsKey(v.ExpressionSetId)) {
                versionsBySetId.put(v.ExpressionSetId, new List<ExpressionSetVersion>());
            }
            versionsBySetId.get(v.ExpressionSetId).add(v);
        }

        List<ExpressionSetInfo> results = new List<ExpressionSetInfo>();
        for (Id defId : allDefIds) {
            ExpressionSetDefinition def = defs.get(defId);
            if (def == null) continue;

            ExpressionSet es = setByDefId.get(defId);
            // Skip definitions with no runtime ExpressionSet. They are not
            // actionable: there is no version to toggle, the row would render an
            // /ExpressionSet/null/view link, and activating one enqueues a job
            // that emits no version PATCH — so getActivateStatus would never reach
            // 'complete' and the LWC would poll to the domain timeout.
            if (es == null) continue;

            List<ExpressionSetVersion> setVersions = versionsBySetId.containsKey(es.Id)
                ? versionsBySetId.get(es.Id)
                : new List<ExpressionSetVersion>();
            ExpressionSetVersion latestVersion = setVersions.isEmpty() ? null : setVersions[setVersions.size() - 1];
            Boolean hasActive = false;
            for (ExpressionSetVersion v : setVersions) {
                if (v.IsActive == true) {
                    hasActive = true;
                }
            }

            ExpressionSetInfo info = new ExpressionSetInfo(
                def,
                es.Id,
                es.UsageType,
                latestVersion,
                hasActive,
                linkedDefIds.contains(defId)
            );
            info.addVersionDetail(setVersions);
            results.add(info);
        }
        return results;
    }

    @AuraEnabled
    public static JobStatus getJobStatus(Id jobId) {
        if (jobId == null) {
            return new JobStatus('unknown', 'Missing job id.');
        }

        // Intentionally system-mode: AsyncApexJob is a system object whose read
        // access cannot be granted via permission-set objectPermissions, so
        // WITH USER_MODE cannot be satisfied by RLM_ExpressionSetManager. The query
        // is scoped to the CALLER's own jobs (CreatedById) for this controller's
        // ApexClass and a specific job id, so the system-mode exception does not
        // bypass record ownership, and returns only job status (no business data).
        Id currentUserId = UserInfo.getUserId();
        List<AsyncApexJob> jobs = [
            SELECT Id, Status, ExtendedStatus, NumberOfErrors
            FROM AsyncApexJob
            WHERE Id = :jobId
            AND CreatedById = :currentUserId
            AND ApexClass.Name = 'RLM_ExpressionSetManagerController'
            LIMIT 1
        ];
        if (jobs.isEmpty()) {
            return new JobStatus('unknown', 'Job was not found.');
        }

        AsyncApexJob job = jobs[0];
        if (RUNNING_JOB_STATUSES.contains(job.Status)) {
            return new JobStatus('running', null);
        }
        if (FAILED_JOB_STATUSES.contains(job.Status) || job.NumberOfErrors > 0) {
            String msg = job.ExtendedStatus != null ? job.ExtendedStatus : 'Operation failed.';
            return new JobStatus('failed', msg);
        }
        return new JobStatus('complete', null);
    }

    @AuraEnabled
    public static Id deactivateExpressionSets(Id contextDefinitionId, List<Id> definitionIds) {
        // ExpressionSetVersion is the only object actually mutated via Apex SOQL/DML
        // before enqueuing — the junction object is mutated through Composite REST
        // (where the session-id user's permissions are enforced server-side), and
        // its describe returns false for createable/deletable on every profile.
        if (!ExpressionSetVersion.SObjectType.getDescribe().isUpdateable()
                || !ExpressionSetVersion.IsActive.getDescribe().isUpdateable()) {
            throw RLM_UtilsAuraErrors.handled('Insufficient access to deactivate Expression Sets.');
        }
        List<Id> validatedDefinitionIds = validateDefinitionIds(contextDefinitionId, definitionIds, OPERATION_MAKE_INACTIVE);
        // The job sends one version PATCH per active version of a non-Constraint set (a set
        // can carry several) and one junction DELETE per Constraint set's link, all in one
        // Composite request. Active Constraint versions are separate callouts.
        Set<Id> setIds = getExpressionSetIds(validatedDefinitionIds);
        Integer activeVersionCount = [
            SELECT COUNT()
            FROM ExpressionSetVersion
            WHERE ExpressionSetId IN :setIds
            AND IsActive = true
            AND ExpressionSet.UsageType != :USAGE_TYPE_CONSTRAINT
            WITH USER_MODE
        ];
        assertWithinConstraintLimit([
            SELECT COUNT()
            FROM ExpressionSetVersion
            WHERE ExpressionSetId IN :setIds
            AND IsActive = true
            AND ExpressionSet.UsageType = :USAGE_TYPE_CONSTRAINT
            WITH USER_MODE
        ]);
        Set<Id> constraintDefIds = getConstraintDefIds(validatedDefinitionIds);
        Integer junctionCount = constraintDefIds.isEmpty() ? 0 : [
            SELECT COUNT()
            FROM ExpressionSetDefinitionContextDefinition
            WHERE ContextDefinitionId = :contextDefinitionId
            AND ExpressionSetDefinitionId IN :constraintDefIds
            WITH USER_MODE
        ];
        assertWithinCompositeLimit(activeVersionCount + junctionCount);
        String sessionId = getApiSessionId();
        return System.enqueueJob(new DeactivateQueueable(contextDefinitionId, validatedDefinitionIds, constraintDefIds, sessionId));
    }

    @AuraEnabled
    public static String getDeactivateStatus(Id contextDefinitionId, List<Id> definitionIds) {
        List<Id> normalizedDefinitionIds = normalizeDefinitionIds(definitionIds);
        Integer activeCount = countActiveVersions(normalizedDefinitionIds);
        if (activeCount > 0) return 'in_progress';

        Set<Id> constraintDefIds = getConstraintDefIds(normalizedDefinitionIds);
        if (!constraintDefIds.isEmpty()) {
            Integer remaining = [
                SELECT COUNT()
                FROM ExpressionSetDefinitionContextDefinition
                WHERE ContextDefinitionId = :contextDefinitionId
                AND ExpressionSetDefinitionId IN :constraintDefIds
                WITH USER_MODE
            ];
            if (remaining > 0) return 'in_progress';
        }

        return 'complete';
    }

    /**
     * versionChoices maps an Expression Set Definition id to the ExpressionSetVersion id to
     * activate for it (both as strings, the shape an LWC object literal arrives in). It may be
     * null or omit sets: a set with exactly one inactive version needs no choice. A set with
     * more than one inactive version and no active version must be named here, with an inactive
     * version of that same set. A choice for a set that already has an active version is ignored
     * (that set is linked only). Choices for definitions outside definitionIds are ignored.
     */
    @AuraEnabled
    public static Id activateExpressionSets(Id contextDefinitionId, List<Id> definitionIds, Map<String, String> versionChoices) {
        // See deactivateExpressionSets — junction is mutated via Composite REST,
        // not Apex DML, so we only guard the field we actually update from Apex.
        if (!ExpressionSetVersion.SObjectType.getDescribe().isUpdateable()
                || !ExpressionSetVersion.IsActive.getDescribe().isUpdateable()) {
            throw RLM_UtilsAuraErrors.handled('Insufficient access to activate Expression Sets.');
        }
        List<Id> validatedDefinitionIds = validateDefinitionIds(contextDefinitionId, definitionIds, OPERATION_MAKE_ACTIVE);
        Map<Id, Id> chosenVersionByDefId = parseVersionChoices(versionChoices);

        Map<Id, Id> setIdByDefId = new Map<Id, Id>();
        Set<Id> constraintDefIds = new Set<Id>();
        for (ExpressionSet es : [
            SELECT Id, ExpressionSetDefinitionId, UsageType
            FROM ExpressionSet
            WHERE ExpressionSetDefinitionId IN :validatedDefinitionIds
            WITH USER_MODE
        ]) {
            setIdByDefId.put(es.ExpressionSetDefinitionId, es.Id);
            if (es.UsageType == USAGE_TYPE_CONSTRAINT) {
                constraintDefIds.add(es.ExpressionSetDefinitionId);
            }
        }
        Map<Id, String> labelByDefId = new Map<Id, String>();
        for (ExpressionSetDefinition def : [
            SELECT Id, MasterLabel
            FROM ExpressionSetDefinition
            WHERE Id IN :validatedDefinitionIds
            WITH USER_MODE
        ]) {
            labelByDefId.put(def.Id, def.MasterLabel);
        }
        // The selected sets' versions, plus any chosen version (so a choice that
        // belongs to another set is recognised as such rather than as missing).
        Set<Id> setIds = new Set<Id>(setIdByDefId.values());
        Set<Id> chosenVersionIds = new Set<Id>(chosenVersionByDefId.values());
        Map<Id, Id> setIdByVersionId = new Map<Id, Id>();
        Set<Id> activeVersionIds = new Set<Id>();
        for (ExpressionSetVersion v : [
            SELECT Id, ExpressionSetId, IsActive
            FROM ExpressionSetVersion
            WHERE ExpressionSetId IN :setIds OR Id IN :chosenVersionIds
            WITH USER_MODE
        ]) {
            setIdByVersionId.put(v.Id, v.ExpressionSetId);
            if (v.IsActive == true) {
                activeVersionIds.add(v.Id);
            }
        }
        Map<Id, Id> versionIdByDefId = resolveVersionsToActivate(
            validatedDefinitionIds, setIdByDefId, labelByDefId, setIdByVersionId, activeVersionIds, chosenVersionByDefId
        );

        Set<Id> existingDefIds = new Set<Id>();
        for (ExpressionSetDefinitionContextDefinition j : [
            SELECT ExpressionSetDefinitionId
            FROM ExpressionSetDefinitionContextDefinition
            WHERE ContextDefinitionId = :contextDefinitionId
            AND ExpressionSetDefinitionId IN :validatedDefinitionIds
            WITH USER_MODE
        ]) {
            existingDefIds.add(j.ExpressionSetDefinitionId);
        }
        Set<Id> needsJunction = new Set<Id>();
        for (Id defId : validatedDefinitionIds) {
            if (!existingDefIds.contains(defId)) {
                needsJunction.add(defId);
            }
        }
        // One junction POST per missing link plus one PATCH per non-Constraint version to
        // activate, all in the job's single Composite request. Constraint versions are
        // separate callouts.
        Integer constraintVersionCount = 0;
        for (Id defId : versionIdByDefId.keySet()) {
            if (constraintDefIds.contains(defId)) {
                constraintVersionCount++;
            }
        }
        assertWithinCompositeLimit(needsJunction.size() + versionIdByDefId.size() - constraintVersionCount);
        assertWithinConstraintLimit(constraintVersionCount);

        Map<Id, String> labelByVersionId = new Map<Id, String>();
        for (Id defId : versionIdByDefId.keySet()) {
            labelByVersionId.put(versionIdByDefId.get(defId), labelFor(labelByDefId, defId));
        }
        String sessionId = getApiSessionId();
        return System.enqueueJob(new ActivateQueueable(contextDefinitionId, needsJunction, labelByVersionId, sessionId));
    }

    @AuraEnabled
    public static String getActivateStatus(Id contextDefinitionId, List<Id> definitionIds) {
        List<Id> normalizedDefinitionIds = normalizeDefinitionIds(definitionIds);
        Integer junctionCount = [
            SELECT COUNT()
            FROM ExpressionSetDefinitionContextDefinition
            WHERE ContextDefinitionId = :contextDefinitionId
            AND ExpressionSetDefinitionId IN :normalizedDefinitionIds
            WITH USER_MODE
        ];
        if (junctionCount < normalizedDefinitionIds.size()) return 'in_progress';

        Integer activeCount = countActiveVersions(normalizedDefinitionIds);
        return activeCount >= normalizedDefinitionIds.size() ? 'complete' : 'in_progress';
    }

    // --- Queueables ---

    public with sharing class DeactivateQueueable implements Queueable, Database.AllowsCallouts {
        private Id contextDefinitionId;
        private List<Id> definitionIds;
        private Set<Id> constraintDefIds;
        private String sessionId;

        public DeactivateQueueable(Id contextDefinitionId, List<Id> definitionIds, Set<Id> constraintDefIds, String sessionId) {
            this.contextDefinitionId = contextDefinitionId;
            this.definitionIds = definitionIds;
            this.constraintDefIds = constraintDefIds;
            this.sessionId = sessionId;
        }

        public void execute(QueueableContext ctx) {
            String baseUrl = System.Url.getOrgDomainUrl().toExternalForm();
            Set<Id> setIds = getExpressionSetIds(definitionIds);

            List<Id> plainVersionIds = new List<Id>();
            List<ExpressionSetVersion> constraintVersions = new List<ExpressionSetVersion>();
            for (ExpressionSetVersion v : [
                SELECT Id, ExpressionSetId, ExpressionSet.UsageType FROM ExpressionSetVersion
                WHERE ExpressionSetId IN :setIds
                AND IsActive = true
                WITH USER_MODE
            ]) {
                if (v.ExpressionSet.UsageType == USAGE_TYPE_CONSTRAINT) {
                    constraintVersions.add(v);
                } else {
                    plainVersionIds.add(v.Id);
                }
            }

            // Junctions are deleted for Constraint types only (platform requires this).
            List<ExpressionSetDefinitionContextDefinition> junctions = new List<ExpressionSetDefinitionContextDefinition>();
            if (!constraintDefIds.isEmpty()) {
                junctions = [
                    SELECT Id FROM ExpressionSetDefinitionContextDefinition
                    WHERE ContextDefinitionId = :contextDefinitionId
                    AND ExpressionSetDefinitionId IN :constraintDefIds
                    WITH USER_MODE
                ];
            }

            // Version PATCHes first, then the junction DELETEs, in one allOrNone request:
            // a delete that fails rolls the version changes back with it.
            List<Object> subrequests = buildDeactivateSubrequests(
                plainVersionIds,
                new List<Id>(new Map<Id, ExpressionSetDefinitionContextDefinition>(junctions).keySet())
            );
            // Refuse before the first Constraint callout, not after it.
            assertSendable(subrequests.size(), constraintVersions.size());

            // Constraint models come off the solver first; their links go in the request after.
            Integer switched = 0;
            for (ExpressionSetVersion v : constraintVersions) {
                try {
                    setConstraintVersionStatus(baseUrl, sessionId, v.ExpressionSetId, v.Id, false);
                } catch (Exception e) {
                    if (switched == 0) {
                        throw new CalloutException('Nothing was changed. ' + e.getMessage());
                    }
                    throw new CalloutException(partialMessage(
                        switched, 'deactivated', 'No other version or Context Definition link was changed.', e
                    ));
                }
                switched++;
            }
            if (!subrequests.isEmpty()) {
                try {
                    sendCompositeAtomic(baseUrl, sessionId, subrequests);
                } catch (Exception e) {
                    if (switched == 0) {
                        throw e;
                    }
                    throw new CalloutException(partialMessage(
                        switched, 'deactivated',
                        'The other versions and the Context Definition links were not changed.', e
                    ));
                }
            }
        }
    }

    /**
     * Sends the junction POSTs and the version PATCHes resolved by activateExpressionSets in one
     * allOrNone Composite request. labelByVersionId holds exactly the versions to activate (keys)
     * and their Expression Set labels (for the refusal message); the job activates nothing else.
     */
    public with sharing class ActivateQueueable implements Queueable, Database.AllowsCallouts {
        private Id contextDefinitionId;
        private Set<Id> needsJunction;
        private Map<Id, String> labelByVersionId;
        private String sessionId;

        public ActivateQueueable(Id contextDefinitionId, Set<Id> needsJunction, Map<Id, String> labelByVersionId, String sessionId) {
            this.contextDefinitionId = contextDefinitionId;
            this.needsJunction = needsJunction;
            this.labelByVersionId = labelByVersionId == null ? new Map<Id, String>() : labelByVersionId;
            this.sessionId = sessionId;
        }

        public void execute(QueueableContext ctx) {
            String baseUrl = System.Url.getOrgDomainUrl().toExternalForm();

            Map<Id, Integer> rankByVersionId = new Map<Id, Integer>();
            Map<Id, Id> constraintSetIdByVersionId = new Map<Id, Id>();
            if (!labelByVersionId.isEmpty()) {
                // Re-check at run time: between the request and this job another user
                // can activate the chosen version, or another version of its set. Then
                // the request no longer describes the org; change nothing rather than
                // activate a version beside one that is already active.
                Map<Id, Id> setIdByVersionId = new Map<Id, Id>();
                Set<Id> activeVersionIds = new Set<Id>();
                for (ExpressionSetVersion v : [
                    SELECT Id, ExpressionSetId, ExpressionSet.UsageType, IsActive, Rank
                    FROM ExpressionSetVersion
                    WHERE Id IN :labelByVersionId.keySet()
                    WITH USER_MODE
                ]) {
                    setIdByVersionId.put(v.Id, v.ExpressionSetId);
                    rankByVersionId.put(v.Id, v.Rank);
                    if (v.ExpressionSet.UsageType == USAGE_TYPE_CONSTRAINT) {
                        constraintSetIdByVersionId.put(v.Id, v.ExpressionSetId);
                    }
                    if (v.IsActive == true) {
                        activeVersionIds.add(v.Id);
                    }
                }
                Set<Id> setIds = new Set<Id>(setIdByVersionId.values());
                Set<Id> setsWithActiveVersion = new Set<Id>();
                for (AggregateResult ar : [
                    SELECT ExpressionSetId setId
                    FROM ExpressionSetVersion
                    WHERE ExpressionSetId IN :setIds
                    AND IsActive = true
                    WITH USER_MODE
                    GROUP BY ExpressionSetId
                ]) {
                    setsWithActiveVersion.add((Id) ar.get('setId'));
                }

                List<String> ineligible = findIneligibleChoices(
                    labelByVersionId, setIdByVersionId, activeVersionIds, setsWithActiveVersion
                );
                if (!ineligible.isEmpty()) {
                    throw new OperationRefusedException(
                        'Nothing was changed. Since the request was made, the version chosen for '
                        + String.join(ineligible, ', ')
                        + ' was activated or removed, or another version of its Expression Set was activated. '
                        + 'Refresh and choose again.'
                    );
                }
            }

            List<Id> plainVersionIds = new List<Id>();
            for (Id versionId : labelByVersionId.keySet()) {
                if (!constraintSetIdByVersionId.containsKey(versionId)) {
                    plainVersionIds.add(versionId);
                }
            }
            List<Object> subrequests = buildActivateSubrequests(
                contextDefinitionId, needsJunction, plainVersionIds, rankByVersionId
            );
            assertSendable(subrequests.size(), constraintSetIdByVersionId.size());
            if (!subrequests.isEmpty()) {
                sendCompositeAtomic(baseUrl, sessionId, subrequests);
            }

            // Constraint models are deployed to the solver after their links exist.
            Integer switched = 0;
            for (Id versionId : constraintSetIdByVersionId.keySet()) {
                try {
                    setConstraintVersionStatus(
                        baseUrl, sessionId, constraintSetIdByVersionId.get(versionId), versionId, true
                    );
                } catch (Exception e) {
                    if (switched == 0 && subrequests.isEmpty()) {
                        throw new CalloutException('Nothing was changed. ' + e.getMessage());
                    }
                    throw new CalloutException(partialMessage(
                        switched, 'activated',
                        subrequests.isEmpty()
                            ? 'Nothing else was changed.'
                            : 'The other versions and the Context Definition links were already saved.',
                        e
                    ));
                }
                switched++;
            }
        }
    }

    // The activation's single Composite body: a junction POST per missing link, then a
    // version PATCH for exactly the versions given, and nothing else.
    @TestVisible
    private static List<Object> buildActivateSubrequests(
        Id contextDefinitionId,
        Set<Id> needsJunction,
        List<Id> versionIds,
        Map<Id, Integer> rankByVersionId
    ) {
        List<Object> subrequests = new List<Object>();
        Integer refIdx = 0;
        for (Id defId : needsJunction) {
            Map<String, Object> sub = new Map<String, Object>();
            sub.put('method', 'POST');
            sub.put('url', '/services/data/' + API_VERSION + '/sobjects/ExpressionSetDefinitionContextDefinition');
            sub.put('referenceId', 'junction_' + refIdx);
            sub.put('body', new Map<String, Object>{
                'ExpressionSetDefinitionId' => defId,
                'ContextDefinitionId' => contextDefinitionId
            });
            subrequests.add(sub);
            refIdx++;
        }
        for (Id versionId : versionIds) {
            subrequests.add(buildVersionPatch(versionId, true, rankByVersionId.get(versionId), refIdx));
            refIdx++;
        }
        return subrequests;
    }

    public class OperationRefusedException extends Exception {}

    // --- Shared Helpers ---

    private static List<Id> validateDefinitionIds(Id contextDefinitionId, List<Id> definitionIds, String operationMode) {
        if (contextDefinitionId == null) {
            throw RLM_UtilsAuraErrors.handled('Select a Context Definition before managing Expression Sets.');
        }

        List<Id> normalizedDefinitionIds = normalizeDefinitionIds(definitionIds);
        Set<Id> allowedDefinitionIds = getAllowedDefinitionIds(contextDefinitionId, normalizedDefinitionIds, operationMode);
        assertRequestedIdsAllowed(normalizedDefinitionIds, allowedDefinitionIds, operationMode);
        return normalizedDefinitionIds;
    }

    @TestVisible
    private static List<Id> normalizeDefinitionIds(List<Id> definitionIds) {
        if (definitionIds == null || definitionIds.isEmpty()) {
            throw RLM_UtilsAuraErrors.handled('Select at least one Expression Set.');
        }

        List<Id> normalizedDefinitionIds = new List<Id>();
        Set<Id> seen = new Set<Id>();
        for (Id definitionId : definitionIds) {
            if (definitionId == null) {
                throw RLM_UtilsAuraErrors.handled('Expression Set selection contains an empty id.');
            }
            if (!seen.contains(definitionId)) {
                normalizedDefinitionIds.add(definitionId);
                seen.add(definitionId);
            }
        }
        return normalizedDefinitionIds;
    }

    private static Set<Id> getAllowedDefinitionIds(Id contextDefinitionId, List<Id> requestedDefinitionIds, String operationMode) {
        // Only definitions backed by a runtime ExpressionSet are actionable. A
        // linked definition without one has no version to toggle, so accepting it
        // would enqueue a job that does nothing while the status poll waits for an
        // active version that can never appear (getLinkedExpressionSets already
        // filters these out; this rejects a stale or hand-built request).
        Set<Id> definitionIdsWithSet = new Set<Id>();
        for (ExpressionSet backingSet : [
            SELECT ExpressionSetDefinitionId
            FROM ExpressionSet
            WHERE ExpressionSetDefinitionId IN :requestedDefinitionIds
            WITH USER_MODE
        ]) {
            definitionIdsWithSet.add(backingSet.ExpressionSetDefinitionId);
        }

        Set<Id> allowedDefinitionIds = new Set<Id>();
        for (ExpressionSetDefinitionContextDefinition junction : [
            SELECT ExpressionSetDefinitionId
            FROM ExpressionSetDefinitionContextDefinition
            WHERE ContextDefinitionId = :contextDefinitionId
            AND ExpressionSetDefinitionId IN :requestedDefinitionIds
            WITH USER_MODE
        ]) {
            if (definitionIdsWithSet.contains(junction.ExpressionSetDefinitionId)) {
                allowedDefinitionIds.add(junction.ExpressionSetDefinitionId);
            }
        }

        if (operationMode == OPERATION_MAKE_ACTIVE) {
            for (ExpressionSet expressionSet : [
                SELECT ExpressionSetDefinitionId
                FROM ExpressionSet
                WHERE UsageType = 'Constraint'
                AND ExpressionSetDefinitionId IN :requestedDefinitionIds
                WITH USER_MODE
            ]) {
                allowedDefinitionIds.add(expressionSet.ExpressionSetDefinitionId);
            }
        }
        return allowedDefinitionIds;
    }

    @TestVisible
    private static void assertRequestedIdsAllowed(List<Id> requestedDefinitionIds, Set<Id> allowedDefinitionIds, String operationMode) {
        for (Id definitionId : requestedDefinitionIds) {
            if (!allowedDefinitionIds.contains(definitionId)) {
                String action = operationMode == OPERATION_MAKE_ACTIVE ? 'activate' : 'deactivate';
                throw RLM_UtilsAuraErrors.handled('You can only ' + action + ' Expression Sets available for the selected Context Definition.');
            }
        }
    }

    // Parses the LWC's { definitionId: versionId } object. Blank values mean "no choice".
    @TestVisible
    private static Map<Id, Id> parseVersionChoices(Map<String, String> versionChoices) {
        Map<Id, Id> chosenVersionByDefId = new Map<Id, Id>();
        if (versionChoices == null) {
            return chosenVersionByDefId;
        }
        for (String defKey : versionChoices.keySet()) {
            String versionValue = versionChoices.get(defKey);
            if (String.isBlank(versionValue)) {
                continue;
            }
            try {
                chosenVersionByDefId.put(Id.valueOf(defKey), Id.valueOf(versionValue));
            } catch (Exception e) {
                throw RLM_UtilsAuraErrors.handled('The version choices contain an invalid id. Refresh and choose again.');
            }
        }
        return chosenVersionByDefId;
    }

    /**
     * Decides, without querying, which version to activate for each requested definition.
     * Inputs are what activateExpressionSets read: the requested definitions, each one's
     * ExpressionSet, labels for messages, the set of every version read (the requested sets'
     * versions and any chosen version) with which of them are active, and the caller's choices.
     *
     * Per definition whose set has no active version: a valid choice (a version of that same
     * set; it is inactive, since the set has none active) is used; else the set's only inactive
     * version; several and no choice is refused; none leaves the set without a PATCH, as
     * before. A set that already has an active version is linked only: its choice is ignored.
     * Returns definition id to version id, only for sets that get a version PATCH.
     */
    @TestVisible
    private static Map<Id, Id> resolveVersionsToActivate(
        List<Id> definitionIds,
        Map<Id, Id> setIdByDefId,
        Map<Id, String> labelByDefId,
        Map<Id, Id> setIdByVersionId,
        Set<Id> activeVersionIds,
        Map<Id, Id> chosenVersionByDefId
    ) {
        Set<Id> setsWithActiveVersion = new Set<Id>();
        Map<Id, List<Id>> inactiveVersionIdsBySetId = new Map<Id, List<Id>>();
        for (Id versionId : setIdByVersionId.keySet()) {
            Id setId = setIdByVersionId.get(versionId);
            if (activeVersionIds.contains(versionId)) {
                setsWithActiveVersion.add(setId);
            } else {
                if (!inactiveVersionIdsBySetId.containsKey(setId)) {
                    inactiveVersionIdsBySetId.put(setId, new List<Id>());
                }
                inactiveVersionIdsBySetId.get(setId).add(versionId);
            }
        }

        Map<Id, Id> versionIdByDefId = new Map<Id, Id>();
        for (Id defId : definitionIds) {
            Id setId = setIdByDefId.get(defId);
            if (setId == null || setsWithActiveVersion.contains(setId)) {
                // No runtime set (rejected earlier by validation), or link-only: do NOT
                // activate one of its inactive versions — that would promote an inactive
                // draft beside the active one.
                continue;
            }
            Id chosen = chosenVersionByDefId == null ? null : chosenVersionByDefId.get(defId);
            List<Id> inactive = inactiveVersionIdsBySetId.containsKey(setId)
                ? inactiveVersionIdsBySetId.get(setId)
                : new List<Id>();
            if (chosen != null) {
                if (setIdByVersionId.get(chosen) != setId) {
                    throw RLM_UtilsAuraErrors.handled('The version chosen for ' + labelFor(labelByDefId, defId)
                        + ' is not one of its inactive versions. Refresh and choose again.');
                }
                versionIdByDefId.put(defId, chosen);
            } else if (inactive.size() == 1) {
                versionIdByDefId.put(defId, inactive[0]);
            } else if (inactive.size() > 1) {
                throw RLM_UtilsAuraErrors.handled('Choose which version of ' + labelFor(labelByDefId, defId) + ' to activate.');
            }
        }
        return versionIdByDefId;
    }

    /**
     * The run-time re-check in ActivateQueueable, without querying: returns the labels of the
     * versions that may no longer be activated — gone, now active, or their set now has an
     * active version. setIdByVersionId holds only the versions still found.
     */
    @TestVisible
    private static List<String> findIneligibleChoices(
        Map<Id, String> labelByVersionId,
        Map<Id, Id> setIdByVersionId,
        Set<Id> activeVersionIds,
        Set<Id> setsWithActiveVersion
    ) {
        List<String> ineligible = new List<String>();
        for (Id versionId : labelByVersionId.keySet()) {
            Id setId = setIdByVersionId.get(versionId);
            if (setId == null || activeVersionIds.contains(versionId) || setsWithActiveVersion.contains(setId)) {
                ineligible.add(labelByVersionId.get(versionId));
            }
        }
        ineligible.sort();
        return ineligible;
    }

    private static String labelFor(Map<Id, String> labelByDefId, Id defId) {
        String label = labelByDefId == null ? null : labelByDefId.get(defId);
        return String.isBlank(label) ? 'the selected Expression Set' : label;
    }

    // Refuses, before anything is queued, an operation that one Composite request cannot carry.
    @TestVisible
    private static void assertWithinCompositeLimit(Integer subrequestCount) {
        if (subrequestCount > COMPOSITE_SUBREQUEST_LIMIT) {
            throw RLM_UtilsAuraErrors.handled('This selection needs ' + subrequestCount
                + ' changes, and one operation can make at most ' + COMPOSITE_SUBREQUEST_LIMIT
                + '. Select fewer Expression Sets.');
        }
    }

    @TestVisible
    private static void assertWithinConstraintLimit(Integer constraintVersionCount) {
        if (constraintVersionCount > CONSTRAINT_VERSION_LIMIT) {
            throw RLM_UtilsAuraErrors.handled('This selection switches ' + constraintVersionCount
                + ' constraint model versions, and one operation can switch at most '
                + CONSTRAINT_VERSION_LIMIT + '. Select fewer Constraint Expression Sets.');
        }
    }

    // The job's own check of both limits, made before its first callout so that a refusal
    // means nothing was changed.
    @TestVisible
    private static void assertSendable(Integer subrequestCount, Integer constraintVersionCount) {
        if (subrequestCount > COMPOSITE_SUBREQUEST_LIMIT || constraintVersionCount > CONSTRAINT_VERSION_LIMIT) {
            throw new OperationRefusedException('Nothing was changed. This operation now needs '
                + subrequestCount + ' changes (at most ' + COMPOSITE_SUBREQUEST_LIMIT + ') and '
                + constraintVersionCount + ' constraint model version switches (at most '
                + CONSTRAINT_VERSION_LIMIT + '). Refresh and select fewer Expression Sets.');
        }
    }

    @TestVisible
    private static String partialMessage(Integer switched, String verb, String rest, Exception cause) {
        return 'Operation partially applied: ' + switched
            + ' constraint model version(s) were ' + verb + ' before a step failed. ' + rest
            + ' Refresh to see current state. ' + cause.getMessage();
    }

    /**
     * Activates or deactivates one constraint model version through the constraint-version
     * resource, which compiles, validates and deploys the model (or removes it from the solver).
     * The resource answers a failed deploy with HTTP 200 and success: false.
     */
    @TestVisible
    private static void setConstraintVersionStatus(String baseUrl, String sessionId, Id expressionSetId, Id versionId, Boolean active) {
        HttpRequest req = new HttpRequest();
        req.setEndpoint(baseUrl + '/services/data/' + API_VERSION + '/industries/constraints/'
            + expressionSetId + '/versions/' + versionId);
        req.setMethod('PATCH');
        req.setHeader('Authorization', 'Bearer ' + sessionId);
        req.setHeader('Content-Type', 'application/json');
        req.setBody(JSON.serialize(new Map<String, Object>{ 'status' => active ? 'Active' : 'Inactive' }));
        req.setTimeout(120000);

        HttpResponse res = new Http().send(req);
        if (res.getStatusCode() != 200 && res.getStatusCode() != 204) {
            System.debug(LoggingLevel.FINE, 'Constraint version HTTP ' + res.getStatusCode() + ' body: ' + res.getBody());
            String concise = constraintErrorFromBody(res.getBody());
            throw new CalloutException('Constraint model status update failed: HTTP ' + res.getStatusCode()
                + (concise != null ? ' - ' + concise : ''));
        }
        assertConstraintStatusSucceeded(res.getBody());
    }

    @TestVisible
    private static void assertConstraintStatusSucceeded(String responseBody) {
        if (String.isBlank(responseBody)) {
            return;
        }
        Object parsed;
        try {
            parsed = JSON.deserializeUntyped(responseBody);
        } catch (Exception e) {
            throw new CalloutException('Constraint model status update returned a response that is not JSON.');
        }
        if (!(parsed instanceof Map<String, Object>)) {
            throw new CalloutException('Constraint model status update returned an unexpected response.');
        }
        Map<String, Object> body = (Map<String, Object>) parsed;
        if (body.get('success') == true) {
            return;
        }
        String concise = constraintErrorFromBody(responseBody);
        throw new CalloutException('Constraint model status update failed'
            + (concise != null ? ': ' + concise : '.'));
    }

    // The resource's errors arrive as { "errors": [ { "message": ... } ] } (or a bare list),
    // and a message can carry a server stack trace after its first line: keep the first line.
    @TestVisible
    private static String constraintErrorFromBody(String responseBody) {
        if (String.isBlank(responseBody)) return null;
        String concise = null;
        try {
            Object parsed = JSON.deserializeUntyped(responseBody);
            if (parsed instanceof Map<String, Object>) {
                Object errors = ((Map<String, Object>) parsed).get('errors');
                if (errors instanceof List<Object>) {
                    List<String> firstLines = new List<String>();
                    for (Object e : (List<Object>) errors) {
                        String m = e instanceof Map<String, Object>
                            ? String.valueOf(((Map<String, Object>) e).get('message'))
                            : String.valueOf(e);
                        if (String.isNotBlank(m) && m != 'null') {
                            firstLines.add(m.substringBefore('\n').trim());
                        }
                    }
                    concise = firstLines.isEmpty() ? null : String.join(firstLines, '; ');
                }
            }
            if (concise == null) {
                concise = conciseErrorFromBody(responseBody);
                if (concise != null) concise = concise.substringBefore('\n').trim();
            }
        } catch (Exception ignored) {
            // Non-JSON body: fall back to the HTTP status.
        }
        return concise == null ? null : concise.left(300);
    }

    private static Set<Id> getConstraintDefIds(List<Id> definitionIds) {
        Set<Id> constraintDefIds = new Set<Id>();
        for (ExpressionSet es : [
            SELECT ExpressionSetDefinitionId FROM ExpressionSet
            WHERE ExpressionSetDefinitionId IN :definitionIds
            AND UsageType = 'Constraint'
            WITH USER_MODE
        ]) {
            constraintDefIds.add(es.ExpressionSetDefinitionId);
        }
        return constraintDefIds;
    }

    private static Set<Id> getExpressionSetIds(List<Id> definitionIds) {
        Set<Id> setIds = new Set<Id>();
        for (ExpressionSet es : [
            SELECT Id FROM ExpressionSet WHERE ExpressionSetDefinitionId IN :definitionIds WITH USER_MODE
        ]) {
            setIds.add(es.Id);
        }
        return setIds;
    }

    private static Integer countActiveVersions(List<Id> definitionIds) {
        Set<Id> setIds = getExpressionSetIds(definitionIds);
        // Count distinct sets that have at least one active version, not the raw
        // number of active versions: a set can carry multiple active versions
        // (Rank resolves overlaps), so COUNT() would let extra active versions on
        // one set mask another requested set that has none — making activation
        // look complete when it is not (getActivateStatus). >0 still means "any
        // active version remains" for getDeactivateStatus.
        AggregateResult ar = [
            SELECT COUNT_DISTINCT(ExpressionSetId) activeSets
            FROM ExpressionSetVersion
            WHERE ExpressionSetId IN :setIds
            AND IsActive = true
            WITH USER_MODE
        ];
        return (Integer) ar.get('activeSets');
    }

    @TestVisible
    private static Map<String, Object> buildVersionPatch(Id versionId, Boolean setActive, Integer currentRank, Integer refIdx) {
        Map<String, Object> sub = new Map<String, Object>();
        sub.put('method', 'PATCH');
        sub.put('url', '/services/data/' + API_VERSION + '/sobjects/ExpressionSetVersion/' + versionId);
        sub.put('referenceId', (setActive ? 'activate_' : 'deactivate_') + refIdx);
        Map<String, Object> body = new Map<String, Object>{ 'IsActive' => setActive };
        if (setActive && currentRank == null) {
            body.put('Rank', 1);
        }
        sub.put('body', body);
        return sub;
    }

    @TestVisible
    private static Map<String, Object> buildJunctionDelete(Id junctionId, Integer refIdx) {
        return new Map<String, Object>{
            'method' => 'DELETE',
            'url' => '/services/data/' + API_VERSION + '/sobjects/ExpressionSetDefinitionContextDefinition/' + junctionId,
            'referenceId' => 'unlink_' + refIdx
        };
    }

    @TestVisible
    private static List<Object> buildDeactivateSubrequests(List<Id> activeVersionIds, List<Id> junctionIds) {
        List<Object> subrequests = new List<Object>();
        for (Integer i = 0; i < activeVersionIds.size(); i++) {
            subrequests.add(buildVersionPatch(activeVersionIds[i], false, null, i));
        }
        for (Integer i = 0; i < junctionIds.size(); i++) {
            subrequests.add(buildJunctionDelete(junctionIds[i], i));
        }
        return subrequests;
    }

    // Sends one operation as ONE allOrNone Composite request. The @AuraEnabled methods
    // already refuse a selection over the limit; this guard covers what changed between
    // the request and the job (say, versions activated meanwhile), so an operation is
    // never split into separately committed requests.
    @TestVisible
    private static void sendCompositeAtomic(String baseUrl, String sessionId, List<Object> subrequests) {
        if (subrequests.size() > COMPOSITE_SUBREQUEST_LIMIT) {
            throw new OperationRefusedException('Nothing was changed. This operation now needs '
                + subrequests.size() + ' changes, and one operation can make at most '
                + COMPOSITE_SUBREQUEST_LIMIT + '. Refresh and select fewer Expression Sets.');
        }
        sendComposite(baseUrl, sessionId, subrequests);
    }

    private static void sendComposite(String baseUrl, String sessionId, List<Object> subrequests) {
        Map<String, Object> compositeBody = new Map<String, Object>{
            'allOrNone' => true,
            'compositeRequest' => subrequests
        };

        HttpRequest req = new HttpRequest();
        req.setEndpoint(baseUrl + '/services/data/' + API_VERSION + '/composite');
        req.setMethod('POST');
        req.setHeader('Authorization', 'Bearer ' + sessionId);
        req.setHeader('Content-Type', 'application/json');
        req.setBody(JSON.serialize(compositeBody));
        req.setTimeout(120000);

        Http http = new Http();
        HttpResponse res = http.send(req);

        if (res.getStatusCode() != 200) {
            System.debug(LoggingLevel.FINE, 'Composite HTTP ' + res.getStatusCode() + ' body: ' + res.getBody());
            String concise = conciseErrorFromBody(res.getBody());
            throw new CalloutException('Composite request failed: HTTP ' + res.getStatusCode()
                + (concise != null ? ' - ' + concise : ''));
        }

        assertNoCompositeSubrequestFailures(res.getBody());
    }

    @TestVisible
    private static void assertNoCompositeSubrequestFailures(String responseBody) {
        Map<String, Object> result = (Map<String, Object>) JSON.deserializeUntyped(responseBody);
        List<Object> results = (List<Object>) result.get('compositeResponse');
        List<String> failures = new List<String>();
        for (Object r : results) {
            Map<String, Object> subResult = (Map<String, Object>) r;
            Integer httpStatusCode = (Integer) subResult.get('httpStatusCode');
            if (httpStatusCode >= 400) {
                // Full detail server-side; concise Salesforce message to the user.
                System.debug(LoggingLevel.FINE, 'Composite subrequest failure: ' + JSON.serialize(subResult));
                String concise = conciseCompositeErrors((List<Object>) subResult.get('body'));
                failures.add(concise != null ? concise : ('HTTP ' + httpStatusCode));
            }
        }
        if (!failures.isEmpty()) {
            throw new CalloutException('Composite subrequest(s) failed: ' + String.join(failures, '; '));
        }
    }

    // Extracts the human-readable Salesforce message(s) from a list of REST error
    // entries (each a { "message": ..., "errorCode": ... } map), so the surfaced
    // exception — and the sticky LWC banner it reaches via AsyncApexJob
    // ExtendedStatus — shows a concise message instead of serialized JSON. Full
    // response detail is written to the debug log at each call site.
    @TestVisible
    private static String conciseCompositeErrors(List<Object> errors) {
        if (errors == null) return null;
        List<String> msgs = new List<String>();
        for (Object e : errors) {
            if (e instanceof Map<String, Object>) {
                Object m = ((Map<String, Object>) e).get('message');
                if (m != null) msgs.add(String.valueOf(m));
            }
        }
        return msgs.isEmpty() ? null : String.join(msgs, '; ');
    }

    // Best-effort concise message from a raw REST error body (transport-level
    // Composite failures). Returns null on a shape it does not
    // recognise so the caller falls back to the HTTP status.
    @TestVisible
    private static String conciseErrorFromBody(String responseBody) {
        if (String.isBlank(responseBody)) return null;
        try {
            Object parsed = JSON.deserializeUntyped(responseBody);
            if (parsed instanceof List<Object>) {
                return conciseCompositeErrors((List<Object>) parsed);
            }
            if (parsed instanceof Map<String, Object>) {
                Map<String, Object> m = (Map<String, Object>) parsed;
                if (m.get('message') != null) return String.valueOf(m.get('message'));
                if (m.get('error_description') != null) return String.valueOf(m.get('error_description'));
            }
        } catch (Exception ignored) {
            // Non-JSON body (e.g. HTML) — fall back to the HTTP status.
        }
        return null;
    }

    @TestVisible
    private static String getApiSessionId() {
        if (Test.isRunningTest()) {
            return 'fake-session-id';
        }
        return Page.RLM_SessionId.getContent().toString().trim();
    }

    // --- DTOs ---

    public class ContextDefinitionWrapper {
        @AuraEnabled public Id id;
        @AuraEnabled public String developerName;
        @AuraEnabled public String label;
        @AuraEnabled public Integer expressionSetCount;

        public ContextDefinitionWrapper(Id id, String developerName, String label, Integer expressionSetCount) {
            this.id = id;
            this.developerName = developerName;
            this.label = label;
            this.expressionSetCount = expressionSetCount;
        }
    }

    public class JobStatus {
        @AuraEnabled public String state;
        @AuraEnabled public String message;

        public JobStatus(String state, String message) {
            this.state = state;
            this.message = message;
        }
    }

    public class ExpressionSetInfo {
        @AuraEnabled public Id definitionId;
        @AuraEnabled public Id expressionSetId;
        @AuraEnabled public String developerName;
        @AuraEnabled public String label;
        @AuraEnabled public String usageType;
        @AuraEnabled public Boolean hasActiveVersion;
        @AuraEnabled public Boolean isLinked;
        @AuraEnabled public Id latestVersionId;
        @AuraEnabled public Integer latestVersionNumber;
        @AuraEnabled public List<VersionInfo> versions;
        // Inactive versions, ascending by number: what activation may choose from.
        @AuraEnabled public List<VersionInfo> inactiveVersions;
        // Active version numbers, ascending (a set can carry several; Rank decides
        // which runs). activeVersionNumber/activeVersionId are the highest-numbered one.
        @AuraEnabled public List<Integer> activeVersionNumbers;
        @AuraEnabled public Integer activeVersionNumber;
        @AuraEnabled public Id activeVersionId;

        public ExpressionSetInfo(ExpressionSetDefinition def, Id esId, String usageType, ExpressionSetVersion latestVersion, Boolean hasActive, Boolean isLinked) {
            this.definitionId = def.Id;
            this.expressionSetId = esId;
            this.developerName = def.DeveloperName;
            this.label = def.MasterLabel;
            this.usageType = usageType;
            this.hasActiveVersion = hasActive;
            this.isLinked = isLinked;
            this.versions = new List<VersionInfo>();
            this.inactiveVersions = new List<VersionInfo>();
            this.activeVersionNumbers = new List<Integer>();
            if (latestVersion != null) {
                this.latestVersionId = latestVersion.Id;
                this.latestVersionNumber = latestVersion.VersionNumber;
                this.versions.add(new VersionInfo(latestVersion));
            }
        }

        // versionsAscending: every version of this row's set, ascending by VersionNumber.
        public void addVersionDetail(List<ExpressionSetVersion> versionsAscending) {
            for (ExpressionSetVersion v : versionsAscending) {
                if (v.IsActive == true) {
                    this.activeVersionNumbers.add(v.VersionNumber);
                    this.activeVersionNumber = v.VersionNumber;
                    this.activeVersionId = v.Id;
                } else {
                    this.inactiveVersions.add(new VersionInfo(v));
                }
            }
        }
    }

    public class VersionInfo {
        @AuraEnabled public Id versionId;
        @AuraEnabled public Integer versionNumber;

        public VersionInfo(ExpressionSetVersion v) {
            this.versionId = v.Id;
            this.versionNumber = v.VersionNumber;
        }
    }
}
