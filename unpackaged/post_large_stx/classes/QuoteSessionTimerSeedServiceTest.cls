@IsTest
private class QuoteSessionTimerSeedServiceTest {
    @IsTest
    static void blankQuoteOrCountIsIgnored() {
        QuoteSessionTimerSeedService.seed(null, 0, 5, 'Set Up Quote');
        QuoteSessionTimerSeedService.seed('0Q0000000000006CAA', 0, 0, 'Set Up Quote');
        System.assertEquals(null, QuoteSessionTimerSeedService.getSeed(null));
        QuoteSessionTimerSeedService.clearSeed(null);
    }

    @IsTest
    static void seedAndClearNeverThrowWhenCacheIsUnavailable() {
        Id quoteId = '0Q0000000000007CAA';
        QuoteSessionTimerSeedService.seed(quoteId, 10, 5, 'Set Up Quote');
        QuoteSessionTimerSeedService.seedFromFlow(quoteId, 10, 5, 'Set Up Quote');
        QuoteSessionTimerSeedService.seedDeferredStart(quoteId, 10, 5, 'Set Up Quote');
        // A cache partition may not exist in the test org; when the seed is stored it carries
        // the requested counts, otherwise the read is null. Either way nothing throws.
        QuoteSessionTimerSeedService.TimerSeed stored = QuoteSessionTimerSeedService.getSeed(quoteId);
        if (stored != null) {
            System.assertEquals(5, stored.requestedAddCount);
            System.assertEquals(15, stored.targetLineCount);
        }
        QuoteSessionTimerSeedService.clearSeed(quoteId);
        System.assertEquals(null, QuoteSessionTimerSeedService.getSeed(quoteId));
    }
}
