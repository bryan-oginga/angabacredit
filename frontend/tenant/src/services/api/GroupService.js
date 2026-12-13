import apiClient from '@/services/api/apiClient';

// Group lending (/api/v1/groups/) — plan feature "group_lending".
const GroupService = {
    list: async (params = {}) => (await apiClient.get('groups/', { params })).data,
    create: async (payload) => (await apiClient.post('groups/', payload)).data,
    get: async (id) => (await apiClient.get(`groups/${id}/`)).data,
    update: async (id, payload) => (await apiClient.patch(`groups/${id}/`, payload)).data,

    addMember: async (id, memberId, role = 'member') =>
        (await apiClient.post(`groups/${id}/members/`, { member_id: memberId, role })).data,
    setRole: async (id, membershipId, role) =>
        (await apiClient.patch(`groups/${id}/members/${membershipId}/`, { role })).data,
    removeMember: async (id, membershipId) =>
        (await apiClient.delete(`groups/${id}/members/${membershipId}/`)).data,

    getCollection: async (id, date) => (await apiClient.get(`groups/${id}/collection/`, { params: { date } })).data,
    recordCollection: async (id, payload) => (await apiClient.post(`groups/${id}/collection/`, payload)).data,

    getSavings: async (memberId) => (await apiClient.get(`groups/savings/${memberId}/`)).data,
    deposit: async (memberId, payload) => (await apiClient.post(`groups/savings/${memberId}/deposit/`, payload)).data,
    refund: async (memberId, payload) => (await apiClient.post(`groups/savings/${memberId}/refund/`, payload)).data,
    applyToLoan: async (memberId, payload) => (await apiClient.post(`groups/savings/${memberId}/apply/`, payload)).data,

    eligibility: async (memberId) => (await apiClient.get(`groups/eligibility/${memberId}/`)).data,
    getRules: async () => (await apiClient.get('groups/settings/')).data,
    updateRules: async (payload) => (await apiClient.patch('groups/settings/', payload)).data,
    // Staff who can run a group — the Loan officer picker (any active staff).
    staffOptions: async () => (await apiClient.get('groups/staff-options/')).data,
};

export default GroupService;
