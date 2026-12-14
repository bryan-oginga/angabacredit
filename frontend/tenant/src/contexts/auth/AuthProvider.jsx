import { useState, useEffect, useCallback } from "react";
import { useNavigate } from "react-router-dom";

import { AuthContext } from "./AuthContext";
import { initializeAuth } from "./authInit";
import { normalizeUser } from "./authUtils";

import AuthService from "@/services/api/AuthServices";
import { authErrorMessage } from "@/components/auth/authUi";
import { tokenStorage } from "@/services/storage/token";
import { userStorage } from "@/services/storage/user";
import { tenantStorage } from "@/services/storage/tenant";

import { isStaffRole, isMemberRole, isShareholderRole, homePath } from "@/config/roles";

/* Staff sign in at admin.<domain>, clients at clients.<domain>. A login on the
   other site is refused with the right address: each site keeps its own session
   (localStorage), so it can't be handed across. Other hosts (localhost) allow both. */
function wrongSiteMessage(role) {
  const [sub, ...rest] = window.location.hostname.split(".");
  const domain = rest.join(".");
  if (sub === "admin" && isMemberRole(role)) {
    return `This is the staff site. Clients log in at clients.${domain}`;
  }
  if (sub === "admin" && isShareholderRole(role)) {
    return `This is the staff site. Shareholders log in at shareholders.${domain}`;
  }
  if (sub === "clients" && isShareholderRole(role)) {
    return `This is the client portal. Shareholders log in at shareholders.${domain}`;
  }
  if (sub === "clients" && !isMemberRole(role)) {
    return `This is the client portal. Staff log in at admin.${domain}`;
  }
  if (sub === "shareholders" && !isShareholderRole(role)) {
    return isMemberRole(role)
      ? `This is the shareholders' portal. Clients log in at clients.${domain}`
      : `This is the shareholders' portal. Staff log in at admin.${domain}`;
  }
  return null;
}

// AuthProvider component to wrap the app and provide auth context
export function AuthProvider({ children }) {
  
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [isAuthenticated, setIsAuthenticated] = useState(false);

  const navigate = useNavigate();

  // Initialize auth
  useEffect(() => {
    const init = async () => {
      await initializeAuth({ setUser, setIsAuthenticated });
      setLoading(false);
    };

    init();
  }, []);

  // Shared tail of a successful login (direct or OTP-verified) — stores
  // tenant/tokens, fetches the profile, and redirects by role.
  const _finishLogin = useCallback(async (response) => {
    // Store tenant first (critical for multi-tenant)
    if (response.schema && response.schema !== "public") {
      tenantStorage.setTenant(response.schema);
    }

    // Store tokens
    tokenStorage.setTokens(response.access, response.refresh);
    // Currency, phone code etc. — reload for the workspace just signed into.
    window.dispatchEvent(new Event("localization:changed"));

    // Fetch user profile
    const userData = await AuthService.fetch_user();
    const normalizedUser = normalizeUser(userData);

    const wrongSite = wrongSiteMessage(normalizedUser.role);
    if (wrongSite) {
      tokenStorage.removeTokens();
      return { success: false, error: wrongSite };
    }

    setUser(normalizedUser);
    setIsAuthenticated(true);

    userStorage.setUser(normalizedUser);

    // Redirect based on role
    navigate(homePath(normalizedUser.role));

    return { success: true, user: normalizedUser };
  }, [navigate]);

  // LOGIN
  const login = useCallback(async (email, password, hp = '') => {
    try {
      console.group("🔐 Login Process");

      const response = await AuthService.login(email, password, hp);

      // Credentials were correct, but this account's role requires a
      // second factor (see backend TenantTokenObtainPairSerializer.
      // _requires_otp) — no tokens yet, caller must collect a code and
      // call verifyOtp(login_ref, code) below.
      if (response.otp_required) {
        console.groupEnd();
        return {
          success: false,
          otpRequired: true,
          loginRef: response.login_ref,
          message: response.message,
        };
      }

      const result = await _finishLogin(response);
      console.groupEnd();
      return result;

    } catch (error) {
      console.group("❌ Login failed");
      console.error(error);
      console.groupEnd();

      return {
        success: false,
        error: authErrorMessage(error, "Login failed. Please check your credentials and try again."),
      };
    }
  }, [_finishLogin]);

  // VERIFY LOGIN OTP — second step after login() returns otpRequired
  const verifyOtp = useCallback(async (loginRef, code) => {
    try {
      const response = await AuthService.verifyLoginOtp(loginRef, code);
      return await _finishLogin(response);
    } catch (error) {
      console.error("❌ OTP verification failed", error);
      return {
        success: false,
        error:
          error.response?.data?.error ||
          error.response?.data?.detail ||
          "Invalid or expired code.",
      };
    }
  }, [_finishLogin]);

  // LOGOUT
  const logout = useCallback(async () => {
    try {
      await AuthService.logout();
    } catch (error) {
      console.warn("Logout API error:", error);
    } finally {
      tokenStorage.removeTokens();
      userStorage.removeUser();
      tenantStorage.removeTenant();

      setUser(null);
      setIsAuthenticated(false);

      navigate("/login");
    }
  }, [navigate]);

  // Keep role and permissions current in an open tab. They were loaded once
  // at login / page load, so when an admin removed someone's rights their
  // open tab kept showing the buttons until a reload (the server already
  // refused the actions). Re-read the profile when the tab regains focus and
  // every 2 minutes while it's visible.
  useEffect(() => {
    if (!isAuthenticated) return undefined;
    let last = Date.now();
    const refresh = async () => {
      if (document.visibilityState !== "visible" || Date.now() - last < 30_000) return;
      last = Date.now();
      try {
        const fresh = normalizeUser(await AuthService.fetch_user());
        setUser((prev) => {
          if (!prev) return prev;
          const same = prev.role === fresh.role
            && JSON.stringify(prev.permissions) === JSON.stringify(fresh.permissions);
          if (same) return prev;
          const updated = { ...prev, ...fresh };
          userStorage.setUser(updated);
          return updated;
        });
      } catch {
        /* offline or token expired — the API client handles the session */
      }
    };
    const timer = setInterval(refresh, 120_000);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [isAuthenticated]);

  // UPDATE USER
  const updateUser = useCallback((updates) => {
    setUser((prev) => {
      const updated = { ...prev, ...updates };
      userStorage.setUser(updated);
      return updated;
    });
  }, []);

  const value = {
    user,
    loading,
    isAuthenticated,
    login,
    verifyOtp,
    logout,
    updateUser,
    isStaff: user ? isStaffRole(user.role) : false,
    isMember: user ? isMemberRole(user.role) : false,
    isShareholder: user ? isShareholderRole(user.role) : false,
    isBusinessAdmin: user?.role === "business_admin",
  };

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
}