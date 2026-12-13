import React, { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import MpesaService from "@/services/api/MpesaService";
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
  CreditCard,
  Key,
  Shield,
  AlertCircle,
  CheckCircle,
  Loader2,
  X,
  Eye,
  EyeOff,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { cn } from "@/lib/utils";

// ─── Steps ──────────────────────────────────────────────────────
const STEPS = [
  { id: 1, name: "Basic Info",     icon: CreditCard },
  { id: 2, name: "Security",       icon: Shield },
  { id: 3, name: "API Keys",       icon: Key },
];

// ─── Progress Bar ───────────────────────────────────────────────
const StepBar = ({ currentStep }) => (
  <div className="flex items-center">
    {STEPS.map((step, index) => {
      const Icon     = step.icon;
      const isActive = currentStep === step.id;
      const isDone   = currentStep > step.id;
      return (
        <React.Fragment key={step.id}>
          <div className="flex flex-col items-center">
            <div className={cn(
              "flex h-9 w-9 items-center justify-center rounded-full border-2 transition-colors",
              isDone   && "border-brand-primary bg-brand-primary text-white",
              isActive && "border-brand-primary bg-card text-brand-primary",
              !isDone && !isActive && "border-border bg-card text-muted-foreground",
            )}>
              {isDone ? <CheckCircle className="h-5 w-5" /> : <Icon className="h-4 w-4" />}
            </div>
            <span className={cn(
              "mt-1.5 text-center text-xs font-medium leading-tight max-w-[68px]",
              isActive && "text-brand-primary",
              isDone   && "text-brand-primary",
              !isDone && !isActive && "text-muted-foreground",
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

// ─── Main Component ─────────────────────────────────────────────
const MpesaConfigModal = ({ open, onClose, existingConfig, refresh }) => {
  const {
    register,
    handleSubmit,
    reset,
    trigger,
    watch,
    setValue,
    formState: { errors },
  } = useForm();

  const accountType = watch("account_type") || "paybill";
  const isTill = accountType === "till";
  const kind = isTill ? "Till" : "Paybill";

  const [toast, setToast] = useState(null);
  const [currentStep, setCurrentStep] = useState(1);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const [showPasswords, setShowPasswords] = useState({
    initiator_password: false,
    security_credential: false,
    consumer_key: false,
    consumer_secret: false,
    stk_passkey: false,
  });

  useEffect(() => {
    if (open) {
      setCurrentStep(1);
      if (existingConfig) {
        reset({
          account_type: existingConfig.account_type || 'paybill',
          till_number: existingConfig.till_number || '',
          shortcode: existingConfig.shortcode || '',
          label: existingConfig.label || '',
          initiator_name: existingConfig.initiator_name || '',
          initiator_password: '',
          security_credential: '',
          consumer_key: '',
          consumer_secret: '',
          stk_passkey: '',  
        });
      } else {
        reset({
          account_type: 'paybill',
          till_number: '',
          shortcode: '',
          label: '',
          initiator_name: '',
          initiator_password: '',
          security_credential: '',
          consumer_key: '',
          consumer_secret: '',
          stk_passkey: '',
        });
      }
    }
  }, [existingConfig, reset, open]);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  const togglePasswordVisibility = (field) => {
    setShowPasswords(prev => ({ ...prev, [field]: !prev[field] }));
  };

  // ── validation ─────────────────────────────────────────────────
  const validateStep = async (step) => {
    switch (step) {
      case 1:
        return await trigger(isTill ? ["till_number"] : ["shortcode", "initiator_name"]);
      case 2:
        if (existingConfig) return true; // passwords optional on edit
        return await trigger(isTill ? ["stk_passkey"] : ["initiator_password", "security_credential", "stk_passkey"]);
      case 3:
        if (existingConfig) return true; // keys optional on edit
        return await trigger(["consumer_key", "consumer_secret"]);
      default:
        return true;
    }
  };

  const handleNext = async (e) => {
    e.preventDefault();
    if (await validateStep(currentStep)) {
      setCurrentStep(prev => Math.min(prev + 1, STEPS.length));
    }
  };

  const handlePrevious = () => setCurrentStep(prev => Math.max(prev - 1, 1));

  const onSubmit = async (data) => {
    setIsSubmitting(true);
    if (isTill) {
      // Tills only collect — no B2C initiator.
      delete data.initiator_name;
      delete data.initiator_password;
      delete data.security_credential;
    } else {
      delete data.till_number;
    }
    try {
      if (existingConfig && existingConfig.id) {
        const updateData = { ...data };
        // remove empty fields to preserve existing values
        if (!updateData.initiator_name) delete updateData.initiator_name;
        if (!updateData.initiator_password) delete updateData.initiator_password;
        if (!updateData.security_credential) delete updateData.security_credential;
        if (!updateData.consumer_key) delete updateData.consumer_key;
        if (!updateData.consumer_secret) delete updateData.consumer_secret;
        if (!updateData.stk_passkey) delete updateData.stk_passkey;
        
        await MpesaService.updateMpesaConfig(existingConfig.id, updateData);
        showToast("success", `${kind} updated`);
      } else {
        await MpesaService.createMpesaConfig(data);
        showToast("success", `${kind} added`);
      }
      
      setTimeout(() => {
        refresh();
        onClose();
      }, 1500);
    } catch (err) {
      console.error("Save error:", err);
      const d = err.response?.data;
      const fieldMsg = d && typeof d === "object"
        ? Object.values(d).flat().find((v) => typeof v === "string")
        : null;
      const errorMsg = d?.message || fieldMsg || err.message || "Failed to save configuration";
      showToast("error", errorMsg);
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
              toast.type === "success" ? "bg-green-50 border-green-200" : "bg-red-50 border-red-200"
            )}>
              {toast.type === "success"
                ? <CheckCircle className="h-5 w-5 text-green-600 shrink-0" />
                : <AlertCircle className="h-5 w-5 text-red-600 shrink-0" />}
              <AlertDescription className={toast.type === "success" ? "text-green-800" : "text-red-800"}>
                {toast.message}
              </AlertDescription>
            </Alert>
          </div>
        )}

        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-foreground">
            {existingConfig
              ? `Edit ${kind} ${isTill ? existingConfig.till_number || existingConfig.shortcode : existingConfig.shortcode}`
              : `Add M-Pesa ${kind}`}
          </DialogTitle>
          <DialogDescription className="text-sm text-muted-foreground">
            {existingConfig
              ? "Update your M-Pesa API credentials. Leave password fields blank to keep current values."
              : `Enter the Daraja credentials for this ${kind.toLowerCase()}. Each one has its own Daraja app.`}
          </DialogDescription>
        </DialogHeader>

        {/* Progress Bar */}
        <Card className="border border-border mt-3">
          <CardContent className="pt-4 pb-3 px-5">
            <StepBar currentStep={currentStep} />
          </CardContent>
        </Card>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4 mt-3">

          {/* ══════ STEP 1 – Basic Info ══════ */}
          {currentStep === 1 && (
            <Card className="border border-border">
              <CardContent className="pt-4 pb-4 space-y-3">
                <div className="flex items-center gap-2 mb-3">
                  <CreditCard className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  <h3 className="text-base font-semibold text-foreground">Basic Information</h3>
                </div>

                <div className="space-y-4">
                  <div className="space-y-1.5">
                    <Label className="text-sm">Account type</Label>
                    <input type="hidden" {...register("account_type")} />
                    <div className="grid grid-cols-2 gap-2">
                      {[
                        { value: "paybill", title: "Paybill", hint: "Collections, prompts & disbursements" },
                        { value: "till", title: "Till number", hint: "Buy Goods: collections & prompts" },
                      ].map((opt) => (
                        <button
                          key={opt.value}
                          type="button"
                          disabled={!!existingConfig}
                          onClick={() => setValue("account_type", opt.value, { shouldDirty: true })}
                          className={cn(
                            "rounded-md border px-3 py-2.5 text-left transition-colors disabled:cursor-not-allowed",
                            accountType === opt.value
                              ? "border-brand-primary ring-1 ring-brand-primary"
                              : "border-border hover:border-brand-primary/50",
                            existingConfig && accountType !== opt.value && "opacity-50",
                          )}
                        >
                          <span className="block text-sm font-medium text-foreground">{opt.title}</span>
                          <span className="block text-xs text-muted-foreground">{opt.hint}</span>
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor="label" className="text-sm">Label</Label>
                    <Input
                      id="label"
                      placeholder="e.g. Loans, Savings, Branch B"
                      className="h-10"
                      maxLength={60}
                      {...register("label")}
                    />
                  </div>

                  {isTill ? (
                  <div className="grid grid-cols-2 gap-3">
                    <div className="space-y-1.5">
                      <Label htmlFor="till_number" className="text-sm">
                        Till Number <span className="text-red-500">*</span>
                      </Label>
                      <Input
                        id="till_number"
                        placeholder="e.g. 5123456"
                        className={cn("h-10", errors.till_number && "border-red-500")}
                        {...register("till_number", { validate: (v) => !isTill || !!v?.trim() || "Till number is required" })}
                      />
                      {errors.till_number && (
                        <p className="flex items-center gap-1 text-xs text-red-600">
                          <AlertCircle className="h-3 w-3" />{errors.till_number.message}
                        </p>
                      )}
                      <p className="text-xs text-muted-foreground">Customers pay to this.</p>
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="shortcode" className="text-sm">Store Number (Head Office)</Label>
                      <Input
                        id="shortcode"
                        placeholder="e.g. 7000001"
                        className="h-10"
                        {...register("shortcode")}
                      />
                      <p className="text-xs text-muted-foreground">Leave blank if same as till.</p>
                    </div>
                  </div>
                  ) : (
                    <div className="space-y-1.5">
                      <Label htmlFor="shortcode" className="text-sm">
                        Paybill Number <span className="text-red-500">*</span>
                      </Label>
                      <Input
                        id="shortcode"
                        placeholder="e.g. 174379"
                        className={cn("h-10", errors.shortcode && "border-red-500")}
                        {...register("shortcode", { validate: (v) => isTill || !!v?.trim() || "Paybill number is required" })}
                      />
                      {errors.shortcode && (
                        <p className="flex items-center gap-1 text-xs text-red-600">
                          <AlertCircle className="h-3 w-3" />{errors.shortcode.message}
                        </p>
                      )}
                    </div>
                  )}

                  {!isTill && (
                  <div className="space-y-1.5">
                    <Label htmlFor="initiator_name" className="text-sm">
                      Initiator Name <span className="text-red-500">*</span>
                    </Label>
                    <Input
                      id="initiator_name"
                      placeholder="Enter initiator name"
                      className={cn("h-10", errors.initiator_name && "border-red-500")}
                      {...register("initiator_name", { validate: (v) => isTill || !!v?.trim() || "Initiator name is required" })}
                    />
                    {errors.initiator_name && (
                      <p className="flex items-center gap-1 text-xs text-red-600">
                        <AlertCircle className="h-3 w-3" />{errors.initiator_name.message}
                      </p>
                    )}
                  </div>
                  )}
                </div>
              </CardContent>
            </Card>
          )}

          {/* ══════ STEP 2 – Security ══════ */}
          {currentStep === 2 && (
            <Card className="border border-border">
              <CardContent className="pt-4 pb-4 space-y-3">
                <div className="flex items-center gap-2 mb-3">
                  <Shield className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  <h3 className="text-base font-semibold text-foreground">Security Credentials</h3>
                </div>

                <div className="space-y-4">
                  {!isTill && (<>
                  {/* Initiator Password */}
                  <div className="space-y-1.5">
                    <Label htmlFor="initiator_password" className="text-sm">
                      Initiator Password {existingConfig ? "(leave blank to keep current)" : <span className="text-red-500">*</span>}
                    </Label>
                    <div className="relative">
                      <Input
                        id="initiator_password"
                        type={showPasswords.initiator_password ? "text" : "password"}
                        placeholder={existingConfig ? "Enter new password or leave blank" : "Enter initiator password"}
                        className={cn("h-10 pr-10", errors.initiator_password && "border-red-500")}
                        {...register("initiator_password", {
                          validate: (v) => isTill || !!existingConfig || !!v || "Initiator password is required",
                        })}
                      />
                      <button
                        type="button"
                        onClick={() => togglePasswordVisibility('initiator_password')}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                      >
                        {showPasswords.initiator_password ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                    {errors.initiator_password && (
                      <p className="flex items-center gap-1 text-xs text-red-600">
                        <AlertCircle className="h-3 w-3" />{errors.initiator_password.message}
                      </p>
                    )}
                  </div>

                  {/* Security Credential */}
                  <div className="space-y-1.5">
                    <Label htmlFor="security_credential" className="text-sm">
                      Security Credential {existingConfig ? "(leave blank to keep current)" : <span className="text-red-500">*</span>}
                    </Label>
                    <div className="relative">
                      <Input
                        id="security_credential"
                        type={showPasswords.security_credential ? "text" : "password"}
                        placeholder={existingConfig ? "Enter new credential or leave blank" : "Enter security credential"}
                        className={cn("h-10 pr-10", errors.security_credential && "border-red-500")}
                        {...register("security_credential", {
                          validate: (v) => isTill || !!existingConfig || !!v || "Security credential is required",
                        })}
                      />
                      <button
                        type="button"
                        onClick={() => togglePasswordVisibility('security_credential')}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                      >
                        {showPasswords.security_credential ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                    {errors.security_credential && (
                      <p className="flex items-center gap-1 text-xs text-red-600">
                        <AlertCircle className="h-3 w-3" />{errors.security_credential.message}
                      </p>
                    )}
                  </div>

                  </>)}

                  {/* STK Passkey */}
                  <div className="space-y-1.5">
                    <Label htmlFor="stk_passkey" className="text-sm">
                      STK Passkey {existingConfig ? "(leave blank to keep current)" : <span className="text-red-500">*</span>}
                    </Label>
                    <div className="relative">
                      <Input
                        id="stk_passkey"
                        type={showPasswords.stk_passkey ? "text" : "password"}
                        placeholder={existingConfig ? "Enter new passkey or leave blank" : "Enter STK passkey"}
                        className={cn("h-10 pr-10", errors.stk_passkey && "border-red-500")}
                        {...register("stk_passkey", { 
                          required: !existingConfig ? "STK passkey is required" : false 
                        })}
                      />
                      <button
                        type="button"
                        onClick={() => togglePasswordVisibility('stk_passkey')}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                      >
                        {showPasswords.stk_passkey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                    {errors.stk_passkey && (
                      <p className="flex items-center gap-1 text-xs text-red-600">
                        <AlertCircle className="h-3 w-3" />{errors.stk_passkey.message}
                      </p>
                    )}
                  </div>
                </div>

                {isTill && (
                  <p className="text-xs text-muted-foreground">
                    Tills can only receive money. Loan disbursements need an M-Pesa paybill.
                  </p>
                )}

                <Alert className="bg-amber-50 border-amber-200">
                  <Shield className="h-4 w-4 text-amber-600" />
                  <AlertDescription className="text-amber-800 text-xs">
                    These credentials are encrypted before storage. Never share them with unauthorized parties.
                  </AlertDescription>
                </Alert>
              </CardContent>
            </Card>
          )}

          {/* ══════ STEP 3 – API Keys ══════ */}
          {currentStep === 3 && (
            <Card className="border border-border">
              <CardContent className="pt-4 pb-4 space-y-3">
                <div className="flex items-center gap-2 mb-3">
                  <Key className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  <h3 className="text-base font-semibold text-foreground">API Credentials</h3>
                </div>

                <div className="space-y-4">
                  {/* Consumer Key */}
                  <div className="space-y-1.5">
                    <Label htmlFor="consumer_key" className="text-sm">
                      Consumer Key {existingConfig ? "(leave blank to keep current)" : <span className="text-red-500">*</span>}
                    </Label>
                    <div className="relative">
                      <Input
                        id="consumer_key"
                        type={showPasswords.consumer_key ? "text" : "password"}
                        placeholder={existingConfig ? "Enter new key or leave blank" : "Enter consumer key"}
                        className={cn("h-10 pr-10", errors.consumer_key && "border-red-500")}
                        {...register("consumer_key", { 
                          required: !existingConfig ? "Consumer key is required" : false 
                        })}
                      />
                      <button
                        type="button"
                        onClick={() => togglePasswordVisibility('consumer_key')}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                      >
                        {showPasswords.consumer_key ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                    {errors.consumer_key && (
                      <p className="flex items-center gap-1 text-xs text-red-600">
                        <AlertCircle className="h-3 w-3" />{errors.consumer_key.message}
                      </p>
                    )}
                  </div>

                  {/* Consumer Secret */}
                  <div className="space-y-1.5">
                    <Label htmlFor="consumer_secret" className="text-sm">
                      Consumer Secret {existingConfig ? "(leave blank to keep current)" : <span className="text-red-500">*</span>}
                    </Label>
                    <div className="relative">
                      <Input
                        id="consumer_secret"
                        type={showPasswords.consumer_secret ? "text" : "password"}
                        placeholder={existingConfig ? "Enter new secret or leave blank" : "Enter consumer secret"}
                        className={cn("h-10 pr-10", errors.consumer_secret && "border-red-500")}
                        {...register("consumer_secret", { 
                          required: !existingConfig ? "Consumer secret is required" : false 
                        })}
                      />
                      <button
                        type="button"
                        onClick={() => togglePasswordVisibility('consumer_secret')}
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                      >
                        {showPasswords.consumer_secret ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                    {errors.consumer_secret && (
                      <p className="flex items-center gap-1 text-xs text-red-600">
                        <AlertCircle className="h-3 w-3" />{errors.consumer_secret.message}
                      </p>
                    )}
                  </div>
                </div>

                <Alert className="bg-blue-50 border-blue-200">
                  <Key className="h-4 w-4 text-blue-600" />
                  <AlertDescription className="text-blue-800 text-xs">
                    Obtain your Consumer Key and Secret from the Safaricom Developer Portal.
                  </AlertDescription>
                </Alert>
              </CardContent>
            </Card>
          )}

          {/* ── Navigation Buttons ── */}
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
                <Button type="submit" disabled={isSubmitting} className="bg-brand-primary text-white font-semibold hover:bg-brand-primary/90 min-w-[160px]">
                  {isSubmitting ? (
                    <><Loader2 className="mr-2 h-4 w-4 animate-spin" /> Saving…</>
                  ) : (
                    <><CheckCircle className="mr-2 h-4 w-4" /> Save Configuration</>
                  )}
                </Button>
              )}
            </div>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
};

export default MpesaConfigModal;