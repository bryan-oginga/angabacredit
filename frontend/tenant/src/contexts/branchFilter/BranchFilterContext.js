import { createContext, useContext } from 'react';

export const BranchFilterContext = createContext({
  branches: [],
  activeBranchId: null,
  setActiveBranchId: () => {},
  canSwitch: false,
  loading: true,
  reloadBranches: () => Promise.resolve(),
});

export const useBranchFilter = () => useContext(BranchFilterContext);
