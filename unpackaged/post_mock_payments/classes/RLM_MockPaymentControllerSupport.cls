public with sharing class RLM_MockPaymentControllerSupport {
    /**
     * Resolve the Account that owns the payment from an Account or Invoice
     * record Id. An Invoice resolves to its Billing Account. Both lookups run in
     * USER_MODE, so the caller needs read access to the record they opened.
     */
    public static Id resolveAccountId(Id recordId, String message) {
        if (recordId != null && recordId.getSObjectType() == Invoice.SObjectType) {
            List<Invoice> invoices = [
                SELECT BillingAccountId
                FROM Invoice
                WHERE Id = :recordId
                WITH USER_MODE
                LIMIT 1
            ];
            if (invoices.isEmpty() || invoices[0].BillingAccountId == null) {
                throw new AuraHandledException(
                    'The Invoice must be accessible and have a Billing Account.'
                );
            }
            validateAccountAccess(invoices[0].BillingAccountId, message);
            return invoices[0].BillingAccountId;
        }
        validateAccountAccess(recordId, message);
        return recordId;
    }

    public static void validateAccountAccess(Id accountId, String message) {
        if (accountId == null || accountId.getSObjectType() != Account.SObjectType) {
            throw new AuraHandledException('Open this component on an Account or Invoice record.');
        }
        List<Account> accounts = [
            SELECT Id
            FROM Account
            WHERE Id = :accountId
            WITH USER_MODE
            LIMIT 1
        ];
        if (accounts.isEmpty()) {
            throw new AuraHandledException(message);
        }
    }

    public static PaymentGateway getActiveGateway(
        String identifier,
        Boolean includeMerchantAccount
    ) {
        if (String.isBlank(identifier)) {
            throw new AuraHandledException(
                'Set an active Payment Gateway record ID or unique name in the component properties.'
            );
        }

        Id gatewayId;
        try {
            gatewayId = Id.valueOf(identifier);
        } catch (Exception e) {
            String fields = includeMerchantAccount == true
                ? 'Id, MerchantAccountId'
                : 'Id';
            List<PaymentGateway> namedGateways = Database.query(
                'SELECT ' + fields +
                ' FROM PaymentGateway WHERE PaymentGatewayName = :identifier' +
                ' AND Status = \'Active\' WITH USER_MODE LIMIT 2'
            );
            if (namedGateways.size() != 1) {
                throw new AuraHandledException(
                    'The configured Payment Gateway name must match exactly one active gateway.'
                );
            }
            return namedGateways[0];
        }

        if (gatewayId.getSObjectType() != PaymentGateway.SObjectType) {
            throw new AuraHandledException(
                'Set an active Payment Gateway record ID or unique name in the component properties.'
            );
        }

        String fields = includeMerchantAccount == true
            ? 'Id, MerchantAccountId'
            : 'Id';
        List<PaymentGateway> gateways = Database.query(
            'SELECT ' + fields +
            ' FROM PaymentGateway WHERE Id = :gatewayId' +
            ' AND Status = \'Active\' WITH USER_MODE LIMIT 1'
        );
        if (gateways.isEmpty()) {
            throw new AuraHandledException(
                'The configured active Payment Gateway was not found.'
            );
        }
        return gateways[0];
    }
}
