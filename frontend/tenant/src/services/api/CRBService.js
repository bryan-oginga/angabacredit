import apiClient from '@/services/api/apiClient';

const list = (data) => data?.results ?? data;

const CRBService = {
    getProviders: async () => list((await apiClient.get('crb/providers/')).data),
    getConnections: async () => list((await apiClient.get('crb/connections/')).data),
    createConnection: async (payload) => (await apiClient.post('crb/connections/', payload)).data,
    updateConnection: async (id, payload) => (await apiClient.patch(`crb/connections/${id}/`, payload)).data,
    deleteConnection: async (id) => (await apiClient.delete(`crb/connections/${id}/`)).data,
    testConnection: async (id) => (await apiClient.post(`crb/connections/${id}/test/`)).data,
    getStatus: async () => (await apiClient.get('crb/status/')).data,
    getChecks: async (params = {}) => list((await apiClient.get('crb/checks/', { params })).data),
    getCheck: async (id) => (await apiClient.get(`crb/checks/${id}/`)).data,
    // A bureau failure comes back as 502 with the saved (failed) check in the body.
    runCheck: async (payload) => {
        try {
            return (await apiClient.post('crb/checks/', payload)).data;
        } catch (e) {
            if (e?.response?.status === 502 && e.response.data?.id) return e.response.data;
            throw e;
        }
    },
    recordManual: async (payload) => (await apiClient.post('crb/checks/manual/', payload)).data,
};

export default CRBService;
