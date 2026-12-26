@IsTest
private class RLM_QuoteSessionTimerSeedServiceTest {
    @IsTest
    static void blankQuoteOrCountIsIgnored() {
        RLM_QuoteSessionTimerSeedService.seed(null, 0, 5, 'Set Up Quote');
        RLM_QuoteSessionTimerSeedService.seed('0Q0000000000006CAA', 0, 0, 'Set Up Quote');
        System.assertEquals(null, RLM_QuoteSessionTimerSeedService.getSeed(null));
        RLM_QuoteSessionTimerSeedService.clearSeed(null);
    }

    @IsTest
    static void seedAndClearNeverThrowWhenCacheIsUnavailable() {
        Id quoteId = '0Q0000000000007CAA';
        RLM_QuoteSessionTimerSeedService.seed(quoteId, 10, 5, 'Set Up Quote');
        RLM_QuoteSessionTimerSeedService.seedFromFlow(quoteId, 10, 5, 'Set Up Quote');
        RLM_QuoteSessionTimerSeedService.seedDeferredStart(quoteId, 10, 5, 'Set Up Quote');
        // A cache partition may not exist in the test org; when the seed is stored it carries
        // the requested counts, otherwise the read is null. Either way nothing throws.
        RLM_QuoteSessionTimerSeedService.TimerSeed stored = RLM_QuoteSessionTimerSeedService.getSeed(quoteId);
        if (stored != null) {
            System.assertEquals(5, stored.requestedAddCount);
            System.assertEquals(15, stored.targetLineCount);
        }
        RLM_QuoteSessionTimerSeedService.clearSeed(quoteId);
        System.assertEquals(null, RLM_QuoteSessionTimerSeedService.getSeed(quoteId));
    }
}
