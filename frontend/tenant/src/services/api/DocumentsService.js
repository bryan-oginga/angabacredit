import apiClient from '@/services/api/apiClient';

const DocumentsService = {

    listDocuments: async (filters = {}) => {
        const response = await apiClient.get('documents/', { params: filters });
        return response.data?.results ?? response.data ?? [];
    },

    /**
     * @param {FormData} formData — title, category, description, file (PDF)
     */
    addDocument: async (formData) => {
        const response = await apiClient.post('documents/', formData, {
            headers: { 'Content-Type': 'multipart/form-data' },
        });
        return response.data;
    },

    /**
     * @param {FormData} formData — same fields as addDocument, partial update (file optional — omit to keep the current file)
     */
    updateDocument: async (id, formData) => {
        const response = await apiClient.patch(`documents/${id}/`, formData, {
            headers: { 'Content-Type': 'multipart/form-data' },
        });
        return response.data;
    },

    deleteDocument: async (id) => {
        const response = await apiClient.delete(`documents/${id}/`);
        return response.data;
    },

};

export default DocumentsService;
