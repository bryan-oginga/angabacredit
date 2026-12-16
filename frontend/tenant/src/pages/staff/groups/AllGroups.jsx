import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import GroupService from "@/services/api/GroupService";
import { useAuth } from "@/hooks/auth/useAuth";
import { usePermissions } from "@/hooks/permissions/usePermissions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Loader2, Plus, Search, SlidersHorizontal, UsersRound } from "lucide-react";
import { RulesDialog, errText, frequencyLabel, useMoney } from "./groupUi";

/* Every lending group: size, savings held, what they owe and who is behind. */
const AllGroups = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const { hasPermission } = usePermissions();
  const fmt = useMoney();
  const [groups, setGroups] = useState(null);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("active");
  const [error, setError] = useState(null);
  const [rulesOpen, setRulesOpen] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => {
      GroupService.list({ search: search || undefined, status: status || undefined })
        .then(setGroups).catch((err) => { setGroups([]); setError(errText(err, "Could not load groups.")); });
    }, 250);
    return () => clearTimeout(t);
  }, [search, status]);

  const sum = (key) => (groups || []).reduce((s, g) => s + Number(g[key] || 0), 0);

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <UsersRound className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
          <div>
            <h1 className="text-2xl font-bold text-foreground tracking-tight">Groups</h1>
            <p className="text-sm text-muted-foreground">Lending groups, their members, savings and arrears.</p>
          </div>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => setRulesOpen(true)}>
            <SlidersHorizontal className="mr-2 h-4 w-4" />Rules
          </Button>
          {hasPermission("groups.add") && (
            <Button onClick={() => navigate("/groups/add-group")} className="bg-brand-primary hover:bg-brand-primary/90 text-white">
              <Plus className="mr-2 h-4 w-4" />New group
            </Button>
          )}
        </div>
      </div>

      {groups && groups.length > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 rounded-2xl border border-border bg-card p-4">
          <div><p className="text-[11px] capitalize tracking-wide text-muted-foreground">Groups</p><p className="text-lg font-bold">{groups.length}</p></div>
          <div><p className="text-[11px] capitalize tracking-wide text-muted-foreground">Savings held</p><p className="text-lg font-bold">{fmt(sum("savings"))}</p></div>
          <div><p className="text-[11px] capitalize tracking-wide text-muted-foreground">Outstanding</p><p className="text-lg font-bold">{fmt(sum("outstanding"))}</p></div>
          <div><p className="text-[11px] capitalize tracking-wide text-muted-foreground">Overdue</p><p className={`text-lg font-bold ${sum("overdue") > 0 ? "text-destructive" : ""}`}>{fmt(sum("overdue"))}</p></div>
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-muted-foreground" />
          <Input className="pl-9" placeholder="Search by name or registration no." value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <select className="h-9 rounded-md border border-input bg-background px-3 text-sm" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
          <option value="">All</option>
        </select>
      </div>

      {error && <p className="text-sm text-destructive">{error}</p>}

      <div className="rounded-2xl border border-border bg-card shadow-sm overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-brand-primary text-white">
            <tr>
              <th className="px-4 py-3 text-left font-semibold">Group</th>
              <th className="px-4 py-3 text-left font-semibold">Meets</th>
              <th className="px-4 py-3 text-left font-semibold">Loan officer</th>
              <th className="px-4 py-3 text-right font-semibold">Members</th>
              <th className="px-4 py-3 text-right font-semibold">Savings</th>
              <th className="px-4 py-3 text-right font-semibold">Outstanding</th>
              <th className="px-4 py-3 text-right font-semibold">Overdue</th>
            </tr>
          </thead>
          <tbody>
            {groups === null && (
              <tr><td colSpan={7} className="px-4 py-10 text-center text-muted-foreground"><Loader2 className="inline h-4 w-4 animate-spin" /></td></tr>
            )}
            {groups && groups.length === 0 && (
              <tr><td colSpan={7} className="px-4 py-10 text-center text-muted-foreground">
                No groups yet.{hasPermission("groups.add") && " Create one to start lending to its members."}
              </td></tr>
            )}
            {(groups || []).map((g) => (
              <tr key={g.id} onClick={() => navigate(`/groups/${g.id}`)} className="border-t border-border hover:bg-muted/40 cursor-pointer">
                <td className="px-4 py-3">
                  <p className="font-semibold text-foreground">{g.name}</p>
                  {g.registration_number && <p className="text-xs text-muted-foreground">{g.registration_number}</p>}
                </td>
                <td className="px-4 py-3 text-muted-foreground">
                  {frequencyLabel(g.meeting_frequency)}{g.meeting_day && `, ${g.meeting_day}`}
                </td>
                <td className="px-4 py-3 text-muted-foreground">{g.loan_officer_name || "—"}</td>
                <td className="px-4 py-3 text-right">{g.members}</td>
                <td className="px-4 py-3 text-right">{fmt(g.savings)}</td>
                <td className="px-4 py-3 text-right">{fmt(g.outstanding)}</td>
                <td className={`px-4 py-3 text-right ${Number(g.overdue) > 0 ? "text-destructive font-semibold" : "text-muted-foreground"}`}>
                  {Number(g.overdue) > 0 ? `${fmt(g.overdue)} · ${g.members_behind} behind` : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <RulesDialog open={rulesOpen} onOpenChange={setRulesOpen} canEdit={user?.role === "business_admin"} />
    </div>
  );
};

export default AllGroups;
