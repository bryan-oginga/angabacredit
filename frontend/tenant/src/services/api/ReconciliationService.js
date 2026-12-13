import apiClient from "@/services/api/apiClient";

// Reconciliation screen — backend: finance/api/views/reconciliation_views.py
const base = "finance/reconciliation";

const ReconciliationService = {
  summary: () => apiClient.get(`${base}/summary/`).then((r) => r.data),
  unmatched: (params) => apiClient.get(`${base}/unmatched/`, { params }).then((r) => r.data.results),
  unmatchedDetail: (id) => apiClient.get(`${base}/unmatched/${id}/`).then((r) => r.data),
  findMembers: (q) => apiClient.get(`${base}/members/`, { params: { q } }).then((r) => r.data.results),
  balances: (params) => apiClient.get(`${base}/balances/`, { params }).then((r) => r.data.results),
  repayments: (params) => apiClient.get(`${base}/repayments/`, { params }).then((r) => r.data.results),
  actions: (params) => apiClient.get(`${base}/actions/`, { params }).then((r) => r.data.results),
  // { kind, reason, amount?, suspense_item?, ledger_entry?, from_member?, to_member?, to_loan?, refund_method?,
  //   from_account_type?, to_account_type? }  — account type null = the member's Client balance
  requestAction: (payload) => apiClient.post(`${base}/actions/`, payload).then((r) => r.data),
  decide: (id, decision, note) =>
    apiClient.post(`${base}/actions/${id}/${decision}/`, { note }).then((r) => r.data),
  updateSettings: (payload) => apiClient.patch(`${base}/settings/`, payload).then((r) => r.data),
};

export default ReconciliationService;
