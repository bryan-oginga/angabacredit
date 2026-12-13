import React, { useEffect, useState } from "react";
import { useForm, Controller } from "react-hook-form";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card, CardContent } from "@/components/ui/card";
import {
  Phone, Key, Shield, AlertCircle, CheckCircle,
  Loader2, Eye, EyeOff, ChevronLeft, ChevronRight,
  Settings, Copy,
} from "lucide-react";
import { cn } from "@/lib/utils";
import USSDService from "@/services/api/USSDService";
import getTenantFromHostname from "@/utils/tenant";

const STEPS = [
  { id: 1, name: "Service Info", icon: Phone    },
  { id: 2, name: "Credentials",  icon: Key      },
  { id: 3, name: "Settings",     icon: Settings },
];

const PROVIDERS = [
  { value: "brilio",         label: "Brilio Technologies", description: "Callback secret only" },
  { value: "africastalking", label: "Africa's Talking",    description: "API username + key" },
  { value: "other",          label: "Other provider",      description: "Any JSON gateway" },
];

// Providers that authenticate with a callback secret (not AT's API key)
const usesSecret = (provider) => provider === "brilio" || provider === "other";

// Mirrors USSDProviderConfig.save() — shown before the first save so the
// admin can paste it into the provider's portal straight away.
const CALLBACK_PATHS = {
  brilio:         "ussd/intouch/session",
  other:          "ussd/gateway/session",
  africastalking: "ussd/session",
};
const callbackUrlFor = (provider) =>
  `${(import.meta.env.VITE_BACKEND_API_URL || "").replace(/\/api\/v1\/?$/, "")}/integrations/${CALLBACK_PATHS[provider] || CALLBACK_PATHS.africastalking}/${getTenantFromHostname()}/`;

const parseIps = (text) =>
  (text || "").split(/[\s,]+/).map((x) => x.trim()).filter(Boolean);

const IP_PATTERN = /^[0-9a-fA-F:.]+(\/\d{1,3})?$/;

const FieldError = ({ error }) => error ? (
  <p className="flex items-center gap-1 text-xs text-red-600">
    <AlertCircle className="h-3 w-3" /> {error.message}
  </p>
) : null;

