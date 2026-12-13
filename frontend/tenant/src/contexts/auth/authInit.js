import AuthService from "@/services/api/AuthServices";
import { tokenStorage } from "@/services/storage/token";
import { userStorage } from "@/services/storage/user";
import { tenantStorage } from "@/services/storage/tenant";
import { normalizeUser } from "./authUtils";

export const initializeAuth = async ({ setUser, setIsAuthenticated }) => {
  try {
    if (tokenStorage.hasToken()) {
      const userData = await AuthService.fetch_user();
      const normalizedUser = normalizeUser(userData);

      if (
        normalizedUser.tenant_schema &&
        normalizedUser.tenant_schema !== "public"
      ) {
        tenantStorage.setTenant(normalizedUser.tenant_schema);
      }

      setUser(normalizedUser);
      setIsAuthenticated(true);
      userStorage.setUser(normalizedUser);
    }
  } catch (error) {
    // Only a refused session signs the user out. Offline, throttled or a server error on page
    // load (a deploy, a bad connection) is temporary: carry on with the user we already know.
    const status = error?.response?.status;
    const temporary = !status || status === 408 || status === 429 || status >= 500;
    if (temporary && tokenStorage.hasToken()) {
      const cached = userStorage.getUser();
      if (cached) {
        setUser(cached);
        setIsAuthenticated(true);
      }
      return;
    }
    tokenStorage.removeTokens();
    userStorage.removeUser();
    tenantStorage.removeTenant();
    setUser(null);
    setIsAuthenticated(false);
  }
};