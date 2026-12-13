/**
 * usePhoneExample — an example phone number in the workspace's country
 * (e.g. "+256 712 345 678"), for phone input placeholders.
 */
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { getPhoneProfile } from "@/utils/localization";

export function usePhoneExample() {
  return getPhoneProfile(useLocalization().phoneCountryCode).placeholder;
}
