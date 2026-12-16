import { apiErrorMessage } from "@/utils/apiError";
import React, { useState, useEffect } from "react";
import USSDService from "@/services/api/USSDService";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import USSDConfigModal from "./USSDModal";
import ConfirmDialog from "@/components/common/ConfirmDialog";
import {
  Phone, Loader2, Trash2, Edit, Plus,
  CheckCircle, AlertCircle, X, Lock, Copy,
} from "lucide-react";
import { cn } from "@/lib/utils";
import BackToIntegrations from "./BackToIntegrations";

// Brand-coloured pill: on = brand green, off = muted
const StatusPill = ({ on, children }) => (
  <span className={cn(
    "rounded-full border px-2.5 py-0.5 text-xs font-semibold",
    on
      ? "border-brand-primary/20 bg-brand-primary/10 text-brand-primary dark:border-brand-secondary/30 dark:bg-brand-secondary/10 dark:text-brand-secondary"
      : "border-border bg-muted text-muted-foreground"
  )}>
    {children}
  </span>
);

const Detail = ({ label, wide, children }) => (
  <div className={cn("min-w-0", wide && "sm:col-span-2")}>
    <dt className="text-xs font-medium capitalize tracking-wide text-muted-foreground mb-1">{label}</dt>
    <dd className="text-sm text-foreground">{children}</dd>
  </div>
);

