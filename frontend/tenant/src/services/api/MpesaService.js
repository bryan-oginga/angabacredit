import apiClient from '@/services/api/apiClient';

// A tenant can have several Daraja paybills (one row each). Incoming payments
// are matched by shortcode; STK prompts, disbursements and SMS reminders use
// the primary paybill.
const MpesaService = {

    listMpesaConfigs: async () => {
        const response = await apiClient.get('integrations/tenant-mpesa-config/');
        const data = response.data?.results ?? response.data;
        return Array.isArray(data) ? data : [];
    },

    createMpesaConfig: async (data) => {
        const response = await apiClient.post('integrations/tenant-mpesa-config/', data);
        return response.data;
    },

    updateMpesaConfig: async (configId, data) => {
        const response = await apiClient.patch(`integrations/tenant-mpesa-config/${configId}/`, data);
        return response.data;
    },

    deleteMpesaConfig: async (configId) => {
        const response = await apiClient.delete(`integrations/tenant-mpesa-config/${configId}/`);
        return response.data;
    },

    makePrimary: async (configId) => {
        const response = await apiClient.post(`integrations/tenant-mpesa-config/${configId}/make-primary/`);
        return response.data;
    },

    registerUrls: async (configId) => {
        const response = await apiClient.post(`integrations/tenant-mpesa-config/${configId}/register-urls/`);
        return response.data;
    },

};

export default MpesaService;
