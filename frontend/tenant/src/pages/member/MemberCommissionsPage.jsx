import React from "react";
import CommissionService from "@/services/api/CommissionService";
import OwnCommissions from "@/components/commissions/OwnCommissions";

// A client's referral earnings: their sign-up link, who they referred, what they've earned and been paid.
export default function MemberCommissionsPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="sm:!text-[28px]">Commissions</h1>
        <p className="mt-1 text-sm text-stone-600">Earn by inviting new clients.</p>
      </div>
      <OwnCommissions load={CommissionService.portal} audience="client" />
    </div>
  );
}
