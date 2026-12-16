import React, { useEffect, useState } from "react";
import { useBranchFilter } from '@/contexts/branchFilter/BranchFilterContext';
import BranchService from "@/services/api/BranchService";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import {
  Loader2, AlertCircle, Plus, Edit3, Trash2, Users, X,
} from "lucide-react";

function StatusBadge({ isActive }) {
  return isActive
    ? <span className="text-sm font-medium text-brand-primary">Active</span>
    : <span className="text-sm font-medium text-muted-foreground">Inactive</span>;
}

const EMPTY_FORM = { name: "", code: "", address: "", is_active: true };

export default function BranchesPage() {
  const { label } = useFeatures();
  const membersLabel = label('members', 'Members');
  const [branches, setBranches] = useState([]);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState(null);

  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingId, setEditingId]   = useState(null);
  const [form, setForm]             = useState(EMPTY_FORM);
  const [saving, setSaving]         = useState(false);
  const [formError, setFormError]   = useState(null);

  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleteError, setDeleteError]   = useState(null);
  const [deleting, setDeleting]         = useState(false);

  const { reloadBranches: reloadSwitcher } = useBranchFilter();

  const loadBranches = async () => {
    setLoading(true);
    try {
      const data = await BranchService.listBranches();
      setBranches(data?.results ?? data ?? []);
      setError(null);
      reloadSwitcher();   // keep the navbar branch switcher in step
    } catch (e) {
      setError(e.response?.data?.detail || "Failed to load branches.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { loadBranches(); }, []);

  const openCreate = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setFormError(null);
    setDialogOpen(true);
  };

  const openEdit = (branch) => {
    setEditingId(branch.id);
    setForm({ name: branch.name, code: branch.code, address: branch.address || "", is_active: branch.is_active });
    setFormError(null);
    setDialogOpen(true);
  };

  const handleSave = async () => {
    setSaving(true);
    setFormError(null);
    try {
      if (editingId) {
        await BranchService.updateBranch(editingId, form);
      } else {
        await BranchService.createBranch(form);
      }
      setDialogOpen(false);
      await loadBranches();
    } catch (e) {
      const data = e.response?.data;
      setFormError(data?.detail || data?.code?.[0] || data?.name?.[0] || "Failed to save branch.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await BranchService.deleteBranch(deleteTarget.id);
      setDeleteTarget(null);
      await loadBranches();
    } catch (e) {
      setDeleteError(e.response?.data?.detail || "Failed to delete branch.");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            Branches
          </h1>
          <p className="text-muted-foreground text-sm mt-1">
            Manage branch locations. Staff and members assigned to a branch only see data for that branch.
          </p>
        </div>
        <Button onClick={openCreate} className="gap-1.5">
          <Plus className="h-4 w-4" /> Add Branch
        </Button>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <Card className="overflow-hidden">
        <CardContent className="p-0">
          {loading ? (
            <div className="flex items-center justify-center py-16">
              <Loader2 className="h-6 w-6 animate-spin text-brand-primary" />
            </div>
          ) : branches.length === 0 ? (
            <div className="text-center py-16 text-sm text-muted-foreground">
              No branches yet. Create your first branch to get started.
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow className="bg-brand-primary hover:bg-brand-primary border-b-0 [&>th]:h-11 [&>th]:text-xs [&>th]:font-semibold [&>th]:capitalize [&>th]:tracking-wide [&>th]:text-white">
                  <TableHead className="pl-6">Name</TableHead>
                  <TableHead>Code</TableHead>
                  <TableHead>Address</TableHead>
                  <TableHead>Staff</TableHead>
                  <TableHead>{membersLabel}</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right pr-6">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {branches.map((b) => (
                  <TableRow key={b.id}>
                    <TableCell className="font-medium pl-6">
                      {b.name}
                    </TableCell>
                    <TableCell className="font-mono text-xs text-muted-foreground">{b.code}</TableCell>
                    <TableCell className="text-sm text-muted-foreground">{b.address || "—"}</TableCell>
                    <TableCell>
                      <span className="inline-flex items-center gap-1 text-sm">
                        <Users className="h-3.5 w-3.5 text-muted-foreground" /> {b.staff_count}
                      </span>
                    </TableCell>
                    <TableCell className="text-sm">{b.member_count}</TableCell>
                    <TableCell><StatusBadge isActive={b.is_active} /></TableCell>
                    <TableCell className="text-right pr-6">
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="sm" onClick={() => openEdit(b)}>
                          <Edit3 className="h-3.5 w-3.5" />
                        </Button>
                        {!b.is_main && (
                          <Button variant="ghost" size="sm" onClick={() => { setDeleteTarget(b); setDeleteError(null); }}>
                            <Trash2 className="h-3.5 w-3.5 text-red-600" />
                          </Button>
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Create/Edit dialog */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editingId ? "Edit Branch" : "Add Branch"}</DialogTitle>
            <DialogDescription>
              {editingId ? "Update this branch's details." : "Create a new branch for your organization."}
            </DialogDescription>
          </DialogHeader>

          {formError && (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          )}

          <div className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="branch-name">Name *</Label>
              <Input
                id="branch-name"
                value={form.name}
                onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                placeholder="e.g. Nairobi CBD Branch"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="branch-code">Code *</Label>
              <Input
                id="branch-code"
                value={form.code}
                onChange={(e) => setForm((f) => ({ ...f, code: e.target.value.toUpperCase() }))}
                placeholder="e.g. NRB01"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="branch-address">Address</Label>
              <Input
                id="branch-address"
                value={form.address}
                onChange={(e) => setForm((f) => ({ ...f, address: e.target.value }))}
                placeholder="Optional"
              />
            </div>
            <div className="flex items-center justify-between rounded-lg border p-3">
              <Label htmlFor="branch-active" className="text-sm">Active</Label>
              <Switch
                id="branch-active"
                checked={form.is_active}
                onCheckedChange={(v) => setForm((f) => ({ ...f, is_active: v }))}
              />
            </div>
          </div>

          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)} disabled={saving}>Cancel</Button>
            <Button onClick={handleSave} disabled={saving || !form.name || !form.code}>
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : (editingId ? "Save Changes" : "Create Branch")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Delete confirmation dialog */}
      <Dialog open={!!deleteTarget} onOpenChange={(open) => !open && setDeleteTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete {deleteTarget?.name}?</DialogTitle>
            <DialogDescription>
              This cannot be undone. If staff or members are still assigned to this branch, deletion will be blocked.
            </DialogDescription>
          </DialogHeader>
          {deleteError && (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{deleteError}</AlertDescription>
            </Alert>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteTarget(null)} disabled={deleting}>Cancel</Button>
            <Button variant="destructive" onClick={handleDelete} disabled={deleting}>
              {deleting ? <Loader2 className="h-4 w-4 animate-spin" /> : "Delete"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
