import apiClient from '@/services/api/apiClient';

const list = (data) => data?.results ?? data;

const BankingService = {
    getProviders: async () => list((await apiClient.get('banking/providers/')).data),
    getConnections: async () => list((await apiClient.get('banking/connections/')).data),
    createConnection: async (payload) => (await apiClient.post('banking/connections/', payload)).data,
    updateConnection: async (id, payload) => (await apiClient.patch(`banking/connections/${id}/`, payload)).data,
    deleteConnection: async (id) => (await apiClient.delete(`banking/connections/${id}/`)).data,
    testConnection: async (id) => (await apiClient.post(`banking/connections/${id}/test/`)).data,
    rotateWebhook: async (id) => (await apiClient.post(`banking/connections/${id}/rotate-webhook/`)).data,
    // Banks we poll (Absa): read new payments from the statement now.
    syncConnection: async (id) => (await apiClient.post(`banking/connections/${id}/sync/`)).data,
    getTransactions: async (params = {}) => list((await apiClient.get('banking/transactions/', { params })).data),
    getPayouts: async (params = {}) => list((await apiClient.get('banking/payouts/', { params })).data),
    resolvePayout: async (id, payload) => (await apiClient.post(`banking/payouts/${id}/resolve/`, payload)).data,
    getPayoutOptions: async () => (await apiClient.get('banking/payout-options/')).data,
    // Payment prompts to a client's phone (MTN MoMo Request to Pay).
    getRequestOptions: async () => (await apiClient.get('banking/request-options/')).data,
    // Returns { id, status, phone_hint, expires_in, ... }; poll getPaymentRequest(id).
    sendPaymentRequest: async ({ loan, amount, phone = '', connection = null }) =>
        (await apiClient.post('banking/requests/', { loan, amount, phone, connection })).data,
    getPaymentRequest: async (id) => (await apiClient.get(`banking/requests/${id}/`)).data,
};

export default BankingService;
