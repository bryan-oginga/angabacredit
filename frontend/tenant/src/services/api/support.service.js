import apiClient from '@/services/api/apiClient';

const SupportService = {

    // GET /api/support/tickets/
    // Returns all tickets for the logged-in user
    getTickets: async () => {
        const response = await apiClient.get('support/tickets/');
        return response.data;
    },

    // POST /api/support/tickets/
    // Creates a new ticket and triggers a Slack notification
    createTicket: async (data) => {
        const response = await apiClient.post('support/tickets/', data);
        return response.data;
    },

    // GET /api/support/tickets/<ticket_number>/
    // e.g. getTicket('TKT-00001')
    getTicket: async (ticketNumber) => {
        const response = await apiClient.get(`support/tickets/${ticketNumber}/`);
        return response.data;
    },

    // PATCH /api/support/tickets/<ticket_number>/
    // e.g. updateTicketStatus('TKT-00001', 'resolved')
    updateTicketStatus: async (ticketNumber, newStatus) => {
        const response = await apiClient.patch(`support/tickets/${ticketNumber}/`, {
            status: newStatus,
        });
        return response.data;
    },

};

export default SupportService;