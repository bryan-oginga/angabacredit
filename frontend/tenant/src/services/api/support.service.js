import apiClient from '@/services/api/apiClient';

const SupportService = {

    // ── Customer inquiries (website contact form) — the Support page ──

    // GET support/inquiries/?status=new|open|replied|closed|all&q=
    // → { counts: {new, open, replied, closed, all}, results: [...] }
    getInquiries: async (params = {}) => {
        const response = await apiClient.get('support/inquiries/', { params });
        return response.data;
    },

    // GET support/inquiries/<id>/ — with replies; opening a new one marks it read
    getInquiry: async (id) => {
        const response = await apiClient.get(`support/inquiries/${id}/`);
        return response.data;
    },

    // PATCH support/inquiries/<id>/ — status "closed" or "open" (reopen)
    setInquiryStatus: async (id, status) => {
        const response = await apiClient.patch(`support/inquiries/${id}/`, { status });
        return response.data;
    },

    // POST support/inquiries/<id>/reply/ — emails the customer from the support address
    replyToInquiry: async (id, body) => {
        const response = await apiClient.post(`support/inquiries/${id}/reply/`, { body });
        return response.data;
    },

    // ── Platform support ticket (Slack) — only Integrations' bank-connection request ──

    createTicket: async (data) => {
        const response = await apiClient.post('support/tickets/', data);
        return response.data;
    },

};

export default SupportService;
