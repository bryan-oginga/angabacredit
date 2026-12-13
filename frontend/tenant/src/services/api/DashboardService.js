import apiClient from '@/services/api/apiClient';

const DashboardService = {

    dashboardOverView: async () => {
        const response = await apiClient.get('analytics/overview/');
        console.log("This is the response", response.data)
        return response.data;
    },

    dashBoardCharts: async () => {
        const response = await apiClient.get('analytics/charts/');
        console.log("This is the response", response.data)
        return response.data;
    },

    recentTransactions: async () => {
        const response = await apiClient.get('analytics/recent-transactions/');
        console.log("This is the response", response.data)
        return response.data;
    },

    // Which optional dashboard sections the workspace shows (admin sets it).
    getLayout: async () => (await apiClient.get('analytics/dashboard-layout/')).data,
    updateLayout: async (changes) => (await apiClient.patch('analytics/dashboard-layout/', changes)).data,
}
export default DashboardService;



