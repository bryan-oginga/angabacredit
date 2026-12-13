import apiClient from '@/services/api/apiClient';

// Commissions for bringing in new clients (/api/v1/commissions/, backend commissions app).
// Settings live in Organization Settings → Commissions (governance section).
const CommissionService = {
    // Staff with commissions.view
    overview: async (params = {}) => (await apiClient.get('commissions/overview/', { params })).data,
    list: async (params = {}) => (await apiClient.get('commissions/', { params })).data,
    payouts: async (params = {}) => (await apiClient.get('commissions/payouts/', { params })).data,

    // Staff with commissions.pay
    pay: async (payload) => (await apiClient.post('commissions/payouts/', payload)).data,
    voidPayout: async (id) => (await apiClient.post(`commissions/payouts/${id}/void/`)).data,
    cancel: async (id) => (await apiClient.post(`commissions/${id}/cancel/`)).data,

    // Active staff for the client form's "Brought in by" picker (members.add / members.change)
    staffOptions: async () => (await apiClient.get('commissions/staff-options/')).data,

    // The signed-in staff member's own
    mine: async () => (await apiClient.get('commissions/mine/')).data,
    // The signed-in client's own (web portal; the mobile app calls the same endpoint)
    portal: async () => (await apiClient.get('portal/commissions/')).data,
};

export default CommissionService;
