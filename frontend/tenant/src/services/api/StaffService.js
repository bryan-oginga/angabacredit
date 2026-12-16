import apiClient from '@/services/api/apiClient';

const StaffService = {
    staffList:         async ()         => (await apiClient.get('staff/staff-list/')).data,
    addStaff:          async (data)     => (await apiClient.post('staff/add/', data)).data,
    checkAvailability: async (params)   => (await apiClient.get('staff/check-availability/', { params })).data,
    getStaff:          async (id)       => (await apiClient.get(`staff/${id}/`)).data,
    updateStaff:       async (id, data) => (await apiClient.put(`staff/${id}/update/`, data)).data,
    deleteStaff:       async (id)       => (await apiClient.delete(`staff/${id}/delete/`)).data,
    toggleSuspend:     async (id, data) => (await apiClient.patch(`staff/${id}/update/`, data)).data,
    update:            async (id, data) => (await apiClient.patch(`staff/${id}/update/`, data)).data,
    resendCredentials: async (id)       => (await apiClient.post(`staff/${id}/resend-credentials/`)).data,
    myPermissions:     async ()         => (await apiClient.get('staff/my-permissions/')).data,
    getLoanOfficers:   async (params)   => (await apiClient.get('staff/loan-officers/', { params })).data,
    getPermissionOptions: async ()      => (await apiClient.get('staff/permission-options/')).data,
    getPerformance:    async (id, params) => (await apiClient.get(`staff/${id}/performance/`, { params })).data,
    getMyPerformance:  async (params)   => (await apiClient.get('staff/my-performance/', { params })).data,
    getMyCollections:  async ()         => (await apiClient.get('staff/my-collections/')).data,
    getCollectionTarget: async (params) => (await apiClient.get('staff/collection-target/', { params })).data,
    setCollectionTarget: async (data)   => (await apiClient.post('staff/collection-target/', data)).data,
    // A loan officer's own targets (officer_id = tenant user id); blank collection_target = org split.
    getOfficerTarget:  async (params)   => (await apiClient.get('staff/officer-target/', { params })).data,
    setOfficerTarget:  async (data)     => (await apiClient.post('staff/officer-target/', data)).data,
    // How the organisation sets targets: "fixed" (typed amounts) or "portfolio" (from each officer's loans).
    setTargetMethod:   async (target_method) => (await apiClient.post('staff/target-method/', { target_method })).data,
};
export default StaffService;