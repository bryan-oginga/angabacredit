// v2: the old key held the Main Branch that used to be set automatically, so
// it can't tell an admin's own choice from the old default — a new key starts
// everyone on All Branches once.
const KEY = "active_branch_id_v2";

// Plain storage module (not React state) so apiClient's request
// interceptor can read it on every call without importing React context —
// same pattern as tokenStorage/tenantStorage.
// Stored value: a branch id, ALL_BRANCHES, or nothing (never chosen yet —
// BranchFilterProvider then defaults to All Branches).
export const ALL_BRANCHES = "all";

export const branchFilterStorage = {
  get: () => localStorage.getItem(KEY) || null,
  set: (branchId) => {
    if (branchId) localStorage.setItem(KEY, String(branchId));
    else localStorage.removeItem(KEY);
  },
};
