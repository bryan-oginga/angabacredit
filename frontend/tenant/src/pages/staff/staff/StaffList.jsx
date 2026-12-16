import { apiErrorMessage } from "@/utils/apiError";
import React, { useEffect, useState } from "react";
import { useCurrency } from "@/hooks/useCurrency";
import StaffService from "@/services/api/StaffService";
import { useNavigate } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Loader2,
  AlertCircle,
  Users,
  UserCheck,
  ShieldAlert,
  Plus,
  Eye,
  Edit3,
  Trash2,
  MoreVertical,
  Search,
  Mail,
  ShieldOff,
  ShieldCheck,
  Target,
  Pencil,
  User,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { AmountInput } from "@/components/ui/amount-input";

const apiError = (err, fallback) => err?.response?.data?.detail
  || Object.values(err?.response?.data || {}).flat().find((v) => typeof v === "string")
  || fallback;

function StatCard({ label, value, icon: Icon, accent = false }) {
  return (
    <Card className={cn(
      "border shadow-sm hover:shadow-md transition-shadow",
      accent ? "bg-brand-primary border-brand-primary" : "bg-card border-border"
    )}>
      <CardContent className="pt-4 pb-3.5">
        <div className="flex items-center gap-3 mb-2.5">
          <Icon className={cn("h-4 w-4 shrink-0", accent ? "text-white/75" : "text-brand-primary")} />
          <p className={cn("text-xs font-semibold capitalize tracking-wide", accent ? "text-white/50" : "text-muted-foreground")}>
            {label}
          </p>
        </div>
        <p className={cn("text-2xl font-bold tracking-tight tabular-nums", accent ? "text-white" : "text-brand-primary")}>
          {value}
        </p>
      </CardContent>
    </Card>
  );
}

function RoleBadge({ role, roleDisplay }) {
  return (
    <span className="text-sm text-foreground capitalize">
      {roleDisplay ?? role?.replace(/_/g, " ") ?? "—"}
    </span>
  );
}

function StatusBadge({ isSuspended, loginEnabled = true }) {
  if (isSuspended) return <span className="text-sm font-medium text-red-600">Suspended</span>;
  if (!loginEnabled) return <span className="text-sm font-medium text-amber-700 dark:text-amber-400">Sign-in off</span>;
  return <span className="text-sm font-medium text-brand-primary">Active</span>;
}

function formatLastLogin(dt) {
  if (!dt) return "Never";
  try {
    return new Date(dt).toLocaleDateString("en-US", {
      year: "numeric", month: "short", day: "numeric",
    });
  } catch {
    return "—";
  }
}

