import apiClient from "@/services/api/apiClient";

// Activity Log — backend: tenantaudit/api/views/activity_view.py
const ActivityService = {
  // { area, actor, q, date_from, date_to, member, loan, page }
  list: (params) => apiClient.get("audits/activity/", { params }).then((r) => r.data),
  actors: () => apiClient.get("audits/activity/actors/").then((r) => r.data),
  exportCsv: async (params) => {
    const res = await apiClient.get("audits/activity/", { params: { ...params, export: "csv" }, responseType: "blob" });
    const url = window.URL.createObjectURL(new Blob([res.data], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", "activity_log.csv");
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },
};

export default ActivityService;
