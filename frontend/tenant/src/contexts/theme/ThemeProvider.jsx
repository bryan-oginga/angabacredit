import { useState, useEffect, useLayoutEffect, useCallback } from "react";
import { useAuth } from "@/hooks/auth/useAuth";
import { userStorage } from "@/services/storage/user";
import ThemeContext, { BRAND_DEFAULTS } from "./ThemeContext";

const VAR_MAP = {
  primary:   "--brand-primary",
  secondary: "--brand-secondary",
  accent:    "--brand-accent",
};

const RGB_VAR_MAP = {
  primary:   "--brand-primary-rgb",
  secondary: "--brand-secondary-rgb",
  accent:    "--brand-accent-rgb",
};

// "#194335" → "25 67 53" — the "R G B" channel format Tailwind's
// rgb(var(--brand-primary-rgb) / <alpha-value>) tokens expect.
const hexToRgbChannels = (hex) => {
  if (!hex) return null;
  const clean = hex.replace("#", "");
  const full = clean.length === 3
    ? clean.split("").map((c) => c + c).join("")
    : clean;
  if (full.length < 6) return null;
  const r = parseInt(full.slice(0, 2), 16);
  const g = parseInt(full.slice(2, 4), 16);
  const b = parseInt(full.slice(4, 6), 16);
  if ([r, g, b].some(Number.isNaN)) return null;
  return `${r} ${g} ${b}`;
};

// `user` starts out null and only resolves once /auth/me returns, so without
// this a returning tenant briefly repaints in BRAND_DEFAULTS on every full
// page load before flipping to their real colors — the "colors keep
// changing" flicker. Seeding from the last-persisted user (userStorage)
// means the very first paint already uses their actual saved colors.
const initialBrandFromCache = () => {
  const cached = userStorage.getUser();
  if (!cached) return BRAND_DEFAULTS;
  return {
    primary:          cached.brand_primary_color   || BRAND_DEFAULTS.primary,
    secondary:        cached.brand_secondary_color || BRAND_DEFAULTS.secondary,
    accent:           cached.brand_accent_color    || BRAND_DEFAULTS.accent,
    logoUrl:          cached.logo_url              || null,
    organizationName: cached.organization_name     || null,
  };
};

const applyBrandVars = (brand) => {
  const root = document.documentElement;
  Object.entries(VAR_MAP).forEach(([key, cssVar]) => {
    const hex = brand[key] || BRAND_DEFAULTS[key];
    root.style.setProperty(cssVar, hex);
    root.style.setProperty(RGB_VAR_MAP[key], hexToRgbChannels(hex) || hexToRgbChannels(BRAND_DEFAULTS[key]));
  });
};

// Reads org branding from the auth/session store (user.brand_*_color, user.logo_url)
// and writes it onto :root as CSS custom properties so every themed component
// (bg-brand-primary, text-[var(--brand-primary)], etc.) repaints with the
// tenant's own colors — live, with no page reload.
export function ThemeProvider({ children }) {
  const { user } = useAuth();
  const [brand, setBrand] = useState(initialBrandFromCache);

  // Paint the cached (or default) brand before the browser's first paint,
  // so a returning tenant sees their own colors immediately instead of a
  // flash of BRAND_DEFAULTS while /auth/me is still in flight.
  useLayoutEffect(() => {
    applyBrandVars(brand);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Single source of truth for light/dark mode. Toggling the "dark" class on
  // <html> is what activates Tailwind's `dark:` variants and the `.dark { }`
  // CSS-variable overrides in index.css — every themed page reads from those
  // vars, so this one flag is what makes the whole app (not just nav chrome)
  // respond to dark mode.
  const [isDarkMode, setIsDarkMode] = useState(() => {
    const saved = localStorage.getItem("darkMode");
    return saved ? JSON.parse(saved) : false;
  });

  useEffect(() => {
    document.documentElement.classList.toggle("dark", isDarkMode);
    localStorage.setItem("darkMode", JSON.stringify(isDarkMode));
  }, [isDarkMode]);

  const toggleDarkMode = useCallback(() => {
    setIsDarkMode((prev) => !prev);
  }, []);

  useEffect(() => {
    // `user` is null until /auth/me resolves — bail instead of resetting to
    // BRAND_DEFAULTS, or every mount would clobber the cached brand painted
    // above with the fallback colors for the brief moment before the fetch
    // completes (the "colors keep changing" flicker).
    if (!user) return;

    const next = {
      primary:          user.brand_primary_color   || BRAND_DEFAULTS.primary,
      secondary:        user.brand_secondary_color || BRAND_DEFAULTS.secondary,
      accent:           user.brand_accent_color    || BRAND_DEFAULTS.accent,
      logoUrl:          user.logo_url || null,
      organizationName: user.organization_name || null,
    };
    setBrand(next);
    applyBrandVars(next);
  }, [
    user?.brand_primary_color,
    user?.brand_secondary_color,
    user?.brand_accent_color,
    user?.logo_url,
    user?.organization_name,
  ]);

  // Lets Org Settings push fresh colors onto :root immediately after a
  // successful save, without waiting for a full session refetch.
  const applyBrand = useCallback((overrides) => {
    setBrand((prev) => {
      const next = { ...prev, ...overrides };
      applyBrandVars(next);
      return next;
    });
  }, []);

  return (
    <ThemeContext.Provider value={{ brand, applyBrand, isDarkMode, toggleDarkMode }}>
      {children}
    </ThemeContext.Provider>
  );
}
