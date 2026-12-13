// authUtils.js
export const normalizeUser = (apiUser) => {
  return {
    id:              apiUser.id,
    email:           apiUser.email,
    first_name:      apiUser.first_name,
    last_name:       apiUser.last_name,
    role:            apiUser.role            || null,
    role_display:    apiUser.role_display    || null,
    allowed_apps:    apiUser.allowed_apps    || [],
    allowed_actions: apiUser.allowed_actions || [],
    permissions:     apiUser.permissions     || null,
    // business_admin only: "module.action" rights taken away from this admin.
    admin_restrictions: apiUser.admin_restrictions || [],
    tenant:          apiUser.tenant          || null,
    tenant_schema:   apiUser.tenant_schema   || null,
    profile_picture: apiUser.profile_picture || null, // ← add this
    // Org branding — used by ThemeProvider to paint :root CSS variables
    organization_name:     apiUser.organization_name     || null,
    brand_primary_color:   apiUser.brand_primary_color   || null,
    brand_secondary_color: apiUser.brand_secondary_color || null,
    brand_accent_color:    apiUser.brand_accent_color    || null,
    logo_url:              apiUser.logo_url              || null,
    // The institution's own support desk — shown on the client portal's Support page
    organization_support_email: apiUser.organization_support_email || null,
    organization_support_phone: apiUser.organization_support_phone || null,
  };
};