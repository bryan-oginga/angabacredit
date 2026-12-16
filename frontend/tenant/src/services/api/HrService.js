import apiClient from '@/services/api/apiClient';

// HR (/api/v1/hrm/, backend hrm app): leave, staff documents, performance
// reviews and disciplinary records on the payroll's employees. Needs the
// "payroll" feature; staff need hrm.view / change / approve_leave.
const get = async (url, params) => (await apiClient.get(url, { params })).data;
const post = async (url, body, config) => (await apiClient.post(url, body, config)).data;
const patch = async (url, body, config) => (await apiClient.patch(url, body, config)).data;
const del = (url) => apiClient.delete(url);
const multipart = { headers: { 'Content-Type': 'multipart/form-data' } };

const HrService = {
  summary: () => get('hrm/summary/'),
  options: () => get('hrm/options/'),
  departments: () => get('hrm/departments/'),
  saveSettings: async (body) => (await apiClient.put('hrm/settings/', body)).data,

  leaveTypes: () => get('hrm/leave-types/'),
  addLeaveType: (body) => post('hrm/leave-types/', body),
  updateLeaveType: (id, body) => patch(`hrm/leave-types/${id}/`, body),
  deleteLeaveType: (id) => del(`hrm/leave-types/${id}/`),
  loadDefaultLeaveTypes: () => post('hrm/leave-types/load-defaults/'),

  holidays: (year) => get('hrm/holidays/', { year }),
  addHoliday: (body) => post('hrm/holidays/', body),
  deleteHoliday: (id) => del(`hrm/holidays/${id}/`),
  loadFixedHolidays: (year) => post('hrm/holidays/load-fixed/', { year }),

  leave: (params = {}) => get('hrm/leave/', params),
  recordLeave: (body) => post('hrm/leave/', body),
  leaveAction: (id, action, note = '') => post(`hrm/leave/${id}/${action}/`, { note }),
  previewDays: (start, end, halfDay) => get('hrm/leave/preview/', { start, end, half_day: halfDay ? 1 : 0 }),

  employeeLeave: (id, year) => get(`hrm/employees/${id}/leave/`, { year }),
  addAdjustment: (id, body) => post(`hrm/employees/${id}/adjustments/`, body),
  deleteAdjustment: (id) => del(`hrm/adjustments/${id}/`),

  documents: (employeeId) => get(`hrm/employees/${employeeId}/documents/`),
  addDocument: (employeeId, formData) => post(`hrm/employees/${employeeId}/documents/`, formData, multipart),
  updateDocument: (id, body) => patch(`hrm/documents/${id}/`, body),
  deleteDocument: (id) => del(`hrm/documents/${id}/`),
  expiringDocuments: (days = 30) => get('hrm/documents/expiring/', { days }),

  reviews: (employeeId, params = {}) => get(employeeId ? `hrm/employees/${employeeId}/reviews/` : 'hrm/reviews/', params),
  addReview: (employeeId, body) => post(`hrm/employees/${employeeId}/reviews/`, body),
  review: (id) => get(`hrm/reviews/${id}/`),
  updateReview: (id, body) => patch(`hrm/reviews/${id}/`, body),
  deleteReview: (id) => del(`hrm/reviews/${id}/`),
  completeReview: (id) => post(`hrm/reviews/${id}/complete/`),

  disciplinary: (employeeId, params = {}) =>
    get(employeeId ? `hrm/employees/${employeeId}/disciplinary/` : 'hrm/disciplinary/', params),
  addDisciplinary: (employeeId, formData) => post(`hrm/employees/${employeeId}/disciplinary/`, formData, multipart),
  updateDisciplinary: (id, formData) => patch(`hrm/disciplinary/${id}/`, formData, multipart),
  deleteDisciplinary: (id) => del(`hrm/disciplinary/${id}/`),

  // The signed-in staff member's own
  mine: (year) => get('hrm/me/', { year }),
  requestLeave: (body) => post('hrm/me/leave/', body),
  cancelMyLeave: (id) => post(`hrm/me/leave/${id}/cancel/`),
  commentOnReview: (id, employee_comment) => post(`hrm/me/reviews/${id}/comment/`, { employee_comment }),
};

export default HrService;
