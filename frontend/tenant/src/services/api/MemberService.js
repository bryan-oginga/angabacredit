import apiClient from '@/services/api/apiClient';

const MemberService = {

  // ── Member CRUD ────────────────────────────────────────────────────────────

  addMember: async (formData) => {
    const res = await apiClient.post('members/add/', formData);
    return res.data.data;
  },

  // ── Bulk upload (Excel) ────────────────────────────────────────────────────

  downloadBulkTemplate: async () => {
    const res = await apiClient.get('members/bulk-import/template/', { responseType: 'blob' });
    const url  = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement('a');
    link.href  = url;
    link.setAttribute('download', 'member-bulk-upload-template.xlsx');
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },

  // dryRun=true validates and returns a per-row preview without saving.
  bulkImport: async (file, { dryRun = true } = {}) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('dry_run', dryRun ? 'true' : 'false');
    const res = await apiClient.post('members/bulk-import/', fd, { timeout: 120000 });
    return res.data;
  },

  // ── Public web self-registration (no login) ────────────────────────────────

  getPublicRegistration: async (params = {}) => {
    const res = await apiClient.get('members/public-registration/', { params });
    return res.data;
  },

  submitPublicRegistration: async (payload) => {
    const res = await apiClient.post('members/public-registration/', payload);
    return res.data;
  },

  // signal lets callers cancel a stale in-flight request (e.g. a faster
  // follow-up search) so an old response can't land after a newer one
  // and flash outdated results back onto the screen.
  listMembers: async (params = {}, signal) => {
    const res = await apiClient.get('members/', { params, signal });
    return res.data;
  },

  // Every client matching the list's filters, as a file. type: "xlsx" | "pdf".
  exportMembers: async (params = {}, type = 'xlsx') => {
    const res = await apiClient.get('members/export/', { params: { ...params, type }, responseType: 'blob' });
    return res.data;
  },

  getMemberStats: async (params = {}) => {
    const res = await apiClient.get('members/stats/', { params });
    return res.data;
  },

  getMember: async (id) => {
    const res = await apiClient.get(`members/${id}/`);
    return res.data;
  },

  // Registration fee: status, record a payment ({amount?, method, receipt?, received_on?}),
  // or choose how it's paid ({mode: "upfront" | "loan"}).
  getRegistrationFee: async (id) => {
    const res = await apiClient.get(`members/${id}/registration-fee/`);
    return res.data;
  },

  getRegistrationFeeReceipt: async (id, paymentId) => {
    const res = await apiClient.get(`members/${id}/registration-fee/receipts/${paymentId}/`);
    return res.data;
  },
  recordRegistrationFee: async (id, payload) => {
    const res = await apiClient.post(`members/${id}/registration-fee/`, payload);
    return res.data;
  },

  getMemberDetail: async (id) => {
    const res = await apiClient.get(`members/${id}/detail/`);
    return res.data;
  },

  /** Repayment track record in LendPoint + suggested next loan limit. */
  getLimitReview: async (id) => {
    const res = await apiClient.get(`members/${id}/limit-review/`);
    return res.data;
  },

  applyLimitReview: async (id) => {
    const res = await apiClient.post(`members/${id}/limit-review/apply/`);
    return res.data;
  },

  searchMembersByName: async (query) => {
    const res = await apiClient.get(`members/?search=${encodeURIComponent(query)}`);
    return res.data.results || res.data || [];
  },

  searchMembers: async (query) => {
    const res = await apiClient.get(`members/?search=${encodeURIComponent(query)}`);
    return res.data.results || [];
  },

  // A Google Maps link (short or long) or "lat, lng" → { latitude, longitude }.
  parseMapLink: async (text) => {
    const res = await apiClient.post(`members/map-link/`, { text });
    return res.data;
  },

  updateMember: async (id, data) => {
    const res = await apiClient.patch(`members/${id}/`, data);
    return res.data;
  },

  activateMember: async (id, { verifyKyc = false } = {}) => {
    const res = await apiClient.patch(`members/${id}/activate/`, verifyKyc ? { verify_kyc: true } : {});
    return res.data;
  },

  // Migrated clients waiting to be activated, and one batch of activating them.
  bulkActivateCount: async () => (await apiClient.get('members/bulk-activate/')).data.waiting,
  bulkActivate: async (data) => (await apiClient.post('members/bulk-activate/', data)).data,

  // New password for an already-active client, sent by SMS/email.
  resendCredentials: async (id) => {
    const res = await apiClient.post(`members/${id}/resend-credentials/`);
    return res.data;
  },

  setDoNotLend: async (id, { on, reason = "" }) => {
    const res = await apiClient.post(`members/${id}/do-not-lend/`, { on, reason });
    return res.data;
  },

  deactivateMember: async (id) => {
    const res = await apiClient.patch(`members/${id}/deactivate/`);
    return res.data;
  },

  reactivateMember: async (id) => {
    const res = await apiClient.patch(`members/${id}/reactivate/`);
    return res.data;
  },

  requestContactChange: async (id, field, value) => {
    const res = await apiClient.post(`members/${id}/contact-change/request/`, { field, value });
    return res.data;
  },

  confirmContactChange: async (id, field, code) => {
    const res = await apiClient.post(`members/${id}/contact-change/confirm/`, { field, code });
    return res.data;
  },

  // Business admin only — applies the change with no code; audit-logged.
  adminContactChange: async (id, field, value, reason = "") => {
    const res = await apiClient.post(`members/${id}/contact-change/admin/`, { field, value, reason });
    return res.data;
  },

  markRegistrationFeePaid: async (memberId) => {
    const res = await apiClient.patch(`members/${memberId}/`, {
      registration_fee_paid: true,
    });
    return res.data;
  },

  setRolloverEligibility: async (memberId, eligible) => {
    const res = await apiClient.patch(`members/${memberId}/`, {
      rollover_eligible: eligible,
    });
    return res.data;
  },

  setOverdueStrategy: async (memberId, strategy) => {
    const res = await apiClient.patch(`members/${memberId}/`, {
      overdue_strategy: strategy,
    });
    return res.data;
  },

  deleteMember: async (id) => {
    const res = await apiClient.delete(`members/${id}/`);
    return res.data;
  },

  assignBranch: async (memberId, branchId) => {
    const res = await apiClient.patch(`members/${memberId}/branch/`, { branch_id: branchId });
    return res.data;
  },

  getLoanDetail: async (member_id, loan_id) => {
    const res = await apiClient.get(`members/${member_id}/loans/${loan_id}/loan-detail/`);
    return res.data;
  },

  // ── Guarantors ─────────────────────────────────────────────────────────────

  listGuarantors: async (memberId) => {
    const res = await apiClient.get(`members/${memberId}/guarantors/`);
    return res.data;
  },

  addGuarantor: async (memberId, formData) => {
    const res = await apiClient.post(`members/${memberId}/guarantors/`, formData);
    return res.data;
  },

  updateGuarantor: async (memberId, guarantorId, formData) => {
    const res = await apiClient.patch(
      `members/${memberId}/guarantors/${guarantorId}/`,
      formData,
    );
    return res.data;
  },

  deleteGuarantor: async (memberId, guarantorId) => {
    const res = await apiClient.delete(
      `members/${memberId}/guarantors/${guarantorId}/`,
    );
    return res.data;
  },

  setPrimaryGuarantor: async (memberId, guarantorId) => {
    const res = await apiClient.post(
      `members/${memberId}/guarantors/${guarantorId}/set-primary/`,
    );
    return res.data;
  },

  // ── Next of Kin ────────────────────────────────────────────────────────────

  listNextOfKin: async (memberId) => {
    const res = await apiClient.get(`members/${memberId}/next-of-kin/`);
    return res.data;
  },

  addNextOfKin: async (memberId, data) => {
    const res = await apiClient.post(`members/${memberId}/next-of-kin/`, data);
    return res.data;
  },

  updateNextOfKin: async (memberId, kinId, data) => {
    const res = await apiClient.patch(
      `members/${memberId}/next-of-kin/${kinId}/`,
      data,
    );
    return res.data;
  },

  deleteNextOfKin: async (memberId, kinId) => {
    const res = await apiClient.delete(
      `members/${memberId}/next-of-kin/${kinId}/`,
    );
    return res.data;
  },

  setPrimaryNextOfKin: async (memberId, kinId) => {
    const res = await apiClient.post(
      `members/${memberId}/next-of-kin/${kinId}/set-primary/`,
    );
    return res.data;
  },

  // ── Collateral Photos ──────────────────────────────────────────────────────

  uploadCollateralPhotos: async (memberId, formData) => {
    const res = await apiClient.post(`members/${memberId}/collaterals/`, formData);
    return res.data;
  },

  getCollateralPhotos: async (memberId) => {
    const res = await apiClient.get(`members/${memberId}/collaterals/`);
    return res.data;
  },

  deleteCollateralPhoto: async (photoId) => {
    const res = await apiClient.delete(`members/collaterals/photos/${photoId}/delete/`);
    return res.data;
  },

  // Collateral items: type, values, status, the type's fields; photos via uploadCollateralPhotos (item=<id>).
  listCollateralItems: async (memberId) => {
    const res = await apiClient.get(`members/${memberId}/collateral-items/`);
    return res.data;
  },

  addCollateralItem: async (memberId, data) => {
    const res = await apiClient.post(`members/${memberId}/collateral-items/`, data);
    return res.data;
  },

  updateCollateralItem: async (itemId, data) => {
    const res = await apiClient.patch(`members/collateral-items/${itemId}/`, data);
    return res.data;
  },

  deleteCollateralItem: async (itemId) => {
    await apiClient.delete(`members/collateral-items/${itemId}/`);
  },

  // ── Credit Score & Loan Limit ──────────────────────────────────────────────

  assignCreditScore: async (analysisId, memberId) => {
    const res = await apiClient.post(
      `insights/financial/${analysisId}/assign/`,
      { member_id: memberId },
    );
    return res.data;
  },

  assignLoanLimit: async (analysisId, memberId, loanLimit) => {
    const res = await apiClient.post(
      `insights/financial/${analysisId}/assign-loan-limit/`,
      { member_id: memberId, loan_limit: loanLimit },
    );
    return res.data;
  },
};

export default MemberService;