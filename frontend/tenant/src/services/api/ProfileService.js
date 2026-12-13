// src/services/api/ProfileService.js
import apiClient from '@/services/api/apiClient';

const ProfileService = {
  fetchProfile: async () => {
    const response = await apiClient.get('auth/profile/');
    return response.data;
  },

  // src/services/api/ProfileService.js
updateProfile: async (data) => {
  // Send as JSON, not FormData — the backend serializer expects plain fields
  const response = await apiClient.put('auth/profile/', data, {
    headers: { 'Content-Type': 'application/json' },
  });
  return response.data;
},

  updateProfilePicture: async (file) => {
    const formData = new FormData();
    formData.append('profile_picture', file);
    const response = await apiClient.put('auth/profile/', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  },
};

export default ProfileService;