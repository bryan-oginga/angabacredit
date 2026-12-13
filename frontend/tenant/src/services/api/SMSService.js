import apiClient from '@/services/api/apiClient';

const SMSService = {
    getConfig: async () => {
        const response = await apiClient.get('integrations/sms/');
        return response.data;
    },

    createSMSConfig: async (data) => {
        const response = await apiClient.post('integrations/sms/', data);
        return response.data;
    },

    updateSMSConfig: async (configId, data) => {
        const response = await apiClient.patch(`integrations/sms/${configId}/`, data);
        return response.data;
    },

    deleteConfig: async (configId) => {
        const response = await apiClient.delete(`integrations/sms/${configId}/`);
        return response.data;
    },
};

export default SMSService;
