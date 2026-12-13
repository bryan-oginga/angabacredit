import { AuthProvider } from "@/contexts/auth/AuthProvider";
import { FeaturesProvider } from "@/contexts/features/FeaturesProvider";
import { BranchFilterProvider } from "@/contexts/branchFilter/BranchFilterProvider";
import { LocalizationProvider } from "@/contexts/localization/LocalizationProvider";
import { ThemeProvider } from "@/contexts/theme/ThemeProvider";

export function AppProviders({ children }) {
  return (
    <AuthProvider>
      <FeaturesProvider>
        <BranchFilterProvider>
          <ThemeProvider>
            <LocalizationProvider>
              {children}
            </LocalizationProvider>
          </ThemeProvider>
        </BranchFilterProvider>
      </FeaturesProvider>
    </AuthProvider>
  );
}
