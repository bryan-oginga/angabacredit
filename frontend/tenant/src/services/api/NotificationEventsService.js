import apiClient from "@/services/api/apiClient";

const NotificationEventsService = {
  list: async () => {
    const response = await apiClient.get("settings/notification-events/");
    return response.data;
  },

  update: async (eventKey, data) => {
    const response = await apiClient.patch(`settings/notification-events/${eventKey}/`, data);
    return response.data;
  },
};

export default NotificationEventsService;
