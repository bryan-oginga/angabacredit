import apiClient from "./apiClient";

const OrganizationService = {
  /**
   * Returns flat org profile used by report letterheads.
   * Calls the existing settings endpoint and maps nested profile fields.
   *
   * Shape: { name, logo_url, address, phone, email, website, reg_number }
   */
  getSettings: () =>
    apiClient.get("settings/organization-settings/").then(({ data }) => {
      const p = data?.profile ?? {};
      return {
        name:       p.organization_name ?? "",
        logo_url:   p.logo ?? null,
        address:    p.physical_address ?? p.postal_address ?? "",
        phone:      p.primary_phone ?? "",
        email:      p.primary_email ?? "",
        website:    p.website ?? "",
        reg_number: p.registration_number ?? "",
      };
    }),
};

export default OrganizationService;
