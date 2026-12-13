import React from "react";
import { Handshake } from "lucide-react";
import CommissionService from "@/services/api/CommissionService";
import OwnCommissions from "@/components/commissions/OwnCommissions";

// A staff member's own commissions for bringing in new clients.
export default function MyCommissionsPage() {
  return (
    <div className="min-h-screen bg-background p-4 sm:p-6">
      <div className="mx-auto max-w-5xl space-y-5">
        <div className="flex items-center gap-3">
          <Handshake className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-foreground">My Commissions</h1>
            <p className="text-sm text-muted-foreground">What you've earned for bringing in new clients</p>
          </div>
        </div>
        <OwnCommissions load={CommissionService.mine} audience="staff" />
      </div>
    </div>
  );
}
