import apiClient from '@/services/api/apiClient';
import { downloadBlob } from '@/lib/csv';

// Payroll (/api/v1/payroll/, backend payroll app). Needs the organisation's
// "payroll" feature; the staff side needs payroll.view / change / approve / pay.
const get = async (url, params) => (await apiClient.get(url, { params })).data;
const post = async (url, body) => (await apiClient.post(url, body)).data;

const download = async (url, filename, params) => {
  const res = await apiClient.get(url, { params, responseType: 'blob' });
  downloadBlob(res.data, filename);
};

const PayrollService = {
  options: () => get('payroll/options/'),
  settings: () => get('payroll/settings/'),
  saveSettings: async (body) => (await apiClient.put('payroll/settings/', body)).data,

  // Statutory deductions outside Kenya
  statutory: () => get('payroll/statutory/'),
  addStatutory: (body) => post('payroll/statutory/', body),
  updateStatutory: async (id, body) => (await apiClient.patch(`payroll/statutory/${id}/`, body)).data,
  deleteStatutory: async (id) => apiClient.delete(`payroll/statutory/${id}/`),
  loadStatutoryDefaults: () => post('payroll/statutory/load-defaults/'),

  // Employees
  employees: (params = {}) => get('payroll/employees/', params),
  employee: (id) => get(`payroll/employees/${id}/`),
  addEmployee: (body) => post('payroll/employees/', body),
  updateEmployee: async (id, body) => (await apiClient.patch(`payroll/employees/${id}/`, body)).data,
  deleteEmployee: async (id) => apiClient.delete(`payroll/employees/${id}/`),
  exitEmployee: (id, date_left) => post(`payroll/employees/${id}/exit/`, { date_left }),
  returnEmployee: (id) => post(`payroll/employees/${id}/exit/`, { undo: true }),
  employeeLoans: (id) => get(`payroll/employees/${id}/loans/`),
  employeePayslips: (id) => get(`payroll/employees/${id}/payslips/`),
  downloadP9: (id, year, employeeNo) => download(`payroll/employees/${id}/p9/`, `P9-${year}-${employeeNo}.pdf`, { year }),

  // Allowances & deductions
  items: (employeeId) => get(`payroll/employees/${employeeId}/items/`),
  addItem: (employeeId, body) => post(`payroll/employees/${employeeId}/items/`, body),
  updateItem: async (id, body) => (await apiClient.patch(`payroll/items/${id}/`, body)).data,
  deleteItem: async (id) => apiClient.delete(`payroll/items/${id}/`),

  // Payrolls
  runs: () => get('payroll/runs/'),
  run: (id) => get(`payroll/runs/${id}/`),
  startRun: (period) => post('payroll/runs/', { period }),
  runAction: (id, action, body = {}) => post(`payroll/runs/${id}/${action}/`, body),
  exportRun: (id, key, filename) => download(`payroll/runs/${id}/export/${key}/`, filename),
  downloadPayslip: (id, filename) => download(`payroll/payslips/${id}/pdf/`, filename),

  // The signed-in staff member's own
  mine: () => get('payroll/mine/'),
  downloadMyPayslip: (id, filename) => download(`payroll/mine/${id}/pdf/`, filename),
  downloadMyP9: (year) => download('payroll/mine/p9/', `P9-${year}.pdf`, { year }),
};

export default PayrollService;
