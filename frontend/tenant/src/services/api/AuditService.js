import apiClient from '@/services/api/apiClient';

const AuditService = {
  // List all audit logs with optional filters
  listAuditLogs: async (params = {}) => {
    const res = await apiClient.get('audits/audit-logs/', { params });
    return res.data;
  },

  // Get specific audit log
  getAuditLog: async (id) => {
    const res = await apiClient.get(`audits/audit-logs/${id}/`);
    return res.data;
  },

  // Get audit statistics
  getAuditStats: async () => {
    const res = await apiClient.get('audits/audit-logs/stats/');
    return res.data;
  },

  // Filter by category
  getAuditLogsByCategory: async (category, params = {}) => {
    const res = await apiClient.get('audits/audit-logs/by-category/', {
      params: { category, ...params }
    });
    return res.data;
  },

  // Filter by object
  getAuditLogsByObject: async (contentType, objectId, params = {}) => {
    const res = await apiClient.get('audits/audit-logs/by-object/', {
      params: { content_type: contentType, object_id: objectId, ...params }
    });
    return res.data;
  },

  // Export audit logs as CSV
  exportAuditLogs: async (params = {}) => {
    const res = await apiClient.get('audits/audit-logs/export/', {
      params,
      responseType: 'blob'
    });
    
    // Create download link
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', 'audit_logs.csv');
    document.body.appendChild(link);
    link.click();
    link.remove();
    
    return res.data;
  },

  // Sign-in history (logins, logouts, lockouts) — not page views
  getAccessLogs: async (params = {}) => {
    const res = await apiClient.get('audits/audit-logs/access-logs/', { params });
    return res.data;
  },

  getAccessLogStatistics: async (params = {}) => {
    const res = await apiClient.get('audits/audit-logs/access-stats/', { params });
    return res.data;
  },

  exportAccessLogs: async (params = {}) => {
    const res = await apiClient.get('audits/audit-logs/access-logs/', {
      params: { ...params, export: 'csv' }, responseType: 'blob',
    });
    return res.data;
  },
};

export default AuditService;