// ── Secret input with show/hide ──────────────────────────────────────
const SecretInput = ({ id, label, keepCurrent, optional, error, register, visible, onToggle, help }) => (
  <div className="space-y-1.5">
    <Label htmlFor={id} className="text-sm">
      {label}{" "}
      {keepCurrent
        ? <span className="text-muted-foreground font-normal">(leave blank to keep current)</span>
        : optional
          ? <span className="text-muted-foreground font-normal">(optional)</span>
          : <span className="text-red-500">*</span>}
    </Label>
    <div className="relative">
      <Input
        id={id}
        type={visible ? "text" : "password"}
        autoComplete="off"
        placeholder={keepCurrent ? "Leave blank to keep current" : `Enter ${label.toLowerCase()}`}
        className={cn("h-10 pr-10 font-mono", error && "border-red-500")}
        {...register(id, { required: keepCurrent || optional ? false : `${label} is required` })}
      />
      <button
        type="button"
        onClick={onToggle}
        className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
      >
        {visible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </button>
    </div>
    {help && !error && <p className="text-xs text-muted-foreground">{help}</p>}
    <FieldError error={error} />
  </div>
);

// ── Toggle component ─────────────────────────────────────────────────
const Toggle = ({ checked, onChange, label, description }) => (
  <div className="flex items-center justify-between p-4 rounded-lg border border-border bg-muted">
    <div>
      <p className="text-sm font-medium text-foreground">{label}</p>
      {description && <p className="text-xs text-muted-foreground mt-0.5">{description}</p>}
    </div>
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className={cn(
        "relative inline-flex h-6 w-11 items-center rounded-full transition-colors focus:outline-none",
        checked ? "bg-brand-primary" : "bg-muted-foreground/40"
      )}
    >
      <span
        className={cn(
          "inline-block h-4 w-4 rounded-full bg-white shadow transition-transform",
          checked ? "translate-x-6" : "translate-x-1"
        )}
      />
    </button>
  </div>
);

// ── Step bar ─────────────────────────────────────────────────────────
const StepBar = ({ currentStep }) => (
  <div className="flex items-center">
    {STEPS.map((step, index) => {
      const Icon = step.icon;
      const isActive = currentStep === step.id;
      const isDone   = currentStep > step.id;
      return (
        <React.Fragment key={step.id}>
          <div className="flex flex-col items-center">
            <div className={cn(
              "flex h-9 w-9 items-center justify-center rounded-full border-2 transition-colors",
              isDone   && "border-brand-primary bg-brand-primary text-white",
              isActive && "border-brand-primary bg-card text-brand-primary",
              !isDone && !isActive && "border-border bg-card text-muted-foreground"
            )}>
              {isDone ? <CheckCircle className="h-5 w-5" /> : <Icon className="h-4 w-4" />}
            </div>
            <span className={cn(
              "mt-1.5 text-center text-xs font-medium leading-tight max-w-[68px]",
              (isActive || isDone) ? "text-brand-primary" : "text-muted-foreground"
            )}>
              {step.name}
            </span>
          </div>
          {index < STEPS.length - 1 && (
            <div className={cn("mb-5 h-0.5 flex-1 mx-1.5 transition-colors", isDone ? "bg-brand-primary" : "bg-muted")} />
          )}
        </React.Fragment>
      );
    })}
  </div>
);

// ── Modal ─────────────────────────────────────────────────────────────
const USSDConfigModal = ({ open, onClose, existingConfig, refresh }) => {
  const { register, handleSubmit, reset, trigger, control, watch, setError, formState: { errors } } = useForm();

  const [toast, setToast]             = useState(null);
  const [currentStep, setCurrentStep] = useState(1);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [showPasswords, setShowPasswords] = useState({ api_key: false, callback_secret: false, sandbox_callback_secret: false });
  const [copied, setCopied] = useState(false);

  const provider = watch("provider") || "brilio";
  const isBrilio = usesSecret(provider);   // secret-based flow (Brilio or other)
  const isOther  = provider === "other";
  // A stored secret only carries over while the provider is unchanged.
  const sameProvider    = existingConfig?.provider === provider;
  const hasStoredKey    = sameProvider && !!existingConfig?.has_api_key;
  const hasStoredSecret = sameProvider && !!existingConfig?.has_callback_secret;
  const hasStoredSandboxSecret = sameProvider && !!existingConfig?.has_sandbox_callback_secret;
  const clearSandbox = watch("clear_sandbox_callback_secret");

  useEffect(() => {
    if (open) {
      setCurrentStep(1);
      reset(existingConfig
        ? {
            provider:        existingConfig.provider     || "africastalking",
            provider_name:   existingConfig.provider === "other" ? (existingConfig.provider_name || "") : "",
            ussd_code:       existingConfig.ussd_code    || "",
            api_username:    existingConfig.api_username || "",
            api_key:         "",   // never pre-fill
            callback_secret: "",   // never pre-fill
            sandbox_callback_secret: "",
            clear_sandbox_callback_secret: false,
            allowed_ips:     (existingConfig.allowed_ips || []).join(", "),
            is_live:         existingConfig.is_live   ?? true,
            is_active:       existingConfig.is_active ?? true,
          }
        : {
            provider: "brilio", provider_name: "", ussd_code: "", api_username: "", api_key: "",
            callback_secret: "", sandbox_callback_secret: "", clear_sandbox_callback_secret: false,
            allowed_ips: "", is_live: true, is_active: true,
          }
      );
    }
  }, [existingConfig, reset, open]);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  const togglePasswordVisibility = (field) =>
    setShowPasswords((prev) => ({ ...prev, [field]: !prev[field] }));

  const copyCallbackUrl = async () => {
    try {
      await navigator.clipboard.writeText(callbackUrlFor(provider));
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch { /* clipboard blocked — the URL is still selectable */ }
  };

  const validateStep = async (step) => {
    switch (step) {
      case 1: return await trigger(isOther ? ["provider_name", "ussd_code"] : ["ussd_code"]);
      case 2: return await trigger(isBrilio ? ["callback_secret", "allowed_ips"] : ["api_username", "api_key", "allowed_ips"]);
      default: return true;
    }
  };

  const handleNext = async (e) => {
    e.preventDefault();
    if (await validateStep(currentStep))
      setCurrentStep((prev) => Math.min(prev + 1, STEPS.length));
  };

  const handlePrevious = () => setCurrentStep((prev) => Math.max(prev - 1, 1));

  const onSubmit = async (data) => {
    setIsSubmitting(true);
    // Send only the active provider's credentials; a blank secret keeps the stored one.
    const payload = { ...data, allowed_ips: parseIps(data.allowed_ips) };
    if (!isOther) delete payload.provider_name;
    if (isBrilio) {
      delete payload.api_username;
      delete payload.api_key;
      delete payload.is_live;
    } else {
      delete payload.callback_secret;
      delete payload.sandbox_callback_secret;
      delete payload.clear_sandbox_callback_secret;
    }
    if (!payload.api_key) delete payload.api_key;
    if (!payload.callback_secret) delete payload.callback_secret;
    if (!payload.sandbox_callback_secret) delete payload.sandbox_callback_secret;
    if (!payload.clear_sandbox_callback_secret || !existingConfig?.id) delete payload.clear_sandbox_callback_secret;

    try {
      if (existingConfig?.id) {
        await USSDService.updateUSSDConfig(existingConfig.id, payload);
        showToast("success", "USSD configuration updated successfully");
      } else {
        await USSDService.createUSSDConfig(payload);
        showToast("success", "USSD configuration created successfully");
      }
      setTimeout(() => { refresh(); onClose(); }, 1500);
    } catch (err) {
      const body = err.response?.data || {};
      const fieldErrors = ["provider_name", "ussd_code", "api_username", "api_key", "callback_secret", "sandbox_callback_secret", "allowed_ips"]
        .filter((f) => body[f]);
      fieldErrors.forEach((f) =>
        setError(f, { message: Array.isArray(body[f]) ? body[f][0] : body[f] }));
      if (fieldErrors.includes("ussd_code") || fieldErrors.includes("provider_name")) setCurrentStep(1);
      else if (fieldErrors.length) setCurrentStep(2);
      const msg = body.detail
        || body.message
        || (fieldErrors.length ? "Check the highlighted fields." : null)
        || err.message
        || "Failed to save configuration";
      showToast("error", msg);
    } finally {
      setIsSubmitting(false);
    }
  };

  if (!open) return null;

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">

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
            </Alert>
          </div>
        )}

        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-foreground">
            {existingConfig ? "Edit USSD Configuration" : "Add USSD Configuration"}
          </DialogTitle>
          <DialogDescription className="text-sm text-muted-foreground">
            {existingConfig
              ? "Update your USSD gateway settings."
              : "Configure your USSD gateway for menu-based services."}
          </DialogDescription>
        </DialogHeader>

        <Card className="border border-border mt-4">
          <CardContent className="pt-5 pb-4 px-5">
            <StepBar currentStep={currentStep} />
          </CardContent>
        </Card>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-5 mt-4">

          {/* ── Step 1: Service Info ── */}
          {currentStep === 1 && (
            <Card className="border border-border">
              <CardContent className="pt-5 space-y-4">
                <div className="flex items-center gap-2 mb-3">
                  <Phone className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  <h3 className="text-base font-semibold text-foreground">Service Information</h3>
                </div>

                <div className="space-y-1.5">
                  <Label className="text-sm">
                    Provider <span className="text-red-500">*</span>
                  </Label>
                  <Controller
                    name="provider"
                    control={control}
                    render={({ field }) => (
                      <div className="grid gap-2 sm:grid-cols-3">
                        {PROVIDERS.map((p) => {
                          const selected = field.value === p.value;
                          return (
                            <button
                              key={p.value}
                              type="button"
                              onClick={() => field.onChange(p.value)}
                              className={cn(
                                "text-left rounded-lg border px-3 py-2.5 transition-colors",
                                selected
                                  ? "border-brand-primary ring-1 ring-brand-primary"
                                  : "border-border hover:border-brand-primary/50"
                              )}
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="text-sm font-semibold text-foreground leading-tight">{p.label}</span>
                                {selected && <CheckCircle className="h-4 w-4 shrink-0 text-brand-primary dark:text-brand-secondary" />}
                              </div>
                              <p className="text-xs text-muted-foreground mt-0.5">{p.description}</p>
                            </button>
                          );
                        })}
                      </div>
                    )}
                  />
                </div>

                {isOther && (
                  <div className="space-y-1.5">
                    <Label htmlFor="provider_name" className="text-sm">
                      Provider Name <span className="text-red-500">*</span>
                    </Label>
                    <Input
                      id="provider_name"
                      placeholder="e.g. Advanta, Onfon Media"
                      className={cn("h-10", errors.provider_name && "border-red-500")}
                      {...register("provider_name", { required: isOther ? "Provider name is required" : false })}
                    />
                    <FieldError error={errors.provider_name} />
                  </div>
                )}

                <div className="space-y-1.5">
                  <Label htmlFor="ussd_code" className="text-sm">
                    USSD Code <span className="text-red-500">*</span>
                  </Label>
                  <Input
                    id="ussd_code"
                    placeholder={isBrilio ? "e.g. *711*5555#" : "e.g. *384*123#"}
                    className={cn("h-10 font-mono", errors.ussd_code && "border-red-500")}
                    {...register("ussd_code", { required: "USSD code is required" })}
                  />
                  <FieldError error={errors.ussd_code} />
                </div>
              </CardContent>
            </Card>
          )}

          {/* ── Step 2: Credentials ── */}
          {currentStep === 2 && (
            <Card className="border border-border">
              <CardContent className="pt-5 space-y-4">
                <div className="flex items-center gap-2 mb-3">
                  <Key className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  <h3 className="text-base font-semibold text-foreground">
                    {provider === "brilio" ? "Brilio Technologies Credentials"
                      : isOther ? "Gateway Credentials" : "Africa's Talking Credentials"}
                  </h3>
                </div>

                <div className="space-y-1.5">
                  <Label className="text-sm">Callback URL</Label>
                  <div className="flex items-center gap-2">
                    <code className="h-9 flex-1 min-w-0 px-3 flex items-center rounded-md bg-muted font-mono text-xs text-foreground truncate">
                      {callbackUrlFor(provider)}
                    </code>
                    <Button
                      type="button" variant="ghost" size="sm" onClick={copyCallbackUrl}
                      className="h-9 w-9 p-0 shrink-0 text-brand-primary dark:text-brand-secondary"
                    >
                      {copied ? <CheckCircle className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                    </Button>
                  </div>
                  {isOther && (
                    <p className="text-xs text-muted-foreground">
                      JSON in <code className="font-mono">{"{sessionId, msisdn, text}"}</code>, out <code className="font-mono">{"{text, responseType}"}</code>
                    </p>
                  )}
                </div>

                {isBrilio ? (
                  <>
                    <SecretInput
                      id="callback_secret"
                      label="Live Secret"
                      keepCurrent={hasStoredSecret}
                      error={errors.callback_secret}
                      register={register}
                      visible={showPasswords.callback_secret}
                      onToggle={() => togglePasswordVisibility("callback_secret")}
                    />
                    {!clearSandbox && (
                      <SecretInput
                        id="sandbox_callback_secret"
                        label="Sandbox Secret"
                        keepCurrent={hasStoredSandboxSecret}
                        optional
                        error={errors.sandbox_callback_secret}
                        register={register}
                        visible={showPasswords.sandbox_callback_secret}
                        onToggle={() => togglePasswordVisibility("sandbox_callback_secret")}
                      />
                    )}
                    {hasStoredSandboxSecret && (
                      <label className="flex items-center gap-2 text-xs text-muted-foreground">
                        <input type="checkbox" className="h-3.5 w-3.5" {...register("clear_sandbox_callback_secret")} />
                        Remove the saved sandbox secret
                      </label>
                    )}
                  </>
                ) : (
                  <>
                    <div className="space-y-1.5">
                      <Label htmlFor="api_username" className="text-sm">
                        API Username <span className="text-red-500">*</span>
                      </Label>
                      <Input
                        id="api_username"
                        autoComplete="off"
                        placeholder="Enter api username"
                        className={cn("h-10", errors.api_username && "border-red-500")}
                        {...register("api_username", { required: "API username is required" })}
                      />
                      <FieldError error={errors.api_username} />
                    </div>

                    <SecretInput
                      id="api_key"
                      label="API Key"
                      keepCurrent={hasStoredKey}
                      error={errors.api_key}
                      register={register}
                      visible={showPasswords.api_key}
                      onToggle={() => togglePasswordVisibility("api_key")}
                    />
                  </>
                )}

                <div className="space-y-1.5">
                  <Label htmlFor="allowed_ips" className="text-sm">
                    Allowed IPs <span className="text-muted-foreground font-normal">(optional)</span>
                  </Label>
                  <Input
                    id="allowed_ips"
                    spellCheck={false}
                    autoComplete="off"
                    placeholder="41.90.10.5, 196.201.214.0/24"
                    className={cn("h-10 font-mono text-xs", errors.allowed_ips && "border-red-500")}
                    {...register("allowed_ips", {
                      validate: (v) => {
                        const bad = parseIps(v).find((ip) => !IP_PATTERN.test(ip));
                        return bad ? `"${bad}" isn't a valid IP or range` : true;
                      },
                    })}
                  />
                  <FieldError error={errors.allowed_ips} />
                </div>
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <Shield className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
                  Encrypted at rest, never shown again.
                </p>
              </CardContent>
            </Card>
          )}

          {/* ── Step 3: Settings ── */}
          {currentStep === 3 && (
            <Card className="border border-border">
              <CardContent className="pt-5 space-y-4">
                <div className="flex items-center gap-2 mb-3">
                  <Settings className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  <h3 className="text-base font-semibold text-foreground">Gateway Settings</h3>
                </div>

                {/* Live/sandbox only applies to Africa's Talking */}
                {!isBrilio && (
                  <Controller
                    name="is_live"
                    control={control}
                    render={({ field }) => (
                      <Toggle
                        checked={field.value}
                        onChange={field.onChange}
                        label="Live Mode"
                        description="Enable to use the production environment. Disable for sandbox/testing."
                      />
                    )}
                  />
                )}

                <Controller
                  name="is_active"
                  control={control}
                  render={({ field }) => (
                    <Toggle
                      checked={field.value}
                      onChange={field.onChange}
                      label="Service Active"
                      description="Enable or disable the USSD service for your customers."
                    />
                  )}
                />

              </CardContent>
            </Card>
          )}

          {/* Navigation */}
          <div className="flex items-center justify-between pt-2">
            <Button type="button" variant="outline" onClick={onClose} disabled={isSubmitting}>
              Cancel
            </Button>
            <div className="flex gap-3">
              {currentStep > 1 && (
                <Button type="button" variant="outline" onClick={handlePrevious} disabled={isSubmitting}>
                  <ChevronLeft className="mr-1.5 h-4 w-4" /> Back
                </Button>
              )}
              {currentStep < STEPS.length ? (
                <Button type="button" onClick={handleNext} className="bg-brand-primary text-white hover:bg-brand-primary/90">
                  Next <ChevronRight className="ml-1.5 h-4 w-4" />
                </Button>
              ) : (
                <Button
                  type="submit"
                  disabled={isSubmitting}
                  className="bg-brand-primary text-white font-semibold hover:bg-brand-primary/90 min-w-[160px]"
                >
                  {isSubmitting
                    ? <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Saving…</>
                    : <><CheckCircle className="mr-2 h-4 w-4" /> Save Configuration</>}
                </Button>
              )}
            </div>
          </div>

        </form>
      </DialogContent>
    </Dialog>
  );
};

export default USSDConfigModal;
