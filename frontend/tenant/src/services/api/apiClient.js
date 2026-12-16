// src/services/api/apiClient.js

import axios from "axios";
import { tenantStorage } from "@/services/storage/tenant";
import { tokenStorage } from "@/services/storage/token";
import { branchFilterStorage, ALL_BRANCHES } from "@/services/storage/branchFilter";
import getTenantFromHostname from "@/utils/tenant";
import { apiErrorMessage } from "@/utils/apiError";

const API_BASE = import.meta.env.VITE_BACKEND_API_URL || "http://localhost:8000/api/v1";

console.log("🔍 API Base URL:", API_BASE);

const DEFAULT_TIMEOUT = 30_000;
const UPLOAD_TIMEOUT = 180_000;   // photos over slow mobile internet

const apiClient = axios.create({
  baseURL: API_BASE,
  timeout: DEFAULT_TIMEOUT,
});

// ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
// SHORT CACHE for session data every page asks for
// ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
// The profile, organisation settings, feature list and unread count were fetched on every page
// change and by every open tab: one busy user made 1,000+ calls an hour, hit the rate limit and
// was signed out. Identical GETs within a few seconds now share one request; any write (POST,
// PATCH, PUT, DELETE) clears the cache so a saved change shows at once.
const SHORT_CACHE = [
  [/^\/?auth\/profile\/?$/, 30_000],
  [/^\/?settings\/organization-settings\/?$/, 60_000],
  [/^\/?settings\/features\/?$/, 60_000],
  [/^\/?notifications\/unread-count\/?$/, 20_000],
];
const shortCache = new Map();
const baseAdapter = axios.getAdapter(apiClient.defaults.adapter);

apiClient.defaults.adapter = (config) => {
  const method = (config.method || "get").toLowerCase();
  if (method !== "get") {
    shortCache.clear();
    return baseAdapter(config);
  }
  const path = (config.url || "").split("?")[0];
  const ttl = (SHORT_CACHE.find(([re]) => re.test(path)) || [])[1];
  if (!ttl) return baseAdapter(config);
  const key = [config.headers?.["X-Tenant"], config.headers?.Authorization, config.url,
               JSON.stringify(config.params || {})].join("|");
  const hit = shortCache.get(key);
  if (hit && Date.now() - hit.at < ttl) return hit.promise.then((r) => ({ ...r, config }));
  const promise = baseAdapter(config);
  shortCache.set(key, { at: Date.now(), promise });
  promise.catch(() => shortCache.delete(key));
  return promise;
};

// ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
// HELPERS
// ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

const AUTH_ENDPOINTS = ["auth/login", "auth/token/refresh", "auth/register"];

const isAuthEndpoint = (url = "") =>
  AUTH_ENDPOINTS.some((e) => url.includes(e));

// Refresh tokens rotate and the old one is blacklisted on use, so concurrent
// 401s must share one refresh call — a second call with the same (now
// blacklisted) token would fail and log the user out.
let refreshPromise = null;

const requestNewTokens = () =>
  axios
    .post(
      `${API_BASE}/auth/token/refresh/`,
      { refresh: tokenStorage.getRefreshToken() },
      { headers: { "X-Tenant": getTenantFromHostname() } }
    )
    .then(({ data }) => {
      tokenStorage.setTokens(data.access, data.refresh ?? tokenStorage.getRefreshToken());
      return data.access;
    });

// Other tabs share the same tokens: one refreshes at a time, and a tab whose token was already
// replaced by another tab uses the new one instead of spending the refresh token again.
const refreshAccessToken = (failedToken) => {
  if (!refreshPromise) {
    const run = () => {
      const current = tokenStorage.getAccessToken();
      return current && failedToken && current !== failedToken ? current : requestNewTokens();
    };
    refreshPromise = (navigator.locks ? navigator.locks.request("lp-token-refresh", run) : Promise.resolve().then(run))
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
};

const clearSessionAndRedirect = (reason) => {
  // Shown on the sign-in page (e.g. "You're outside your working hours …").
  if (reason) sessionStorage.setItem("signout_reason", reason);
  tokenStorage.removeTokens();
  tenantStorage.removeTenant();
  localStorage.removeItem("user_data");
  window.location.href = "/login";
};

// ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
// REQUEST INTERCEPTOR
// ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

apiClient.interceptors.request.use(
  (config) => {
    const token  = tokenStorage.getAccessToken();
    const tenant = getTenantFromHostname();

    // JWT
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }

    // Tenant
    config.headers["X-Tenant"] = tenant;

    // Branch switcher (business_admin convenience filter, set by
    // BranchFilterProvider). Harmless on endpoints that don't read
    // branch_id — only the ones explicitly wired to it actually narrow.
    const activeBranchId = branchFilterStorage.get();
    if (activeBranchId && activeBranchId !== ALL_BRANCHES && !(config.params && "branch_id" in config.params)) {
      config.params = { ...config.params, branch_id: activeBranchId };
    }

    // Content-Type — let browser set it for FormData (needs boundary)
    if (config.data instanceof FormData) {
      delete config.headers["Content-Type"];
      if (config.timeout === DEFAULT_TIMEOUT) config.timeout = UPLOAD_TIMEOUT;
    } else if (!config.headers["Content-Type"]) {
      config.headers["Content-Type"] = "application/json";
    }

    console.group("📤 API Request");
    console.log("URL:", config.method?.toUpperCase(), config.url);
    console.log("Tenant:", tenant);
    console.log("Has Token:", !!token);
    if (token) console.log("Token Preview:", token.substring(0, 20) + "...");
    console.log("Data type:", config.data instanceof FormData ? "FormData" : typeof config.data);
    console.log("Headers:", {
      Authorization: config.headers.Authorization ? "Bearer ***" : "MISSING",
      "X-Tenant": config.headers["X-Tenant"],
      "Content-Type": config.headers["Content-Type"] || "auto (FormData)",
    });
    console.groupEnd();

    return config;
  },
  (error) => {
    console.error("❌ Request interceptor error:", error);
    return Promise.reject(error);
  }
);

// ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
// RESPONSE INTERCEPTOR
// ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

apiClient.interceptors.response.use(
  (response) => {
    console.log("✅ API Response:", response.status, response.config.url);
    // Maker-checker: the action was held for a second person (PendingApprovalNotice).
    if (response.data && response.data.pending_approval && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("lp:pending-approval", { detail: response.data }));
    }
    return response;
  },
  async (error) => {
    const originalRequest = error.config;
    const status          = error.response?.status;
    const url             = originalRequest?.url || "";

    // Screens that show err.message get the real reason, not "Network Error" or "status code 500".
    if (error.isAxiosError && error.code !== "ERR_CANCELED") error.message = apiErrorMessage(error);

    console.group("❌ API Error");
    console.log("Status:", status);
    console.log("URL:", url);
    console.log("Error:", error.response?.data);
    console.groupEnd();

    // ── 401 Unauthorized ──────────────────────────────────────────────
    if (status === 401) {
      // Auth endpoints (login, refresh): wrong credentials — just reject.
      // Never wipe the session or redirect for these.
      if (isAuthEndpoint(url)) {
        return Promise.reject(error);
      }

      // Authenticated endpoint — try a token refresh once
      if (!originalRequest._retry) {
        originalRequest._retry = true;

        const refreshToken = tokenStorage.getRefreshToken();

        if (refreshToken) {
          try {
            console.log("🔄 Attempting token refresh...");

            const access = await refreshAccessToken(
              String(originalRequest.headers?.Authorization || "").replace("Bearer ", "")
            );
            originalRequest.headers.Authorization = `Bearer ${access}`;
            return apiClient(originalRequest);

          } catch (refreshError) {
            // Only a refused refresh token ends the session. Throttled (429), offline or a
            // server error is temporary: keep the user signed in and let the next call retry.
            const refreshStatus = refreshError?.response?.status;
            if (refreshStatus === 401 || refreshStatus === 400) {
              console.error("❌ Token refresh refused — clearing session");
              const detail = refreshError?.response?.data?.detail;
              const reason = typeof detail === "string"
                && /outside your working hours|sign-in has been switched off/i.test(detail) ? detail : null;
              clearSessionAndRedirect(reason);
            }
            return Promise.reject(refreshError);
          }
        }

        // No refresh token at all
        console.log("🔄 No refresh token — clearing session");
        clearSessionAndRedirect();
      }
    }

    // ── 429 Too Many Requests — never a reason to sign out. A read is retried once after
    // the server's Retry-After (capped at 5 s); anything else just fails quietly.
    if (status === 429) {
      if (!originalRequest._retry429 && (originalRequest.method || "get").toLowerCase() === "get") {
        originalRequest._retry429 = true;
        const wait = Math.min(5, Number(error.response?.headers?.["retry-after"]) || 2) * 1000;
        await new Promise((r) => setTimeout(r, wait));
        return apiClient(originalRequest);
      }
      return Promise.reject(error);
    }

    // ── 402 Payment Required — tenant suspended (trial expired / unpaid) ──
    if (status === 402 && error.response?.data?.error === "tenant_suspended") {
      if (!window.location.pathname.startsWith("/subscription-locked")) {
        window.location.href = "/subscription-locked";
      }
      return Promise.reject(error);
    }

    // ── 403 Forbidden ─────────────────────────────────────────────────
    if (status === 403) {
      console.error("🚫 Permission denied");
      const tenant = getTenantFromHostname();
      console.log("Tenant:", tenant);
      console.log("Has Token:", !!tokenStorage.getAccessToken());
      if (tenant === "public") {
        console.error("⚠️ CRITICAL: Making API call with 'public' tenant!");
      }
    }

    // ── 404 Not Found ─────────────────────────────────────────────────
    if (status === 404) {
      const errorData = error.response?.data;
      if (errorData?.error?.includes("Tenant") && errorData?.error?.includes("not found")) {
        console.error("🚫 Tenant not found — redirecting to main site");
        window.location.href = import.meta.env.VITE_FRONTEND_URL || "/";
        return Promise.reject(error);
      }
    }

    return Promise.reject(error);
  }
);

export default apiClient;