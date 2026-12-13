import apiClient from '@/services/api/apiClient';

const BranchService = {
    listBranches:  async ()         => (await apiClient.get('branches/')).data,
    getBranch:     async (id)       => (await apiClient.get(`branches/${id}/`)).data,
    createBranch:  async (data)     => (await apiClient.post('branches/', data)).data,
    updateBranch:  async (id, data) => (await apiClient.patch(`branches/${id}/`, data)).data,
    deleteBranch:  async (id)       => (await apiClient.delete(`branches/${id}/`)).data,
};
export default BranchService;
