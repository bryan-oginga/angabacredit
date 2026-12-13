// src/services/api/AutomationsService.js
import apiClient from '@/services/api/apiClient';

const AutomationsService = {

  /**
   * GET /automations/schedules/
   * Returns all scheduled jobs for the current tenant.
   * Auto-bootstraps missing rows on the backend.
   */
  getSchedules: async () => {
    const response = await apiClient.get('automations/schedules/');
    return response.data;
  },

  /**
   * PATCH /automations/schedules/<job_key>/
   * Update a single job's timing or enabled state.
   */
  updateSchedule: async (jobKey, data) => {
    const response = await apiClient.patch(`automations/schedules/${jobKey}/`, data);
    return response.data;
  },

  /**
   * POST /automations/schedules/bulk/
   * Update many jobs in one request.
   * Body: { jobs: [{ job_key, enabled, time_of_day, ... }] }
   */
  bulkUpdateSchedules: async (jobs) => {
    const response = await apiClient.post('automations/schedules/bulk/', { jobs });
    return response.data;
  },
};

export default AutomationsService;