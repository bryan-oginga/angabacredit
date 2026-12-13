import apiClient from '@/services/api/apiClient';

const ExpenseService = {

    listCategories: async () => {
        const response = await apiClient.get('expenses/categories/');
        return response.data?.results ?? response.data ?? [];
    },

    addCategory: async (payload) => {
        const response = await apiClient.post('expenses/categories/', payload);
        return response.data;
    },

    // Returns the raw paginated payload ({count, next, previous, results})
    // so callers can drive real server-side pagination — see MemberService.listMembers.
    listExpenses: async (filters = {}) => {
        const response = await apiClient.get('expenses/expenses/', { params: filters });
        return response.data;
    },

    // { id, name, locked } — the branch a new expense goes to; locked = the recorder can't change it.
    getDefaultBranch: async () => {
        const response = await apiClient.get('expenses/expenses/default-branch/');
        return response.data;
    },

    getExpenseStats: async (filters = {}) => {
        const response = await apiClient.get('expenses/expenses/stats/', { params: filters });
        return response.data;
    },

    /**
     * @param {FormData} formData — category, amount, description, incurred_on, receipt (optional file)
     */
    addExpense: async (formData) => {
        const response = await apiClient.post('expenses/expenses/', formData, {
            headers: { 'Content-Type': 'multipart/form-data' },
        });
        return response.data;
    },

    /**
     * @param {FormData} formData — same fields as addExpense, partial update
     */
    updateExpense: async (id, formData) => {
        const response = await apiClient.patch(`expenses/expenses/${id}/`, formData, {
            headers: { 'Content-Type': 'multipart/form-data' },
        });
        return response.data;
    },

    deleteExpense: async (id) => {
        const response = await apiClient.delete(`expenses/expenses/${id}/`);
        return response.data;
    },

    approveExpense: async (id) => {
        const response = await apiClient.post(`expenses/expenses/${id}/approve/`);
        return response.data;
    },

}
export default ExpenseService;
