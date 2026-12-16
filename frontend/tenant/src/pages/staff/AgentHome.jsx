import { useEffect, useState } from "react";
import MyCollectionsCard from "@/components/dashboard/MyCollectionsCard";
import { useNavigate } from "react-router-dom";
import { UserPlus, Users, UserCheck, Clock, Loader2, ChevronRight } from "lucide-react";
import MemberService from "@/services/api/MemberService";
import { useAuth } from "@/hooks/auth/useAuth";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";

/* Home page for field agents. They don't see organisation-wide totals —
   only the clients they registered (the backend scopes /members/ to them). */

function StatCard({ label, value, icon: Icon }) {
  return (
    <Card className="border border-border shadow-md hover:shadow-lg transition-shadow">
      <CardContent className="pt-5 pb-4">
        <div className="flex items-center gap-3 mb-2">
          <Icon className="h-5 w-5 text-brand-primary dark:text-brand-secondary" />
          <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide">{label}</p>
        </div>
        <p className="text-2xl font-bold text-brand-primary">{value}</p>
      </CardContent>
    </Card>
  );
}

export default function AgentHome() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { label } = useFeatures();
  const { hasPermission } = usePermissions();
  const membersLabel = label("members", "Clients");
  const memberLabel = label("member", "Client");

  const [stats, setStats] = useState(null);
  const [recent, setRecent] = useState(null);

  useEffect(() => {
    MemberService.getMemberStats().then(setStats).catch(() => setStats({ total: 0, active: 0 }));
    MemberService.listMembers({ ordering: "-created_at" })
      .then((d) => setRecent((d?.results ?? d ?? []).slice(0, 8)))
      .catch(() => setRecent([]));
  }, []);

  const total = stats?.total ?? 0;
  const active = stats?.active ?? 0;

  return (
    <div className="min-h-screen bg-background p-6">
      <div className="max-w-5xl mx-auto space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
          <div>
            <h1 className="text-3xl font-bold text-brand-primary">Hello, {user?.first_name || "there"}</h1>
            <p className="text-sm text-muted-foreground mt-1">
              {membersLabel} you register wait for approval before they can borrow.
            </p>
          </div>
          {hasPermission("members.add") && (
            <Button className="gap-1.5" onClick={() => navigate("/members/add")}>
              <UserPlus className="h-4 w-4" /> Register {memberLabel.toLowerCase()}
            </Button>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <StatCard label="Registered" value={stats ? total : "—"} icon={Users} />
          <StatCard label="Approved" value={stats ? active : "—"} icon={UserCheck} />
          <StatCard label="Waiting approval" value={stats ? total - active : "—"} icon={Clock} />
        </div>

        <MyCollectionsCard />

        <Card className="border border-border shadow-sm overflow-hidden">
          <div className="flex items-center justify-between px-5 py-3.5 border-b border-border bg-muted/70">
            <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide">Recently registered</p>
            <button type="button" onClick={() => navigate("/members")}
              className="text-xs font-semibold text-brand-primary hover:underline">View all</button>
          </div>
          {recent === null ? (
            <div className="flex justify-center py-10"><Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>
          ) : recent.length === 0 ? (
            <p className="py-10 text-center text-sm text-muted-foreground">
              You haven't registered any {membersLabel.toLowerCase()} yet.
            </p>
          ) : (
            <div className="divide-y divide-border">
              {recent.map((m) => (
                <button key={m.id} type="button" onClick={() => navigate(`/members/${m.id}/detail`)}
                  className="flex w-full items-center gap-3 px-5 py-3 text-left hover:bg-brand-primary/5 transition-colors">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-semibold text-foreground truncate">{m.full_name}</p>
                    <p className="text-xs text-muted-foreground truncate">
                      {m.phone_number || "—"} · {new Date(m.created_at).toLocaleDateString()}
                    </p>
                  </div>
                  <span className={`text-xs font-semibold ${m.is_activated ? "text-brand-primary" : "text-amber-600"}`}>
                    {m.is_activated ? "Approved" : "Waiting approval"}
                  </span>
                  <ChevronRight className="h-4 w-4 text-muted-foreground" />
                </button>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
