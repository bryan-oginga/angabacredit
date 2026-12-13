import apiClient from '@/services/api/apiClient';


const FinanceService = {

    getGeneralLedger: async (params = {}) => {
        const response = await apiClient.get('finance/general-ledger/', { params });
        return response.data;
    },

    getDisbursements: async (params = {}) => {
        const response = await apiClient.get('finance/disbursements/', { params });
        return response.data;
    },

    getRepayments: async (params = {}) => {
        const response = await apiClient.get('finance/repayments/', { params });
        return response.data;
    },

    getAllTransactions: async (params = {}) => {
        const response = await apiClient.get('finance/all-transactions/', { params });
        return response.data;
    },


}
export default FinanceService;