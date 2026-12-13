import { createContext, useContext } from "react";

// System-wide fallback brand colors — match backend DEFAULT_BRAND_*_COLOR
// (accounts/api/serializers/profile.py) and OrganizationProfile model defaults.
export const BRAND_DEFAULTS = {
  primary:   "#194335",
  secondary: "#9AD147",
  accent:    "#042C22",
  logoUrl:   null,
  organizationName: null,
};

const ThemeContext = createContext({
  brand: BRAND_DEFAULTS,
  applyBrand: () => {},
  isDarkMode: false,
  toggleDarkMode: () => {},
});

export const useTheme = () => useContext(ThemeContext);
export default ThemeContext;
