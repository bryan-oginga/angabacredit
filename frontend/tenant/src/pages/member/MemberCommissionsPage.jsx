import React from "react";
import { Handshake } from "lucide-react";
import CommissionService from "@/services/api/CommissionService";
import OwnCommissions from "@/components/commissions/OwnCommissions";

// A client's referral earnings: their sign-up link, who they referred, what they've earned and been paid.
export default function MemberCommissionsPage() {
  return (
    <div className="mx-auto max-w-5xl space-y-5 p-4 sm:p-6">
      <div className="flex items-center gap-3">
        <Handshake className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">Commissions</h1>
          <p className="text-sm text-muted-foreground">Earn by inviting new clients</p>
        </div>
      </div>
      <OwnCommissions load={CommissionService.portal} audience="client" />
    </div>
  );
}
