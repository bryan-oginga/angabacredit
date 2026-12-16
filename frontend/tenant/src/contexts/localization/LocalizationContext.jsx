import { createContext, useContext } from "react";

export const LOCALIZATION_DEFAULTS = {
  countryCode:       "UG",
  countryName:       "Uganda",
  currencyCode:      "UGX",
  currencySymbol:    "USh",
  phoneCountryCode:  "+256",
  locale:            "en-UG",
  timezone:          "Africa/Kampala",
  language:          "en",
};

const LocalizationContext = createContext(LOCALIZATION_DEFAULTS);

export const useLocalization = () => useContext(LocalizationContext);
export default LocalizationContext;
