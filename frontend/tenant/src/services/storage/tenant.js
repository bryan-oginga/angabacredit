// src/services/storage/tenant.js (NEW FILE)

const TENANT_KEY = 'tenant_schema';

export const tenantStorage = {
  /**
   * Get current tenant schema
   */
  getTenant: () => localStorage.getItem(TENANT_KEY),
  
  /**
   * Store tenant schema
   */
  setTenant: (schema) => {
    if (schema) {
      localStorage.setItem(TENANT_KEY, schema);
      console.log('✅ Tenant schema stored:', schema);
    }
  },
  
  /**
   * Remove tenant schema
   */
  removeTenant: () => {
    localStorage.removeItem(TENANT_KEY);
    console.log('✅ Tenant schema removed');
  },
  
  /**
   * Check if tenant is set
   */
  hasTenant: () => !!localStorage.getItem(TENANT_KEY),
};