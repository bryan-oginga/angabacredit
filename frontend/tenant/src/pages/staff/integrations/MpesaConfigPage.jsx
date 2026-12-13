import { apiErrorMessage } from "@/utils/apiError";
import React, { useState, useEffect } from "react";
import MpesaService from "@/services/api/MpesaService";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import MpesaConfigModal from "./MpesaConfigModal";
import {
  CreditCard,
  Loader2,
  Trash2,
  Edit,
  Plus,
  CheckCircle2,
  AlertCircle,
  X,
  Star,
  Link2,
  Info,
} from "lucide-react";
import { cn } from "@/lib/utils";
import BackToIntegrations from "./BackToIntegrations";
import ConfirmDialog from "@/components/common/ConfirmDialog";

const fmtDate = (d) =>
  d
    ? new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })
    : "—";

const Row = ({ label, children, last }) => (
  <div className={cn("flex items-center justify-between gap-4 py-2", !last && "border-b border-border")}>
    <span className="text-sm text-muted-foreground shrink-0">{label}</span>
    <span className="text-sm text-foreground text-right break-all">{children}</span>
  </div>
);

const isTill = (c) => c?.account_type === "till";
// The number customers pay to.
const payNumber = (c) => (isTill(c) ? c.till_number || c.shortcode : c?.shortcode);
const kindOf = (c) => (isTill(c) ? "till" : "paybill");

const PaybillCard = ({ config, busy, onEdit, onDelete, onMakePrimary, onRegister }) => {
  const reg = config.url_registration;
  const till = isTill(config);
  return (
    <Card>
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <CardTitle className="text-base flex items-center gap-2">
            <CreditCard className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
            <span className="font-mono">{payNumber(config)}</span>
            {config.label && <span className="text-muted-foreground font-normal">· {config.label}</span>}
          </CardTitle>
          <div className="flex items-center gap-2">
            <Badge variant="outline">{till ? "Till" : "Paybill"}</Badge>
            {config.environment === "sandbox" && (
              <Badge variant="outline" className="border-blue-300 text-blue-700 dark:text-blue-400">Sandbox</Badge>
            )}
            {config.is_primary && (
              <Badge className="bg-brand-primary text-white hover:bg-brand-primary">Primary</Badge>
            )}
            {reg?.is_registered ? (
              <Badge variant="outline" className="border-emerald-300 text-emerald-700 dark:text-emerald-400">
                URLs registered
              </Badge>
            ) : (
              <Badge variant="outline" className="border-amber-300 text-amber-700 dark:text-amber-400">
                URLs not registered
              </Badge>
            )}
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <div>
          {till ? (
            <>
              {config.shortcode !== config.till_number && (
                <Row label="Store number"><span className="font-mono">{config.shortcode}</span></Row>
              )}
              <Row label="Disbursements">
                <span className="text-muted-foreground">Not available on a till</span>
              </Row>
            </>
          ) : (
            <Row label="Initiator">{config.initiator_name || "—"}</Row>
          )}
          <Row label="Confirmation URL">
            <span className="font-mono text-xs">{config.c2b_confirmation_url || "—"}</span>
          </Row>
          {reg && !reg.is_registered && reg.response_description && (
            <Row label="Last registration">
              <span className="text-red-600">{reg.response_description}</span>
            </Row>
          )}
          {reg?.registered_at && <Row label="Registered">{fmtDate(reg.registered_at)}</Row>}
          <Row label="Last updated" last>{fmtDate(config.updated_at)}</Row>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => onEdit(config)} disabled={!!busy}>
            <Edit className="h-4 w-4 mr-2" /> Edit
          </Button>
          {!config.is_primary && (
            <Button variant="outline" size="sm" onClick={() => onMakePrimary(config)} disabled={!!busy}>
              {busy === "primary" ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Star className="h-4 w-4 mr-2" />}
              Make primary
            </Button>
          )}
          <Button variant="outline" size="sm" onClick={() => onRegister(config)} disabled={!!busy}>
            {busy === "register" ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Link2 className="h-4 w-4 mr-2" />}
            {reg?.is_registered ? "Re-register URLs" : "Register URLs"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => onDelete(config)}
            disabled={!!busy}
            className="text-red-600 hover:text-red-700 hover:bg-red-50 hover:border-red-300 sm:ml-auto"
          >
            {busy === "delete" ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Trash2 className="h-4 w-4 mr-2" />}
            Delete
          </Button>
        </div>
      </CardContent>
    </Card>
  );
};