export default function StaffList() {
  const { sym } = useCurrency();
  const [staff, setStaff] = useState([]);
  const [filteredStaff, setFilteredStaff] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [searchQuery, setSearchQuery] = useState("");

  // Action state
  const [actionLoading, setActionLoading] = useState(null); // staffId being actioned
  const [deleteDialog, setDeleteDialog] = useState({ open: false, staff: null });
  const [suspendDialog, setSuspendDialog] = useState({ open: false, staff: null });
  const [resendDialog, setResendDialog] = useState({ open: false, staff: null });

  // Monthly collection target (org-wide; officers without their own target share what's left)
  const [targetInfo, setTargetInfo] = useState(null);
  const [targetLoading, setTargetLoading] = useState(true);
  const [targetEditing, setTargetEditing] = useState(false);
  const [targetInput, setTargetInput] = useState("");
  const [targetSaving, setTargetSaving] = useState(false);

  const navigate = useNavigate();

  useEffect(() => { fetchStaff(); fetchTarget(); }, []);

  const fetchTarget = async () => {
    setTargetLoading(true);
    try {
      const data = await StaffService.getCollectionTarget();
      setTargetInfo(data);
      setTargetInput(String(data.org_target_amount ?? ""));
    } catch {
      // Non-fatal — the target widget just won't render data if this fails.
    } finally {
      setTargetLoading(false);
    }
  };

  const handleSaveTarget = async () => {
    setTargetSaving(true);
    try {
      const data = await StaffService.setCollectionTarget({ target_amount: targetInput });
      setTargetInfo(data);
      setTargetEditing(false);
    } catch (err) {
      alert(apiErrorMessage(err, "Failed to save the collection target. Please try again."));
    } finally {
      setTargetSaving(false);
    }
  };

  useEffect(() => {
    if (!searchQuery.trim()) {
      setFilteredStaff(staff);
    } else {
      const q = searchQuery.toLowerCase();
      setFilteredStaff(
        staff.filter(
          (s) =>
            s.full_name?.toLowerCase().includes(q) ||
            s.first_name?.toLowerCase().includes(q) ||
            s.last_name?.toLowerCase().includes(q) ||
            s.email?.toLowerCase().includes(q) ||
            s.phone_number?.includes(q) ||
            s.employee_id?.toLowerCase().includes(q) ||
            s.job_title?.toLowerCase().includes(q) ||
            s.role?.toLowerCase().includes(q)
        )
      );
    }
  }, [searchQuery, staff]);

  const fetchStaff = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await StaffService.staffList();
      const data = Array.isArray(response) ? response : response.results ?? [];
      setStaff(data);
      setFilteredStaff(data);
    } catch (err) {
      console.error("Failed to fetch staff:", err);
      setError("Failed to load staff. Please check your connection.");
    } finally {
      setLoading(false);
    }
  };

  const handleDelete = async () => {
    if (!deleteDialog.staff) return;
    const id = deleteDialog.staff.id;
    setActionLoading(id);
    try {
      const res = await StaffService.deleteStaff(id);
      setDeleteDialog({ open: false, staff: null });
      if (res?.detail) {
        // Kept (linked loans etc.) and deactivated instead of deleted.
        alert(res.detail);
        setStaff((prev) => prev.map((s) => (s.id === id ? { ...s, is_suspended: true } : s)));
      } else {
        setStaff((prev) => prev.filter((s) => s.id !== id));
      }
    } catch (err) {
      alert(apiError(err, "Failed to delete staff member. Please try again."));
    } finally {
      setActionLoading(null);
    }
  };

  const handleToggleSuspend = async () => {
    if (!suspendDialog.staff) return;
    const { id, is_suspended } = suspendDialog.staff;
    setActionLoading(id);
    try {
      await StaffService.toggleSuspend(id, { is_suspended: !is_suspended });
      setStaff((prev) =>
        prev.map((s) => (s.id === id ? { ...s, is_suspended: !is_suspended } : s))
      );
      setSuspendDialog({ open: false, staff: null });
    } catch (err) {
      alert(apiError(err, "Failed to update staff status. Please try again."));
    } finally {
      setActionLoading(null);
    }
  };

  const handleResendCredentials = async () => {
    if (!resendDialog.staff) return;
    const { id } = resendDialog.staff;
    setActionLoading(id);
    try {
      await StaffService.resendCredentials(id);
      setResendDialog({ open: false, staff: null });
      alert("Credentials sent successfully.");
    } catch (err) {
      alert(apiErrorMessage(err, "Failed to resend credentials. Please try again."));
    } finally {
      setActionLoading(null);
    }
  };

  if (loading) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center bg-background">
        <Loader2 className="h-8 w-8 animate-spin text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading staff...</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-6 max-w-6xl mx-auto">
        <Card className="border-red-200 shadow-sm">
          <CardContent className="pt-6">
            <div className="flex items-center gap-2 text-red-600 mb-4">
              <AlertCircle className="h-5 w-5" />
              <span>{error}</span>
            </div>
            <Button onClick={fetchStaff} className="bg-brand-primary hover:bg-brand-primary/90">
              Retry
            </Button>
          </CardContent>
        </Card>
      </div>
    );
  }

  const totalStaff     = staff.length;
  const suspendedCount = staff.filter((s) => s.is_suspended).length;
  const activeCount    = totalStaff - suspendedCount;
  const adminCount     = staff.filter((s) => s.role === "business_admin").length;

  return (
    <div className="min-h-screen bg-background p-8">
      <div className="max-w-7xl mx-auto space-y-6">

        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold text-brand-primary dark:text-brand-secondary tracking-tight">Staff Management</h1>
            <p className="text-sm text-muted-foreground mt-0.5">Manage your team members and permissions</p>
          </div>
          <Button
            onClick={() => navigate("/staff/add")}
            className="bg-brand-primary text-white hover:bg-brand-accent font-semibold"
          >
            <Plus className="h-4 w-4 mr-2" />
            Add Staff
          </Button>
        </div>

        {/* Stats */}
        <div className="grid gap-4 grid-cols-2 md:grid-cols-4">
          <StatCard label="Total Staff" value={totalStaff} icon={Users} accent />
          <StatCard label="Active" value={activeCount} icon={UserCheck} />
          <StatCard label="Suspended" value={suspendedCount} icon={ShieldAlert} />
          <StatCard label="Admins" value={adminCount} icon={ShieldCheck} />
        </div>

        {/* Monthly Collection Target */}
        {!targetLoading && targetInfo && (
          <Card className="border-brand-primary/20 shadow-sm overflow-hidden">
            <div className="bg-brand-primary/5 px-5 py-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div className="flex items-center gap-3">
                <Target className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                <div>
                  <p className="text-sm font-semibold text-foreground">
                    Monthly Collection Target
                    {targetInfo.month && (
                      <span className="ml-1.5 font-normal text-muted-foreground">
                        — {new Date(`${targetInfo.month}-01T00:00:00`).toLocaleDateString("en-US", { month: "long", year: "numeric" })}
                      </span>
                    )}
                  </p>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    {Number(targetInfo.personal_total ?? 0) > 0
                      ? `${sym} ${Number(targetInfo.personal_total).toLocaleString()} set as officers' own targets; the rest is shared by the others — `
                      : `Split evenly across ${targetInfo.active_loan_officer_count} active loan officer${targetInfo.active_loan_officer_count === 1 ? "" : "s"} — `}
                    <strong className="text-foreground">
                      {sym} {Number(targetInfo.individual_target_amount ?? 0).toLocaleString()} each
                    </strong>
                  </p>
                </div>
              </div>

              {targetEditing ? (
                <div className="flex items-center gap-2">
                  <span className="text-xs font-medium text-muted-foreground">{sym}</span>
                  <AmountInput
                   
                    min="0"
                    step="1"
                    autoFocus
                    value={targetInput}
                    onChange={(e) => setTargetInput(e.target.value)}
                    className="h-9 w-36"
                  />
                  <Button size="sm" onClick={handleSaveTarget} disabled={targetSaving}
                    className="h-9 bg-brand-primary text-white hover:bg-brand-primary/90">
                    {targetSaving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Save"}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => { setTargetEditing(false); setTargetInput(String(targetInfo.org_target_amount ?? "")); }}
                    disabled={targetSaving} className="h-9">
                    Cancel
                  </Button>
                </div>
              ) : (
                <div className="flex items-center gap-3">
                  <p className="text-2xl font-bold text-brand-primary tabular-nums">
                    {sym} {Number(targetInfo.org_target_amount ?? 0).toLocaleString()}
                  </p>
                  <Button size="sm" variant="outline" onClick={() => setTargetEditing(true)} className="h-8 gap-1.5">
                    <Pencil className="h-3 w-3" /> Edit
                  </Button>
                </div>
              )}
            </div>
          </Card>
        )}

        {/* Search */}
        <Card className="border-border shadow-sm">
          <CardContent className="pt-6">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                placeholder="Search by name, email, phone, role, or employee ID..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="pl-10 h-10"
              />
            </div>
          </CardContent>
        </Card>

        {/* Table */}
        <Card className="border-border shadow-sm overflow-hidden">
          <CardContent className="p-0">
            {filteredStaff.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-12">
                <Users className="h-10 w-10 text-brand-primary dark:text-brand-secondary mb-4" />
                <p className="text-muted-foreground text-sm">
                  {searchQuery ? "No staff found matching your search" : "No staff members yet"}
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow className="bg-brand-primary hover:bg-brand-primary border-b-0 [&>th]:text-white [&>th]:font-semibold [&>th]:capitalize [&>th]:tracking-wide">
                      <TableHead className="text-xs font-medium px-4 py-3 pl-6 w-[130px]">Employee ID</TableHead>
                      <TableHead className="text-xs font-medium px-4 py-3 w-[200px]">Full Name</TableHead>
                      <TableHead className="text-xs font-medium px-4 py-3">Email</TableHead>
                      <TableHead className="text-xs font-medium px-4 py-3 w-[150px]">Role</TableHead>
                      <TableHead className="text-xs font-medium px-4 py-3 w-[140px]">Job Title</TableHead>
                      <TableHead className="text-xs font-medium px-4 py-3 w-[120px]">Last Login</TableHead>
                      <TableHead className="text-xs font-medium px-4 py-3 w-[110px]">Status</TableHead>
                      <TableHead className="text-xs font-medium px-4 py-3 pr-6 text-right w-[70px]">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {filteredStaff.map((s) => (
                      <TableRow key={s.id} className="hover:bg-accent cursor-pointer"
                                onClick={() => navigate(`/staff/${s.id}/detail`)}>
                        <TableCell className="px-4 py-3 pl-6 font-mono text-xs text-muted-foreground">
                          {s.employee_id || "—"}
                        </TableCell>
                        <TableCell className="px-4 py-3">
                          <div className="flex items-center gap-2.5">
                            <Avatar className="h-8 w-8 shrink-0">
                              <AvatarImage src={s.profile_picture} />
                              <AvatarFallback className="bg-transparent text-brand-primary dark:text-brand-secondary">
                                <User className="h-5 w-5" />
                              </AvatarFallback>
                            </Avatar>
                            <span className="font-medium text-foreground">{s.full_name || "—"}</span>
                          </div>
                        </TableCell>
                        <TableCell className="px-4 py-3 text-sm text-muted-foreground">{s.email || "—"}</TableCell>
                        <TableCell className="px-4 py-3">
                          <RoleBadge role={s.role} roleDisplay={s.role_display} />
                        </TableCell>
                        <TableCell className="px-4 py-3 text-sm text-muted-foreground">{s.job_title || "—"}</TableCell>
                        <TableCell className="px-4 py-3 text-sm text-muted-foreground">
                          {formatLastLogin(s.last_login)}
                        </TableCell>
                        <TableCell className="px-4 py-3">
                          <StatusBadge isSuspended={s.is_suspended} loginEnabled={s.login_enabled !== false} />
                        </TableCell>
                        <TableCell className="px-4 py-3 pr-6" onClick={(e) => e.stopPropagation()}>
                          <div className="flex items-center justify-end">
                            <DropdownMenu>
                              <DropdownMenuTrigger asChild>
                                <Button variant="ghost" size="icon" className="h-8 w-8">
                                  <MoreVertical className="h-4 w-4" />
                                </Button>
                              </DropdownMenuTrigger>
                              <DropdownMenuContent align="end" className="w-48">
                                <DropdownMenuItem
                                  onClick={() => navigate(`/staff/${s.id}/detail`)}
                                  className="cursor-pointer"
                                >
                                  <Eye className="h-4 w-4 mr-2 text-brand-primary" />
                                  View Details
                                </DropdownMenuItem>
                                <DropdownMenuItem
                                  onClick={() => navigate(`/staff/${s.id}/update`)}
                                  className="cursor-pointer"
                                >
                                  <Edit3 className="h-4 w-4 mr-2 text-blue-600" />
                                  Edit Staff
                                </DropdownMenuItem>
                                <DropdownMenuSeparator />
                                <DropdownMenuItem
                                  onClick={() => setSuspendDialog({ open: true, staff: s })}
                                  className="cursor-pointer"
                                >
                                  {s.is_suspended ? (
                                    <><ShieldCheck className="h-4 w-4 mr-2 text-green-600" />Unsuspend</>
                                  ) : (
                                    <><ShieldOff className="h-4 w-4 mr-2 text-amber-600" />Suspend</>
                                  )}
                                </DropdownMenuItem>
                                <DropdownMenuItem
                                  onClick={() => setResendDialog({ open: true, staff: s })}
                                  className="cursor-pointer"
                                >
                                  <Mail className="h-4 w-4 mr-2 text-muted-foreground" />
                                  Resend Credentials
                                </DropdownMenuItem>
                                <DropdownMenuSeparator />
                                <DropdownMenuItem
                                  onClick={() => setDeleteDialog({ open: true, staff: s })}
                                  className="cursor-pointer text-red-600 focus:text-red-600"
                                >
                                  <Trash2 className="h-4 w-4 mr-2" />
                                  Delete
                                </DropdownMenuItem>
                              </DropdownMenuContent>
                            </DropdownMenu>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Delete Dialog */}
      <Dialog open={deleteDialog.open} onOpenChange={(open) => !actionLoading && setDeleteDialog({ open, staff: null })}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-red-600">
              <AlertCircle className="h-5 w-5" />
              Delete Staff Member
            </DialogTitle>
            <DialogDescription>
              Are you sure you want to delete{" "}
              <strong>{deleteDialog.staff?.full_name}</strong>? This action cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setDeleteDialog({ open: false, staff: null })}
              disabled={!!actionLoading}
            >
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={handleDelete}
              disabled={!!actionLoading}
            >
              {actionLoading ? (
                <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Deleting...</>
              ) : (
                <><Trash2 className="mr-2 h-4 w-4" />Delete Staff</>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Suspend / Unsuspend Dialog */}
      <Dialog open={suspendDialog.open} onOpenChange={(open) => !actionLoading && setSuspendDialog({ open, staff: null })}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              {suspendDialog.staff?.is_suspended ? (
                <><ShieldCheck className="h-5 w-5 text-green-600" />Unsuspend Staff Member</>
              ) : (
                <><ShieldOff className="h-5 w-5 text-amber-600" />Suspend Staff Member</>
              )}
            </DialogTitle>
            <DialogDescription>
              {suspendDialog.staff?.is_suspended
                ? `Restore access for ${suspendDialog.staff?.full_name}? They will be able to log in immediately.`
                : `Suspend ${suspendDialog.staff?.full_name}? They will lose access until unsuspended.`}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setSuspendDialog({ open: false, staff: null })}
              disabled={!!actionLoading}
            >
              Cancel
            </Button>
            <Button
              onClick={handleToggleSuspend}
              disabled={!!actionLoading}
              className={suspendDialog.staff?.is_suspended
                ? "bg-green-600 hover:bg-green-700 text-white"
                : "bg-amber-600 hover:bg-amber-700 text-white"}
            >
              {actionLoading ? (
                <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Updating...</>
              ) : suspendDialog.staff?.is_suspended ? (
                <><ShieldCheck className="mr-2 h-4 w-4" />Unsuspend</>
              ) : (
                <><ShieldOff className="mr-2 h-4 w-4" />Suspend</>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Resend Credentials Dialog */}
      <Dialog open={resendDialog.open} onOpenChange={(open) => !actionLoading && setResendDialog({ open, staff: null })}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Mail className="h-5 w-5 text-muted-foreground" />
              Resend Credentials
            </DialogTitle>
            <DialogDescription>
              Generate a new temporary password and send login credentials to{" "}
              <strong>{resendDialog.staff?.full_name}</strong> via email and SMS.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => setResendDialog({ open: false, staff: null })}
              disabled={!!actionLoading}
            >
              Cancel
            </Button>
            <Button
              onClick={handleResendCredentials}
              disabled={!!actionLoading}
              className="bg-brand-primary hover:bg-brand-primary/90 text-white"
            >
              {actionLoading ? (
                <><Loader2 className="mr-2 h-4 w-4 animate-spin" />Sending...</>
              ) : (
                <><Mail className="mr-2 h-4 w-4" />Send Credentials</>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
