import { createContext, useContext } from 'react';

export const FeaturesContext = createContext({
  features: {},
  labels: {},
  planSlug: null,
  trialEndsAt: null,
  loading: true,
  isFeatureEnabled: () => true,   // fail-open default
  label: (key, fallback = '') => fallback,
});

export const useFeatures = () => useContext(FeaturesContext);
