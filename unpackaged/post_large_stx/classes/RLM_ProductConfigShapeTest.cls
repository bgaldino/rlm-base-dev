@IsTest
public class RLM_ProductConfigShapeTest {
    private static Integer counter = 0;

    private static AttributeDefinition newDefinition() {
        return newDefinition(null);
    }

    private static AttributeDefinition newDefinition(Id picklistId) {
        counter++;
        String developerName = 'RLMTest_Shape_' + counter;
        AttributeDefinition definition = new AttributeDefinition(
            Name = developerName,
            Label = developerName,
            DeveloperName = developerName,
            Code = developerName.toUpperCase(),
            DataType = picklistId == null ? 'Text' : 'Picklist',
            PicklistId = picklistId,
            IsActive = true
        );
        insert definition;
        return definition;
    }

    private static ProductClassification newClassification() {
        counter++;
        ProductClassification classification = new ProductClassification(
            Name = 'RLMTest Shape Classification ' + counter,
            Code = 'RLMTEST_SHAPE_PC_' + counter,
            Status = 'Active'
        );
        insert classification;
        return classification;
    }

    /** An attribute on a classification. The platform copies the required flag on insert, so it is set by update. */
    private static ProductClassificationAttr classificationAttr(
        Id classificationId,
        Boolean isRequired,
        String defaultValue,
        String status
    ) {
        return classificationAttr(classificationId, newDefinition(), isRequired, defaultValue, status);
    }

    private static ProductClassificationAttr classificationAttr(
        Id classificationId,
        AttributeDefinition definition,
        Boolean isRequired,
        String defaultValue,
        String status
    ) {
        ProductClassificationAttr row = new ProductClassificationAttr(
            Name = definition.Name,
            ProductClassificationId = classificationId,
            AttributeDefinitionId = definition.Id,
            Status = status
        );
        insert row;
        update new ProductClassificationAttr(Id = row.Id, IsRequired = isRequired, DefaultValue = defaultValue);
        return row;
    }

    private static Product2 newProduct(String code, Id classificationId) {
        Product2 product = new Product2(Name = code, ProductCode = code, IsActive = true, BasedOnId = classificationId);
        insert product;
        return product;
    }

    /** The product's own row for a classification attribute: the one the platform made, else a new one. */
    private static ProductAttributeDefinition ownRow(Id product2Id, ProductClassificationAttr classAttr) {
        List<ProductAttributeDefinition> existing = [
            SELECT Id FROM ProductAttributeDefinition
            WHERE Product2Id = :product2Id AND AttributeDefinitionId = :classAttr.AttributeDefinitionId
        ];
        if (!existing.isEmpty()) {
            return existing[0];
        }
        ProductAttributeDefinition row = new ProductAttributeDefinition(
            Name = classAttr.Name,
            Product2Id = product2Id,
            AttributeDefinitionId = classAttr.AttributeDefinitionId,
            ProductClassificationAttributeId = classAttr.Id,
            Status = 'Active'
        );
        insert row;
        return row;
    }

    /** A product with an active required attribute and no default. Shared with the other tests of this change. */
    public static Product2 productNeedingAChoice(String code) {
        ProductClassification classification = newClassification();
        classificationAttr(classification.Id, true, null, 'Active');
        return newProduct(code, classification.Id);
    }

    private static Set<Id> ids(Product2 product) {
        return new Set<Id>{ product.Id };
    }

    @IsTest
    static void aRequiredAttributeWithNoDefaultNeedsAChoice() {
        Product2 product = productNeedingAChoice('SHAPE-REQ');
        Map<Id, String> flagged = RLM_ProductConfigShape.needingAChoice(ids(product));
        System.assertEquals(1, flagged.size());
        System.assertEquals('SHAPE-REQ (SHAPE-REQ)', flagged.get(product.Id));
    }

