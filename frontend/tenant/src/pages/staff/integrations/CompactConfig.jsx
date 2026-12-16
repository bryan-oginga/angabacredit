import { apiErrorMessage } from "@/utils/apiError";
import React, { useState, useEffect } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Separator } from "@/components/ui/separator";
import {
  Loader2,
  Trash2,
  Edit,
  Plus,
  CheckCircle2,
  AlertCircle,
  X,
  Shield,
  ArrowLeft,
  Clock,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useConfirm } from "@/components/common/ConfirmDialog";

// Reusable compact config page component
const CompactConfigPage = ({
  title,
  Icon,
  serviceName,
  Service,
  Modal,
  fields,
  sections,
  emptyMessage,
}) => {
  const [config, setConfig] = useState(null);
  const [loading, setLoading] = useState(true);
  const [confirm, confirmDialog] = useConfirm();
  const [modalOpen, setModalOpen] = useState(false);
  const [toast, setToast] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const { id } = useParams();
  const navigate = useNavigate();

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  const loadConfig = async () => {
    setLoading(true);
    try {
      const res = await Service.getConfig(id);
      setConfig(res);
    } catch (err) {
      if (err.response?.status !== 404) {
        showToast("error", `Failed to load ${serviceName} configuration`);
      }
      setConfig(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadConfig();
  }, [id]);

  const handleDelete = async (configId) => {
    if (!configId) return;
    const ok = await confirm({
      title: `Delete ${serviceName} configuration?`,
      description: "This can't be undone.",
      confirmLabel: "Delete",
      tone: "danger",
    });
    if (!ok) return;
    setDeleting(true);
    try {
      await Service.deleteConfig(configId);
      showToast("success", "Configuration deleted successfully");
      setConfig(null);
      loadConfig();
    } catch (err) {
      showToast("error", apiErrorMessage(err, "Failed to delete configuration"));
    } finally {
      setDeleting(false);
    }
  };

  if (loading) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading configuration...</span>
      </div>
    );
  }

  const StatusBadge = ({ active }) => (
    <div
      className={cn(
        "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border",
        active
          ? "bg-brand-primary/10 text-brand-primary border-brand-primary/20"
          : "bg-muted text-muted-foreground border-border"
      )}
    >
      <div className={cn("h-1.5 w-1.5 rounded-full", active ? "bg-brand-primary" : "bg-muted-foreground/60")} />
      {active ? "Active" : "Inactive"}
    </div>
  );

  return (
    <div className="min-h-screen bg-background">
      {/* Toast */}
      {toast && (
        <div className="fixed top-4 right-4 z-[100] animate-in slide-in-from-top-2">
          <Alert
            className={cn(
              "flex items-center gap-3 shadow-lg border-l-4",
              toast.type === "success"
                ? "bg-card border-l-brand-primary border-border"
                : "bg-card border-l-red-500 border-border"
            )}
          >
            {toast.type === "success" ? (
              <CheckCircle2 className="h-5 w-5 text-brand-primary shrink-0" />
            ) : (
              <AlertCircle className="h-5 w-5 text-red-600 shrink-0" />
            )}
            <AlertDescription className={toast.type === "success" ? "text-foreground" : "text-red-900"}>
              {toast.message}
            </AlertDescription>
            <Button variant="ghost" size="icon" onClick={() => setToast(null)} className="ml-auto h-8 w-8">
              <X className="h-4 w-4" />
            </Button>
          </Alert>
        </div>
      )}

      <div className="max-w-5xl mx-auto p-6 space-y-6">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="space-y-1">
            <div className="flex items-center gap-3">
              <Button
                variant="ghost"
                size="icon"
                onClick={() => navigate("/settings?tab=integrations&section=channels")}
                aria-label="Back to integrations"
                className="h-9 w-9 rounded-lg hover:bg-accent"
              >
                <ArrowLeft className="h-4 w-4" />
              </Button>
              <Icon className="h-6 w-6 text-white" />
              <div>
                <h1 className="text-2xl font-bold text-foreground tracking-tight">{title}</h1>
                <p className="text-sm text-muted-foreground mt-0.5">Configuration and settings</p>
              </div>
            </div>
          </div>
          <Button
            onClick={() => setModalOpen(true)}
            className="bg-brand-primary text-white hover:bg-brand-primary/90 font-semibold shadow-sm"
          >
            {config?.id ? (
              <>
                <Edit className="h-4 w-4 mr-2" />
                Edit
              </>
            ) : (
              <>
                <Plus className="h-4 w-4 mr-2" />
                Configure
              </>
            )}
          </Button>
        </div>

        {!config?.id ? (
          <Card className="border-2 border-dashed border-border">
            <CardContent className="flex flex-col items-center justify-center py-16">
              <Icon className="mb-4 h-8 w-8 text-brand-primary" />
              <h3 className="text-lg font-semibold text-foreground mb-2">No Configuration</h3>
              <p className="text-sm text-muted-foreground mb-6 text-center max-w-md">{emptyMessage}</p>
              <Button onClick={() => setModalOpen(true)} className="bg-brand-primary text-white hover:bg-brand-primary/90">
                <Plus className="h-4 w-4 mr-2" />
                Set Up Now
              </Button>
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-6">
            {/* Status Card */}
            <Card className="border-brand-primary/20 bg-gradient-to-br from-brand-primary/5 to-card shadow-sm">
              <CardContent className="pt-5 pb-5">
                <div className="flex items-center gap-4">
                  <CheckCircle2 className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
                  <div className="flex-1">
                    <h3 className="text-base font-bold text-foreground">Configuration Active</h3>
                    <p className="text-sm text-muted-foreground mt-0.5">System is configured and operational</p>
                  </div>
                  <StatusBadge active={true} />
                </div>
              </CardContent>
            </Card>

            {/* Configuration Sections */}
            <div className="grid gap-6 md:grid-cols-2">
              {sections.map((section, idx) => (
                <Card key={idx} className="border-border shadow-sm hover:shadow-md transition-shadow">
                  <CardHeader className="pb-3">
                    <CardTitle className="text-sm font-semibold flex items-center gap-2">
                      <section.icon className="h-4 w-4 text-brand-primary" />
                      {section.title}
                    </CardTitle>
                  </CardHeader>
                  <Separator />
                  <CardContent className="pt-4 space-y-3">
                    {section.fields.map((field) => (
                      <div key={field.key}>
                        <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide mb-1">
                          {field.label}
                        </p>
                        <p className={cn("text-sm", field.bold ? "font-semibold text-brand-primary" : "text-foreground")}>
                          {field.render ? field.render(config[field.key]) : config[field.key] || "—"}
                        </p>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              ))}
            </div>

            {/* Security Notice */}
            <Card className="border-brand-primary/20 bg-brand-primary/5">
              <CardContent className="pt-4 pb-4">
                <div className="flex items-center gap-3">
                  <Shield className="h-4 w-4 text-brand-primary" />
                  <p className="text-sm text-muted-foreground">
                    <strong className="font-semibold text-brand-primary">Encrypted:</strong> All credentials are secured
                    with AES-256 encryption
                  </p>
                </div>
              </CardContent>
            </Card>

            {/* Actions */}
            <Card className="border-border">
              <CardContent className="pt-5 pb-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs text-muted-foreground">
                    <Clock className="h-3.5 w-3.5" />
                    <span>
                      Updated{" "}
                      {config.updated_at
                        ? new Date(config.updated_at).toLocaleDateString("en-US", {
                            month: "short",
                            day: "numeric",
                            year: "numeric",
                          })
                        : "Never"}
                    </span>
                  </div>
                  <div className="flex gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setModalOpen(true)}
                      className="hover:bg-brand-primary/5 hover:text-brand-primary hover:border-brand-primary"
                    >
                      <Edit className="h-3.5 w-3.5 mr-1.5" />
                      Edit
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => handleDelete(config.id)}
                      disabled={deleting}
                      className="text-red-600 hover:bg-red-50 hover:border-red-300"
                    >
                      {deleting ? (
                        <>
                          <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" />
                          Deleting
                        </>
                      ) : (
                        <>
                          <Trash2 className="h-3.5 w-3.5 mr-1.5" />
                          Delete
                        </>
                      )}
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        )}
      </div>

      {confirmDialog}

      {modalOpen && (
        <Modal open={modalOpen} onClose={() => setModalOpen(false)} existingConfig={config} refresh={loadConfig} />
      )}
    </div>
  );
};

export default CompactConfigPage;