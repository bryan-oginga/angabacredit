// src/utils/tenant.js

import { tenantStorage } from '@/services/storage/tenant';

export default function getTenantFromHostname() {
  const hostname = window.location.hostname;

  // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  // PRODUCTION: single organisation
  // Angaba runs one workspace on its own domain (admin./clients.<domain>), so the
  // tenant is fixed at build time instead of read from the subdomain.
  // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  if (import.meta.env.VITE_ENV === "production") {
    return import.meta.env.VITE_TENANT_SCHEMA || "angaba";
  }

  // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  // DEVELOPMENT
  // ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  // 1. Subdomain on localhost (e.g. creditsacco.localhost:5173)
  //    Requires browser/OS support or /etc/hosts entry
  if (hostname.includes(".localhost") || hostname.includes(".127.0.0.1.nip.io")) {
    const tenant = hostname.split(".")[0];
    console.log(`🔍 [DEV] Subdomain in localhost → ${tenant}`);
    return tenant;
  }

  // 2. Plain localhost / 127.0.0.1
  if (hostname === "localhost" || hostname === "127.0.0.1") {

    // Priority 1: localStorage (set after first successful login)
    const storedTenant = tenantStorage.getTenant();
    if (storedTenant && storedTenant !== "public") {
      console.log(`🔍 [DEV] Stored tenant → ${storedTenant}`);
      return storedTenant;
    }

    // Priority 2: VITE_TENANT_SCHEMA env var
    // This is the fallback for fresh sessions (first load, after clearing storage)
    // Set this in .env.development or .env.local to your dev tenant schema
    const envTenant = import.meta.env.VITE_TENANT_SCHEMA;
    if (envTenant && envTenant !== "public") {
      console.log(`🔍 [DEV] Env tenant → ${envTenant}`);
      return envTenant;
    }

    console.warn('⚠️ [DEV] No tenant found. Set VITE_TENANT_SCHEMA in .env.development');
    return "public";
  }

  console.warn('⚠️ Unknown hostname, cannot determine tenant');
  return "public";
}