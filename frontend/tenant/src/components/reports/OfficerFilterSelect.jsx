import { useEffect, useState } from "react";
import StaffService from "@/services/api/StaffService";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import { useAuth } from "@/hooks/auth/useAuth";

/**
 * "Filter by officer" dropdown for report pages. Only renders for
 * business_admin/branch_manager on plans with 'officer_assignment' —
 * a loan_officer's report queryset is already locked to themselves
 * server-side, so the filter would be a no-op for them.
 */
export function OfficerFilterSelect({ value, onChange, className = "" }) {
  const { isFeatureEnabled } = useFeatures();
  const { user } = useAuth();
  const [officers, setOfficers] = useState([]);

  const canFilterByOfficer =
    isFeatureEnabled("officer_assignment") &&
    ["business_admin", "credit_admin", "branch_manager"].includes(user?.role);

  useEffect(() => {
    if (!canFilterByOfficer) return;
    StaffService.getLoanOfficers()
      .then((data) => setOfficers(data?.results ?? data ?? []))
      .catch((err) => console.error("Could not load loan officers", err));
  }, [canFilterByOfficer]);

  if (!canFilterByOfficer) return null;

  return (
    <select
      name="officer_id"
      value={value || ""}
      onChange={onChange}
      className={`h-8 rounded-md border border-input bg-background px-3 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-ring ${className}`}
    >
      <option value="">All officers</option>
      {officers.map((o) => (
        <option key={o.id} value={o.id}>{o.name}</option>
      ))}
    </select>
  );
}
