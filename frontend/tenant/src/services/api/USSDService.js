import apiClient from '@/services/api/apiClient';

const USSDService = {
  /**
   * Fetch the tenant's USSD config.
   * Returns null (200 with null body) if not yet configured.
   */
  getUSSDConfig: async () => {
    const response = await apiClient.get('integrations/ussd/');
    return response.data;
  },

  /**
   * Create a new USSD configuration.
   * callback_url is auto-generated server-side.
   */
  createUSSDConfig: async (data) => {
    const response = await apiClient.post('integrations/ussd/', data);
    return response.data;
  },

  /**
   * Partially update an existing config.
   * Omit api_key to keep the existing encrypted value.
   */
  updateUSSDConfig: async (id, data) => {
    const response = await apiClient.patch(`integrations/ussd/${id}/`, data);
    return response.data;
  },

  /**
   * Delete the USSD configuration.
   */
  deleteUSSDConfig: async (id) => {
    const response = await apiClient.delete(`integrations/ussd/${id}/`);
    return response.data;
  },
};

export default USSDService;