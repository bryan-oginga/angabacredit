import { useState, useEffect, useCallback } from 'react';
import { BranchFilterContext } from './BranchFilterContext';
import { useAuth } from '@/hooks/auth/useAuth';
import { useFeatures } from '@/contexts/features/FeaturesContext';
import BranchService from '@/services/api/BranchService';
import { branchFilterStorage, ALL_BRANCHES } from '@/services/storage/branchFilter';

export function BranchFilterProvider({ children }) {
  const { user, isAuthenticated } = useAuth();
  const { isFeatureEnabled } = useFeatures();
  const canSwitch = isAuthenticated && ['business_admin', 'credit_admin'].includes(user?.role) && isFeatureEnabled('multi_branch');

  const [branches, setBranches]               = useState([]);
  const [activeBranchId, setActiveBranchIdState] = useState(branchFilterStorage.get());
  const [loading, setLoading]                 = useState(true);

  // Called on mount and again whenever branches change (the Branches page
  // calls reloadBranches after add/edit/delete) — otherwise a branch created
  // after login never appears in the switcher until a full page reload.
  const reloadBranches = useCallback(() => {
    if (!canSwitch) {
      setBranches([]);
      setLoading(false);
      return Promise.resolve();
    }
    return BranchService.listBranches()
      .then((data) => setBranches(data?.results ?? data ?? []))
      .catch(() => setBranches([]))
      .finally(() => setLoading(false));
  }, [canSwitch]);

  useEffect(() => { reloadBranches(); }, [reloadBranches]);

  // Default view is All Branches: an admin sees the whole organisation until
  // they pick a branch. Also applied if the remembered branch was deleted.
  // (Defaulting to the Main Branch hid every other branch's clients from
  // owners who never noticed the switcher.)
  useEffect(() => {
    if (!canSwitch || !branches.length) return;
    const known = activeBranchId === ALL_BRANCHES || branches.some((b) => String(b.id) === String(activeBranchId));
    if (known) return;
    branchFilterStorage.set(ALL_BRANCHES);
    setActiveBranchIdState(ALL_BRANCHES);
  }, [canSwitch, branches, activeBranchId]);

  // Only business_admin actually applies the filter — clear it for
  // everyone else so a stale localStorage value never silently narrows
  // a branch_manager/loan_officer's already-scoped queries.
  useEffect(() => {
    if (!canSwitch && activeBranchId) {
      branchFilterStorage.set(null);
      setActiveBranchIdState(null);
    }
  }, [canSwitch, activeBranchId]);

  const setActiveBranchId = useCallback((branchId) => {
    branchFilterStorage.set(branchId);
    setActiveBranchIdState(branchId);
  }, []);

  return (
    <BranchFilterContext.Provider
      value={{ branches, activeBranchId, setActiveBranchId, canSwitch, loading, reloadBranches }}
    >
      {children}
    </BranchFilterContext.Provider>
  );
}
