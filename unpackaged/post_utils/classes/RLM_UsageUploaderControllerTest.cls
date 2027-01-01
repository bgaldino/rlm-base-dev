/**
 * RLM_UsageUploaderControllerTest
 *
 * Test class for RLM_UsageUploaderController.
 * Tests all CRUD operations for usage uploading on Revenue Cloud assets.
 */
@IsTest
private with sharing class RLM_UsageUploaderControllerTest {

    /**
     * Creates test data: Account, Product, UoM, UsageResource, ProductUsageResource, Asset
     */
    @TestSetup
    static void setupTestData() {
        // Account
        Account acc = new Account(Name = 'Test Account');
        insert acc;

        // Product — must have UsageModelType for ProductUsageResource linkage
        Product2 prod = new Product2(
            Name = 'Test Usage Product',
            IsActive = true,
            UsageModelType = 'Anchor'
        );
        insert prod;

        // Unit of Measure Class — must be created in Draft, then activated
        UnitOfMeasureClass uomClass = new UnitOfMeasureClass(
            Name = 'Data Volume',
            Code = 'DATA_VOL',
            Type = 'Usage',
            Status = 'Draft'
        );
        insert uomClass;
        uomClass.Status = 'Active';
        update uomClass;

        // Unit of Measure — must be created in Draft, then activated
        UnitOfMeasure uom = new UnitOfMeasure(
            Name = 'Gigabyte',
            UnitCode = 'GB',
            Type = 'Usage',
            UnitOfMeasureClassId = uomClass.Id,
            Status = 'Draft'
        );
        insert uom;
        uom.Status = 'Active';
        update uom;

        // Usage Resource — must be created in Draft, then activated
        UsageResource ur = new UsageResource(
            Name = 'Data Storage',
            Code = 'DATA_STORAGE',
            Category = 'Usage',
            Status = 'Draft',
            DefaultUnitOfMeasureId = uom.Id,
            UnitOfMeasureClassId = uomClass.Id
        );
        insert ur;
        ur.Status = 'Active';
        update ur;

        // Product Usage Resource — must be created in Draft, then activated
        ProductUsageResource pur = new ProductUsageResource(
            ProductId = prod.Id,
            UsageResourceId = ur.Id,
            Status = 'Draft',
            EffectiveStartDate = Datetime.now().addDays(-30),
            IsOptional = false
        );
        insert pur;
        pur.Status = 'Active';
        update pur;

        // Asset
        Asset ast = new Asset(
            Name = 'Test Usage Asset',
            AccountId = acc.Id,
            Product2Id = prod.Id
        );
        insert ast;
    }

    // ─── Helper Methods ─────────────────────────────────────────────────

    static Asset getTestAsset() {
        return [SELECT Id, Product2Id FROM Asset WHERE Name = 'Test Usage Asset' LIMIT 1];
    }

    static UsageResource getTestUsageResource() {
        return [SELECT Id, Name, DefaultUnitOfMeasureId FROM UsageResource WHERE Name = 'Data Storage' LIMIT 1];
    }

    // ─── getUsageResourcesForAsset Tests ────────────────────────────────

    @IsTest
    static void testGetUsageResourcesForAsset_ReturnsResources() {
        Asset ast = getTestAsset();

        Test.startTest();
        List<RLM_UsageUploaderController.UsageResourceWrapper> resources =
            RLM_UsageUploaderController.getUsageResourcesForAsset(ast.Id);
        Test.stopTest();

        System.assertEquals(1, resources.size(), 'Should return 1 usage resource');
        System.assertEquals('Data Storage', resources[0].resourceName);
        System.assertEquals('Gigabyte', resources[0].unitOfMeasureName);
        System.assertEquals('GB', resources[0].unitOfMeasureCode);
        System.assertNotEquals(null, resources[0].resourceId);
        System.assertNotEquals(null, resources[0].unitOfMeasureId);
        System.assertNotEquals(null, resources[0].unitOfMeasureClassId);
        System.assertNotEquals(null, resources[0].availableUoms);
        System.assert(resources[0].availableUoms.size() >= 1, 'Should have at least 1 available UoM');
        // Verify available UoM contains the default Gigabyte
        Boolean foundGb = false;
        for (RLM_UsageUploaderController.UomOption opt : resources[0].availableUoms) {
            if (opt.uomCode == 'GB') {
                foundGb = true;
                System.assertEquals('Gigabyte', opt.uomName);
            }
        }
        System.assert(foundGb, 'Available UoMs should include Gigabyte (GB)');
    }

    @IsTest
    static void testGetUsageResourcesForAsset_NoProduct() {
        Account acc = [SELECT Id FROM Account LIMIT 1];
        Asset noProductAsset = new Asset(Name = 'No Product Asset', AccountId = acc.Id);
        insert noProductAsset;

        Test.startTest();
        Boolean exceptionThrown = false;
        try {
            RLM_UsageUploaderController.getUsageResourcesForAsset(noProductAsset.Id);
        } catch (AuraHandledException e) {
            exceptionThrown = true;
        }
        Test.stopTest();

        System.assert(exceptionThrown, 'Should have thrown AuraHandledException for asset without product');
    }

    // ─── uploadUsage Tests ──────────────────────────────────────────────

    @IsTest
    static void testUploadUsage_SingleRecord() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();

        Test.startTest();
        Id journalId = RLM_UsageUploaderController.uploadUsage(
            ast.Id,
            ur.Id,
            150.0,
            Date.today(),
            null
        );
        Test.stopTest();

        System.assertNotEquals(null, journalId, 'Should return a journal ID');

        TransactionJournal tj = [
            SELECT Id, ReferenceRecordId, UsageResourceId, Quantity,
                   ActivityDate, Status, UsageType, QuantityUnitOfMeasureId
            FROM TransactionJournal
            WHERE Id = :journalId
        ];

        System.assertEquals(ast.Id, tj.ReferenceRecordId);
        System.assertEquals(ur.Id, tj.UsageResourceId);
        System.assertEquals(150.0, tj.Quantity);
        // When unitOfMeasureId is null, should fall back to the resource's default UoM
        System.assertEquals(ur.DefaultUnitOfMeasureId, tj.QuantityUnitOfMeasureId);
        // ActivityDate is a datetime stored in UTC — allow 1-day offset from timezone conversion
        Integer dayDiff = Math.abs(Date.today().daysBetween(tj.ActivityDate.date()));
        System.assert(dayDiff <= 1, 'ActivityDate should be within 1 day of today, got: ' + tj.ActivityDate);
        System.assertEquals('Pending', tj.Status);
        System.assertEquals('UsageManagement', tj.UsageType);
    }

    @IsTest
    static void testUploadUsage_DefaultUom() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();

        Test.startTest();
        Id journalId = RLM_UsageUploaderController.uploadUsage(
            ast.Id, ur.Id, 50.0, Date.today(), null
        );
        Test.stopTest();

        System.assertNotEquals(null, journalId, 'Should create journal');
    }

    @IsTest
    static void testUploadUsage_WithExplicitUom() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();

        // Create a second UoM in the same class for explicit selection
        UnitOfMeasureClass uomClass = [SELECT Id FROM UnitOfMeasureClass WHERE Code = 'DATA_VOL' LIMIT 1];
        UnitOfMeasure uom2 = new UnitOfMeasure(
            Name = 'Megabyte',
            UnitCode = 'MB',
            Type = 'Usage',
            UnitOfMeasureClassId = uomClass.Id,
            Status = 'Draft'
        );
        insert uom2;
        uom2.Status = 'Active';
        update uom2;

        Test.startTest();
        Id journalId = RLM_UsageUploaderController.uploadUsage(
            ast.Id, ur.Id, 1024.0, Date.today(), uom2.Id
        );
        Test.stopTest();

        TransactionJournal tj = [
            SELECT QuantityUnitOfMeasureId FROM TransactionJournal WHERE Id = :journalId
        ];
        System.assertEquals(uom2.Id, tj.QuantityUnitOfMeasureId,
            'Should use the explicitly provided UoM, not the default');
    }

    // ─── validateUsageEntries Tests ─────────────────────────────────────

    @IsTest
    static void testValidateUsageEntries_ValidEntries() {
        Asset ast = getTestAsset();

        List<RLM_UsageUploaderController.UsageEntry> entries = new List<RLM_UsageUploaderController.UsageEntry>();
        RLM_UsageUploaderController.UsageEntry e = new RLM_UsageUploaderController.UsageEntry();
        e.usageResourceName = 'Data Storage';
        e.quantity = 100;
        e.transactionDate = Date.today();
        entries.add(e);

        Test.startTest();
        List<RLM_UsageUploaderController.ValidationResult> results =
            RLM_UsageUploaderController.validateUsageEntries(ast.Id, entries);
        Test.stopTest();

        System.assertEquals(1, results.size());
        System.assertEquals(true, results[0].isValid);
        System.assertNotEquals(null, results[0].resolvedResourceId);
    }

    @IsTest
    static void testValidateUsageEntries_InvalidResource() {
        Asset ast = getTestAsset();

        List<RLM_UsageUploaderController.UsageEntry> entries = new List<RLM_UsageUploaderController.UsageEntry>();
        RLM_UsageUploaderController.UsageEntry e = new RLM_UsageUploaderController.UsageEntry();
        e.usageResourceName = 'NonExistent Resource';
        e.quantity = 100;
        e.transactionDate = Date.today();
        entries.add(e);

        Test.startTest();
        List<RLM_UsageUploaderController.ValidationResult> results =
            RLM_UsageUploaderController.validateUsageEntries(ast.Id, entries);
        Test.stopTest();

        System.assertEquals(false, results[0].isValid);
        System.assert(results[0].errorMessage.contains('Unknown usage resource'));
    }

    @IsTest
    static void testValidateUsageEntries_InvalidQuantity() {
        Asset ast = getTestAsset();

        List<RLM_UsageUploaderController.UsageEntry> entries = new List<RLM_UsageUploaderController.UsageEntry>();
        RLM_UsageUploaderController.UsageEntry e = new RLM_UsageUploaderController.UsageEntry();
        e.usageResourceName = 'Data Storage';
        e.quantity = -5;
        e.transactionDate = Date.today();
        entries.add(e);

        Test.startTest();
        List<RLM_UsageUploaderController.ValidationResult> results =
            RLM_UsageUploaderController.validateUsageEntries(ast.Id, entries);
        Test.stopTest();

        System.assertEquals(false, results[0].isValid);
        System.assert(results[0].errorMessage.contains('Quantity must be greater than 0'));
    }

    @IsTest
    static void testValidateUsageEntries_NullDate() {
        Asset ast = getTestAsset();

        List<RLM_UsageUploaderController.UsageEntry> entries = new List<RLM_UsageUploaderController.UsageEntry>();
        RLM_UsageUploaderController.UsageEntry e = new RLM_UsageUploaderController.UsageEntry();
        e.usageResourceName = 'Data Storage';
        e.quantity = 100;
        e.transactionDate = null;
        entries.add(e);

        Test.startTest();
        List<RLM_UsageUploaderController.ValidationResult> results =
            RLM_UsageUploaderController.validateUsageEntries(ast.Id, entries);
        Test.stopTest();

        System.assertEquals(false, results[0].isValid);
        System.assert(results[0].errorMessage.contains('Transaction date is required'));
    }

    // ─── bulkUploadUsage Tests ──────────────────────────────────────────

    @IsTest
    static void testBulkUploadUsage_MixedEntries() {
        Asset ast = getTestAsset();

        List<RLM_UsageUploaderController.UsageEntry> entries = new List<RLM_UsageUploaderController.UsageEntry>();

        // Valid entry
        RLM_UsageUploaderController.UsageEntry e1 = new RLM_UsageUploaderController.UsageEntry();
        e1.usageResourceName = 'Data Storage';
        e1.quantity = 100;
        e1.transactionDate = Date.today();
        entries.add(e1);

        // Valid entry
        RLM_UsageUploaderController.UsageEntry e2 = new RLM_UsageUploaderController.UsageEntry();
        e2.usageResourceName = 'Data Storage';
        e2.quantity = 200;
        e2.transactionDate = Date.today().addDays(-1);
        entries.add(e2);

        // Invalid entry (bad resource name)
        RLM_UsageUploaderController.UsageEntry e3 = new RLM_UsageUploaderController.UsageEntry();
        e3.usageResourceName = 'Bad Resource';
        e3.quantity = 50;
        e3.transactionDate = Date.today();
        entries.add(e3);

        Test.startTest();
        RLM_UsageUploaderController.BulkUploadResult result =
            RLM_UsageUploaderController.bulkUploadUsage(ast.Id, entries);
        Test.stopTest();

        System.assertEquals(2, result.successCount, 'Should have 2 successful inserts');
        System.assertEquals(1, result.errorCount, 'Should have 1 validation error');
        System.assertEquals(2, result.journalIds.size());
        System.assertEquals(1, result.errors.size());
    }

    // A save error that is not a validation rule message (here a missing required field, which
    // names the field) is replaced by the fixed sentence; an empty error list gets it too.
    @isTest
    static void rowErrorText_hidesSaveErrorsThatAreNotValidationMessages() {
        Database.SaveResult failed = Database.insert(new Account(), false);
        System.assert(!failed.isSuccess(), 'PRECONDITION: an account with no name fails to save');

        System.assertEquals(RLM_UsageUploaderController.ROW_SAVE_FAILED_MESSAGE,
            RLM_UsageUploaderController.rowErrorText(failed.getErrors(), 1));
        System.assertEquals(RLM_UsageUploaderController.ROW_SAVE_FAILED_MESSAGE,
            RLM_UsageUploaderController.rowErrorText(new List<Database.Error>(), 1));
    }

    private static List<Database.Error> saveErrors(String json) {
        return (List<Database.Error>) System.JSON.deserialize(json, List<Database.Error>.class);
    }

    // A validation rule's message (or a trigger's addError text; the platform gives both this
    // status) is shown as written.
    @isTest
    static void rowErrorText_showsAValidationMessage() {
        System.assertEquals('Quantity is over the plan limit.', RLM_UsageUploaderController.rowErrorText(saveErrors(
            '[{"statusCode":"FIELD_CUSTOM_VALIDATION_EXCEPTION","message":"Quantity is over the plan limit.","fields":[]}]'
        ), 1));
    }

    @isTest
    static void rowErrorText_joinsTwoValidationMessages() {
        System.assertEquals('First rule. Second rule.', RLM_UsageUploaderController.rowErrorText(saveErrors(
            '[{"statusCode":"FIELD_CUSTOM_VALIDATION_EXCEPTION","message":"First rule.","fields":[]},'
            + '{"statusCode":"FIELD_CUSTOM_VALIDATION_EXCEPTION","message":"Second rule.","fields":["Quantity"]}]'
        ), 1));
    }

    // A shown message beside a hidden error keeps the message and adds the fixed sentence, so the
    // hidden error is not silently dropped. The hidden texts are shapes measured on a 264 org.
    @isTest
    static void rowErrorText_showsTheMessageAndTheFixedSentenceWhenAnotherErrorIsHidden() {
        System.assertEquals('First rule. ' + RLM_UsageUploaderController.ROW_SAVE_FAILED_MESSAGE,
            RLM_UsageUploaderController.rowErrorText(saveErrors(
                '[{"statusCode":"FIELD_CUSTOM_VALIDATION_EXCEPTION","message":"First rule.","fields":[]},'
                + '{"statusCode":"FIELD_INTEGRITY_EXCEPTION","message":"Reference Record ID: id value of incorrect type: 001000000000001AAA","fields":["ReferenceRecordId"]}]'
            ), 1));
        System.assertEquals(RLM_UsageUploaderController.ROW_SAVE_FAILED_MESSAGE,
            RLM_UsageUploaderController.rowErrorText(saveErrors(
                '[{"statusCode":"CANNOT_INSERT_UPDATE_ACTIVATE_ENTITY","message":"SomeTrigger: execution of BeforeInsert caused by: System.ListException","fields":[]}]'
            ), 1), 'An unhandled trigger exception is hidden.');
        System.assertEquals(RLM_UsageUploaderController.ROW_SAVE_FAILED_MESSAGE,
            RLM_UsageUploaderController.rowErrorText(saveErrors(
                '[{"statusCode":"FIELD_CUSTOM_VALIDATION_EXCEPTION","message":"  ","fields":[]}]'
            ), 1), 'A blank validation message gets the fixed sentence.');
    }

    // An Asset id that resolves to no row the caller can read (deleted here; one hidden by sharing
    // behaves the same) is a fixed sentence on every entry point, not "List has no rows".
    @isTest
    static void aMissingAssetIsAFixedSentenceOnEveryEntryPoint() {
        Account acc = [SELECT Id FROM Account LIMIT 1];
        UsageResource ur = getTestUsageResource();
        Asset gone = new Asset(Name = 'Deleted Asset', AccountId = acc.Id, Product2Id = getTestAsset().Product2Id);
        insert gone;
        delete gone;

        List<RLM_UsageUploaderController.UsageEntry> entries = new List<RLM_UsageUploaderController.UsageEntry>();
        RLM_UsageUploaderController.UsageEntry e1 = new RLM_UsageUploaderController.UsageEntry();
        e1.usageResourceId = ur.Id;
        e1.quantity = 1;
        e1.transactionDate = Date.today();
        entries.add(e1);

        Test.startTest();
        List<String> messages = new List<String>();
        try {
            RLM_UsageUploaderController.getUsageResourcesForAsset(gone.Id);
        } catch (AuraHandledException e) {
            messages.add(e.getMessage());
        }
        try {
            RLM_UsageUploaderController.uploadUsage(gone.Id, ur.Id, 1, Date.today(), null);
        } catch (AuraHandledException e) {
            messages.add(e.getMessage());
        }
        try {
            RLM_UsageUploaderController.validateUsageEntries(gone.Id, entries);
        } catch (AuraHandledException e) {
            messages.add(e.getMessage());
        }
        try {
            RLM_UsageUploaderController.bulkUploadUsage(gone.Id, entries);
        } catch (AuraHandledException e) {
            messages.add(e.getMessage());
        }
        Test.stopTest();

        System.assertEquals(4, messages.size(), 'Every entry point refuses: ' + messages);
        for (String m : messages) {
            System.assertEquals(RLM_UsageUploaderController.ASSET_NOT_FOUND_MESSAGE, m);
        }
    }

    // uploadUsage's validation-message branch (a DmlException carrying
    // FIELD_CUSTOM_VALIDATION_EXCEPTION) is covered through rowErrorText's shared saveErrorText:
    // a unit test cannot create a validation rule or a trigger, so the platform's mapping of those
    // to that status was measured on a 264 org instead.
    // A refused single save (an asset with no account: the platform's text names the field) is
    // the fixed sentence, not the DML exception text.
    @isTest
    static void aRefusedSingleSaveIsAFixedSentence() {
        Contact c = new Contact(LastName = 'Usage Contact', AccountId = [SELECT Id FROM Account LIMIT 1].Id);
        insert c;
        Asset contactAsset = new Asset(Name = 'Contact Asset', ContactId = c.Id, Product2Id = getTestAsset().Product2Id);
        insert contactAsset;
        System.assertEquals(null, [SELECT AccountId FROM Asset WHERE Id = :contactAsset.Id].AccountId,
            'PRECONDITION: the asset has no account, so the usage record is refused');
        UsageResource ur = getTestUsageResource();

        Test.startTest();
        String message;
        try {
            RLM_UsageUploaderController.uploadUsage(contactAsset.Id, ur.Id, 1, Date.today(), null);
        } catch (AuraHandledException e) {
            message = e.getMessage();
        }
        Test.stopTest();

        System.assertEquals(RLM_UsageUploaderController.ROW_SAVE_FAILED_MESSAGE, message);
        System.assertEquals(0, [SELECT COUNT() FROM TransactionJournal WHERE ReferenceRecordId = :contactAsset.Id]);
    }

    // A caller without read access to the usage objects gets each method's fixed sentence, not the
    // user-mode query text that names the object or field.
    @isTest
    static void aCallerWithoutReadAccessGetsFixedSentences() {
        Asset ast = getTestAsset();
        Account acc = [SELECT Id FROM Account LIMIT 1];
        User lowPermission = buildMinimalAccessUser();
        Map<String, String> got = new Map<String, String>();

        Boolean assetReadRefused = false;
        System.runAs(lowPermission) {
            try {
                List<Asset> unused = [SELECT Id FROM Asset WITH USER_MODE LIMIT 1];
            } catch (QueryException e) {
                assetReadRefused = true;
            }
        }
        System.assert(assetReadRefused,
            'PRECONDITION: the least-privileged profile cannot read Asset, so every method fails at its first user-mode query');

        Test.startTest();
        System.runAs(lowPermission) {
            try {
                RLM_UsageUploaderController.getAssetsForAccount(acc.Id);
            } catch (AuraHandledException e) {
                got.put('assets', e.getMessage());
            }
            try {
                RLM_UsageUploaderController.getUsageResourcesForAsset(ast.Id);
            } catch (AuraHandledException e) {
                got.put('resources', e.getMessage());
            }
            try {
                RLM_UsageUploaderController.validateUsageEntries(ast.Id, new List<RLM_UsageUploaderController.UsageEntry>());
            } catch (AuraHandledException e) {
                got.put('validate', e.getMessage());
            }
            try {
                RLM_UsageUploaderController.bulkUploadUsage(ast.Id, new List<RLM_UsageUploaderController.UsageEntry>());
            } catch (AuraHandledException e) {
                got.put('bulk', e.getMessage());
            }
            try {
                RLM_UsageUploaderController.getRatesForAsset(ast.Id);
            } catch (AuraHandledException e) {
                got.put('rates', e.getMessage());
            }
            try {
                RLM_UsageUploaderController.getGrantsForAsset(ast.Id);
            } catch (AuraHandledException e) {
                got.put('grants', e.getMessage());
            }
        }
        Test.stopTest();

        System.assertEquals(RLM_UsageUploaderController.ASSETS_LOAD_FAILED_MESSAGE, got.get('assets'));
        System.assertEquals(RLM_UsageUploaderController.RESOURCES_LOAD_FAILED_MESSAGE, got.get('resources'));
        System.assertEquals(RLM_UsageUploaderController.VALIDATE_FAILED_MESSAGE, got.get('validate'));
        System.assertEquals(RLM_UsageUploaderController.BULK_UPLOAD_FAILED_MESSAGE, got.get('bulk'));
        System.assertEquals(RLM_UsageUploaderController.RATES_LOAD_FAILED_MESSAGE, got.get('rates'));
        System.assertEquals(RLM_UsageUploaderController.GRANTS_LOAD_FAILED_MESSAGE, got.get('grants'));
    }

    // The sales representative case: the caller can read the asset and create usage records but
    // cannot read the usage resources. The read fails past the asset, and each method shows its
    // own fixed sentence, not the user-mode query text.
    @isTest
    static void aCallerWhoCanReadTheAssetButNotTheResourcesGetsFixedSentences() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();
        // The user, the permission set and its assignment are setup objects and the account update
        // below is not. All of the setup DML runs in its own runAs context, so the test does not
        // rely on which setup DML the platform lets share a context with the update.
        User rep;
        System.runAs(new User(Id = UserInfo.getUserId())) {
            rep = buildMinimalAccessUser();
            // Create on TransactionJournal is granted without read on the usage resource or unit of
            // measure objects; measured on a 264 org, the permission set insert accepts that.
            PermissionSet ps = new PermissionSet(Name = 'Usage_Asset_Reader', Label = 'Usage Asset Reader');
            insert ps;
            insert new List<ObjectPermissions>{
                new ObjectPermissions(ParentId = ps.Id, SobjectType = 'Account', PermissionsRead = true),
                new ObjectPermissions(ParentId = ps.Id, SobjectType = 'Asset', PermissionsRead = true),
                new ObjectPermissions(ParentId = ps.Id, SobjectType = 'Product2', PermissionsRead = true),
                new ObjectPermissions(ParentId = ps.Id, SobjectType = 'TransactionJournal',
                    PermissionsRead = true, PermissionsCreate = true)
            };
            insert new List<FieldPermissions>{
                new FieldPermissions(ParentId = ps.Id, SobjectType = 'Asset', Field = 'Asset.AccountId', PermissionsRead = true),
                new FieldPermissions(ParentId = ps.Id, SobjectType = 'Asset', Field = 'Asset.Product2Id', PermissionsRead = true)
            };
            insert new PermissionSetAssignment(AssigneeId = rep.Id, PermissionSetId = ps.Id);
        }
        Account acc = [SELECT Id FROM Account LIMIT 1];
        acc.OwnerId = rep.Id;
        update acc;

        Map<String, String> got = new Map<String, String>();
        Boolean resourceReadRefused = false;
        Test.startTest();
        System.runAs(rep) {
            System.assertEquals(1, [SELECT COUNT() FROM Asset WHERE Id = :ast.Id WITH USER_MODE],
                'PRECONDITION: the caller can read the asset');
            try {
                List<ProductUsageResource> unused = [SELECT Id FROM ProductUsageResource WITH USER_MODE LIMIT 1];
            } catch (QueryException e) {
                resourceReadRefused = true;
            }
            try {
                RLM_UsageUploaderController.getUsageResourcesForAsset(ast.Id);
            } catch (AuraHandledException e) {
                got.put('resources', e.getMessage());
            }
            try {
                RLM_UsageUploaderController.uploadUsage(ast.Id, ur.Id, 1, Date.today(), null);
            } catch (AuraHandledException e) {
                got.put('upload', e.getMessage());
            }
            try {
                RLM_UsageUploaderController.bulkUploadUsage(ast.Id, new List<RLM_UsageUploaderController.UsageEntry>());
            } catch (AuraHandledException e) {
                got.put('bulk', e.getMessage());
            }
        }
        Test.stopTest();

        System.assert(resourceReadRefused, 'PRECONDITION: the caller cannot read the usage resources');
        System.assertEquals(RLM_UsageUploaderController.RESOURCES_LOAD_FAILED_MESSAGE, got.get('resources'));
        System.assertEquals(RLM_UsageUploaderController.UPLOAD_FAILED_MESSAGE, got.get('upload'));
        System.assertEquals(RLM_UsageUploaderController.BULK_UPLOAD_FAILED_MESSAGE, got.get('bulk'));
        System.assertEquals(0, [SELECT COUNT() FROM TransactionJournal WHERE ReferenceRecordId = :ast.Id]);
    }

    // ─── getRatesForAsset Tests ──────────────────────────────────────

    @IsTest
    static void testGetRatesForAsset_NoRates() {
        Asset ast = getTestAsset();

        Test.startTest();
        List<RLM_UsageUploaderController.RateInfoWrapper> rates =
            RLM_UsageUploaderController.getRatesForAsset(ast.Id);
        Test.stopTest();

        System.assertEquals(0, rates.size(), 'Asset without rate card entries should return empty list');
    }

    // The transform on uninserted rows. boundAssetReturnsTheRatesItBroughtToItsTarget and
    // unboundAssetStillReturnsItsOwnRates below cover the queries and the derived values on real rows.
    @IsTest
    static void testBuildRateInfoWrappers_MapsFieldsAndTiers() {
        // RateCardType and RateUnitOfMeasureName (on RateCardEntry and
        // RateAdjustmentByTier) and UsageResourceId (on AssetRateCardEntry) are
        // formula/derived fields — "Field is not writeable" even on an uninserted
        // sObject — and the RateCard relationship itself is "not editable" via
        // putSObject, so none of those can be faked here. This test covers the
        // pass-through mapping it CAN exercise (Rate, NegotiatedRate, dates) and the
        // tier/no-tier branches, not those specific derived values — rateCardName and
        // usageResourceName resolve to null, same as a real record with no match.
        Id fakeAssetId = getTestAsset().Id;
        Id fakeRceId = getTestUsageResource().Id; // any well-formed Id; never queried by the helper

        AssetRateCardEntry withTier = new AssetRateCardEntry(
            RateCardEntryId = fakeRceId,
            NegotiatedRate = 0.04,
            StartDate = Datetime.now().addDays(-30),
            EndDate = null
        );
        withTier.putSObject('RateCardEntry', new RateCardEntry(Rate = 0.05));

        AssetRateCardEntry noTier = new AssetRateCardEntry(
            RateCardEntryId = fakeAssetId, // distinct fake id from withTier's, so it has no tier
            StartDate = Datetime.now().addDays(-30)
        );
        noTier.putSObject('RateCardEntry', new RateCardEntry(Rate = 0.05));

        RateAdjustmentByTier tier = new RateAdjustmentByTier(
            RateCardEntryId = fakeRceId,
            LowerBound = 0,
            UpperBound = 100,
            AdjustmentType = 'Percentage',
            AdjustmentValue = 10
        );
        Map<Id, List<RateAdjustmentByTier>> tiersByRce =
            new Map<Id, List<RateAdjustmentByTier>>{ fakeRceId => new List<RateAdjustmentByTier>{ tier } };
        Map<Id, String> resourceNames = new Map<Id, String>{ fakeRceId => 'Data Storage' };

        List<RLM_UsageUploaderController.RateInfoWrapper> wrappers =
            RLM_UsageUploaderController.buildRateInfoWrappers(
                new List<AssetRateCardEntry>{ withTier, noTier }, new List<BindingObjectRateCardEntry>(),
                tiersByRce, resourceNames);

        System.assertEquals(2, wrappers.size());

        RLM_UsageUploaderController.RateInfoWrapper w0 = wrappers[0];
        System.assertEquals(0.05, w0.baseRate);
        System.assertEquals(0.04, w0.negotiatedRate);
        System.assertEquals(1, w0.tiers.size());
        System.assertEquals(10, w0.tiers[0].adjustmentValue);
        System.assertEquals('Percentage', w0.tiers[0].adjustmentType);

        RLM_UsageUploaderController.RateInfoWrapper w1 = wrappers[1];
        System.assertEquals(0.05, w1.baseRate);
        System.assertEquals(null, w1.tiers);
    }

    // Real rate card entries: a base rate of 0.05 and a tier card with two ranges, both active.
    private static List<RateCardEntry> insertRateCardEntries() {
        // A rate's unit must be of a Token or Currency class (platform validation, 264).
        UnitOfMeasureClass currencyClass = new UnitOfMeasureClass(Name = 'Uploader Test Currency',
            Code = 'RLM_UU_TEST_CUR', Type = 'Currency', Status = 'Draft');
        insert currencyClass;
        currencyClass.Status = 'Active';
        update currencyClass;
        UnitOfMeasure currencyUnit = new UnitOfMeasure(Name = 'Uploader Test Unit', UnitCode = 'RLMUUCU',
            Type = 'Currency', UnitOfMeasureClassId = currencyClass.Id, Status = 'Draft');
        insert currencyUnit;
        currencyUnit.Status = 'Active';
        update currencyUnit;

        Datetime start = Datetime.now().addDays(-10);
        List<RateCard> cards = new List<RateCard>{
            new RateCard(Name = 'Uploader Test Base', Type = 'Base', EffectiveFrom = start),
            new RateCard(Name = 'Uploader Test Tier', Type = 'Tier', EffectiveFrom = start)
        };
        insert cards;
        UsageResource ur = getTestUsageResource();
        List<RateCardEntry> entries = new List<RateCardEntry>{
            new RateCardEntry(RateCardId = cards[0].Id, UsageResourceId = ur.Id,
                RateUnitOfMeasureId = currencyUnit.Id, EffectiveFrom = start, Rate = 0.05),
            new RateCardEntry(RateCardId = cards[1].Id, UsageResourceId = ur.Id,
                RateUnitOfMeasureId = currencyUnit.Id, EffectiveFrom = start)
        };
        insert entries;
        insert new List<RateAdjustmentByTier>{
            new RateAdjustmentByTier(RateCardEntryId = entries[1].Id, LowerBound = 10, UpperBound = 100,
                AdjustmentType = 'Override', AdjustmentValue = 0.03),
            new RateAdjustmentByTier(RateCardEntryId = entries[1].Id, LowerBound = 1, UpperBound = 10,
                AdjustmentType = 'Override', AdjustmentValue = 0.04)
        };
        // An asset or binding rate needs an active entry, which is created as Draft. Status alone:
        // RateCardId can't be updated.
        update new List<RateCardEntry>{
            new RateCardEntry(Id = entries[0].Id, Status = 'Active'),
            new RateCardEntry(Id = entries[1].Id, Status = 'Active')
        };
        return entries;
    }

    private static Map<String, RLM_UsageUploaderController.RateInfoWrapper> ratesByCard(Id assetId) {
        Map<String, RLM_UsageUploaderController.RateInfoWrapper> byCard =
            new Map<String, RLM_UsageUploaderController.RateInfoWrapper>();
        for (RLM_UsageUploaderController.RateInfoWrapper w : RLM_UsageUploaderController.getRatesForAsset(assetId)) {
            Assert.isFalse(byCard.containsKey(w.rateCardName), 'One rate per card, got two for ' + w.rateCardName);
            byCard.put(w.rateCardName, w);
        }
        return byCard;
    }

    // An asset bound to an account, contract or custom object has no AssetRateCardEntry: its rates are
    // BindingObjectRateCardEntry rows on the target that name the asset as their source.
    @IsTest
    static void boundAssetReturnsTheRatesItBroughtToItsTarget() {
        Asset ast = getTestAsset();
        Id accountId = [SELECT AccountId FROM Asset WHERE Id = :ast.Id].AccountId;
        Asset other = new Asset(Name = 'Other Bound Asset', AccountId = accountId, Product2Id = ast.Product2Id);
        insert other;
        List<RateCardEntry> entries = insertRateCardEntries();
        Datetime start = Datetime.now().addDays(-5);
        Datetime finish = Datetime.now().addDays(5);
        insert new List<BindingObjectRateCardEntry>{
            new BindingObjectRateCardEntry(BindingObjectId = accountId, SourceAssetId = ast.Id,
                RateCardEntryId = entries[0].Id, NegotiatedRate = 0.02, EffectiveFrom = start, EffectiveTo = finish),
            new BindingObjectRateCardEntry(BindingObjectId = accountId, SourceAssetId = ast.Id,
                RateCardEntryId = entries[1].Id, EffectiveFrom = start, EffectiveTo = finish),
            new BindingObjectRateCardEntry(BindingObjectId = accountId, SourceAssetId = other.Id,
                RateCardEntryId = entries[0].Id, NegotiatedRate = 0.01, EffectiveFrom = start, EffectiveTo = finish)
        };

        Test.startTest();
        Map<String, RLM_UsageUploaderController.RateInfoWrapper> rates = ratesByCard(ast.Id);
        Test.stopTest();

        Assert.areEqual(new Set<String>{ 'Uploader Test Base', 'Uploader Test Tier' }, rates.keySet(),
            'Both cards of this asset, and nothing of the other asset on the same target');
        RLM_UsageUploaderController.RateInfoWrapper base = rates.get('Uploader Test Base');
        Assert.areEqual(entries[0].Id, base.rateCardEntryId);
        Assert.areEqual('Base', base.rateCardType);
        Assert.areEqual(getTestUsageResource().Id, base.usageResourceId);
        Assert.areEqual('Data Storage', base.usageResourceName);
        Assert.areEqual(0.05, base.baseRate);
        Assert.areEqual(0.02, base.negotiatedRate, 'The rate this asset negotiated, not the other asset\'s');
        Assert.isNotNull(base.rateUomName, 'The rate has a unit');
        Assert.areEqual(start.getTime() / 1000, base.startDate.getTime() / 1000);
        Assert.areEqual(finish.getTime() / 1000, base.endDate.getTime() / 1000);
        Assert.isNull(base.tiers, 'A base rate has no tiers');
        RLM_UsageUploaderController.RateInfoWrapper tier = rates.get('Uploader Test Tier');
        Assert.areEqual('Tier', tier.rateCardType);
        Assert.areEqual(2, tier.tiers.size());
        Assert.areEqual(0.04, tier.tiers[0].adjustmentValue, 'Tiers come lowest range first');
        Assert.areEqual(0.03, tier.tiers[1].adjustmentValue);
    }

    @IsTest
    static void unboundAssetStillReturnsItsOwnRates() {
        Asset ast = getTestAsset();
        List<RateCardEntry> entries = insertRateCardEntries();
        Datetime start = Datetime.now().addDays(-5);
        Datetime finish = Datetime.now().addDays(5);
        insert new AssetRateCardEntry(AssetId = ast.Id, RateCardEntryId = entries[0].Id,
            NegotiatedRate = 0.02, StartDate = start, EndDate = finish);

        Test.startTest();
        Map<String, RLM_UsageUploaderController.RateInfoWrapper> rates = ratesByCard(ast.Id);
        Test.stopTest();

        Assert.areEqual(new Set<String>{ 'Uploader Test Base' }, rates.keySet());
        RLM_UsageUploaderController.RateInfoWrapper base = rates.get('Uploader Test Base');
        Assert.areEqual(entries[0].Id, base.rateCardEntryId);
        Assert.areEqual('Base', base.rateCardType);
        Assert.areEqual(getTestUsageResource().Id, base.usageResourceId);
        Assert.areEqual('Data Storage', base.usageResourceName);
        Assert.areEqual(0.05, base.baseRate);
        Assert.areEqual(0.02, base.negotiatedRate);
        Assert.isNotNull(base.rateUomName, 'The rate has a unit');
        Assert.areEqual(start.getTime() / 1000, base.startDate.getTime() / 1000);
        Assert.areEqual(finish.getTime() / 1000, base.endDate.getTime() / 1000);
    }

    // Rows on both objects: all are shown, except that a rate card entry both hold is shown once,
    // from the asset's own row.
    @IsTest
    static void assetWithRowsOnBothObjectsReturnsEachRateCardEntryOnce() {
        Asset ast = getTestAsset();
        Id accountId = [SELECT AccountId FROM Asset WHERE Id = :ast.Id].AccountId;
        List<RateCardEntry> entries = insertRateCardEntries();
        Datetime start = Datetime.now().addDays(-5);
        insert new AssetRateCardEntry(AssetId = ast.Id, RateCardEntryId = entries[0].Id,
            NegotiatedRate = 0.02, StartDate = start);
        insert new List<BindingObjectRateCardEntry>{
            new BindingObjectRateCardEntry(BindingObjectId = accountId, SourceAssetId = ast.Id,
                RateCardEntryId = entries[0].Id, NegotiatedRate = 0.01, EffectiveFrom = start),
            new BindingObjectRateCardEntry(BindingObjectId = accountId, SourceAssetId = ast.Id,
                RateCardEntryId = entries[1].Id, EffectiveFrom = start)
        };

        Test.startTest();
        Map<String, RLM_UsageUploaderController.RateInfoWrapper> rates = ratesByCard(ast.Id);
        Test.stopTest();

        Assert.areEqual(new Set<String>{ 'Uploader Test Base', 'Uploader Test Tier' }, rates.keySet());
        Assert.areEqual(0.02, rates.get('Uploader Test Base').negotiatedRate, 'The asset\'s own row');
        Assert.areEqual(2, rates.get('Uploader Test Tier').tiers.size(), 'The row only the target has');
    }

    // Read on everything the rates need except the target's rows. Only the target query is refused:
    // the asset's own rates still come back, and a bound asset has none to show.
    @IsTest
    static void aCallerWithoutReadOnTheTargetRowsStillGetsTheAssetsOwnRates() {
        Asset unbound = getTestAsset();
        Id accountId = [SELECT AccountId FROM Asset WHERE Id = :unbound.Id].AccountId;
        Asset bound = new Asset(Name = 'Bound Asset', AccountId = accountId, Product2Id = unbound.Product2Id);
        insert bound;
        List<RateCardEntry> entries = insertRateCardEntries();
        Datetime start = Datetime.now().addDays(-5);
        insert new AssetRateCardEntry(AssetId = unbound.Id, RateCardEntryId = entries[0].Id,
            NegotiatedRate = 0.02, StartDate = start);
        insert new BindingObjectRateCardEntry(BindingObjectId = accountId, SourceAssetId = bound.Id,
            RateCardEntryId = entries[0].Id, NegotiatedRate = 0.01, EffectiveFrom = start);
        User rep;
        System.runAs(new User(Id = UserInfo.getUserId())) {
            rep = buildMinimalAccessUser();
            // The rating objects stay unreadable without a Rate Management system permission, whatever
            // object access is granted. It comes with a license.
            List<PermissionSetLicense> licenses = [SELECT Id FROM PermissionSetLicense WHERE DeveloperName = 'RatingRunTimePsl'];
            Assert.areEqual(1, licenses.size(), 'PRECONDITION: license not in this org: RatingRunTimePsl');
            Id licenseId = licenses[0].Id;
            insert new PermissionSetLicenseAssign(AssigneeId = rep.Id, PermissionSetLicenseId = licenseId);
            PermissionSet ps = new PermissionSet(Name = 'Usage_Own_Rates_Reader', Label = 'Usage Own Rates Reader',
                LicenseId = licenseId);
            ps.put('PermissionsRatingRunTimeUser', true);
            insert ps;
            List<ObjectPermissions> reads = new List<ObjectPermissions>();
            for (String objectName : new List<String>{ 'Account', 'Contact', 'Asset', 'Product2', 'UnitOfMeasureClass',
                'UnitOfMeasure', 'UsageResource', 'RateCard', 'RateCardEntry', 'RateAdjustmentByTier',
                'AssetRateCardEntry' }) {
                reads.add(new ObjectPermissions(ParentId = ps.Id, SobjectType = objectName, PermissionsRead = true));
            }
            insert reads;
            insert new PermissionSetAssignment(AssigneeId = rep.Id, PermissionSetId = ps.Id);
        }
        // Owning the account opens its assets, and with them the asset's own rows, unless the org's
        // default for Asset is Private. The precondition below then fails.
        update new Account(Id = accountId, OwnerId = rep.Id);

        Boolean targetReadRefused = false;
        List<RLM_UsageUploaderController.RateInfoWrapper> ownRates;
        List<RLM_UsageUploaderController.RateInfoWrapper> boundRates;
        Test.startTest();
        System.runAs(rep) {
            Assert.areEqual(0.05, [SELECT RateCardEntry.Rate FROM AssetRateCardEntry WHERE AssetId = :unbound.Id WITH USER_MODE].RateCardEntry.Rate,
                'PRECONDITION: the caller can read the asset\'s own row and its entry, so the target query is reached');
            try {
                List<BindingObjectRateCardEntry> unused = [SELECT Id FROM BindingObjectRateCardEntry WITH USER_MODE LIMIT 1];
            } catch (QueryException e) {
                targetReadRefused = true;
            }
            ownRates = RLM_UsageUploaderController.getRatesForAsset(unbound.Id);
            boundRates = RLM_UsageUploaderController.getRatesForAsset(bound.Id);
        }
        Test.stopTest();

        Assert.isTrue(targetReadRefused, 'PRECONDITION: the caller cannot read the target rows');
        Assert.areEqual(1, ownRates.size(), 'The asset\'s own rate is still shown');
        Assert.areEqual(entries[0].Id, ownRates[0].rateCardEntryId);
        Assert.areEqual(0.02, ownRates[0].negotiatedRate);
        Assert.areEqual(0, boundRates.size(), 'A bound asset shows no rates without the grant');
    }

    // SourceAssetId is optional, so without a guard a null asset would match every row that has none.
    @IsTest
    static void nullAssetReturnsNoRates() {
        Asset ast = getTestAsset();
        Id accountId = [SELECT AccountId FROM Asset WHERE Id = :ast.Id].AccountId;
        List<RateCardEntry> entries = insertRateCardEntries();
        insert new BindingObjectRateCardEntry(BindingObjectId = accountId, RateCardEntryId = entries[0].Id,
            EffectiveFrom = Datetime.now().addDays(-5));

        Test.startTest();
        List<RLM_UsageUploaderController.RateInfoWrapper> rates = RLM_UsageUploaderController.getRatesForAsset(null);
        Test.stopTest();

        Assert.areEqual(0, rates.size());
    }

    // ─── getGrantsForAsset Tests ──────────────────────────────────────

    @IsTest
    static void testGetGrantsForAsset_NoGrants() {
        Asset ast = getTestAsset();

        Test.startTest();
        List<RLM_UsageUploaderController.GrantInfoWrapper> grants =
            RLM_UsageUploaderController.getGrantsForAsset(ast.Id);
        Test.stopTest();

        System.assertEquals(0, grants.size(), 'Asset without entitlements should return empty list');
    }

    // ─── Current-bucket selection (todo 301) ──────────────────────────
    //
    // Buckets and entitlements cannot be inserted in a test (see the overage note below), so these
    // drive pickCurrentBuckets with in-memory rows in the shapes measured on 264: per entitlement a
    // term-length bucket whose parent is a UsageEntitlementAccount, and one child under it, either a
    // monthly bucket or an open-ended one. All start at the asset start.

    private static final Id TOKEN_TUE = '1B0000000000001';
    private static final Id CPU_TUE = '1B0000000000002';
    private static final Id BINDING = '1Gv000000000001';

    private static UsageEntitlementBucket bucket(
            String id, Id parentId, Id tueId, String startAt, String endAt, Decimal balance) {
        Map<String, Object> row = new Map<String, Object>{
            'Id' => id,
            'ParentId' => parentId,
            'TransactionUsageEntitlementId' => tueId,
            'EffectiveStartDateTime' => startAt,
            'EffectiveEndDateTime' => endAt,
            'BucketBalance' => balance
        };
        return (UsageEntitlementBucket) JSON.deserialize(JSON.serialize(row), UsageEntitlementBucket.class);
    }

    // A 12-month asset started on 2026-10-01 or 2026-11-01; its monthly bucket covers that month only.
    private static List<UsageEntitlementBucket> threeShapes(Integer startMonth) {
        Boolean nov = startMonth == 11;
        String start = nov ? '2026-11-01T00:00:00.000Z' : '2026-10-01T00:00:00.000Z';
        String monthEnd = nov ? '2026-11-30T23:59:59.000Z' : '2026-10-31T23:59:59.000Z';
        String termEnd = nov ? '2027-10-31T23:59:59.000Z' : '2027-09-30T23:59:59.000Z';
        return new List<UsageEntitlementBucket>{
            // Term buckets first: the old pick took the first row per entitlement among equal starts.
            bucket('1B3000000000001', BINDING, TOKEN_TUE, start, termEnd, 0),
            bucket('1B3000000000002', BINDING, CPU_TUE, start, termEnd, 0),
            bucket('1B3000000000003', '1B3000000000001', TOKEN_TUE, start, monthEnd, 10000),
            bucket('1B3000000000004', '1B3000000000002', CPU_TUE, start, null, 0)
        };
    }

    @IsTest
    static void pickCurrentBuckets_takesTheMonthlyBucketOverTheTermAndOpenOnesThatShareItsStart() {
        Datetime asOf = Datetime.newInstanceGmt(2026, 11, 28, 12, 0, 0);
        Map<Id, UsageEntitlementBucket> picked =
            RLM_UsageUploaderController.pickCurrentBuckets(threeShapes(11), asOf);

        System.assertEquals('1B3000000000003', String.valueOf(picked.get(TOKEN_TUE).Id).left(15),
            'The monthly bucket covering now carries the balance; the term bucket ties on start');
        System.assertEquals(10000, picked.get(TOKEN_TUE).BucketBalance);
        System.assert(!picked.containsKey(CPU_TUE),
            'An entitlement whose only child is open-ended has no period bucket: none, not a zero bucket');
    }

    @IsTest
    static void pickCurrentBuckets_reportsNoneAfterABackdatedAssetsFirstPeriod() {
        // A backdated asset gets a monthly bucket for its first period only; after it, only the
        // term bucket covers now, and it is not a per-period figure.
        Datetime asOf = Datetime.newInstanceGmt(2026, 11, 28, 12, 0, 0);
        Map<Id, UsageEntitlementBucket> picked =
            RLM_UsageUploaderController.pickCurrentBuckets(threeShapes(10), asOf);

        System.assert(picked.isEmpty(), 'No monthly bucket covers now, so no bucket is current: ' + picked);
    }

    @IsTest
    static void pickCurrentBuckets_coversTheWholeMonthAndNotTheDayAfter() {
        List<UsageEntitlementBucket> buckets = threeShapes(10);
        System.assert(RLM_UsageUploaderController.pickCurrentBuckets(
            buckets, Datetime.newInstanceGmt(2026, 10, 1, 0, 0, 0)).containsKey(TOKEN_TUE), 'first instant');
        System.assert(RLM_UsageUploaderController.pickCurrentBuckets(
            buckets, Datetime.newInstanceGmt(2026, 10, 31, 23, 59, 59)).containsKey(TOKEN_TUE), 'last instant');
        System.assert(!RLM_UsageUploaderController.pickCurrentBuckets(
            buckets, Datetime.newInstanceGmt(2026, 11, 1, 0, 0, 0)).containsKey(TOKEN_TUE), 'next month');
    }

    // Two assets bound to one account share a wallet. The second gets no term bucket of its own: its
    // children hang under the first asset's. So its list, the one built from its own entitlements, holds
    // no parent at all (measured on 264). Two entitlements with a dated child, one of them a real zero,
    // and one with only an open-ended child.
    @IsTest
    static void pickCurrentBuckets_takesTheSecondAssetsOwnBucketUnderTheFirstAssetsParent() {
        Id throughputTue = '1B0000000000003';
        String start = '2026-11-01T00:00:00.000Z';
        String monthEnd = '2026-11-30T23:59:59.000Z';
        List<UsageEntitlementBucket> secondAssetsOwn = new List<UsageEntitlementBucket>{
            bucket('1B3000000000011', '1B3000000000001', TOKEN_TUE, start, monthEnd, 10),
            bucket('1B3000000000012', '1B3000000000002', CPU_TUE, start, monthEnd, 0),
            bucket('1B3000000000013', '1B3000000000005', throughputTue, start, null, 0)
        };
        Map<Id, UsageEntitlementBucket> picked = RLM_UsageUploaderController.pickCurrentBuckets(
            secondAssetsOwn, Datetime.newInstanceGmt(2026, 11, 28, 12, 0, 0));

        Assert.areEqual(new Set<Id>{ TOKEN_TUE, CPU_TUE }, picked.keySet(),
            'Both dated children are current; the open-ended one is no period bucket');
        Assert.areEqual(10, picked.get(TOKEN_TUE).BucketBalance, 'Its own balance, not the 20 of both assets');
        Assert.areEqual(0, picked.get(CPU_TUE).BucketBalance, 'A real zero is a bucket, not a missing one');
    }

    // ─── Overage resolution ───────────────────────────────────────────
    //
    // 264 removed TransactionUsageEntitlement.ChargeForOverage, so overage is re-sourced from
    // ProductUsageResourcePolicy. These tests drive OverageLookup directly, which is the seam
    // that makes the resolution assertable: TransactionUsageEntitlement is transactional and
    // its ProductId is not createable, so a test cannot insert an entitlement to drive
    // getGrantsForAsset end to end — but it can assert the exact logic that reads one.

    /**
     * An Anchor entitlement resolves from its own product+resource row.
     */
    @IsTest
    static void testOverageLookup_ResolvesOwnProductResourceRow() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();

        RLM_UsageUploaderController.OverageLookup lookup =
            new RLM_UsageUploaderController.OverageLookup();
        lookup.add(ast.Product2Id, ur.Id, null, null, 'Yes');

        System.assertEquals(
            'Yes',
            lookup.resolve(ast.Product2Id, ur.Id, null),
            'An Anchor entitlement must resolve from its own product+resource policy row'
        );
    }

    /**
     * Regression lock for the Pack and Commit case.
     *
     * Only an Anchor product's policy row may carry a UsageOveragePolicy — the platform rejects
     * it on Pack and Commit — so a Pack or Commit entitlement never has a row under its own
     * product. It must fall back to the resource's Anchor-owned value. Resolving strictly on
     * product+resource blanks these out: on the built 264 org, 8 of 14 entitlements are
     * non-Anchor and 7 of them share a resource with an Anchor that does carry a policy.
     */
    @IsTest
    static void testOverageLookup_FallsBackToResourceForNonAnchorProduct() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();

        Product2 packProduct = new Product2(
            Name = 'Pack Sharing The Anchor Resource',
            IsActive = true,
            UsageModelType = 'Pack'
        );
        insert packProduct;

        // Only the Anchor has a policy row, which is the only shape the platform allows.
        RLM_UsageUploaderController.OverageLookup lookup =
            new RLM_UsageUploaderController.OverageLookup();
        lookup.add(ast.Product2Id, ur.Id, null, null, 'Yes');

        System.assertEquals(
            'Yes',
            lookup.resolve(packProduct.Id, ur.Id, null),
            'A Pack entitlement must inherit the resource\'s Anchor-owned overage value, not blank'
        );
    }

    /**
     * Two Anchors disagreeing about one resource is genuinely ambiguous, so the fallback must
     * withdraw rather than return whichever row SOQL happened to yield last.
     */
    @IsTest
    static void testOverageLookup_WithholdsWhenTwoProductsDisagreeOnOneResource() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();

        Product2 secondAnchor = new Product2(
            Name = 'Second Anchor On Same Resource',
            IsActive = true,
            UsageModelType = 'Anchor'
        );
        insert secondAnchor;

        Product2 unrelatedPack = new Product2(
            Name = 'Pack With No Row Of Its Own',
            IsActive = true,
            UsageModelType = 'Pack'
        );
        insert unrelatedPack;

        RLM_UsageUploaderController.OverageLookup lookup =
            new RLM_UsageUploaderController.OverageLookup();
        lookup.add(ast.Product2Id, ur.Id, null, null, 'Yes');
        lookup.add(secondAnchor.Id, ur.Id, null, null, 'No');

        System.assertEquals(
            null,
            lookup.resolve(unrelatedPack.Id, ur.Id, null),
            'A resource two Anchors disagree about must resolve to null, not to either value'
        );

        // Each Anchor still resolves its own row unambiguously.
        System.assertEquals(
            'Yes',
            lookup.resolve(ast.Product2Id, ur.Id, null),
            'An exact product+resource match must survive resource-level ambiguity'
        );
        System.assertEquals(
            'No',
            lookup.resolve(secondAnchor.Id, ur.Id, null),
            'An exact product+resource match must survive resource-level ambiguity'
        );
    }

    /**
     * ProductUsageResourcePolicy also carries ProductSellingModelId, so two rows for one
     * product+resource pair are schema-legal. Disagreeing rows must withhold rather than let
     * SOQL order decide.
     */
    @IsTest
    static void testOverageLookup_WithholdsWhenOnePairHasConflictingRows() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();

        RLM_UsageUploaderController.OverageLookup lookup =
            new RLM_UsageUploaderController.OverageLookup();
        lookup.add(ast.Product2Id, ur.Id, null, null, 'Yes');
        lookup.add(ast.Product2Id, ur.Id, null, null, 'No');

        System.assertEquals(
            null,
            lookup.resolve(ast.Product2Id, ur.Id, null),
            'Conflicting rows for one product+resource pair must resolve to null'
        );
    }

    /**
     * A resource with no overage policy at all resolves to null, and a null resource cannot
     * match on the product alone.
     */
    @IsTest
    static void testOverageLookup_ResolvesNullWhenNothingGoverns() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();

        RLM_UsageUploaderController.OverageLookup empty =
            new RLM_UsageUploaderController.OverageLookup();

        System.assertEquals(
            null,
            empty.resolve(ast.Product2Id, ur.Id, null),
            'A resource with no overage policy must resolve to null'
        );
        System.assertEquals(
            null,
            empty.resolve(ast.Product2Id, null, null),
            'A missing resource must not match on the product alone'
        );

        // A row with no resource is unkeyable and must be ignored outright.
        RLM_UsageUploaderController.OverageLookup lookup =
            new RLM_UsageUploaderController.OverageLookup();
        lookup.add(ast.Product2Id, null, null, null, 'Yes');
        System.assertEquals(
            null,
            lookup.resolve(ast.Product2Id, ur.Id, null),
            'A policy row with no usage resource must not be resolvable'
        );
    }

    // Overage periods (todo 121). activateRatingRecords keeps several Active associations for
    // one product and resource when their periods do not overlap, so a policy that changes over
    // time arrives as rows that disagree on purpose. Each entitlement resolves against the rows
    // whose period contains its start.

    private static Datetime gmt(Integer year, Integer month, Integer day) {
        return Datetime.newInstanceGmt(year, month, day, 0, 0, 0);
    }

    /**
     * Two non-overlapping periods with different values: each entitlement gets its own period's
     * value, on the Anchor's own row and through the resource fallback alike. The period-blind
     * lookup read the two rows as a conflict and blanked both.
     */
    @IsTest
    static void testOverageLookup_ResolvesEachPeriodOfATimeVaryingPolicy() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();
        Product2 packProduct = new Product2(Name = 'Pack On A Time-Varying Resource', IsActive = true, UsageModelType = 'Pack');
        insert packProduct;

        RLM_UsageUploaderController.OverageLookup lookup =
            new RLM_UsageUploaderController.OverageLookup();
        lookup.add(ast.Product2Id, ur.Id, gmt(2026, 1, 1), Datetime.newInstanceGmt(2026, 6, 30, 23, 59, 59), 'Yes');
        lookup.add(ast.Product2Id, ur.Id, gmt(2026, 7, 1), null, 'No');

        System.assertEquals('Yes', lookup.resolve(ast.Product2Id, ur.Id, gmt(2026, 3, 1)), 'first period, own row');
        System.assertEquals('No', lookup.resolve(ast.Product2Id, ur.Id, gmt(2026, 8, 1)), 'second period, own row');
        System.assertEquals('Yes', lookup.resolve(packProduct.Id, ur.Id, gmt(2026, 3, 1)), 'first period, resource fallback');
        System.assertEquals('No', lookup.resolve(packProduct.Id, ur.Id, gmt(2026, 8, 1)), 'second period, resource fallback');
        System.assertEquals('Yes', lookup.resolve(ast.Product2Id, ur.Id, Datetime.newInstanceGmt(2026, 6, 30, 23, 59, 59)),
            'the last instant of a period belongs to it');
        System.assertEquals('No', lookup.resolve(ast.Product2Id, ur.Id, gmt(2026, 7, 1)),
            'the first instant of a period belongs to it');
    }

    /**
     * The ambiguity guard still fires, but only where the disagreeing rows share a period. Two
     * overlapping rows (from March) disagree: before March only one row counts and answers;
     * from March both count and the answer is unknown.
     */
    @IsTest
    static void testOverageLookup_WithholdsOnlyWhenRowsDisagreeForTheSamePeriod() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();
        Product2 secondAnchor = new Product2(Name = 'Second Anchor From March', IsActive = true, UsageModelType = 'Anchor');
        Product2 packProduct = new Product2(Name = 'Pack With No Row Of Its Own', IsActive = true, UsageModelType = 'Pack');
        insert new List<Product2>{ secondAnchor, packProduct };

        // Two Anchors disagreeing about one resource, from March.
        RLM_UsageUploaderController.OverageLookup anchors =
            new RLM_UsageUploaderController.OverageLookup();
        anchors.add(ast.Product2Id, ur.Id, gmt(2026, 1, 1), null, 'Yes');
        anchors.add(secondAnchor.Id, ur.Id, gmt(2026, 3, 1), null, 'No');
        System.assertEquals('Yes', anchors.resolve(packProduct.Id, ur.Id, gmt(2026, 2, 1)),
            'Before March only one Anchor governs the resource');
        System.assertEquals(null, anchors.resolve(packProduct.Id, ur.Id, gmt(2026, 4, 1)),
            'From March two Anchors disagree about the same period: unknown');

        // Two rows for one product+resource pair disagreeing, from March.
        RLM_UsageUploaderController.OverageLookup pair =
            new RLM_UsageUploaderController.OverageLookup();
        pair.add(ast.Product2Id, ur.Id, gmt(2026, 1, 1), null, 'Yes');
        pair.add(ast.Product2Id, ur.Id, gmt(2026, 3, 1), null, 'No');
        System.assertEquals('Yes', pair.resolve(ast.Product2Id, ur.Id, gmt(2026, 2, 1)),
            'Before March only one row covers the pair');
        System.assertEquals(null, pair.resolve(ast.Product2Id, ur.Id, gmt(2026, 4, 1)),
            'From March the pair\'s rows disagree about the same period: unknown');
    }

    /**
     * An entitlement whose start no row covers, or which has no start, falls back to every row:
     * the period-blind rule. Agreeing rows still answer, and disagreeing ones are unknown.
     */
    @IsTest
    static void testOverageLookup_UsesEveryRowWhenNoPeriodCoversTheStart() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();

        RLM_UsageUploaderController.OverageLookup agreeing =
            new RLM_UsageUploaderController.OverageLookup();
        agreeing.add(ast.Product2Id, ur.Id, gmt(2026, 1, 1), gmt(2026, 6, 30), 'Yes');
        agreeing.add(ast.Product2Id, ur.Id, gmt(2026, 7, 1), gmt(2026, 12, 31), 'Yes');
        System.assertEquals('Yes', agreeing.resolve(ast.Product2Id, ur.Id, gmt(2025, 6, 1)), 'before every period');
        System.assertEquals('Yes', agreeing.resolve(ast.Product2Id, ur.Id, null), 'no start');

        RLM_UsageUploaderController.OverageLookup disagreeing =
            new RLM_UsageUploaderController.OverageLookup();
        disagreeing.add(ast.Product2Id, ur.Id, gmt(2026, 1, 1), gmt(2026, 6, 30), 'Yes');
        disagreeing.add(ast.Product2Id, ur.Id, gmt(2026, 7, 1), gmt(2026, 12, 31), 'No');
        System.assertEquals(null, disagreeing.resolve(ast.Product2Id, ur.Id, gmt(2025, 6, 1)),
            'Outside every period, disagreeing rows give no answer');
    }

    /**
     * Covers the period fields in the query: two Active associations for one product and
     * resource, one ending before the other starts, each with its own overage policy.
     */
    @IsTest
    static void testLoadOverageLookup_ReadsEachPeriodOfATimeVaryingPolicy() {
        UsageResource ur = getTestUsageResource();
        ProductUsageResource firstPeriod = [
            SELECT Id, ProductId, UsageResourceId, EffectiveStartDate
            FROM ProductUsageResource
            WHERE UsageResourceId = :ur.Id AND Status = 'Active'
            LIMIT 1
        ];
        // The platform refuses an end date before today, so the change of policy is in the future.
        Datetime changeAt = Datetime.now().addDays(10);
        firstPeriod.EffectiveEndDate = changeAt.addSeconds(-1);
        update firstPeriod;
        insert new ProductUsageResourcePolicy(
            ProductUsageResourceId = firstPeriod.Id,
            UsageOveragePolicyId = buildOveragePolicy('First Period Policy', 'Yes'),
            RatingFrequencyPolicyId = buildRatingFrequencyPolicy('First Period Rating'),
            UsageAggregationPolicyId = buildAggregationPolicy('First Period Agg', 'TEST_AGG_FIRST')
        );

        ProductUsageResource secondPeriod = new ProductUsageResource(
            ProductId = firstPeriod.ProductId,
            UsageResourceId = firstPeriod.UsageResourceId,
            Status = 'Draft',
            EffectiveStartDate = changeAt,
            IsOptional = false
        );
        insert secondPeriod;
        insert new ProductUsageResourcePolicy(
            ProductUsageResourceId = secondPeriod.Id,
            UsageOveragePolicyId = buildOveragePolicy('Second Period Policy', 'No'),
            RatingFrequencyPolicyId = buildRatingFrequencyPolicy('Second Period Rating'),
            UsageAggregationPolicyId = buildAggregationPolicy('Second Period Agg', 'TEST_AGG_SECOND')
        );
        secondPeriod.Status = 'Active';
        update secondPeriod;

        Test.startTest();
        RLM_UsageUploaderController.OverageLookup lookup =
            RLM_UsageUploaderController.loadOverageLookup(new Set<Id>{ ur.Id });
        Test.stopTest();

        System.assertEquals('Yes', lookup.resolve(firstPeriod.ProductId, ur.Id, Datetime.now()),
            'An entitlement starting in the first period reads the first policy');
        System.assertEquals('No', lookup.resolve(firstPeriod.ProductId, ur.Id, changeAt.addDays(5)),
            'An entitlement starting in the second period reads the second policy');
    }

    /**
     * Covers the query itself — the traversal, the UsageOveragePolicyId filter, and USER_MODE —
     * against real ProductUsageResourcePolicy and UsageOveragePolicy records.
     */
    @IsTest
    static void testLoadOverageLookup_ReadsPolicyFromTheOrg() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();
        ProductUsageResource pur = [
            SELECT Id, ProductId, UsageResourceId FROM ProductUsageResource LIMIT 1
        ];

        UsageOveragePolicy overagePolicy = new UsageOveragePolicy(
            Name = 'Test Overage Policy',
            OverageChargeable = 'Yes'
        );
        insert overagePolicy;

        // The platform requires a rating frequency alongside the overage policy whenever the
        // product is Anchor — "Complete this field when the product associated with the product
        // usage resource is of Anchor usage model type" — which is the same Anchor-centric rule
        // that makes the resource-level fallback in OverageLookup necessary.
        RatingFrequencyPolicy ratingPolicy = new RatingFrequencyPolicy(
            Name = 'Test Rating Frequency Policy',
            RatingPeriod = 'Monthly'
        );
        insert ratingPolicy;

        // UsageAggregationPolicyId points at UsageResourceBillingPolicy, not at an object of
        // the field's own name, and is required on an Anchor row for the same reason.
        UsageResourceBillingPolicy aggregationPolicy = new UsageResourceBillingPolicy(
            Name = 'Test Aggregation Policy',
            Code = 'TEST_AGG',
            Status = 'Draft'
        );
        insert aggregationPolicy;

        insert new ProductUsageResourcePolicy(
            ProductUsageResourceId = pur.Id,
            UsageOveragePolicyId = overagePolicy.Id,
            RatingFrequencyPolicyId = ratingPolicy.Id,
            UsageAggregationPolicyId = aggregationPolicy.Id
        );

        Test.startTest();
        RLM_UsageUploaderController.OverageLookup lookup =
            RLM_UsageUploaderController.loadOverageLookup(new Set<Id>{ ur.Id });
        Test.stopTest();

        System.assertEquals(
            'Yes',
            lookup.resolve(pur.ProductId, ur.Id, null),
            'The policy row inserted for this product and resource must be readable'
        );
    }

    /**
     * A Draft duplicate association must not be read. This reproduces the state a reloaded
     * dataset leaves behind: SFDMU cannot delete Active records, so a rerun inserts a fresh
     * Draft ProductUsageResource with its own policy children overlapping the Active row, and
     * activateRatingRecords step 2.5a exists to clear exactly that.
     *
     * The consequence is worse than a stale read. A Draft row disagreeing with the Active one
     * on the same product and resource trips OverageLookup's ambiguity guard, so an unfiltered
     * query does not merely risk the wrong answer — it blanks the correct one. Mutation-tested:
     * removing `ProductUsageResource.Status = 'Active'` fails this test with
     * `Expected: Yes, Actual: null`, i.e. the guard withholding rather than 'No' winning.
     */
    @IsTest
    static void testLoadOverageLookup_IgnoresPolicyOnADraftDuplicateAssociation() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();
        ProductUsageResource activePur = [
            SELECT Id, ProductId, UsageResourceId
            FROM ProductUsageResource
            WHERE UsageResourceId = :ur.Id AND Status = 'Active'
            LIMIT 1
        ];

        insert new ProductUsageResourcePolicy(
            ProductUsageResourceId = activePur.Id,
            UsageOveragePolicyId = buildOveragePolicy('Active Policy', 'Yes'),
            RatingFrequencyPolicyId = buildRatingFrequencyPolicy('Active Rating'),
            UsageAggregationPolicyId = buildAggregationPolicy('Active Agg', 'TEST_AGG_ACTIVE')
        );

        // The duplicate the reload leaves behind: same product and resource, left in Draft,
        // carrying a policy that disagrees with the Active one.
        ProductUsageResource draftDuplicate = new ProductUsageResource(
            ProductId = activePur.ProductId,
            UsageResourceId = activePur.UsageResourceId,
            Status = 'Draft',
            EffectiveStartDate = Datetime.now().addDays(-30),
            IsOptional = false
        );
        insert draftDuplicate;

        insert new ProductUsageResourcePolicy(
            ProductUsageResourceId = draftDuplicate.Id,
            UsageOveragePolicyId = buildOveragePolicy('Stale Draft Policy', 'No'),
            RatingFrequencyPolicyId = buildRatingFrequencyPolicy('Draft Rating'),
            UsageAggregationPolicyId = buildAggregationPolicy('Draft Agg', 'TEST_AGG_DRAFT')
        );

        Test.startTest();
        RLM_UsageUploaderController.OverageLookup lookup =
            RLM_UsageUploaderController.loadOverageLookup(new Set<Id>{ ur.Id });
        Test.stopTest();

        System.assertEquals(
            'Yes',
            lookup.resolve(activePur.ProductId, ur.Id, null),
            'The Active association governs; a Draft duplicate must neither supply the value ' +
            'nor blank it by disagreeing'
        );
    }

    private static Id buildOveragePolicy(String name, String chargeable) {
        UsageOveragePolicy p = new UsageOveragePolicy(
            Name = name,
            OverageChargeable = chargeable
        );
        insert p;
        return p.Id;
    }

    private static Id buildRatingFrequencyPolicy(String name) {
        RatingFrequencyPolicy p = new RatingFrequencyPolicy(
            Name = name,
            RatingPeriod = 'Monthly'
        );
        insert p;
        return p.Id;
    }

    private static Id buildAggregationPolicy(String name, String code) {
        UsageResourceBillingPolicy p = new UsageResourceBillingPolicy(
            Name = name,
            Code = code,
            Status = 'Draft'
        );
        insert p;
        return p.Id;
    }

    /**
     * The fail-soft USER_MODE path. Nothing in this repo grants read on
     * ProductUsageResourcePolicy or UsageOveragePolicy, so a low-permission caller's query
     * throws and the catch degrades to a blank overage column rather than taking the whole
     * grants wire down with it.
     *
     * Asserting only "the lookup came back empty" would not test the catch at all — an org
     * that happened to grant the chain would pass identically, and so would a build with the
     * catch deleted if the query never threw. So the query is first shown to throw for this
     * user, which makes the assertion below evidence about the catch specifically. Remove the
     * catch, or narrow it to the wrong exception type, and this test fails.
     */
    @IsTest
    static void testLoadOverageLookup_DegradesToBlankWhenCallerCannotReadPolicies() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();
        Set<Id> resourceIds = new Set<Id>{ ur.Id };
        User lowPermission = buildMinimalAccessUser();

        Boolean rawQueryWasDenied = false;
        RLM_UsageUploaderController.OverageLookup lookup = null;

        System.runAs(lowPermission) {
            try {
                // Negative control: the same traversal the method runs, unguarded.
                List<ProductUsageResourcePolicy> denied = [
                    SELECT Id
                    FROM ProductUsageResourcePolicy
                    WHERE ProductUsageResource.UsageResourceId IN :resourceIds
                    WITH USER_MODE
                ];
                System.debug('policy rows visible to a minimal user: ' + denied.size());
            } catch (QueryException e) {
                rawQueryWasDenied = true;
            }

            lookup = RLM_UsageUploaderController.loadOverageLookup(resourceIds);
        }

        System.assertEquals(
            true,
            rawQueryWasDenied,
            'Premise of this test: a minimal-access user must be denied the policy chain. ' +
            'If this org grants it, the assertions below prove nothing about the catch'
        );
        System.assertNotEquals(
            null,
            lookup,
            'A denied caller must still receive a lookup'
        );
        System.assertEquals(
            null,
            lookup.resolve(ast.Product2Id, ur.Id, null),
            'A denied caller must get a blank overage column, not a QueryException'
        );
    }

    /**
     * The least-privileged standard profile the org offers, for exercising USER_MODE denial.
     * 'Minimum Access - Salesforce' sorts before 'Standard User', so it wins where it exists
     * and orgs without it still get a user that lacks the Revenue Cloud policy objects.
     */
    private static User buildMinimalAccessUser() {
        Profile leastPrivileged = [
            SELECT Id
            FROM Profile
            WHERE Name IN ('Minimum Access - Salesforce', 'Standard User')
            ORDER BY Name ASC
            LIMIT 1
        ];

        User u = new User(
            ProfileId = leastPrivileged.Id,
            LastName = 'Overage',
            Email = 'rlm.overage.minimal@example.com',
            Username = 'rlm.overage.minimal.' + Datetime.now().getTime() + '@example.com',
            Alias = 'rlmovg',
            TimeZoneSidKey = 'America/Los_Angeles',
            LocaleSidKey = 'en_US',
            EmailEncodingKey = 'UTF-8',
            LanguageLocaleKey = 'en_US'
        );
        insert u;
        return u;
    }

    /**
     * No resources means no query and an empty lookup, not a wasted SOQL call.
     */
    @IsTest
    static void testLoadOverageLookup_SkipsQueryWhenNoResources() {
        Integer before = Limits.getQueries();

        RLM_UsageUploaderController.OverageLookup lookup =
            RLM_UsageUploaderController.loadOverageLookup(new Set<Id>());

        System.assertEquals(
            before,
            Limits.getQueries(),
            'An empty resource set must not consume a SOQL query'
        );
        System.assertEquals(
            null,
            lookup.resolve(getTestAsset().Product2Id, getTestUsageResource().Id, null),
            'An empty lookup must resolve to null'
        );
    }

    // ─── Wrapper Class Coverage ───────────────────────────────────────

    @IsTest
    static void testWrapperClassInstantiation() {
        // Exercise RateInfoWrapper
        RLM_UsageUploaderController.RateInfoWrapper rw = new RLM_UsageUploaderController.RateInfoWrapper();
        rw.rateCardEntryId = null;
        rw.rateCardName = 'Test';
        rw.rateCardType = 'Standard';
        rw.usageResourceId = null;
        rw.usageResourceName = 'Test Resource';
        rw.baseRate = 10.0;
        rw.negotiatedRate = 8.0;
        rw.rateUomName = 'USD';
        rw.startDate = Datetime.now();
        rw.endDate = Datetime.now().addDays(365);
        rw.tiers = new List<RLM_UsageUploaderController.TierInfo>();

        // Exercise TierInfo
        RLM_UsageUploaderController.TierInfo ti = new RLM_UsageUploaderController.TierInfo();
        ti.lowerBound = 0;
        ti.upperBound = 100;
        ti.adjustmentType = 'Override';
        ti.adjustmentValue = 0.05;
        ti.rateUomName = 'USD';

        // Exercise GrantInfoWrapper
        RLM_UsageUploaderController.GrantInfoWrapper gw = new RLM_UsageUploaderController.GrantInfoWrapper();
        gw.entitlementId = null;
        gw.entitlementName = 'TUE-001';
        gw.usageResourceId = null;
        gw.usageResourceName = 'Compute Time';
        gw.entitlementQuantity = 1000;
        gw.usageModelType = 'Anchor';
        gw.grantType = 'Grant';
        gw.chargeForOverage = 'Yes';
        gw.startDate = Datetime.now();
        gw.endDate = Datetime.now().addDays(30);
        gw.bucketBalance = 800;
        gw.consumedEntitlement = 200;
        gw.totalConsumedEntitlement = 200;

        // Exercise UomOption
        RLM_UsageUploaderController.UomOption uOpt = new RLM_UsageUploaderController.UomOption();
        uOpt.uomId = null;
        uOpt.uomName = 'Gigabyte';
        uOpt.uomCode = 'GB';

        // Exercise UsageResourceWrapper new fields
        RLM_UsageUploaderController.UsageResourceWrapper urw = new RLM_UsageUploaderController.UsageResourceWrapper();
        urw.unitOfMeasureClassId = null;
        urw.availableUoms = new List<RLM_UsageUploaderController.UomOption>{ uOpt };

        // Verify no exceptions thrown
        System.assertNotEquals(null, rw.rateCardName);
        System.assertNotEquals(null, gw.entitlementName);
        System.assertEquals('Gigabyte', uOpt.uomName);
        System.assertEquals(1, urw.availableUoms.size());
    }

    @IsTest
    static void testBulkUploadUsage_AllValid() {
        Asset ast = getTestAsset();

        List<RLM_UsageUploaderController.UsageEntry> entries = new List<RLM_UsageUploaderController.UsageEntry>();

        RLM_UsageUploaderController.UsageEntry e1 = new RLM_UsageUploaderController.UsageEntry();
        e1.usageResourceName = 'data storage'; // test case-insensitive matching
        e1.quantity = 500;
        e1.transactionDate = Date.today();
        entries.add(e1);

        Test.startTest();
        RLM_UsageUploaderController.BulkUploadResult result =
            RLM_UsageUploaderController.bulkUploadUsage(ast.Id, entries);
        Test.stopTest();

        System.assertEquals(1, result.successCount);
        System.assertEquals(0, result.errorCount);
    }

    @IsTest
    static void testValidateUsageEntries_ByResourceId() {
        Asset ast = getTestAsset();
        UsageResource ur = getTestUsageResource();

        List<RLM_UsageUploaderController.UsageEntry> entries = new List<RLM_UsageUploaderController.UsageEntry>();
        RLM_UsageUploaderController.UsageEntry e = new RLM_UsageUploaderController.UsageEntry();
        e.usageResourceId = ur.Id;
        e.quantity = 75;
        e.transactionDate = Date.today();
        entries.add(e);

        Test.startTest();
        List<RLM_UsageUploaderController.ValidationResult> results =
            RLM_UsageUploaderController.validateUsageEntries(ast.Id, entries);
        Test.stopTest();

        System.assertEquals(1, results.size());
        System.assertEquals(true, results[0].isValid);
        System.assertEquals(ur.Id, results[0].resolvedResourceId);
    }
}