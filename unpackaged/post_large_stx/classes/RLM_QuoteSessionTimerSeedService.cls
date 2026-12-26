public with sharing class RLM_QuoteSessionTimerSeedService {
    public class TimerSeed {
        @AuraEnabled public String profileMode; // seed(add-products) | backend
        @AuraEnabled public String actionName;
        @AuraEnabled public Id quoteId;
        @AuraEnabled public Long seededAtMs;
        @AuraEnabled public Long startMs;
        @AuraEnabled public Integer startLineCount;
        @AuraEnabled public Integer requestedAddCount;
        @AuraEnabled public Integer targetLineCount;
    }

    // Platform Cache keys are alphanumeric and at most 50 characters: prefix 3 + user Id 18 + quote Id 18.
    private static final String KEY_PREFIX = 'stx';
    private static final Long MAX_SEED_AGE_MS = 2L * 60L * 60L * 1000L;

    private static String buildKey(Id quoteId) {
        return KEY_PREFIX + String.valueOf(UserInfo.getUserId()) + String.valueOf(quoteId);
    }

    private static void putSeed(String key, String payload) {
        try {
            Cache.Session.put(key, payload, 1800);
            return;
        } catch (Exception e) {
            // Fall through to org cache.
        }
        try {
            Cache.Org.put(key, payload, 1800);
        } catch (Exception e) {
            // Never break flow/Apex business logic if cache is unavailable; the banner just stays off.
            System.debug(LoggingLevel.WARN, 'Timer seed not stored: ' + e.getMessage());
        }
    }

    private static Object getSeedRaw(String key) {
        try {
            Object sessionRaw = Cache.Session.get(key);
            if (sessionRaw != null) {
                return sessionRaw;
            }
        } catch (Exception e) {
            // Fall through to org cache.
        }
        try {
            return Cache.Org.get(key);
        } catch (Exception e) {
            return null;
        }
    }

    private static void removeSeed(String key) {
        try {
            Cache.Session.remove(key);
        } catch (Exception e) {
            // No-op.
        }
        try {
            Cache.Org.remove(key);
        } catch (Exception e) {
            // No-op.
        }
    }

    private static TimerSeed normalizeSeed(TimerSeed seed) {
        if (seed == null || seed.quoteId == null) {
            return null;
        }
        if (seed.requestedAddCount == null || seed.requestedAddCount <= 0) {
            return null;
        }

        Integer safeStart = (seed.startLineCount == null) ? 0 : seed.startLineCount;
        Integer safeRequested = Math.max(1, seed.requestedAddCount);
        Integer safeTarget = (seed.targetLineCount == null) ? (safeStart + safeRequested) : seed.targetLineCount;
        if (safeTarget < safeStart) {
            safeTarget = safeStart + safeRequested;
        }

        Long nowMs = DateTime.now().getTime();
        Long ageAnchor = (seed.seededAtMs == null) ? seed.startMs : seed.seededAtMs;
        if (ageAnchor != null && ageAnchor > 0 && nowMs - ageAnchor > MAX_SEED_AGE_MS) {
            return null;
        }

        seed.startLineCount = safeStart;
        seed.requestedAddCount = safeRequested;
        seed.targetLineCount = safeTarget;
        seed.profileMode = String.isBlank(seed.profileMode) ? 'seed' : seed.profileMode;
        seed.actionName = String.isBlank(seed.actionName) ? 'Add Products' : seed.actionName;
        seed.seededAtMs = (seed.seededAtMs == null || seed.seededAtMs <= 0) ? nowMs : seed.seededAtMs;
        return seed;
    }

    public static void seed(Id quoteId, Integer startLineCount, Integer requestedAddCount, String actionName) {
        if (quoteId == null || requestedAddCount == null || requestedAddCount <= 0) {
            return;
        }

        Integer safeStart = (startLineCount == null) ? 0 : startLineCount;
        Integer safeRequested = Math.max(1, requestedAddCount);

        TimerSeed seed = new TimerSeed();
        seed.profileMode = 'seed';
        seed.actionName = String.isBlank(actionName) ? 'Add Products' : actionName;
        seed.quoteId = quoteId;
        seed.seededAtMs = DateTime.now().getTime();
        seed.startMs = DateTime.now().getTime();
        seed.startLineCount = safeStart;
        seed.requestedAddCount = safeRequested;
        seed.targetLineCount = safeStart + safeRequested;

        putSeed(buildKey(quoteId), JSON.serialize(seed));
    }

    public static void seedDeferredStart(Id quoteId, Integer startLineCount, Integer requestedAddCount, String actionName) {
        if (quoteId == null || requestedAddCount == null || requestedAddCount <= 0) {
            return;
        }

        Integer safeStart = (startLineCount == null) ? 0 : startLineCount;
        Integer safeRequested = Math.max(1, requestedAddCount);

        TimerSeed seed = new TimerSeed();
        seed.profileMode = 'seed';
        seed.actionName = String.isBlank(actionName) ? 'Add Products' : actionName;
        seed.quoteId = quoteId;
        seed.seededAtMs = DateTime.now().getTime();
        // Start timer when record-page timer picks up seed after modal closes.
        seed.startMs = null;
        seed.startLineCount = safeStart;
        seed.requestedAddCount = safeRequested;
        seed.targetLineCount = safeStart + safeRequested;

        putSeed(buildKey(quoteId), JSON.serialize(seed));
    }

    @AuraEnabled(cacheable=false)
    public static void seedFromFlow(Id quoteId, Integer startLineCount, Integer requestedAddCount, String actionName) {
        if (quoteId == null || requestedAddCount == null || requestedAddCount <= 0) {
            return;
        }

        Integer safeStart = (startLineCount == null) ? 0 : startLineCount;
        Integer safeRequested = Math.max(1, requestedAddCount);

        TimerSeed seed = new TimerSeed();
        seed.profileMode = 'seed';
        seed.actionName = String.isBlank(actionName) ? 'Add Products' : actionName;
        seed.quoteId = quoteId;
        seed.seededAtMs = DateTime.now().getTime();
        // Start at record-page pickup time, not while still in the flow modal.
        seed.startMs = null;
        seed.startLineCount = safeStart;
        seed.requestedAddCount = safeRequested;
        seed.targetLineCount = safeStart + safeRequested;

        putSeed(buildKey(quoteId), JSON.serialize(seed));
    }

    @AuraEnabled(cacheable=false)
    public static TimerSeed getSeed(Id quoteId) {
        if (quoteId == null) {
            return null;
        }
        Object raw = getSeedRaw(buildKey(quoteId));
        if (raw == null) {
            return null;
        }
        try {
            TimerSeed parsed = (TimerSeed) JSON.deserialize((String) raw, TimerSeed.class);
            TimerSeed normalized = normalizeSeed(parsed);
            if (normalized == null) {
                removeSeed(buildKey(quoteId));
            }
            return normalized;
        } catch (Exception e) {
            removeSeed(buildKey(quoteId));
            return null;
        }
    }

    @AuraEnabled(cacheable=false)
    public static void clearSeed(Id quoteId) {
        if (quoteId == null) {
            return;
        }
        removeSeed(buildKey(quoteId));
    }
}