import apiClient from '@/services/api/apiClient';

const IntegrationsService = {
    getStatus: async () => {
        const response = await apiClient.get('integrations/status/');
        return response.data;
    },

    // Mobile money / bank accounts clients pay to (MTN MoMo, Airtel Money, Wave…).
    getProviderCatalogue: async () => {
        const response = await apiClient.get('integrations/payment-providers/catalogue/');
        return response.data?.providers ?? [];
    },
    listPaymentProviders: async () => {
        const response = await apiClient.get('integrations/payment-providers/');
        return response.data;
    },
    addPaymentProvider: async (data) => {
        const response = await apiClient.post('integrations/payment-providers/', data);
        return response.data;
    },
    updatePaymentProvider: async (id, data) => {
        const response = await apiClient.patch(`integrations/payment-providers/${id}/`, data);
        return response.data;
    },
    deletePaymentProvider: async (id) => {
        await apiClient.delete(`integrations/payment-providers/${id}/`);
    },
};

export default IntegrationsService;
