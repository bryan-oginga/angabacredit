import apiClient from '@/services/api/apiClient';

const MemberPortalService = {

  getDashboard: async () => {
    const response = await apiClient.get('portal/dashboard/');
    return response.data;
  },

  listMyLoans: async () => {
    const response = await apiClient.get('portal/loans/');
    return response.data;
  },

  /** Products the client can apply for online, their limit and credit score. */
  getApplyOptions: async () => {
    const response = await apiClient.get('portal/loans/apply/');
    return response.data;
  },

  /** { loan_product, principal_amount, term_override?, custom_fields? } → { application_ref, id, loan_status } */
  applyForLoan: async (payload) => {
    const response = await apiClient.post('portal/loans/apply/', payload);
    return response.data;
  },

  getLoanDetail: async (ref) => {
    const response = await apiClient.get(`portal/loans/${ref}/`);
    return response.data;
  },

  /**
   * Full paginated statement.
   * Supported params:
   *   date_from  "YYYY-MM-DD"
   *   date_to    "YYYY-MM-DD"
   *   category   "loan"
   *   page       number
   *   page_size  number
   */
  getStatement: async (params = {}) => {
    const response = await apiClient.get('portal/statements/', { params });
    return response.data;           // { count, next, previous, results: [...] }
  },

  /**
   * Flat list preview — used by dashboard widget.
   * Returns { results: [...] }  (no pagination wrapper)
   */
  getRecentTransactions: async (limit = 5) => {
    const response = await apiClient.get('portal/statements/', {
      params: { limit },
    });
    return response.data.results ?? [];
  },

};

export default MemberPortalService;