const USSDConfig = () => {
  const [config, setConfig]   = useState(null);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [toast, setToast]     = useState(null);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  // 403 = USSD isn't in this workspace's plan (or the user isn't an admin) — not a load failure.
  const [blocked, setBlocked] = useState(null);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  const copyText = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      showToast("success", "Callback URL copied");
    } catch { /* clipboard blocked */ }
  };

  const loadConfig = async () => {
    setLoading(true);
    try {
      const data = await USSDService.getUSSDConfig();
      // View returns null body (200) when not configured — treat both as "no config"
      setConfig(data?.id ? data : null);
    } catch (err) {
      // 404 is fine — just means not configured yet
      if (err.response?.status === 403) {
        const detail = err.response?.data?.detail || "";
        setBlocked(/plan/i.test(detail) || !detail
          ? "USSD isn't included in your current plan. Contact us to add it to your workspace."
          : detail);
      } else if (err.response?.status !== 404) {
        showToast("error", "Failed to load USSD configuration");
      }
      setConfig(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { loadConfig(); }, []);

  const handleDelete = async (configId) => {
    if (!configId) return;
    setDeleting(true);
    try {
      await USSDService.deleteUSSDConfig(configId);
      showToast("success", "Configuration deleted successfully");
      setConfig(null);
    } catch (err) {
      showToast("error", apiErrorMessage(err, "Failed to delete configuration"));
    } finally {
      setDeleting(false);
      setConfirmDelete(false);
    }
  };

  if (loading) return (
    <div className="flex h-[60vh] flex-col items-center justify-center">
      <Loader2 className="h-8 w-8 animate-spin text-brand-primary mb-3" />
      <span className="text-sm text-muted-foreground">Loading USSD configuration...</span>
    </div>
  );

  return (
    <div className="min-h-screen bg-background p-6">

      {/* Toast */}
      {toast && (
        <div className="fixed top-4 right-4 z-[100]">
          <Alert className={cn(
            "flex items-center gap-3 shadow-lg max-w-md border",
            toast.type === "success" ? "bg-emerald-50 border-emerald-200" : "bg-red-50 border-red-200"
          )}>
            {toast.type === "success"
              ? <CheckCircle className="h-5 w-5 text-emerald-600 shrink-0" />
              : <AlertCircle className="h-5 w-5 text-red-600 shrink-0" />}
            <AlertDescription className={toast.type === "success" ? "text-emerald-800" : "text-red-800"}>
              {toast.message}
            </AlertDescription>
            <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="ml-auto h-6 w-6 p-0">
              <X className="h-4 w-4" />
            </Button>
          </Alert>
        </div>
      )}

      <div className="max-w-5xl mx-auto space-y-6">
        <BackToIntegrations section="channels" />

        {/* Page header */}
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
          <div className="flex items-center gap-3">
            <Phone className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
            <div>
              <h1 className="text-2xl font-bold text-foreground tracking-tight">USSD Configuration</h1>
              <p className="text-sm text-muted-foreground mt-0.5">Manage your USSD menu integration and settings</p>
            </div>
          </div>
          {!blocked && <Button
            onClick={() => setModalOpen(true)}
            className="bg-brand-primary text-white hover:bg-brand-primary/90 font-semibold"
          >
            {config?.id
              ? <><Edit className="h-4 w-4 mr-2" /> Edit Configuration</>
              : <><Plus className="h-4 w-4 mr-2" /> Add Configuration</>}
          </Button>}
        </div>

        {blocked ? (
          <Card className="border-2 border-dashed border-border shadow-sm">
            <CardContent className="flex flex-col items-center justify-center py-16 text-center">
              <Lock className="mb-4 h-8 w-8 text-brand-primary dark:text-brand-secondary" />
              <h3 className="text-lg font-semibold text-foreground mb-2">USSD isn't available</h3>
              <p className="text-sm text-muted-foreground max-w-md">
                {blocked}
              </p>
            </CardContent>
          </Card>
        ) : /* ── Empty state ── */ !config?.id ? (
          <Card className="border-2 border-dashed border-border shadow-sm">
            <CardContent className="flex flex-col items-center justify-center py-16">
              <Phone className="mb-4 h-8 w-8 text-brand-primary" />
              <h3 className="text-lg font-semibold text-foreground mb-2">No USSD Configuration</h3>
              <p className="text-sm text-muted-foreground mb-6 text-center max-w-md">
                Set up your USSD gateway credentials to enable menu-based services for your clients.
              </p>
              <Button onClick={() => setModalOpen(true)} className="bg-brand-primary text-white hover:bg-brand-primary/90">
                <Plus className="h-4 w-4 mr-2" /> Configure USSD Gateway
              </Button>
            </CardContent>
          </Card>
        ) : (
          <Card className="border border-border shadow-sm">
            <CardContent className="p-0">
              {/* Summary row */}
              <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 border-b border-border">
                <div className="flex items-center gap-3 min-w-0">
                  <CheckCircle className={cn(
                    "h-5 w-5 shrink-0",
                    config.is_active ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground"
                  )} />
                  <div className="min-w-0">
                    <p className="text-base font-semibold text-foreground truncate">
                      {config.provider_name || "USSD Gateway"}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {config.is_active ? "Live and serving customers" : "Switched off"}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusPill on={config.is_active}>{config.is_active ? "Active" : "Inactive"}</StatusPill>
                  {config.provider === "africastalking" && (
                    <StatusPill on={config.is_live}>{config.is_live ? "Live" : "Sandbox"}</StatusPill>
                  )}
                </div>
              </div>

              {/* Details */}
              <dl className="grid gap-x-8 gap-y-4 px-5 py-4 sm:grid-cols-2">
                <Detail label="USSD code">
                  <span className="font-mono font-semibold text-brand-primary dark:text-brand-secondary">
                    {config.ussd_code || "—"}
                  </span>
                </Detail>
                <Detail label={config.provider === "africastalking" ? "API credentials" : "Callback secret"}>
                  {(config.provider === "africastalking" ? config.has_api_key : config.has_callback_secret)
                    ? <span className="inline-flex items-center gap-1.5"><Lock className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" /> Set · encrypted</span>
                    : <span className="text-red-600">Missing</span>}
                </Detail>
                {config.provider !== "africastalking" && (
                  <Detail label="Sandbox secret">
                    {config.has_sandbox_callback_secret
                      ? <span className="inline-flex items-center gap-1.5"><Lock className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" /> Set · encrypted</span>
                      : <span className="text-muted-foreground">Not set</span>}
                  </Detail>
                )}
                <Detail label="Allowed IPs">
                  {config.allowed_ips?.length
                    ? <span className="font-mono text-xs">{config.allowed_ips.join(", ")}</span>
                    : <span className="text-muted-foreground">Any</span>}
                </Detail>
                <Detail label="Last updated">
                  {config.updated_at
                    ? new Date(config.updated_at).toLocaleDateString("en-UG", { month: "short", day: "numeric", year: "numeric" })
                    : "—"}
                </Detail>
                <Detail label="Callback URL" wide>
                  <div className="flex items-center gap-2">
                    <code className="flex-1 min-w-0 truncate rounded-md bg-muted px-2.5 py-1.5 font-mono text-xs text-foreground">
                      {config.callback_url || "—"}
                    </code>
                    <Button
                      variant="ghost" size="sm" className="h-8 w-8 p-0 shrink-0 text-brand-primary dark:text-brand-secondary"
                      onClick={() => copyText(config.callback_url)}
                    >
                      <Copy className="h-4 w-4" />
                    </Button>
                  </div>
                </Detail>
              </dl>

              {/* Actions */}
              <div className="flex items-center justify-end gap-2 px-5 py-3 border-t border-border">
                <Button
                  variant="ghost" size="sm"
                  onClick={() => setConfirmDelete(true)}
                  disabled={deleting}
                  className="text-red-600 hover:text-red-700 hover:bg-red-50"
                >
                  {deleting
                    ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />
                    : <Trash2 className="h-4 w-4 mr-1.5" />}
                  Delete
                </Button>
                <Button
                  size="sm"
                  onClick={() => setModalOpen(true)}
                  className="bg-brand-primary text-white hover:bg-brand-primary/90"
                >
                  <Edit className="h-4 w-4 mr-1.5" /> Edit
                </Button>
              </div>
            </CardContent>
          </Card>
        )}
      </div>

      {modalOpen && (
        <USSDConfigModal
          open={modalOpen}
          onClose={() => setModalOpen(false)}
          existingConfig={config}
          refresh={loadConfig}
        />
      )}
      <ConfirmDialog
        open={confirmDelete} onOpenChange={setConfirmDelete} loading={deleting}
        tone="danger" confirmLabel="Delete" onConfirm={() => handleDelete(config?.id)}
        title="Delete the USSD configuration?"
        description="Your USSD menu stops working for clients straight away. This can't be undone — you'd need to enter the gateway details again."
      />
    </div>
  );
};

export default USSDConfig;