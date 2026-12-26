/**
 * @description Represents the payload for a PST Add request. This class is
 * designed to be immutable and should be constructed using the provided Builder pattern.
 */
public inherited sharing class RLM_PSTAddPayloadRequest {

    public enum HeaderType { Order, Quote }
    // Properties are publicly accessible for reading, but can only be set
    // within this class, ensuring immutability after construction.
    @AuraEnabled public String contextId { get; private set; }
    @AuraEnabled public String headerId { get; private set; }
    @AuraEnabled public HeaderType headerType { get; private set; }
    @AuraEnabled public Integer oneTimeCount { get; private set; }
    @AuraEnabled public Integer termedCount { get; private set; }
    @AuraEnabled public Integer evergreenCount { get; private set; }
    @AuraEnabled public Integer bundleCount { get; private set; }
    @AuraEnabled public Integer numberOfGroups { get; private set; }
    @AuraEnabled public Boolean runConfig { get; private set; }
    @AuraEnabled public Boolean runPricing { get; private set; }
    @AuraEnabled public Boolean runPersist { get; private set; }
    @AuraEnabled public Boolean runTax { get; private set; }
    @AuraEnabled public String salesTransactionName { get; private set; }
    @AuraEnabled public Boolean withAttributes { get; private set; }
    @AuraEnabled public Integer numberLinesDelete { get; private set; }
    @AuraEnabled public Integer numberGroupsDelete { get; private set; }
    @AuraEnabled public Map<String, Object> itemFieldsToUpdate { get; private set; }
    @AuraEnabled public String transactionProcessingType { get; private set; }
    @AuraEnabled public String currencyCode { get; private set; }
    @AuraEnabled public Map<String, Object> oneTimeIds { get; private set; }
    @AuraEnabled public Map<String, Object> evergreenIds { get; private set; }
    @AuraEnabled public Map<String, Object> termedIds { get; private set; }
    @AuraEnabled public Map<String, Object> bundleIds { get; private set; }
    @AuraEnabled public Boolean nestedGroups { get; private set; }

    /**
     * @description Private constructor to enforce object creation via the Builder.
     * @param builder The builder instance containing the configuration.
     */
    private RLM_PSTAddPayloadRequest(Builder builder) {
        this.contextId = builder.contextId;
        this.headerId = builder.headerId;
        this.headerType = builder.headerType;
        this.oneTimeCount = builder.oneTimeCount;
        this.termedCount = builder.termedCount;
        this.evergreenCount = builder.evergreenCount;
        this.bundleCount = builder.bundleCount;
        this.numberOfGroups = builder.numberOfGroups;
        this.runConfig = builder.runConfig;
        this.runPricing = builder.runPricing;
        this.runPersist = builder.runPersist;
        this.runTax = builder.runTax;
        this.salesTransactionName = builder.salesTransactionName;
        this.withAttributes = builder.withAttributes;
        this.numberLinesDelete = builder.numberLinesDelete;
        this.numberGroupsDelete = builder.numberGroupsDelete;
        this.itemFieldsToUpdate = builder.itemFieldsToUpdate;
        this.transactionProcessingType = builder.transactionProcessingType;
        this.currencyCode = builder.currencyCode;
        this.oneTimeIds = builder.oneTimeIds;
        this.evergreenIds = builder.evergreenIds;
        this.termedIds = builder.termedIds;
        this.bundleIds = builder.bundleIds;
        this.nestedGroups = builder.nestedGroups;
    }


    /**
     * @description Provides a new instance of the Builder class.
     * @return A new Builder instance to start constructing the request.
     */
    public static Builder builder() {
        return new Builder();
    }

    /**
     * @description Builder class for constructing RLM_PSTAddPayloadRequest instances fluently.
     */
    public class Builder {
        // Public properties to be set during the build process
        public String contextId;
        public String headerId;
        public HeaderType headerType;
        public Integer oneTimeCount = 0;
        public Integer termedCount = 0;
        public Integer evergreenCount = 0;
        public Integer bundleCount = 0;
        public Integer numberOfGroups = 0;
        public Boolean withAttributes = false;
        public Boolean runConfig = true;
        public Boolean runPricing = true;
        public Boolean runPersist = true;
        public Boolean runTax = true;
        public String salesTransactionName;
        public Integer numberLinesDelete;
        public Integer numberGroupsDelete;
        public String transactionProcessingType;
        public Map<String, Object> itemFieldsToUpdate;
        public String currencyCode;
        public Map<String, Object> oneTimeIds = new Map<String, Object>();
        public Map<String, Object> evergreenIds = new Map<String, Object>();
        public Map<String, Object> termedIds = new Map<String, Object>();
        public Map<String, Object> bundleIds = new Map<String, Object>();
        public Boolean nestedGroups = false;

        // Fluent "with" methods for chaining
        public Builder withContextId(String contextId) { this.contextId = contextId; return this; }
        public Builder withHeaderId(String headerId) { this.headerId = headerId; return this; }
        public Builder withHeaderType(HeaderType headerType) { this.headerType = headerType; return this; }
        public Builder withOneTimeCount(Integer oneTimeCount) { this.oneTimeCount = oneTimeCount; return this; }
        public Builder withTermedCount(Integer termedCount) { this.termedCount = termedCount; return this; }
        public Builder withEvergreenCount(Integer evergreenCount) { this.evergreenCount = evergreenCount; return this; }
        public Builder withBundleCount(Integer bundleCount) { this.bundleCount = bundleCount; return this; }
        public Builder withNumberOfGroups(Integer numberOfGroups) { this.numberOfGroups = numberOfGroups; return this; }
        public Builder withRunConfig(Boolean runConfig) { this.runConfig = runConfig; return this; }
        public Builder withRunPricing(Boolean runPricing) { this.runPricing = runPricing; return this; }
        public Builder withRunPersist(Boolean runPersist) { this.runPersist = runPersist; return this; }
        public Builder withRunTax(Boolean runTax) { this.runTax = runTax; return this; }
        public Builder withSalesTransactionName(String name) { this.salesTransactionName = name; return this; }
        public Builder withAttributes(Boolean withAttributes) { this.withAttributes = withAttributes; return this; }
        public Builder withLinesDelete(Integer withLinesDelete) { this.numberLinesDelete = withLinesDelete; return this; }
        public Builder withGroupsDelete(Integer withGroupsDelete) { this.numberGroupsDelete = withGroupsDelete; return this; }
        public Builder withItemFieldsToUpdate(Map<String, Object> withItemFieldsToUpdate)  { this.itemFieldsToUpdate = withItemFieldsToUpdate; return this; }
        public Builder withTransactionProcessingType(String withTransactionProcessingType) { this.transactionProcessingType = withTransactionProcessingType; return this;}
        public Builder withCurrencyCode(String withCurrencyCode) {this.currencyCode = withCurrencyCode; return this;}
        public Builder withOneTimeIds(Map<String, Object> oneTimeIds) {this.oneTimeIds = oneTimeIds; return this;}
        public Builder withEvergreenIds(Map<String, Object> evergreenIds) {this.evergreenIds = evergreenIds; return this;}
        public Builder withTermedIds(Map<String, Object> termedIds) {this.termedIds = termedIds; return this;}
        public Builder withBundleIds(Map<String, Object> bundleIds) {this.bundleIds = bundleIds; return this;}
        public Builder withNestedGroups(Boolean nestedGroups) {this.nestedGroups = nestedGroups; return this;}
        /**
         * @description Constructs the RLM_PSTAddPayloadRequest from the builder state; it does not validate it.
         * @return A new, immutable RLM_PSTAddPayloadRequest instance.
         */
        public RLM_PSTAddPayloadRequest build() {
            return new RLM_PSTAddPayloadRequest(this);
        }

    }

    /**
     * @description Custom exception for validation errors within the builder.
     */
    public class PSTAddPayloadRequestException extends Exception {}
}