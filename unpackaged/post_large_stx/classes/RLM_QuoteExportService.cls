public with sharing class RLM_QuoteExportService {
    private static final String MODE_EXPORT = 'EXPORT';
    private static final String STATUS_QUEUED = 'ExportQueued';
    private static final String STATUS_GENERATING = 'ExportGenerating';
    private static final String STATUS_COMPLETED = 'Completed';
    private static final String STATUS_FAILED = 'Failed';
    private static final Integer MAX_PHYSICAL_LINES = 15000;
    private static final Integer MAX_CSV_CHARACTERS = 3000000;
    private static final String CSV_HEADER =
        'Group 1,Group 2,Group 3,Group 4,Group 5,Bundle Product,Product,' +
        'Selling Model Type,Pricing Term,Pricing Term Unit,Quantity,Pricing Term Count';
    // Rows the job reads besides the groups, lines, products, candidates and entries:
    // the run, the quote twice, two snapshots, the quote's currency, two counts and the
    // file, about 15 in all. Kept well above that.
    private static final Integer FIXED_JOB_QUERY_ROWS = 50;
    private static final String TOO_LARGE_MESSAGE =
        'This quote is too large to export in one file: the export would read more ' +
        'records than one background job may. A quote with fewer distinct products, ' +
        'price book entries or groups fits.';
    @TestVisible
    private static Integer queryRowLimitOverride;

    public class QuoteExportException extends Exception {}

    public class Snapshot {
        public Datetime quoteLastModified;
        public Integer groupCount;
        public Datetime groupLastModified;
        public Integer physicalLineCount;
        public Integer rootLineCount;
        public Datetime lineLastModified;
    }

    public class ExportSummary {
        public String quoteId;
        public String quoteLabel;
        public String calculationStatus;
        public Integer physicalLineCount;
        public Integer exportedRootCount;
        public Integer omittedGeneratedChildCount;
        public Integer groupCount;
        public Integer emptyGroupCount;
        public Integer bundleRootCount;
        public Integer standaloneRootCount;
        public Integer oneTimeRootCount;
        public Integer evergreenRootCount;
        public Integer termDefinedRootCount;
        public List<String> warnings = new List<String>();
    }

    public class ExportState {
        public Snapshot snapshot;
        public ExportSummary summary;
        public String asyncJobId;
        public String fileName;
        public String contentDocumentId;
        public String contentVersionId;
    }

    private class ProductResolution {
        public String identifier;
        public Boolean isBundle;
        public String sellingModelType;
        public String pricingTerm;
        public String pricingTermUnit;
    }

    @AuraEnabled
    public static String startExport(String quoteId) {
        Savepoint startSavepoint;
        try {
            Id parsedQuoteId = parseId(quoteId);
            Quote quoteRow = loadQuote(parsedQuoteId);
            if (RLM_SetUpQuoteRunStore.isCalculationUnsettled(quoteRow.CalculationStatus)) {
                throw new QuoteExportException(
                    'This quote is still calculating. Export it once the calculation finishes.'
                );
            }
            if (RLM_SetUpQuoteRunStore.hasActiveRun(parsedQuoteId)) {
                throw new QuoteExportException(
                    'A Set Up Quote run on this quote is still adding lines. Export it once the run finishes.'
                );
            }
            Snapshot snapshot = captureSnapshot(parsedQuoteId, quoteRow, true);
            if (snapshot.physicalLineCount == 0 || snapshot.rootLineCount == 0) {
                throw new QuoteExportException(
                    'This quote has no product roots to export.'
                );
            }
            if (snapshot.physicalLineCount > MAX_PHYSICAL_LINES) {
                throw new QuoteExportException(
                    'The quote export supports at most 15,000 quote lines.'
                );
            }
            if (
                minimumJobQueryRows(
                    snapshot.groupCount,
                    snapshot.physicalLineCount,
                    countDistinctRootProducts(parsedQuoteId)
                ) > queryRowLimit()
            ) {
                throw new QuoteExportException(TOO_LARGE_MESSAGE);
            }

            ExportState state = new ExportState();
            state.snapshot = snapshot;
            state.summary = buildBaselineSummary(quoteRow, snapshot);

            startSavepoint = Database.setSavepoint();
            RLM_Setup_Quote_Run__c run = new RLM_Setup_Quote_Run__c(
                RLM_Quote_Id__c = String.valueOf(parsedQuoteId),
                RLM_Mode__c = MODE_EXPORT,
                RLM_Status__c = STATUS_QUEUED,
                RLM_State_JSON__c = JSON.serialize(state),
                RLM_Expected_Line_Count__c = snapshot.rootLineCount,
                RLM_Persisted_Line_Count__c = 0,
                RLM_Current_Batch__c = 0,
                RLM_Started_At__c = System.now()
            );
            insert as system run;
            Id asyncJobId = System.enqueueJob(new ExportQueueable(run.Id));
            state.asyncJobId = String.valueOf(asyncJobId);
            run.RLM_State_JSON__c = JSON.serialize(state);
            update as system run;
            return envelope(run, state);
        } catch (Exception e) {
            if (startSavepoint != null) {
                Database.rollback(startSavepoint);
            }
            return errorEnvelope(
                userMessage(e, 'The export could not start. Review the quote and try again.')
            );
        }
    }

    @AuraEnabled
    public static String getExportStatus(String runId) {
        try {
            Id parsedRunId = parseId(runId);
            // System mode: the permission set grants a seller read on status and last error
            // only, not on the state field; the CreatedById filter keeps it to the user's run.
            List<RLM_Setup_Quote_Run__c> runs = [
                SELECT Id, RLM_Quote_Id__c, RLM_Mode__c, RLM_Status__c,
                    RLM_State_JSON__c,
                    RLM_Last_Error__c, RLM_Started_At__c, RLM_Completed_At__c
                FROM RLM_Setup_Quote_Run__c
                WHERE Id = :parsedRunId
                AND RLM_Mode__c = :MODE_EXPORT
                AND CreatedById = :UserInfo.getUserId()
                WITH SYSTEM_MODE
                LIMIT 1
            ];
            if (runs.isEmpty()) {
                throw new QuoteExportException(
                    'This export request is unavailable or belongs to another user.'
                );
            }
            RLM_Setup_Quote_Run__c run = runs[0];
            ExportState state = readState(run);
            if (
                run.RLM_Status__c != STATUS_COMPLETED &&
                run.RLM_Status__c != STATUS_FAILED &&
                String.isNotBlank(state.asyncJobId)
            ) {
                reconcileStoppedJob(run, state);
            }
            return envelope(run, state);
        } catch (Exception e) {
            return errorEnvelope(
                userMessage(e, 'The export status could not be read. Try again.')
            );
        }
    }

    public class ExportQueueable implements Queueable {
        private final Id runId;

        public ExportQueueable(Id runId) {
            this.runId = runId;
        }

        public void execute(QueueableContext context) {
            generateExport(runId);
        }
    }

    @TestVisible
    private static void generateExport(Id runId) {
        Savepoint generationSavepoint;
        try {
            RLM_Setup_Quote_Run__c run = loadRun(runId);
            ExportState state = readState(run);
            run.RLM_Status__c = STATUS_GENERATING;
            update as system run;
            generationSavepoint = Database.setSavepoint();

            Id quoteId = parseId(run.RLM_Quote_Id__c);
            Quote quoteRow = loadQuote(quoteId);
            assertSnapshotUnchanged(
                state.snapshot,
                captureSnapshot(quoteId, quoteRow, false)
            );
            String csv = buildCsv(quoteRow, state.summary);
            assertSnapshotUnchanged(
                state.snapshot,
                captureSnapshot(quoteId, loadQuote(quoteId), false)
            );

            String fileName = exportFileName(quoteRow);
            ContentVersion versionRow = new ContentVersion(
                Title = fileName.substring(0, fileName.length() - 4),
                PathOnClient = fileName,
                Description = 'Quote export of the quote\'s product roots.',
                VersionData = Blob.valueOf(csv)
            );
            insert as user versionRow;
            versionRow = [
                SELECT Id, ContentDocumentId
                FROM ContentVersion
                WHERE Id = :versionRow.Id
                WITH USER_MODE
                LIMIT 1
            ];
            insert as user new ContentDocumentLink(
                ContentDocumentId = versionRow.ContentDocumentId,
                LinkedEntityId = quoteId,
                ShareType = 'V',
                Visibility = 'AllUsers'
            );

            state.fileName = fileName;
            state.contentDocumentId = String.valueOf(versionRow.ContentDocumentId);
            state.contentVersionId = String.valueOf(versionRow.Id);
            run = new RLM_Setup_Quote_Run__c(
                Id = runId,
                RLM_Status__c = STATUS_COMPLETED,
                RLM_State_JSON__c = JSON.serialize(state),
                RLM_Persisted_Line_Count__c = state.summary.exportedRootCount,
                RLM_Completed_At__c = System.now(),
                RLM_Last_Error__c = null
            );
            update as system run;
        } catch (Exception e) {
            if (generationSavepoint != null) {
                Database.rollback(generationSavepoint);
            }
            String safeMessage = e instanceof QuoteExportException
                ? operatorMessage(e)
                : 'Export failed before a file was created. Review the quote and try again.';
            System.debug(
                LoggingLevel.ERROR,
                'RLM_QuoteExportService failed: ' + operatorMessage(e)
            );
            try {
                update as system new RLM_Setup_Quote_Run__c(
                    Id = runId,
                    RLM_Status__c = STATUS_FAILED,
                    RLM_Last_Error__c = safeMessage.left(32768),
                    RLM_Completed_At__c = System.now()
                );
            } catch (Exception statusError) {
                System.debug(
                    LoggingLevel.ERROR,
                    'RLM_QuoteExportService could not record failure: ' +
                    operatorMessage(statusError)
                );
            }
        }
    }

    private static String buildCsv(Quote quoteRow, ExportSummary summary) {
        List<QuoteLineGroup> groups = [
            SELECT Id, Name, ParentQuoteLineGroupId, SortOrder, CreatedDate
            FROM QuoteLineGroup
            WHERE QuoteId = :quoteRow.Id
            WITH USER_MODE
            ORDER BY ParentQuoteLineGroupId NULLS FIRST,
                SortOrder NULLS LAST, CreatedDate, Id
        ];
        Map<Id, QuoteLineGroup> groupById =
            new Map<Id, QuoteLineGroup>(groups);
        Map<Id, List<Id>> groupChildren = new Map<Id, List<Id>>();
        List<Id> rootGroupIds = new List<Id>();
        Map<String, Id> normalizedSibling = new Map<String, Id>();
        for (QuoteLineGroup groupRow : groups) {
            validateCsvIdentity(groupRow.Name, 'Group name');
            Id parentId = groupRow.ParentQuoteLineGroupId;
            if (parentId == null) {
                rootGroupIds.add(groupRow.Id);
            } else {
                if (!groupById.containsKey(parentId)) {
                    throw new QuoteExportException(
                        'A quote group has a missing parent.'
                    );
                }
                if (!groupChildren.containsKey(parentId)) {
                    groupChildren.put(parentId, new List<Id>());
                }
                groupChildren.get(parentId).add(groupRow.Id);
            }
            String siblingKey =
                String.valueOf(parentId) + '|' + normalizeGroupName(groupRow.Name);
            if (
                normalizedSibling.containsKey(siblingKey) &&
                normalizedSibling.get(siblingKey) != groupRow.Id
            ) {
                throw new QuoteExportException(
                    'Two sibling groups collapse to the same CSV path when spaces and letter case are ignored.'
                );
            }
            normalizedSibling.put(siblingKey, groupRow.Id);
        }

        Map<Id, List<String>> pathByGroupId = new Map<Id, List<String>>();
        for (QuoteLineGroup groupRow : groups) {
            resolveGroupPath(
                groupRow.Id,
                groupById,
                pathByGroupId,
                new Set<Id>()
            );
        }

        Map<Id, Id> parentByLineId = new Map<Id, Id>();
        Set<Id> rootLineIds = new Set<Id>();
        Set<Id> rootProductIds = new Set<Id>();
        Set<Id> rootPricebookEntryIds = new Set<Id>();
        Map<Id, Integer> descendantCountByRoot = new Map<Id, Integer>();
        // One read of every line: the roots come out in file order, and the job's
        // record budget counts the lines once.
        List<QuoteLineItem> orderedRootLines = new List<QuoteLineItem>();
        for (QuoteLineItem lineRow : [
            SELECT Id, ParentQuoteLineItemId, Product2Id, PricebookEntryId,
                Quantity, QuoteLineGroupId, PricingTermCount
            FROM QuoteLineItem
            WHERE QuoteId = :quoteRow.Id
            WITH USER_MODE
            ORDER BY QuoteLineGroupId NULLS FIRST,
                SortOrder NULLS LAST, CreatedDate, Id
            LIMIT 15001
        ]) {
            parentByLineId.put(lineRow.Id, lineRow.ParentQuoteLineItemId);
            if (lineRow.ParentQuoteLineItemId == null) {
                orderedRootLines.add(lineRow);
                rootLineIds.add(lineRow.Id);
                rootProductIds.add(lineRow.Product2Id);
                rootPricebookEntryIds.add(lineRow.PricebookEntryId);
                descendantCountByRoot.put(lineRow.Id, 0);
            }
        }
        if (parentByLineId.size() > MAX_PHYSICAL_LINES) {
            throw new QuoteExportException(
                'The quote export supports at most 15,000 quote lines.'
            );
        }
        if (
            parentByLineId.size() != summary.physicalLineCount ||
            rootLineIds.size() != summary.exportedRootCount
        ) {
            throw new QuoteExportException(
                'Quote changed—review and export again.'
            );
        }
        for (Id lineId : parentByLineId.keySet()) {
            if (parentByLineId.get(lineId) == null) continue;
            Id rootId = resolveRootLine(
                lineId,
                parentByLineId,
                rootLineIds,
                new Set<Id>()
            );
            descendantCountByRoot.put(
                rootId,
                descendantCountByRoot.get(rootId) + 1
            );
        }

        Map<Id, ProductResolution> productResolutionByPbeId =
            loadProductResolutions(
                rootProductIds,
                rootPricebookEntryIds,
                quoteRow
            );
        Map<Id, List<String>> rowsByGroupId = new Map<Id, List<String>>();
        List<String> ungroupedRows = new List<String>();
        Integer bundleRoots = 0;
        Integer standaloneRoots = 0;
        Integer oneTimeRoots = 0;
        Integer evergreenRoots = 0;
        Integer termDefinedRoots = 0;

        for (QuoteLineItem rootLine : orderedRootLines) {
            if (!isPositiveQuantity(rootLine.Quantity)) {
                throw new QuoteExportException(
                    'Every exported root quantity must be a positive number.'
                );
            }
            ProductResolution resolution =
                productResolutionByPbeId.get(rootLine.PricebookEntryId);
            if (resolution == null) {
                throw new QuoteExportException(
                    'A quote line would resolve to a different active Price Book Entry during CSV import.'
                );
            }
            Integer descendantCount = descendantCountByRoot.get(rootLine.Id);
            if (descendantCount > 0 && !resolution.isBundle) {
                throw new QuoteExportException(
                    'A non-bundle root has generated descendants, so its topology cannot be exported safely.'
                );
            }
            List<String> path = rootLine.QuoteLineGroupId == null
                ? new List<String>()
                : pathByGroupId.get(rootLine.QuoteLineGroupId);
            if (rootLine.QuoteLineGroupId != null) {
                if (path == null) {
                    throw new QuoteExportException(
                        'A quote line references a missing group.'
                    );
                }
                if (groupChildren.containsKey(rootLine.QuoteLineGroupId)) {
                    throw new QuoteExportException(
                        'CSV import cannot place a product directly in a group that also has child groups.'
                    );
                }
            }
            String row = csvRow(
                path,
                resolution.isBundle ? resolution.identifier : null,
                resolution.isBundle ? null : resolution.identifier,
                resolution.sellingModelType,
                resolution.pricingTerm,
                resolution.pricingTermUnit,
                formatDecimal(rootLine.Quantity),
                lengthCell(resolution.sellingModelType, resolution.pricingTermUnit, rootLine.PricingTermCount)
            );
            if (rootLine.QuoteLineGroupId == null) {
                ungroupedRows.add(row);
            } else {
                if (!rowsByGroupId.containsKey(rootLine.QuoteLineGroupId)) {
                    rowsByGroupId.put(
                        rootLine.QuoteLineGroupId,
                        new List<String>()
                    );
                }
                rowsByGroupId.get(rootLine.QuoteLineGroupId).add(row);
            }
            if (resolution.isBundle) bundleRoots++;
            else standaloneRoots++;
            if (resolution.sellingModelType == 'OneTime') oneTimeRoots++;
            else if (resolution.sellingModelType == 'Evergreen') evergreenRoots++;
            else if (resolution.sellingModelType == 'TermDefined') termDefinedRoots++;
        }

        List<Id> orderedLeafGroups = new List<Id>();
        for (Id rootGroupId : rootGroupIds) {
            appendLeafGroups(rootGroupId, groupChildren, orderedLeafGroups);
        }
        List<String> csvRows = new List<String>{ CSV_HEADER };
        csvRows.addAll(ungroupedRows);
        Integer emptyGroups = 0;
        for (Id leafGroupId : orderedLeafGroups) {
            if (rowsByGroupId.containsKey(leafGroupId)) {
                csvRows.addAll(rowsByGroupId.get(leafGroupId));
            } else {
                csvRows.add(
                    csvRow(
                        pathByGroupId.get(leafGroupId),
                        null,
                        null,
                        null,
                        null,
                        null,
                        null,
                        null
                    )
                );
                emptyGroups++;
            }
        }
        // Measured before the join, so an oversized file never holds a second copy on the heap.
        Integer csvLength = 0;
        for (String csvRow : csvRows) {
            csvLength += csvRow.length() + 2;
        }
        if (csvLength > MAX_CSV_CHARACTERS) {
            throw new QuoteExportException(
                'The export file would exceed the safe server-side file size. Shorten group or product identifiers.'
            );
        }
        String csv = String.join(csvRows, '\r\n') + '\r\n';

        summary.emptyGroupCount = emptyGroups;
        summary.bundleRootCount = bundleRoots;
        summary.standaloneRootCount = standaloneRoots;
        summary.oneTimeRootCount = oneTimeRoots;
        summary.evergreenRootCount = evergreenRoots;
        summary.termDefinedRootCount = termDefinedRoots;
        summary.exportedRootCount = bundleRoots + standaloneRoots;
        summary.omittedGeneratedChildCount =
            summary.physicalLineCount - summary.exportedRootCount;
        return csv;
    }

    private static Map<Id, ProductResolution> loadProductResolutions(
        Set<Id> productIds,
        Set<Id> sourcePricebookEntryIds,
        Quote quoteRow
    ) {
        Id pricebook2Id = quoteRow.Pricebook2Id;
        if (pricebook2Id == null) {
            throw new QuoteExportException(
                'The quote must have a Price Book before it can be exported.'
            );
        }
        Map<Id, Product2> productsById = new Map<Id, Product2>([
            SELECT Id, Name, ProductCode, ProductClass, IsActive
            FROM Product2
            WHERE Id IN :productIds
            WITH USER_MODE
        ]);
        Set<String> identifiers = new Set<String>();
        for (Id productId : productIds) {
            Product2 productRow = productsById.get(productId);
            if (productRow == null || !productRow.IsActive) {
                throw new QuoteExportException(
                    'Every exported root must reference an active, accessible product.'
                );
            }
            String identifier = String.isNotBlank(productRow.ProductCode)
                ? productRow.ProductCode
                : productRow.Name;
            validateCsvIdentity(identifier, 'Product identifier');
            identifiers.add(identifier);
        }

        // Quote lines carry the quote's currency, so only entries in that currency matter.
        Map<String, Object> pbeBinds = new Map<String, Object>{
            'productIds' => productIds,
            'pricebook2Id' => pricebook2Id
        };
        String pbeFilter = ' FROM PricebookEntry WHERE Product2Id IN :productIds' +
            ' AND Pricebook2Id = :pricebook2Id AND IsActive = true';
        if (UserInfo.isMultiCurrencyOrganization()) {
            pbeBinds.put('currencyIsoCode', quoteCurrency(quoteRow.Id));
            pbeFilter += ' AND CurrencyIsoCode = :currencyIsoCode';
        }
        // COUNT() costs one record against the limit, so the two larger reads are
        // measured before they run and refused rather than stopping the job midway.
        Integer candidateCount = [
            SELECT COUNT()
            FROM Product2
            WHERE IsActive = true
            AND (ProductCode IN :identifiers OR Name IN :identifiers)
            WITH USER_MODE
        ];
        Integer entryCount = Database.countQueryWithBinds(
            'SELECT COUNT()' + pbeFilter,
            pbeBinds,
            AccessLevel.USER_MODE
        );
        if (candidateCount + entryCount + FIXED_JOB_QUERY_ROWS > queryRowsLeft()) {
            throw new QuoteExportException(TOO_LARGE_MESSAGE);
        }

        Map<String, Set<Id>> productIdsByCode = new Map<String, Set<Id>>();
        Map<String, Set<Id>> productIdsByName = new Map<String, Set<Id>>();
        for (Product2 candidate : [
            SELECT Id, ProductCode, Name
            FROM Product2
            WHERE IsActive = true
            AND (ProductCode IN :identifiers OR Name IN :identifiers)
            WITH USER_MODE
        ]) {
            addCandidate(productIdsByCode, candidate.ProductCode, candidate.Id);
            addCandidate(productIdsByName, candidate.Name, candidate.Id);
        }

        Map<Id, PricebookEntry> pbeById = new Map<Id, PricebookEntry>();
        Map<String, List<PricebookEntry>> pbesBySemanticKey =
            new Map<String, List<PricebookEntry>>();
        String pbeSoql = 'SELECT Id, Product2Id, ProductSellingModel.SellingModelType, ' +
            'ProductSellingModel.PricingTerm, ProductSellingModel.PricingTermUnit' +
            (UserInfo.isMultiCurrencyOrganization() ? ', CurrencyIsoCode' : '') +
            pbeFilter;
        List<PricebookEntry> activeEntries = Database.queryWithBinds(
            pbeSoql,
            pbeBinds,
            AccessLevel.USER_MODE
        );
        for (PricebookEntry pbe : activeEntries) {
            pbeById.put(pbe.Id, pbe);
            String key = sellingModelSemanticKey(pbe);
            if (!pbesBySemanticKey.containsKey(key)) {
                pbesBySemanticKey.put(
                    key,
                    new List<PricebookEntry>()
                );
            }
            pbesBySemanticKey.get(key).add(pbe);
        }

        Map<Id, ProductResolution> result =
            new Map<Id, ProductResolution>();
        for (Id sourcePbeId : sourcePricebookEntryIds) {
            PricebookEntry sourcePbe = pbeById.get(sourcePbeId);
            if (sourcePbe == null) {
                throw new QuoteExportException(
                    'An exported root references an inactive or unavailable Price Book Entry.'
                );
            }
            Id productId = sourcePbe.Product2Id;
            Product2 productRow = productsById.get(productId);
            String identifier = String.isNotBlank(productRow.ProductCode)
                ? productRow.ProductCode
                : productRow.Name;
            Set<Id> candidates =
                productIdsByCode.containsKey(identifier)
                ? productIdsByCode.get(identifier)
                : productIdsByName.get(identifier);
            if (
                candidates == null ||
                candidates.size() != 1 ||
                !candidates.contains(productId)
            ) {
                throw new QuoteExportException(
                    'A product identifier is missing or ambiguous under the importer Product Code/Name rules.'
                );
            }
            if (sourcePbe.ProductSellingModel == null) {
                throw new QuoteExportException(
                    'An exported Price Book Entry has no Product Selling Model.'
                );
            }
            Decimal pricingTerm = sourcePbe.ProductSellingModel.PricingTerm;
            Boolean hasPricingTerm = pricingTerm != null;
            Boolean hasPricingTermUnit =
                sourcePbe.ProductSellingModel.PricingTermUnit != null;
            if (
                hasPricingTerm != hasPricingTermUnit ||
                (
                    hasPricingTerm &&
                    (
                        pricingTerm <= 0 ||
                        pricingTerm != pricingTerm.setScale(0)
                    )
                )
            ) {
                throw new QuoteExportException(
                    'Product ' + identifier +
                    ' has an invalid selling-model term. Pricing Term and Unit must be paired, and the term must be a positive whole number.'
                );
            }
            List<PricebookEntry> semanticMatches =
                pbesBySemanticKey.get(sellingModelSemanticKey(sourcePbe));
            if (semanticMatches == null || semanticMatches.size() != 1) {
                throw new QuoteExportException(
                    'Product ' + identifier +
                    ' does not have exactly one active Price Book Entry for its selling-model type, term, and unit.'
                );
            }
            ProductResolution resolution = new ProductResolution();
            resolution.identifier = identifier;
            resolution.isBundle =
                String.valueOf(productRow.ProductClass) == 'Bundle';
            resolution.sellingModelType = String.valueOf(
                sourcePbe.ProductSellingModel.SellingModelType
            );
            resolution.pricingTerm =
                sourcePbe.ProductSellingModel.PricingTerm == null
                ? null
                : String.valueOf(sourcePbe.ProductSellingModel.PricingTerm);
            resolution.pricingTermUnit =
                sourcePbe.ProductSellingModel.PricingTermUnit == null
                ? null
                : String.valueOf(sourcePbe.ProductSellingModel.PricingTermUnit);
            result.put(sourcePbe.Id, resolution);
        }
        return result;
    }

    private static String sellingModelSemanticKey(PricebookEntry pbe) {
        return String.valueOf(pbe.Product2Id) + '|' +
            (
                pbe.ProductSellingModel == null
                ? ''
                : String.valueOf(pbe.ProductSellingModel.SellingModelType)
            ) + '|' +
            (
                pbe.ProductSellingModel == null ||
                pbe.ProductSellingModel.PricingTerm == null
                ? ''
                : String.valueOf(pbe.ProductSellingModel.PricingTerm)
            ) + '|' +
            (
                pbe.ProductSellingModel == null ||
                pbe.ProductSellingModel.PricingTermUnit == null
                ? ''
                : String.valueOf(pbe.ProductSellingModel.PricingTermUnit)
            ) + '|' +
            (
                UserInfo.isMultiCurrencyOrganization()
                ? String.valueOf(pbe.get('CurrencyIsoCode'))
                : ''
            );
    }

    private static ExportSummary buildBaselineSummary(
        Quote quoteRow,
        Snapshot snapshot
    ) {
        ExportSummary summary = new ExportSummary();
        summary.quoteId = String.valueOf(quoteRow.Id);
        summary.quoteLabel = String.isNotBlank(quoteRow.Name)
            ? quoteRow.Name + ' (' + quoteRow.QuoteNumber + ')'
            : quoteRow.QuoteNumber;
        summary.calculationStatus = quoteRow.CalculationStatus;
        summary.physicalLineCount = snapshot.physicalLineCount;
        summary.exportedRootCount = snapshot.rootLineCount;
        summary.omittedGeneratedChildCount =
            snapshot.physicalLineCount - snapshot.rootLineCount;
        summary.groupCount = snapshot.groupCount;
        summary.emptyGroupCount = 0;
        summary.bundleRootCount = 0;
        summary.oneTimeRootCount = 0;
        summary.evergreenRootCount = 0;
        summary.termDefinedRootCount = 0;
        for (AggregateResult aggregateRow : [
            SELECT Product2.ProductClass productClass,
                PricebookEntry.ProductSellingModel.SellingModelType modelType,
                COUNT(Id) rootCount
            FROM QuoteLineItem
            WHERE QuoteId = :quoteRow.Id
            AND ParentQuoteLineItemId = null
            WITH USER_MODE
            GROUP BY Product2.ProductClass,
                PricebookEntry.ProductSellingModel.SellingModelType
        ]) {
            Integer count = Integer.valueOf(
                String.valueOf(aggregateRow.get('rootCount'))
            );
            if (String.valueOf(aggregateRow.get('productClass')) == 'Bundle') {
                summary.bundleRootCount += count;
            }
            String modelType = String.valueOf(aggregateRow.get('modelType'));
            if (modelType == 'OneTime') summary.oneTimeRootCount += count;
            else if (modelType == 'Evergreen') summary.evergreenRootCount += count;
            else if (modelType == 'TermDefined') summary.termDefinedRootCount += count;
        }
        summary.standaloneRootCount =
            snapshot.rootLineCount - summary.bundleRootCount;
        if (RLM_SetUpQuoteRunStore.isCalculationFailed(quoteRow.CalculationStatus)) {
            summary.warnings.add(
                'This quote\'s last calculation did not finish cleanly. The export uses persisted structure only.'
            );
        }
        return summary;
    }

    private static Snapshot captureSnapshot(
        Id quoteId,
        Quote quoteRow,
        Boolean includeRootCount
    ) {
        List<QuoteLineGroup> latestGroups = [
            SELECT LastModifiedDate
            FROM QuoteLineGroup
            WHERE QuoteId = :quoteId
            WITH USER_MODE
            ORDER BY LastModifiedDate DESC
            LIMIT 1
        ];
        List<QuoteLineItem> latestLines = [
            SELECT LastModifiedDate
            FROM QuoteLineItem
            WHERE QuoteId = :quoteId
            WITH USER_MODE
            ORDER BY LastModifiedDate DESC
            LIMIT 1
        ];
        Snapshot snapshot = new Snapshot();
        snapshot.quoteLastModified = quoteRow.LastModifiedDate;
        snapshot.groupCount = [
            SELECT COUNT() FROM QuoteLineGroup WHERE QuoteId = :quoteId WITH USER_MODE
        ];
        snapshot.groupLastModified =
            latestGroups.isEmpty() ? null : latestGroups[0].LastModifiedDate;
        snapshot.physicalLineCount = [
            SELECT COUNT() FROM QuoteLineItem WHERE QuoteId = :quoteId WITH USER_MODE
        ];
        snapshot.lineLastModified =
            latestLines.isEmpty() ? null : latestLines[0].LastModifiedDate;
        snapshot.rootLineCount = includeRootCount == true
            ? [
                SELECT COUNT()
                FROM QuoteLineItem
                WHERE QuoteId = :quoteId
                AND ParentQuoteLineItemId = null
                WITH USER_MODE
            ]
            : null;
        return snapshot;
    }

    private static Quote loadQuote(Id quoteId) {
        if (quoteId == null) {
            throw new QuoteExportException(
                'A valid Quote record is required for export.'
            );
        }
        List<Quote> quotes = [
            SELECT Id, Name, QuoteNumber, Pricebook2Id, CalculationStatus,
                LastModifiedDate
            FROM Quote
            WHERE Id = :quoteId
            WITH USER_MODE
            LIMIT 1
        ];
        if (quotes.isEmpty()) {
            throw new QuoteExportException(
                'The Quote is unavailable or you do not have access.'
            );
        }
        return quotes[0];
    }

    // The fewest records the job reads: its fixed reads, every group and line once, and
    // per distinct root product the product, at least one name or code candidate and at
    // least one price book entry.
    @TestVisible
    private static Integer minimumJobQueryRows(
        Integer groupCount,
        Integer lineCount,
        Integer distinctRootProducts
    ) {
        return FIXED_JOB_QUERY_ROWS + groupCount + lineCount + 3 * distinctRootProducts;
    }

    private static Integer countDistinctRootProducts(Id quoteId) {
        // Costs one record per root line read, at most 15,000 here.
        AggregateResult[] rows = [
            SELECT COUNT_DISTINCT(Product2Id) productCount
            FROM QuoteLineItem
            WHERE QuoteId = :quoteId
            AND ParentQuoteLineItemId = null
            WITH USER_MODE
        ];
        return Integer.valueOf(String.valueOf(rows[0].get('productCount')));
    }

    private static Integer queryRowLimit() {
        return queryRowLimitOverride != null
            ? queryRowLimitOverride
            : Limits.getLimitQueryRows();
    }

    private static Integer queryRowsLeft() {
        return queryRowLimit() - Limits.getQueryRows();
    }

    private static String quoteCurrency(Id quoteId) {
        List<SObject> rows = Database.queryWithBinds(
            'SELECT CurrencyIsoCode FROM Quote WHERE Id = :quoteId LIMIT 1',
            new Map<String, Object>{ 'quoteId' => quoteId },
            AccessLevel.USER_MODE
        );
        if (rows.isEmpty() || rows[0].get('CurrencyIsoCode') == null) {
            throw new QuoteExportException(
                'The quote\'s currency could not be read.'
            );
        }
        return String.valueOf(rows[0].get('CurrencyIsoCode'));
    }

    private static RLM_Setup_Quote_Run__c loadRun(Id runId) {
        // System mode: the job reads the state field, which the permission set does not grant.
        List<RLM_Setup_Quote_Run__c> runs = [
            SELECT Id, RLM_Quote_Id__c, RLM_Mode__c, RLM_Status__c,
                RLM_State_JSON__c,
                RLM_Last_Error__c, CreatedById
            FROM RLM_Setup_Quote_Run__c
            WHERE Id = :runId
            AND RLM_Mode__c = :MODE_EXPORT
            AND CreatedById = :UserInfo.getUserId()
            WITH SYSTEM_MODE
            LIMIT 1
        ];
        if (runs.isEmpty()) {
            throw new QuoteExportException('The export request is unavailable.');
        }
        return runs[0];
    }

    private static ExportState readState(RLM_Setup_Quote_Run__c run) {
        if (String.isBlank(run.RLM_State_JSON__c)) {
            throw new QuoteExportException(
                'The export request state is unavailable.'
            );
        }
        return (ExportState) JSON.deserialize(
            run.RLM_State_JSON__c,
            ExportState.class
        );
    }

    private static void reconcileStoppedJob(
        RLM_Setup_Quote_Run__c run,
        ExportState state
    ) {
        Id jobId;
        try {
            jobId = Id.valueOf(state.asyncJobId);
        } catch (Exception e) {
            return;
        }
        // System mode: a seller cannot read the platform's job table. Only the user's own job.
        List<AsyncApexJob> jobs = [
            SELECT Status
            FROM AsyncApexJob
            WHERE Id = :jobId
            AND CreatedById = :UserInfo.getUserId()
            WITH SYSTEM_MODE
            LIMIT 1
        ];
        if (jobs.isEmpty()) {
            return;
        }
        String jobStatus = jobs[0].Status;
        if (jobStatus == 'Completed') {
            // The job writes the run before it completes, so a run still not finished once the
            // job reads Completed means the job could not record its end. Read the row again,
            // after the job status, so a run that finished in between is not overwritten. System
            // mode, like the other run-row reads here.
            List<RLM_Setup_Quote_Run__c> fresh = [
                SELECT RLM_Status__c
                FROM RLM_Setup_Quote_Run__c
                WHERE Id = :run.Id
                WITH SYSTEM_MODE
                LIMIT 1
            ];
            if (
                fresh.isEmpty() ||
                fresh[0].RLM_Status__c == STATUS_COMPLETED ||
                fresh[0].RLM_Status__c == STATUS_FAILED
            ) {
                return;
            }
        } else if (jobStatus != 'Aborted' && jobStatus != 'Failed') {
            return;
        }
        run.RLM_Status__c = STATUS_FAILED;
        run.RLM_Last_Error__c =
            'Export failed before a file was created. Review the quote and try again.';
        run.RLM_Completed_At__c = System.now();
        update as system run;
    }

    @TestVisible
    private static void assertSnapshotUnchanged(
        Snapshot expected,
        Snapshot actual
    ) {
        if (
            expected == null ||
            actual == null ||
            expected.quoteLastModified != actual.quoteLastModified ||
            expected.groupCount != actual.groupCount ||
            expected.groupLastModified != actual.groupLastModified ||
            expected.physicalLineCount != actual.physicalLineCount ||
            (
                actual.rootLineCount != null &&
                expected.rootLineCount != actual.rootLineCount
            ) ||
            expected.lineLastModified != actual.lineLastModified
        ) {
            throw new QuoteExportException(
                'Quote changed—review and export again.'
            );
        }
    }

    private static List<String> resolveGroupPath(
        Id groupId,
        Map<Id, QuoteLineGroup> groupById,
        Map<Id, List<String>> cache,
        Set<Id> visiting
    ) {
        if (cache.containsKey(groupId)) return cache.get(groupId);
        if (visiting.contains(groupId)) {
            throw new QuoteExportException('The quote group hierarchy contains a cycle.');
        }
        QuoteLineGroup groupRow = groupById.get(groupId);
        if (groupRow == null) {
            throw new QuoteExportException('A quote group has a missing parent.');
        }
        visiting.add(groupId);
        List<String> path = groupRow.ParentQuoteLineGroupId == null
            ? new List<String>()
            : new List<String>(
                resolveGroupPath(
                    groupRow.ParentQuoteLineGroupId,
                    groupById,
                    cache,
                    visiting
                )
            );
        path.add(groupRow.Name);
        visiting.remove(groupId);
        if (path.size() > 5) {
            throw new QuoteExportException(
                'The quote group hierarchy exceeds the five CSV group columns.'
            );
        }
        cache.put(groupId, path);
        return path;
    }

    private static Id resolveRootLine(
        Id lineId,
        Map<Id, Id> parentByLineId,
        Set<Id> roots,
        Set<Id> visiting
    ) {
        if (visiting.contains(lineId)) {
            throw new QuoteExportException(
                'The quote line bundle topology contains a cycle.'
            );
        }
        if (!parentByLineId.containsKey(lineId)) {
            throw new QuoteExportException(
                'A generated quote line has a missing parent.'
            );
        }
        if (roots.contains(lineId)) return lineId;
        visiting.add(lineId);
        Id parentId = parentByLineId.get(lineId);
        if (parentId == null) {
            throw new QuoteExportException(
                'A generated quote line cannot be resolved to one exported root.'
            );
        }
        Id rootId = resolveRootLine(
            parentId,
            parentByLineId,
            roots,
            visiting
        );
        visiting.remove(lineId);
        return rootId;
    }

    private static void appendLeafGroups(
        Id groupId,
        Map<Id, List<Id>> children,
        List<Id> output
    ) {
        if (!children.containsKey(groupId) || children.get(groupId).isEmpty()) {
            output.add(groupId);
            return;
        }
        for (Id childId : children.get(groupId)) {
            appendLeafGroups(childId, children, output);
        }
    }

    private static String csvRow(
        List<String> path,
        String bundleProduct,
        String product,
        String sellingModelType,
        String pricingTerm,
        String pricingTermUnit,
        String quantity,
        String pricingTermCount
    ) {
        List<String> cells = new List<String>();
        for (Integer i = 0; i < 5; i++) {
            cells.add(
                path != null && i < path.size()
                    ? escapeCsv(path[i])
                    : ''
            );
        }
        cells.add(escapeCsv(bundleProduct));
        cells.add(escapeCsv(product));
        cells.add(escapeCsv(sellingModelType));
        cells.add(escapeCsv(pricingTerm));
        cells.add(escapeCsv(pricingTermUnit));
        cells.add(escapeCsv(quantity));
        cells.add(escapeCsv(pricingTermCount));
        return String.join(cells, ',');
    }

    @TestVisible
    private static String escapeCsv(String raw) {
        String value = raw == null ? '' : raw;
        if (
            value.contains(',') ||
            value.contains('"') ||
            value.contains('\r') ||
            value.contains('\n')
        ) {
            return '"' + value.replace('"', '""') + '"';
        }
        return value;
    }

    @TestVisible
    private static Boolean isPositiveQuantity(Decimal quantity) {
        return quantity != null && quantity > 0;
    }

    /**
     * A term-defined line's length: the platform's own count of the row's pricing term unit, written
     * exactly as stored (it is a fraction when the end date is not a whole number of terms). The unit
     * is the row's Pricing Term Unit, and only a unit the import dates a line by carries a length
     * (the import refuses a count on any other). Other selling models carry no length.
     */
    @TestVisible
    private static String lengthCell(String sellingModelType, String pricingTermUnit, Decimal pricingTermCount) {
        return sellingModelType == 'TermDefined' && RLM_SetUpQuoteInvocable.unitSetsEndDate(pricingTermUnit)
            && pricingTermCount != null && pricingTermCount > 0
            ? formatDecimal(pricingTermCount)
            : null;
    }

    private static String formatDecimal(Decimal value) {
        String formatted = value.toPlainString();
        while (formatted.contains('.') && formatted.endsWith('0')) {
            formatted = formatted.substring(0, formatted.length() - 1);
        }
        return formatted.endsWith('.')
            ? formatted.substring(0, formatted.length() - 1)
            : formatted;
    }

    @TestVisible
    private static void validateCsvIdentity(String value, String label) {
        if (String.isBlank(value) || value != value.trim()) {
            throw new QuoteExportException(
                label + ' must be nonblank and cannot have leading or trailing whitespace.'
            );
        }
        if (value.contains('\r') || value.contains('\n')) {
            throw new QuoteExportException(
                label + ' cannot contain a line break.'
            );
        }
    }

    private static String normalizeGroupName(String name) {
        return String.isBlank(name)
            ? ''
            : name.trim().replaceAll('\\s+', '').toLowerCase();
    }

    private static void addCandidate(
        Map<String, Set<Id>> candidates,
        String key,
        Id productId
    ) {
        if (String.isBlank(key)) return;
        if (!candidates.containsKey(key)) {
            candidates.put(key, new Set<Id>());
        }
        candidates.get(key).add(productId);
    }

    private static String exportFileName(Quote quoteRow) {
        String stem = String.isNotBlank(quoteRow.QuoteNumber)
            ? quoteRow.QuoteNumber
            : quoteRow.Name;
        stem = String.isBlank(stem)
            ? String.valueOf(quoteRow.Id)
            : stem.replaceAll('[^A-Za-z0-9_-]+', '-');
        return 'quote-export-' + stem + '-' +
            System.now().formatGmt('yyyyMMdd-HHmmss') + '.csv';
    }

    private static String envelope(
        RLM_Setup_Quote_Run__c run,
        ExportState state
    ) {
        return JSON.serialize(new Map<String, Object>{
            'success' => true,
            'runId' => run.Id,
            'quoteId' => run.RLM_Quote_Id__c,
            'status' => run.RLM_Status__c,
            'terminal' =>
                run.RLM_Status__c == STATUS_COMPLETED ||
                run.RLM_Status__c == STATUS_FAILED,
            'completed' => run.RLM_Status__c == STATUS_COMPLETED,
            'failed' => run.RLM_Status__c == STATUS_FAILED,
            'errorMessage' => run.RLM_Last_Error__c,
            'summary' => state == null ? null : state.summary,
            'fileName' => state == null ? null : state.fileName,
            'contentVersionId' => state == null ? null : state.contentVersionId,
            'contentDocumentId' =>
                state == null ? null : state.contentDocumentId
        });
    }

    private static String errorEnvelope(String message) {
        return JSON.serialize(new Map<String, Object>{
            'success' => false,
            'errorMessage' => message
        });
    }

    private static Id parseId(String raw) {
        if (String.isBlank(raw)) {
            throw new QuoteExportException(
                'A valid Quote or export request id is required.'
            );
        }
        try {
            return Id.valueOf(raw);
        } catch (Exception e) {
            throw new QuoteExportException(
                'A valid Quote or export request id is required.'
            );
        }
    }

    /** The export's own message, or a fixed one; the platform's text goes to the debug log only. */
    private static String userMessage(Exception e, String fallback) {
        if (e instanceof QuoteExportException) {
            return operatorMessage(e);
        }
        System.debug(LoggingLevel.ERROR, 'RLM_QuoteExportService: ' + operatorMessage(e));
        return fallback;
    }

    private static String operatorMessage(Exception e) {
        String message = e == null ? null : e.getMessage();
        return String.isBlank(message)
            ? 'The quote export failed.'
            : message;
    }
}
