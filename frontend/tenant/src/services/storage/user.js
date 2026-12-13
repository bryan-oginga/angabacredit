// src/services/storage/user.js

const USER_KEY = 'user_data';

export const userStorage = {
  getUser: () => {
    const userData = localStorage.getItem(USER_KEY);
    return userData ? JSON.parse(userData) : null;
  },
  
  setUser: (user) => {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
    console.log('✅ User data stored:', user.email);
  },
  
  removeUser: () => {
    localStorage.removeItem(USER_KEY);
    console.log('✅ User data removed');
  },
  
  updateUser: (updates) => {
    const currentUser = userStorage.getUser();
    if (currentUser) {
      const updatedUser = { ...currentUser, ...updates };
      userStorage.setUser(updatedUser);
      return updatedUser;
    }
    return null;
  }
};