// src/services/storage/token.js

const TOKEN_KEY = 'access_token';
const REFRESH_KEY = 'refresh_token';

export const tokenStorage = {
  getAccessToken: () => localStorage.getItem(TOKEN_KEY),
  
  getRefreshToken: () => localStorage.getItem(REFRESH_KEY),
  
  setTokens: (accessToken, refreshToken) => {
    if (accessToken) {
      localStorage.setItem(TOKEN_KEY, accessToken);
      console.log('✅ Access token stored');
    }
    if (refreshToken) {
      localStorage.setItem(REFRESH_KEY, refreshToken);
      console.log('✅ Refresh token stored');
    }
  },
  
  removeTokens: () => {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(REFRESH_KEY);
    console.log('✅ Tokens removed');
  },
  
  hasToken: () => !!localStorage.getItem(TOKEN_KEY)
};