    @IsTest
    static void aDefaultOrAnOptionalAttributeNeedsNoChoice() {
        ProductClassification withDefaultClass = newClassification();
        classificationAttr(withDefaultClass.Id, true, 'Standard', 'Active');
        Product2 withDefault = newProduct('SHAPE-DEF', withDefaultClass.Id);
        ProductClassification optionalClass = newClassification();
        classificationAttr(optionalClass.Id, false, null, 'Active');
        Product2 optional = newProduct('SHAPE-OPT', optionalClass.Id);
        Product2 none = newProduct('SHAPE-NONE', null);
        System.assert(RLM_ProductConfigShape.needingAChoice(new Set<Id>{ withDefault.Id, optional.Id, none.Id }).isEmpty());
    }

    @IsTest
    static void anInactiveAttributeIsNotRead() {
        ProductClassification classification = newClassification();
        classificationAttr(classification.Id, true, null, 'Inactive');
        Product2 product = newProduct('SHAPE-INACTIVE', classification.Id);
        System.assert(RLM_ProductConfigShape.needingAChoice(ids(product)).isEmpty());
    }

    @IsTest
    static void aProductRowWithADefaultReplacesTheClassificationsRequiredRow() {
        ProductClassification classification = newClassification();
        ProductClassificationAttr classAttr = classificationAttr(classification.Id, true, null, 'Active');
        Product2 inherits = newProduct('SHAPE-INHERIT', classification.Id);
        System.assertEquals(1, RLM_ProductConfigShape.needingAChoice(ids(inherits)).size());

        Product2 overrides = newProduct('SHAPE-OWN', classification.Id);
        ProductAttributeDefinition own = ownRow(overrides.Id, classAttr);
        update new ProductAttributeDefinition(Id = own.Id, IsRequired = true, DefaultValue = 'Standard');
        System.assert(RLM_ProductConfigShape.needingAChoice(ids(overrides)).isEmpty());
    }

    @IsTest
    static void aProductRowThatIsRequiredWithNoDefaultNeedsAChoiceEvenWhenTheClassificationDoesNot() {
        ProductClassification classification = newClassification();
        ProductClassificationAttr classAttr = classificationAttr(classification.Id, false, null, 'Active');
        Product2 product = newProduct('SHAPE-OWNREQ', classification.Id);
        ProductAttributeDefinition own = ownRow(product.Id, classAttr);
        update new ProductAttributeDefinition(Id = own.Id, IsRequired = true, DefaultValue = null);
        System.assertEquals(1, RLM_ProductConfigShape.needingAChoice(ids(product)).size());
    }

    @IsTest
    static void aRowThatAppliesOnlyInsideABundleIsNotRead() {
        ProductClassification classification = newClassification();
        ProductClassificationAttr classAttr = classificationAttr(classification.Id, false, null, 'Active');
        Product2 bundle = newProduct('SHAPE-ROOT', null);
        Product2 product = newProduct('SHAPE-CTX', classification.Id);
        // A row that applies only inside the bundle; the context is set when the row is made.
        ProductAttributeDefinition inContext = new ProductAttributeDefinition(
            Name = classAttr.Name,
            Product2Id = product.Id,
            AttributeDefinitionId = classAttr.AttributeDefinitionId,
            ProductClassificationAttributeId = classAttr.Id,
            OverrideContextId = bundle.Id,
            Status = 'Active'
        );
        insert inContext;
        update new ProductAttributeDefinition(Id = inContext.Id, IsRequired = true, DefaultValue = null);
        System.assert(RLM_ProductConfigShape.needingAChoice(ids(product)).isEmpty());
    }

    @IsTest
    static void noProductsGiveNoFlags() {
        System.assert(RLM_ProductConfigShape.needingAChoice(null).isEmpty());
        System.assert(RLM_ProductConfigShape.needingAChoice(new Set<Id>()).isEmpty());
        System.assertEquals(null, RLM_ProductConfigShape.warningFor(new Set<Id>()));
    }

    @IsTest
    static void theWarningNamesTheProductsAndSaysTheyAreStillAdded() {
        Product2 product = productNeedingAChoice('SHAPE-WARN');
        String warning = RLM_ProductConfigShape.warningFor(ids(product));
        System.assert(warning.contains('SHAPE-WARN'), warning);
        System.assert(warning.contains('still added as named'), warning);
    }

