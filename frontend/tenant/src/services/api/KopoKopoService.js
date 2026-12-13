import apiClient from '@/services/api/apiClient';

const list = (data) => data?.results ?? data;
const BASE = 'integrations/kopokopo';

const KopoKopoService = {
    getConfig: async () => (await apiClient.get(`${BASE}/config/`)).data,
    saveConfig: async (payload) => (await apiClient.put(`${BASE}/config/`, payload)).data,
    removeConfig: async () => (await apiClient.delete(`${BASE}/config/`)).data,
    testConnection: async () => (await apiClient.post(`${BASE}/config/test/`)).data,
    registerWebhooks: async () => (await apiClient.post(`${BASE}/config/register-webhooks/`)).data,
    getPayments: async () => list((await apiClient.get(`${BASE}/payments/`)).data),
    getPayouts: async (params = {}) => list((await apiClient.get(`${BASE}/payouts/`, { params })).data),
    resolvePayout: async (id, payload) => (await apiClient.post(`${BASE}/payouts/${id}/resolve/`, payload)).data,
    getPayoutOptions: async () => (await apiClient.get(`${BASE}/payout-options/`)).data,
};

export default KopoKopoService;
