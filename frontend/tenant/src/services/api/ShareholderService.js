import apiClient from '@/services/api/apiClient';
import { downloadBlob } from '@/lib/csv';

// Shareholders & dividends (/api/v1/shareholders/, backend shareholders app).
// Staff need shareholders.view / change / approve / pay; a shareholder signed
// in on shareholders.<domain> only reads me/.
const get = async (url, params) => (await apiClient.get(url, { params })).data;
const post = async (url, body) => (await apiClient.post(url, body)).data;
const patch = async (url, body) => (await apiClient.patch(url, body)).data;

const ShareholderService = {
  summary: () => get('shareholders/summary/'),
  options: () => get('shareholders/options/'),
  saveSettings: async (body) => (await apiClient.put('shareholders/settings/', body)).data,

  holders: (params = {}) => get('shareholders/holders/', params),
  holder: (id) => get(`shareholders/holders/${id}/`),
  addHolder: (body) => post('shareholders/holders/', body),
  updateHolder: (id, body) => patch(`shareholders/holders/${id}/`, body),
  deleteHolder: (id) => apiClient.delete(`shareholders/holders/${id}/`),
  exitHolder: (id, undo = false) => post(`shareholders/holders/${id}/exit/`, { undo }),
  shareMovement: (id, body) => post(`shareholders/holders/${id}/transactions/`, body),
  portal: (id, action) => post(`shareholders/holders/${id}/portal/`, { action }),
  transactions: () => get('shareholders/transactions/'),
  undoTransaction: (id) => apiClient.delete(`shareholders/transactions/${id}/`),

  profit: (start, end) => get('shareholders/profit/', { start, end }),
  declarations: () => get('shareholders/declarations/'),
  declaration: (id) => get(`shareholders/declarations/${id}/`),
  addDeclaration: (body) => post('shareholders/declarations/', body),
  updateDeclaration: (id, body) => patch(`shareholders/declarations/${id}/`, body),
  declarationAction: (id, action) => post(`shareholders/declarations/${id}/${action}/`),

  due: (date, all = false) => get('shareholders/payouts/due/', { date, all: all ? 1 : 0 }),
  payouts: () => get('shareholders/payouts/'),
  payout: (id) => get(`shareholders/payouts/${id}/`),
  preparePayout: (body) => post('shareholders/payouts/', body),
  payoutAction: (id, action, body = {}) => post(`shareholders/payouts/${id}/${action}/`, body),
  removePayment: async (id) => (await apiClient.delete(`shareholders/payments/${id}/`)).data,
  exportPayout: async (id, filename) => {
    const res = await apiClient.get(`shareholders/payouts/${id}/export/`, { responseType: 'blob' });
    downloadBlob(res.data, filename);
  },

  // The signed-in shareholder's own
  me: () => get('shareholders/me/'),
};

export default ShareholderService;
