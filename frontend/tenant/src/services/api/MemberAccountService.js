import apiClient from "@/services/api/apiClient";

// Member accounts (Client balance, Repossession, …) — backend: finance/api/views/member_account_views.py
// Moving money between them goes through ReconciliationService.requestAction.
const MemberAccountService = {
  // { results: [{ id, name, code, description, is_active, accounts, total_balance }], default_label }
  listTypes: () => apiClient.get("finance/account-types/").then((r) => r.data),
  createType: (body) => apiClient.post("finance/account-types/", body).then((r) => r.data),
  updateType: (id, body) => apiClient.patch(`finance/account-types/${id}/`, body).then((r) => r.data),
  // { member, accounts: [{ account_type, label, balance, available, paybill_account, entries, … }] }
  forMember: (memberId) => apiClient.get(`finance/member-accounts/${memberId}/`).then((r) => r.data),
};

export default MemberAccountService;
