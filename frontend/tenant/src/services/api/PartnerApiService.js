import apiClient from '@/services/api/apiClient';

const BASE = 'partner/manage';

const PartnerApiService = {
    getCatalog: async () => (await apiClient.get(`${BASE}/catalog/`)).data,

    // API keys
    listKeys: async () => (await apiClient.get(`${BASE}/keys/`)).data,
    createKey: async (payload) => (await apiClient.post(`${BASE}/keys/`, payload)).data,
    updateKey: async (id, payload) => (await apiClient.patch(`${BASE}/keys/${id}/`, payload)).data,
    revokeKey: async (id) => (await apiClient.post(`${BASE}/keys/${id}/revoke/`)).data,

    // Request log
    listLogs: async (params = {}) => (await apiClient.get(`${BASE}/logs/`, { params })).data,

    // Webhooks
    listWebhooks: async () => (await apiClient.get(`${BASE}/webhooks/`)).data,
    createWebhook: async (payload) => (await apiClient.post(`${BASE}/webhooks/`, payload)).data,
    updateWebhook: async (id, payload) => (await apiClient.patch(`${BASE}/webhooks/${id}/`, payload)).data,
    deleteWebhook: async (id) => apiClient.delete(`${BASE}/webhooks/${id}/`),
    rotateSecret: async (id) => (await apiClient.post(`${BASE}/webhooks/${id}/rotate-secret/`)).data,
    testWebhook: async (id) => (await apiClient.post(`${BASE}/webhooks/${id}/test/`)).data,
    listDeliveries: async (id, params = {}) =>
        (await apiClient.get(`${BASE}/webhooks/${id}/deliveries/`, { params })).data,
    redeliver: async (id, deliveryId) =>
        (await apiClient.post(`${BASE}/webhooks/${id}/deliveries/${deliveryId}/redeliver/`)).data,
};

export default PartnerApiService;
