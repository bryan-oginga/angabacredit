import apiClient from '@/services/api/apiClient';

// Deliberately not named NotificationsService — that file already exists
// and is for unrelated celery-beat automation schedules, not the in-app bell.
const InAppNotificationsService = {

    list: async (params = {}) => {
        const response = await apiClient.get('notifications/', { params });
        return response.data;
    },

    unreadCount: async () => {
        const response = await apiClient.get('notifications/unread-count/');
        return response.data.count;
    },

    markRead: async (id) => {
        const response = await apiClient.post(`notifications/${id}/mark-read/`);
        return response.data;
    },

    markAllRead: async () => {
        const response = await apiClient.post('notifications/mark-all-read/');
        return response.data;
    },

    dismiss: async (id) => {
        const response = await apiClient.post(`notifications/${id}/dismiss/`);
        return response.data;
    },

    dismissAll: async () => {
        const response = await apiClient.post('notifications/dismiss-all/');
        return response.data;
    },

}
export default InAppNotificationsService;
