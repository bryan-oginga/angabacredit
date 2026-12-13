// src/services/api/AuthServices.js

import apiClient from '@/services/api/apiClient';

const AuthService = {
  // hp is the honeypot field — always empty for a real user, only a
  // scripted submitter that blindly fills every input populates it.
  login: async (email, password, hp = '') => {
    const response = await apiClient.post('auth/login/', { email, password, hp_website: hp });
    return response.data;
  },

  // Second step when login() returns { otp_required: true, login_ref }.
  // Returns the same { access, refresh, schema, user } shape login() does
  // on a direct (non-OTP) success.
  verifyLoginOtp: async (loginRef, code) => {
    const response = await apiClient.post('auth/login/verify-otp/', {
      login_ref: loginRef,
      code,
    });
    return response.data;
  },

  logout: async () => {
    const response = await apiClient.post('auth/logout/');
    return response.data;
  },

  // ── Profile ──────────────────────────────────────────────────────────────

  /**
   * Fetch the currently authenticated user's profile.
   * Called by ProfilePage on mount.
   */
  fetch_user: async () => {
    const response = await apiClient.get('auth/profile/');
    return response.data;
  },

  /**
   * Update editable profile fields (first_name, last_name, email,
   * phone_number, address) via PATCH.
   * FIX: this method was missing — ProfilePage called it but it didn't exist.
   */
  updateProfile: async (data) => {
    const response = await apiClient.patch('auth/profile/', data);
    return response.data;
  },

  /**
   * Upload a new profile picture as multipart/form-data via PATCH.
   * FIX: this method was missing — the camera button had no handler at all.
   *
   * If your backend uses a separate endpoint (e.g. auth/profile/picture/),
   * change the URL here — the rest of the code stays the same.
   */
  updateProfilePicture: async (file) => {
    const formData = new FormData();
    formData.append('profile_picture', file);
    const response = await apiClient.patch('auth/profile/', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    return response.data;
  },

  // ── Password ─────────────────────────────────────────────────────────────

  /**
   * Change password.
   * FIX: ProfilePage was calling AuthService.changePassword() (camelCase)
   * with { current_password, new_password }. The original service only had
   * change_password() (snake_case) with { old_password, new_password }.
   *
   * ProfilePage now calls change_password() directly and maps the field name,
   * so both callers are consistent.
   */
  change_password: async ({ old_password, new_password }) => {
    const response = await apiClient.post('auth/password/change/', {
      old_password,
      new_password,
    });
    return response.data;
  },

  // Step 1 — request a reset link by email. Always resolves with a generic
  // "if that email exists..." message; never reveals whether the email
  // is actually registered.
  request_password_reset: async (email) => {
    const response = await apiClient.post('auth/password/reset/', { email });
    return response.data;
  },

  // Step 2 — uid/token come from the link in the email; new_password is
  // what the user just typed.
  confirm_password_reset: async (uid, token, new_password) => {
    const response = await apiClient.post('auth/password/reset/confirm/', {
      uid,
      token,
      new_password,
    });
    return response.data;
  },
};

export default AuthService;