const MpesaConfig = () => {
  const [configs, setConfigs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [modal, setModal] = useState(null); // { config } — config null when adding
  const [toast, setToast] = useState(null);
  const [busy, setBusy] = useState({}); // { [id]: "primary" | "register" | "delete" }
  const [confirmDelete, setConfirmDelete] = useState(null); // config awaiting confirmation
  const [deleting, setDeleting] = useState(false);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 4000);
  };

  const loadConfigs = async () => {
    setLoading(true);
    try {
      setConfigs(await MpesaService.listMpesaConfigs());
    } catch (err) {
      if (err.response?.status !== 404) showToast("error", apiErrorMessage(err, "Failed to load M-Pesa paybills and tills"));
      setConfigs([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadConfigs();
  }, []);

  const run = async (config, kind, fn) => {
    setBusy((b) => ({ ...b, [config.id]: kind }));
    try {
      await fn();
    } finally {
      setBusy((b) => ({ ...b, [config.id]: undefined }));
    }
  };

  const handleDelete = (config) => setConfirmDelete(config);

  const doDelete = async () => {
    const config = confirmDelete;
    setDeleting(true);
    await run(config, "delete", async () => {
      try {
        await MpesaService.deleteMpesaConfig(config.id);
        showToast("success", `${isTill(config) ? "Till" : "Paybill"} ${payNumber(config)} deleted`);
        loadConfigs();
      } catch {
        showToast("error", `Failed to delete ${kindOf(config)}`);
      }
    });
    setDeleting(false);
    setConfirmDelete(null);
  };

  const handleMakePrimary = (config) =>
    run(config, "primary", async () => {
      try {
        await MpesaService.makePrimary(config.id);
        showToast("success", `${payNumber(config)} is now the primary ${kindOf(config)}`);
        loadConfigs();
      } catch (err) {
        showToast("error", apiErrorMessage(err, "Failed to change the primary"));
      }
    });

  const handleRegister = (config) =>
    run(config, "register", async () => {
      try {
        await MpesaService.registerUrls(config.id);
        showToast("success", `Payment URLs registered with Safaricom for ${payNumber(config)}`);
      } catch (err) {
        const msg = err.response?.data?.message || "Safaricom did not accept the registration";
        showToast("error", `${payNumber(config)}: ${msg}`);
      } finally {
        loadConfigs();
      }
    });

  if (loading)
    return (
      <div className="flex h-[70vh] flex-col items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading paybills and tills...</span>
      </div>
    );

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      {toast && (
        <div className="fixed top-6 right-6 z-[100] animate-in slide-in-from-top-2">
          <Alert
            className={cn(
              "flex items-center gap-3 shadow-xl border-l-4 min-w-[340px]",
              toast.type === "success" ? "border-l-brand-primary bg-card" : "border-l-red-500 bg-card"
            )}
          >
            {toast.type === "success" ? (
              <CheckCircle2 className="h-5 w-5 text-brand-primary" />
            ) : (
              <AlertCircle className="h-5 w-5 text-red-600" />
            )}
            <AlertDescription className="flex-1 font-medium">{toast.message}</AlertDescription>
            <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="h-6 w-6 p-0 hover:bg-accent">
              <X className="h-4 w-4" />
            </Button>
          </Alert>
        </div>
      )}

      <div className="max-w-6xl mx-auto space-y-6">
        <BackToIntegrations section="payments" />
        <div className="flex items-center justify-between border-b border-border pb-6">
          <div>
            <h1 className="text-2xl font-bold text-foreground">M-Pesa Paybills &amp; Tills</h1>
            <p className="text-sm text-muted-foreground mt-1">
              Daraja paybills and Buy Goods tills for collections, repayment prompts and disbursements
            </p>
          </div>
          <Button
            onClick={() => setModal({ config: null })}
            className="bg-brand-primary hover:bg-brand-primary/90 text-white"
          >
            <Plus className="h-4 w-4 mr-2" />
            Add Paybill or Till
          </Button>
        </div>

        {configs.length === 0 ? (
          <Card className="border-2 border-dashed border-border">
            <CardContent className="flex flex-col items-center py-20">
              <CreditCard className="mb-4 h-8 w-8 text-muted-foreground" />
              <h3 className="text-lg font-semibold text-foreground mb-2">No paybill or till set up</h3>
              <p className="text-sm text-muted-foreground mb-6 max-w-sm text-center">
                Add your M-Pesa paybill or till's Daraja credentials to collect repayments. Disbursements need a paybill.
              </p>
              <Button
                onClick={() => setModal({ config: null })}
                className="bg-brand-primary hover:bg-brand-primary/90 text-white"
              >
                <Plus className="h-4 w-4 mr-2" />
                Add Paybill or Till
              </Button>
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-6">
            {configs.length > 1 && (
              <Alert className="border-border bg-muted">
                <Info className="h-4 w-4 text-muted-foreground" />
                <AlertDescription className="text-sm text-muted-foreground">
                  Payments into any of these are credited automatically. Repayment prompts and the number in
                  SMS reminders use the <strong>primary</strong>. Disbursements go out of the primary if it's a
                  paybill, otherwise the first paybill. Tills can't send money.
                </AlertDescription>
              </Alert>
            )}

            {configs.map((c) => (
              <PaybillCard
                key={c.id}
                config={c}
                busy={busy[c.id]}
                onEdit={(config) => setModal({ config })}
                onDelete={handleDelete}
                onMakePrimary={handleMakePrimary}
                onRegister={handleRegister}
              />
            ))}

            <Alert className="border-border bg-muted">
              <Info className="h-4 w-4 text-muted-foreground" />
              <AlertDescription className="text-sm text-muted-foreground">
                Credentials are encrypted before storage. After adding a paybill or till, use <strong>Register URLs</strong> so
                Safaricom sends its payments here. Safaricom only accepts a shortcode's registration once. Till
                payments have no account number, so they're matched to the client by phone number.
              </AlertDescription>
            </Alert>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={!!confirmDelete}
        onOpenChange={(open) => !open && setConfirmDelete(null)}
        tone="danger"
        title={`Delete ${kindOf(confirmDelete)} ${payNumber(confirmDelete) ?? ""}?`}
        description={
          confirmDelete?.is_primary && configs.length > 1
            ? "This is the primary. Payments into it will no longer be credited, and the oldest remaining one becomes primary."
            : "Payments into it will no longer be credited."
        }
        confirmLabel={`Delete ${kindOf(confirmDelete)}`}
        loading={deleting}
        onConfirm={doDelete}
      />

      {modal && (
        <MpesaConfigModal
          open
          onClose={() => setModal(null)}
          existingConfig={modal.config}
          refresh={loadConfigs}
        />
      )}
    </div>
  );
};

export default MpesaConfig;
