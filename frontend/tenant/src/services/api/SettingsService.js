import apiClient from "@/services/api/apiClient";

const OrganizationSettingsService = {
  getSettings: async () => {
    const response = await apiClient.get("settings/organization-settings/");
    return response.data;
  },

  // Convert #RRGGBB → #RRGGBBAA for django-colorfield
  convertToHexa: (color) => {
    if (!color) return color;
    if (color.length === 9) return color;
    if (color.length === 7) return color + "FF";
    return color;
  },

  _cleanSection: (sectionData, isColorField = () => false) => {
    const cleaned = {};
    Object.entries(sectionData).forEach(([key, value]) => {
      if (value === undefined || value === null) return;

      if (isColorField(key)) {
        cleaned[key] = OrganizationSettingsService.convertToHexa(value);
      } else if (typeof value === "boolean" || typeof value === "number") {
        cleaned[key] = value;
      } else {
        cleaned[key] = value; // keep empty strings
      }
    });
    return cleaned;
  },

  updateSettings: async (data) => {
    const isColorField = (key) => key.includes("color");

    const logoFile =
      data.profile?.logo instanceof FileList && data.profile.logo.length > 0
        ? data.profile.logo[0]
        : null;

    // ─────────────────────────────────────────────
    // MULTIPART PATH (logo present)
    // ─────────────────────────────────────────────
    if (logoFile) {
      const formData = new FormData();
      const sections = [
        "profile",
        "localization",
        "financial",
        "governance",
        "notifications",
      ];

      sections.forEach((section) => {
        if (!data[section]) return;

        Object.entries(data[section]).forEach(([key, value]) => {
          if (value === undefined || value === null) return;
          if (section === "profile" && key === "logo") return;

          const fullKey = `${section}.${key}`;

          if (isColorField(key)) {
            formData.append(fullKey, OrganizationSettingsService.convertToHexa(value));
          } else if (typeof value === "boolean") {
            formData.append(fullKey, value ? "true" : "false");
          } else {
            formData.append(fullKey, value);
          }
        });
      });

      formData.append("profile.logo", logoFile);

      const response = await apiClient.patch(
        "settings/organization-settings/",
        formData
        // ❌ DO NOT set Content-Type manually
      );

      return response.data;
    }

    // ─────────────────────────────────────────────
    // JSON PATH (no logo)
    // ─────────────────────────────────────────────
    const payload = {};

    if (data.profile) {
      const { logo, ...rest } = data.profile;
      payload.profile = OrganizationSettingsService._cleanSection(rest, isColorField);
    }

    if (data.localization) {
      payload.localization = OrganizationSettingsService._cleanSection(data.localization);
    }

    if (data.financial) {
      payload.financial = OrganizationSettingsService._cleanSection(data.financial);
    }

    if (data.governance) {
      payload.governance = OrganizationSettingsService._cleanSection(data.governance);
    }

    if (data.notifications) {
      payload.notifications = OrganizationSettingsService._cleanSection(data.notifications);
    }

    const response = await apiClient.patch(
      "settings/organization-settings/",
      payload
    );

    return response.data;
  },
};

export default OrganizationSettingsService;