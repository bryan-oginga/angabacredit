import apiClient from "./apiClient";

const BillingService = {
  getSubscription: () => apiClient.get("/billing/subscription/"),

  getInvoices: () => apiClient.get("/billing/invoices/"),

  getInvoice: (id) => apiClient.get(`/billing/invoices/${id}/`),

  // Same blob-download pattern as ReportService's _downloadFromPath.
  downloadInvoicePdf: async (id, invoiceNumber) => {
    const response = await apiClient.get(`/billing/invoices/${id}/download/`, {
      responseType: "blob",
    });

    if (response.data?.type === "application/json") {
      const text = await response.data.text();
      throw new Error(text);
    }

    const filename = `INVOICE-${invoiceNumber || id}.pdf`;
    const url  = window.URL.createObjectURL(new Blob([response.data]));
    const link = document.createElement("a");
    link.href  = url;
    link.setAttribute("download", filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },

  // Tenant-scoped (/subscriptions/plans/ is public-schema and rejects tenant tokens)
  getPlans: () => apiClient.get("/billing/plans/"),

  initiatePaystack: (invoiceId, email, callbackUrl) =>
    apiClient.post(`/billing/invoices/${invoiceId}/paystack/`, {
      email,
      callback_url: callbackUrl,
    }),

  subscribePaystack: (planId, billingCycle, email, callbackUrl, months) =>
    apiClient.post("/billing/subscribe/paystack/", {
      plan_id: planId,
      billing_cycle: billingCycle,
      email,
      callback_url: callbackUrl,
      ...(months ? { months } : {}),
    }),

  // Pay ahead / pay for multiple months on the current plan — used from the
  // tenant portal's Billing page, not just the lockout screen. Pass
  // invoiceId to update+pay an existing unpaid invoice (e.g. the
  // auto-generated upcoming one) instead of opening a fresh one.
  renewPaystack: (months, email, callbackUrl, invoiceId) =>
    apiClient.post("/billing/renew/paystack/", {
      months,
      email,
      callback_url: callbackUrl,
      ...(invoiceId ? { invoice_id: invoiceId } : {}),
    }),

  // Change plan (billing.plan_change): the options carry a quote per plan;
  // changePlan either applies a free change or returns a Paystack
  // authorization_url for a paid one.
  getPlanChangeOptions: (months = 1) =>
    apiClient.get("/billing/plan-change/", { params: { months } }),

  changePlan: ({ planId, months, email, callbackUrl }) =>
    apiClient.post("/billing/plan-change/", {
      plan_id: planId,
      months,
      email,
      callback_url: callbackUrl,
    }),

  cancelPlanChange: () => apiClient.delete("/billing/plan-change/"),

  checkPaystackStatus: (reference) =>
    apiClient.get(`/billing/paystack/${reference}/status/`),

  // ── M-Pesa (Kenyan lenders) ──────────────────────────────────────────
  // checkout opens the invoice to pay and returns { invoice, paybill,
  // account_number, stk_enabled }:
  //   { kind: "renew", months, invoiceId? }            pay ahead / pay an invoice
  //   { kind: "subscribe", planId, billingCycle, months } lockout screen
  checkout: ({ kind = "renew", months, invoiceId, planId, billingCycle }) =>
    apiClient.post("/billing/checkout/", {
      kind,
      ...(months ? { months } : {}),
      ...(invoiceId ? { invoice_id: invoiceId } : {}),
      ...(planId ? { plan_id: planId } : {}),
      ...(billingCycle ? { billing_cycle: billingCycle } : {}),
    }),

  // amount: optional — less than the balance is a part payment.
  sendMpesaPrompt: (invoiceId, phoneNumber, amount) =>
    apiClient.post(`/billing/invoices/${invoiceId}/mpesa/`, { phone_number: phoneNumber, ...(amount ? { amount } : {}) }),

  checkMpesaStatus: (checkoutId) =>
    apiClient.get(`/billing/mpesa/${checkoutId}/status/`),
};

export default BillingService;
