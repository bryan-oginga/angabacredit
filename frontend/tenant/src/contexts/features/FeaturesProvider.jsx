import { useState, useEffect, useCallback } from 'react';
import { FeaturesContext } from './FeaturesContext';
import { useAuth } from '@/hooks/auth/useAuth';
import apiClient from '@/services/api/apiClient';

// LendPoint's own terminology — used until the workspace's labels load, or if
// they fail to (e.g. a network blip). "Member" is chama/SACCO wording
// (ChamaPoint, SaccoPoint), never LendPoint's.
const DEFAULT_LABELS = { member: 'Client', members: 'Clients' };

export function FeaturesProvider({ children }) {
  const { isAuthenticated } = useAuth();
  const [features, setFeatures]         = useState({});
  const [labels, setLabels]             = useState({});
  const [planSlug, setPlanSlug]         = useState(null);
  const [trialEndsAt, setTrialEndsAt]   = useState(null);
  const [isSuspended, setIsSuspended]   = useState(false);
  const [suspensionReason, setSuspensionReason] = useState(null);
  const [accountNumber, setAccountNumber] = useState(null);
  const [supportEmail, setSupportEmail] = useState(null);
  const [supportPhone, setSupportPhone] = useState(null);
  const [loading, setLoading]           = useState(true);

  const fetchFeatures = useCallback(async () => {
    try {
      const { data } = await apiClient.get('/settings/features/');
      setFeatures(data.features   || {});
      setLabels(data.labels       || {});
      setPlanSlug(data.plan_slug  || null);
      setTrialEndsAt(data.trial_ends_at || null);
      setIsSuspended(Boolean(data.is_suspended));
      setSuspensionReason(data.suspension_reason || null);
      setAccountNumber(data.account_number || null);
      setSupportEmail(data.support_email || null);
      setSupportPhone(data.support_phone || null);

      // Force onto the paywall the moment we know the workspace is locked —
      // don't wait for some other API call to 402.
      if (data.is_suspended && !window.location.pathname.startsWith('/subscription-locked')) {
        window.location.href = '/subscription-locked';
      }
    } catch {
      // Network/auth error — keep defaults (fail-open)
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (isAuthenticated) {
      fetchFeatures();
    } else {
      setLoading(false);
    }
  }, [isAuthenticated, fetchFeatures]);

  // Returns true when feature is enabled OR when no flag is set (fail-open)
  const isFeatureEnabled = useCallback(
    (key) => {
      if (!key) return true;
      if (!(key in features)) return true;
      return Boolean(features[key]);
    },
    [features]
  );

  // Returns the tenant's display label for a given key, falling back to the provided default
  const label = useCallback(
    (key, fallback = '') => labels[key] || DEFAULT_LABELS[key] || fallback,
    [labels]
  );

  return (
    <FeaturesContext.Provider
      value={{
        features, labels, planSlug, trialEndsAt,
        isSuspended, suspensionReason, accountNumber,
        supportEmail, supportPhone,
        loading, isFeatureEnabled, label,
        refreshFeatures: fetchFeatures,
      }}
    >
      {children}
    </FeaturesContext.Provider>
  );
}