    @IsTest
    static void theWarningShowsFiveNamesAndCountsTheRest() {
        System.assertEquals(null, RLM_ProductConfigShape.warningText(null));
        System.assertEquals(null, RLM_ProductConfigShape.warningText(new List<String>()));
        String warning = RLM_ProductConfigShape.warningText(new List<String>{ 'G', 'B', 'A', 'F', 'E', 'D', 'C' });
        System.assert(warning.contains('A, B, C, D, E and 2 more.'), warning);
        System.assert(!warning.contains('F'), warning);
    }

    /** A picklist attribute whose one value has the given status and default flag. */
    private static AttributeDefinition picklistDefinition(Boolean valueIsDefault, String valueStatus) {
        counter++;
        AttributePicklist picklist = new AttributePicklist(Name = 'RLMTest Shape List ' + counter, DataType = 'Text', Status = 'Active');
        insert picklist;
        insert new AttributePicklistValue(
            Name = 'Value ' + counter, PicklistId = picklist.Id, Code = 'V' + counter, Value = 'Value ' + counter,
            Status = valueStatus, IsDefault = valueIsDefault
        );
        return newDefinition(picklist.Id);
    }

    @IsTest
    static void aPicklistWithAnActiveDefaultValueHasADefault() {
        ProductClassification classification = newClassification();
        classificationAttr(classification.Id, picklistDefinition(true, 'Active'), true, null, 'Active');
        Product2 product = newProduct('SHAPE-PICK', classification.Id);
        System.assert(RLM_ProductConfigShape.needingAChoice(ids(product)).isEmpty());
    }

    @IsTest
    static void aPicklistWithNoActiveDefaultValueStillNeedsAChoice() {
        ProductClassification noDefault = newClassification();
        classificationAttr(noDefault.Id, picklistDefinition(false, 'Active'), true, null, 'Active');
        Product2 plain = newProduct('SHAPE-PICK-NONE', noDefault.Id);
        ProductClassification inactiveDefault = newClassification();
        classificationAttr(inactiveDefault.Id, picklistDefinition(true, 'Inactive'), true, null, 'Active');
        Product2 inactive = newProduct('SHAPE-PICK-INACTIVE', inactiveDefault.Id);
        System.assertEquals(2, RLM_ProductConfigShape.needingAChoice(new Set<Id>{ plain.Id, inactive.Id }).size());
    }

    @IsTest
    static void aCheckThatCannotFinishWithinTheRowBudgetIsUnavailableNotClear() {
        Product2 product = productNeedingAChoice('SHAPE-BUDGET');
        RLM_ProductConfigShape.checkRowBudget = 2;

        try {
            RLM_ProductConfigShape.needingAChoice(ids(product));
            System.assert(false, 'A check cut short must not answer.');
        } catch (RLM_ProductConfigShape.CheckUnavailableException expected) {
            System.assert(expected.getMessage().contains('query'), expected.getMessage());
        }
        System.assertEquals(null, RLM_ProductConfigShape.warningFor(ids(product)),
            'Advice that cannot be checked gives no warning');
    }

    @IsTest
    static void aCheckStaysWithinTheRowBudget() {
        Product2 product = productNeedingAChoice('SHAPE-WITHIN');
        Integer before = Limits.getQueryRows();
        System.assertEquals(1, RLM_ProductConfigShape.needingAChoice(ids(product)).size());
        System.assert(Limits.getQueryRows() - before <= RLM_ProductConfigShape.checkRowBudget);
    }

    @IsTest
    static void theRecipeWarningDoesNotPromiseEveryProductIsAdded() {
        String warning = RLM_ProductConfigShape.warningText(new List<String>{ 'RECIPE-A' }, false);
        System.assert(warning.contains('RECIPE-A'), warning);
        System.assert(!warning.contains('still added as named'), warning);
        System.assert(warning.contains('A count that reaches'), warning);
    }
}
