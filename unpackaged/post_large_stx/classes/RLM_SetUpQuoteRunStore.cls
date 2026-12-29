/**
 * Reads and writes Set Up Quote run rows (RLM_Setup_Quote_Run__c) and the platform's async-work
 * records a run waits on. The quote export (RLM_QuoteExportService) keeps its own rows, Mode
 * EXPORT, on the same object and writes them itself. Every query and write names system mode,
 * because the permission set grants the row read only and the platform's tracker and error
 * records are not readable by a seller.
 *
 * A caller reaches a quote's data only after requireEditAccess has confirmed, in this
 * transaction and as the running user, that the quote may be edited; every method that reads
 * the quote or its records, or changes a run, checks that. The two cleanup methods act only on
 * the running user's own finished rows, and hasActiveRun reads only run rows; none touches
 * quote data or needs the check. A run row is
 * read and written only by the user who created it. A finished row (Completed or Failed) is never rewritten. Readers return counts,
 * flags and picklist values, never the platform's error text.
 */
public without sharing class RLM_SetUpQuoteRunStore {
    public class StoreException extends Exception {}

    public static final String QUEUED = 'Queued';
    public static final String WAITING = 'Waiting';
    public static final String COMPLETED = 'Completed';
    public static final String FAILED = 'Failed';
    public static final String ACTIVE_RUN_MESSAGE =
        'Another run on this quote is still in progress. Wait for it to finish, then start again.';
    public static final Set<String> ACTIVE_STATUSES = new Set<String>{ QUEUED, WAITING };

    /** A run no one has touched for this long no longer blocks a new run on its quote. */
    private static final Integer ACTIVE_STALE_MINUTES = 120;
    private static final Set<String> TERMINAL_TRACKER_SUCCESS = new Set<String>{ 'Completed', 'Complete', 'Succeeded', 'Success' };
    private static final Set<String> TERMINAL_TRACKER_FAILURE = new Set<String>{
        'Failed', 'Failure', 'Error', 'Canceled', 'Cancelled', 'CompletedWithFailures'
    };
    /** Calculation statuses that end a save with lines missing; neither name contains "fail". */
    private static final Set<String> PARTIAL_SAVE_CALCULATION = new Set<String>{
        'QuoteRequestPartiallySaved', 'PartialSaveSuccess'
    };
    private static final List<String> PST_JOB_TYPES = new List<String>{ 'PSTBaseJob', 'PSTConfig', 'PSTPrice', 'PSTPersist' };

    /** Quotes whose edit access this transaction has confirmed for the running user; filled only by requireEditAccess. */
    @TestVisible private static Set<Id> checkedQuotes = new Set<Id>();
    /** Test seams: stand in for the quote's Large Deal flag and calculation status, which a test cannot drive. */
    @TestVisible private static Boolean largeDealOverride;
    @TestVisible private static String calculationStatusOverride;

    /** What the platform's records say about a quote's save: counts and flags only. */
    public class Settlement {
        public Integer lineCount = 0;
        public Integer groupCount = 0;
        public Integer trackerCount = 0;
        public Integer pendingCount = 0;
        public Integer failedCount = 0;
        public Integer errorCount = 0;
        public Boolean calculationUnsettled = false;
        public Boolean calculationFailed = false;
        public Boolean largeDeal = false;
        public String calculationStatus;
        public Datetime latestActivityAt;
    }

    /**
     * Confirms, as the running user, that the quote may be edited, and only then records it
     * as checked. This is the only code that fills checkedQuotes.
     */
    public static void requireEditAccess(Id quoteId) {
        if (quoteId == null || quoteId.getSObjectType() != Quote.SObjectType) {
            throw new RLM_FavoriteService.FavoriteConfigurationException('A valid quote Id is required.');
        }
        if (checkedQuotes.contains(quoteId)) {
            return;
        }
        RLM_FavoriteService.assertCanEdit(quoteId);
        checkedQuotes.add(quoteId);
    }

    private static void requireChecked(Id quoteId) {
        if (quoteId == null || !checkedQuotes.contains(quoteId)) {
            throw new StoreException('A run was reached for a quote whose edit access was not checked.');
        }
    }

    private static Id parseId(String value) {
        try {
            return String.isBlank(value) ? null : (Id) value;
        } catch (Exception e) {
            return null;
        }
    }

    /**
     * Creates a Queued run for the quote, or refuses when another run on it is still active.
     * The quote row is locked first, so two requests cannot both pass the check.
     */
    public static RLM_Setup_Quote_Run__c createRun(
        Id quoteId,
        String mode,
        Integer expectedLineCount,
        String stateJson,
        String payloadVersionId
    ) {
        requireChecked(quoteId);
        String quoteIdText = String.valueOf(quoteId);
        List<Quote> locked = [SELECT Id FROM Quote WHERE Id = :quoteId WITH SYSTEM_MODE LIMIT 1 FOR UPDATE];
        if (locked.isEmpty()) {
            throw new RLM_FavoriteService.FavoriteConfigurationException('A valid quote Id is required.');
        }
        if (hasActiveRun(quoteId)) {
            throw new RLM_FavoriteService.FavoriteConfigurationException(ACTIVE_RUN_MESSAGE);
        }
        RLM_Setup_Quote_Run__c run = new RLM_Setup_Quote_Run__c(
            RLM_Quote_Id__c = quoteIdText,
            RLM_Mode__c = mode,
            RLM_Status__c = QUEUED,
            RLM_Current_Batch__c = 0,
            RLM_Expected_Line_Count__c = expectedLineCount,
            RLM_Persisted_Line_Count__c = 0,
            RLM_Started_At__c = Datetime.now(),
            RLM_State_JSON__c = stateJson,
            RLM_Payload_Content_Version_Id__c = payloadVersionId
        );
        insert as system run;
        return run;
    }

    /**
     * True when a Set Up Quote run on the quote is Queued or Waiting and moved in the last two
     * hours, whoever started it. It reads run rows only, never quote data, so it needs no edit
     * check: the quote export, which only reads the quote, calls it to refuse while lines are
     * still being added.
     */
    public static Boolean hasActiveRun(Id quoteId) {
        String quoteIdText = String.valueOf(quoteId);
        Datetime cutoff = Datetime.now().addMinutes(-ACTIVE_STALE_MINUTES);
        Set<String> active = ACTIVE_STATUSES;
        return [
            SELECT COUNT()
            FROM RLM_Setup_Quote_Run__c
            WHERE RLM_Quote_Id__c = :quoteIdText AND RLM_Status__c IN :active AND LastModifiedDate > :cutoff
            WITH SYSTEM_MODE
        ] > 0;
    }

    /**
     * Returns the run when the running user created it and may edit its quote, else null.
     * With lockRow the row is locked until the transaction ends.
     */
    public static RLM_Setup_Quote_Run__c loadRun(Id runId, Boolean lockRow) {
        if (runId == null) {
            return null;
        }
        Id userId = UserInfo.getUserId();
        List<RLM_Setup_Quote_Run__c> rows = lockRow == true
            ? [
                SELECT Id, RLM_Quote_Id__c, RLM_Mode__c, RLM_Status__c, RLM_Current_Batch__c, RLM_Expected_Line_Count__c,
                    RLM_Persisted_Line_Count__c, RLM_Last_Error__c, RLM_State_JSON__c,
                    RLM_Started_At__c, RLM_Completed_At__c, RLM_Payload_Content_Version_Id__c, LastModifiedDate
                FROM RLM_Setup_Quote_Run__c
                WHERE Id = :runId AND CreatedById = :userId
                WITH SYSTEM_MODE
                LIMIT 1
                FOR UPDATE
            ]
            : [
                SELECT Id, RLM_Quote_Id__c, RLM_Mode__c, RLM_Status__c, RLM_Current_Batch__c, RLM_Expected_Line_Count__c,
                    RLM_Persisted_Line_Count__c, RLM_Last_Error__c, RLM_State_JSON__c,
                    RLM_Started_At__c, RLM_Completed_At__c, RLM_Payload_Content_Version_Id__c, LastModifiedDate
                FROM RLM_Setup_Quote_Run__c
                WHERE Id = :runId AND CreatedById = :userId
                WITH SYSTEM_MODE
                LIMIT 1
            ];
        if (rows.isEmpty()) {
            return null;
        }
        // Throws when the user can no longer edit the quote: the row is then not returned.
        requireEditAccess(parseId(rows[0].RLM_Quote_Id__c));
        return rows[0];
    }

    /**
     * Writes the run's progress, only while its stored row is still in fromStatus at fromBatch
     * and not finished, so a request that lost a race writes nothing. Returns true when it wrote.
     * Only the progress fields are written; the quote, mode and creator never change.
     */
    public static Boolean saveRun(RLM_Setup_Quote_Run__c run, String fromStatus, Integer fromBatch) {
        if (run == null || run.Id == null) {
            return false;
        }
        Id userId = UserInfo.getUserId();
        Id runId = run.Id;
        List<RLM_Setup_Quote_Run__c> current = [
            SELECT Id, RLM_Quote_Id__c, RLM_Status__c, RLM_Current_Batch__c
            FROM RLM_Setup_Quote_Run__c
            WHERE Id = :runId AND CreatedById = :userId
            WITH SYSTEM_MODE
            LIMIT 1
            FOR UPDATE
        ];
        if (current.isEmpty()) {
            return false;
        }
        requireChecked(parseId(current[0].RLM_Quote_Id__c));
        String stored = current[0].RLM_Status__c;
        if (stored == COMPLETED || stored == FAILED || stored != fromStatus) {
            return false;
        }
        if (fromBatch != null && (current[0].RLM_Current_Batch__c == null ? 0 : current[0].RLM_Current_Batch__c.intValue()) != fromBatch) {
            return false;
        }
        update as system new RLM_Setup_Quote_Run__c(
            Id = runId,
            RLM_Status__c = run.RLM_Status__c,
            RLM_Current_Batch__c = run.RLM_Current_Batch__c,
            RLM_Expected_Line_Count__c = run.RLM_Expected_Line_Count__c,
            RLM_Persisted_Line_Count__c = run.RLM_Persisted_Line_Count__c,
            RLM_Last_Error__c = run.RLM_Last_Error__c,
            RLM_State_JSON__c = run.RLM_State_JSON__c,
            RLM_Completed_At__c = run.RLM_Completed_At__c,
            RLM_Payload_Content_Version_Id__c = run.RLM_Payload_Content_Version_Id__c
        );
        return true;
    }

    /** The running user's own finished runs that still point at a stored payload. */
    public static List<RLM_Setup_Quote_Run__c> finishedRunsWithPayload(Integer maxRows) {
        Id userId = UserInfo.getUserId();
        return [
            SELECT Id, RLM_Payload_Content_Version_Id__c
            FROM RLM_Setup_Quote_Run__c
            WHERE CreatedById = :userId
            AND RLM_Status__c IN ('Completed', 'Failed')
            AND RLM_Payload_Content_Version_Id__c != null
            WITH SYSTEM_MODE
            LIMIT :maxRows
        ];
    }

    /** Clears the payload pointer of the running user's own finished runs among the Ids. */
    public static void clearPayloadPointers(Set<Id> runIds) {
        if (runIds == null || runIds.isEmpty()) {
            return;
        }
        Id userId = UserInfo.getUserId();
        List<RLM_Setup_Quote_Run__c> rows = [
            SELECT Id
            FROM RLM_Setup_Quote_Run__c
            WHERE Id IN :runIds AND CreatedById = :userId AND RLM_Status__c IN ('Completed', 'Failed')
            WITH SYSTEM_MODE
        ];
        for (RLM_Setup_Quote_Run__c row : rows) {
            row.RLM_Payload_Content_Version_Id__c = null;
        }
        update as system rows;
    }

    /** Whether the quote is a Large Deal. Read in system mode, so a seller needs no field grant; returns a flag only. */
    public static Boolean isLargeDeal(Id quoteId) {
        requireChecked(quoteId);
        if (largeDealOverride != null) {
            return largeDealOverride;
        }
        if (!Schema.SObjectType.Quote.fields.getMap().containsKey('islargedeal')) {
            return false;
        }
        List<Quote> rows = Database.queryWithBinds(
            'SELECT IsLargeDeal FROM Quote WHERE Id = :quoteId LIMIT 1',
            new Map<String, Object>{ 'quoteId' => quoteId },
            AccessLevel.SYSTEM_MODE
        );
        return !rows.isEmpty() && rows[0].get('IsLargeDeal') == true;
    }

    /**
     * Reads what the platform's records say about the quote's save since `since`: its status,
     * line and group counts, the async work it started (and, with includeUnscopedPst, the
     * Place Sales Transaction jobs the running user started since then that name no record)
     * and the errors it logged. A job that names no record may be another of the user's
     * transactions, so it can only make the run wait, never fail it. Returns counts and flags only.
     */
    public static Settlement readSettlement(Id quoteId, Datetime since, Boolean includeUnscopedPst) {
        requireChecked(quoteId);
        Settlement result = new Settlement();
        Boolean hasLargeDealField = Schema.SObjectType.Quote.fields.getMap().containsKey('islargedeal');
        String quoteSoql = 'SELECT CalculationStatus, LineGroupCount' + (hasLargeDealField ? ', IsLargeDeal' : '')
            + ' FROM Quote WHERE Id = :quoteId LIMIT 1';
        List<Quote> quotes = Database.queryWithBinds(
            quoteSoql, new Map<String, Object>{ 'quoteId' => quoteId }, AccessLevel.SYSTEM_MODE
        );
        if (quotes.isEmpty()) {
            throw new StoreException('The quote is no longer available.');
        }
        Quote quote = quotes[0];
        result.calculationStatus = calculationStatusOverride != null
            ? calculationStatusOverride
            : String.valueOf(quote.get('CalculationStatus'));
        result.groupCount = quote.get('LineGroupCount') == null ? 0 : Integer.valueOf(quote.get('LineGroupCount'));
        result.largeDeal = largeDealOverride != null ? largeDealOverride : (hasLargeDealField && quote.get('IsLargeDeal') == true);
        result.calculationUnsettled = isCalculationUnsettled(result.calculationStatus);
        result.calculationFailed = isCalculationFailed(result.calculationStatus);
        result.lineCount = [SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :quoteId WITH SYSTEM_MODE];

        Datetime floorTime = since == null ? Datetime.now().addHours(-1) : since.addSeconds(-5);
        Id userId = UserInfo.getUserId();
        List<AsyncOperationTracker> trackers = includeUnscopedPst == true
            ? [
                SELECT Status, LastModifiedDate, ReferenceEntityId
                FROM AsyncOperationTracker
                WHERE CreatedDate >= :floorTime
                AND (
                    ReferenceEntityId = :quoteId
                    OR (ReferenceEntityId = null AND CreatedById = :userId AND JobType IN :PST_JOB_TYPES)
                )
                WITH SYSTEM_MODE
                LIMIT 2000
            ]
            : [
                SELECT Status, LastModifiedDate, ReferenceEntityId
                FROM AsyncOperationTracker
                WHERE CreatedDate >= :floorTime AND ReferenceEntityId = :quoteId
                WITH SYSTEM_MODE
                LIMIT 2000
            ];
        result.trackerCount = trackers.size();
        for (AsyncOperationTracker tracker : trackers) {
            if (TERMINAL_TRACKER_FAILURE.contains(tracker.Status)) {
                if (tracker.ReferenceEntityId == quoteId) {
                    result.failedCount++;
                }
            } else if (!TERMINAL_TRACKER_SUCCESS.contains(tracker.Status)) {
                result.pendingCount++;
            }
            if (result.latestActivityAt == null || tracker.LastModifiedDate > result.latestActivityAt) {
                result.latestActivityAt = tracker.LastModifiedDate;
            }
        }
        List<RevenueTransactionErrorLog> errors = [
            SELECT ErrorCode
            FROM RevenueTransactionErrorLog
            WHERE (PrimaryRecordId = :quoteId OR PrimaryRecord2Id = :quoteId) AND CreatedDate >= :floorTime
            WITH SYSTEM_MODE
            ORDER BY CreatedDate DESC
            LIMIT 20
        ];
        result.errorCount = errors.size();
        return result;
    }

    /** A calculation still running: queued, in progress, waiting, or saving (the rule the Robot quote poller uses). */
    public static Boolean isCalculationUnsettled(String calculationStatus) {
        return calculationStatus != null
            && (calculationStatus.contains('Queued') || calculationStatus.endsWith('InProgress')
                || calculationStatus.endsWith('InProcess') || calculationStatus.endsWith('Waiting')
                || calculationStatus == 'Saving');
    }

    /** A failed or partly saved calculation: any status naming a failure, or a partial save. */
    public static Boolean isCalculationFailed(String calculationStatus) {
        return calculationStatus != null
            && (calculationStatus.toLowerCase().contains('fail') || PARTIAL_SAVE_CALCULATION.contains(calculationStatus));
    }
}
