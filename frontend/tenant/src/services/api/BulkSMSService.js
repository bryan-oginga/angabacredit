import apiClient from '@/services/api/apiClient';

// Bulk SMS — backend: notifications/api/views/bulk_sms_views.py
const BulkSMSService = {
  getOptions: async () => (await apiClient.get('notifications/bulk-sms/options/')).data,

  // { audience, filters, message, kind } → counts, skipped, segments, cost, samples
  preview: async (payload) => (await apiClient.post('notifications/bulk-sms/preview/', payload)).data,

  send: async (payload) => (await apiClient.post('notifications/bulk-sms/', payload)).data,

  listCampaigns: async (params = {}) => (await apiClient.get('notifications/bulk-sms/', { params })).data,
  getCampaign: async (id) => (await apiClient.get(`notifications/bulk-sms/${id}/`)).data,
  listRecipients: async (id, params = {}) =>
    (await apiClient.get(`notifications/bulk-sms/${id}/recipients/`, { params })).data,
  cancel: async (id) => (await apiClient.post(`notifications/bulk-sms/${id}/cancel/`)).data,
  retryFailed: async (id) => (await apiClient.post(`notifications/bulk-sms/${id}/retry-failed/`)).data,

  listTemplates: async () => {
    const res = await apiClient.get('notifications/sms-templates/');
    return res.data?.results ?? res.data;
  },
  createTemplate: async (data) => (await apiClient.post('notifications/sms-templates/', data)).data,
  updateTemplate: async (id, data) => (await apiClient.patch(`notifications/sms-templates/${id}/`, data)).data,
  deleteTemplate: async (id) => (await apiClient.delete(`notifications/sms-templates/${id}/`)).data,
};

export default BulkSMSService;
