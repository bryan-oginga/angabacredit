import apiClient from '@/services/api/apiClient';

/** Income from outside lending — insurance commission, brokerage fees… (backend: expenses/api/views/other_income_views.py) */
const OtherIncomeService = {
  listCategories: async () => (await apiClient.get('expenses/income-categories/')).data,
  addCategory: async (payload) => (await apiClient.post('expenses/income-categories/', payload)).data,
  list: async (params = {}) => (await apiClient.get('expenses/other-income/', { params })).data,
  stats: async (params = {}) => (await apiClient.get('expenses/other-income/stats/', { params })).data,
  add: async (payload) => (await apiClient.post('expenses/other-income/', payload)).data,
  update: async (id, payload) => (await apiClient.patch(`expenses/other-income/${id}/`, payload)).data,
  remove: async (id) => apiClient.delete(`expenses/other-income/${id}/`),
};

export default OtherIncomeService;
