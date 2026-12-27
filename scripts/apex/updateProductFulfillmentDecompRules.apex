// Re-saves every ProductFulfillmentDecompRule. Written for a 260 bug: ExecuteOnRuleId was not
// created on INSERT, only on UPDATE. 264 creates it on INSERT, so a fresh load no longer needs this.
// It still makes the platform refill SourceIdentifier (see datasets/sfdmu/mfg/en-US/mfg-dro/README.md).
List<ProductFulfillmentDecompRule> rules = [SELECT Id FROM ProductFulfillmentDecompRule];
update rules;
