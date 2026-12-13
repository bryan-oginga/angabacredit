import { createContext, useContext } from "react";

export const LOCALIZATION_DEFAULTS = {
  countryCode:       "KE",
  countryName:       "Kenya",
  currencyCode:      "KES",
  currencySymbol:    "KSh",
  phoneCountryCode:  "+254",
  locale:            "en-KE",
  timezone:          "Africa/Nairobi",
  language:          "en",
};

const LocalizationContext = createContext(LOCALIZATION_DEFAULTS);

export const useLocalization = () => useContext(LocalizationContext);
export default LocalizationContext;
