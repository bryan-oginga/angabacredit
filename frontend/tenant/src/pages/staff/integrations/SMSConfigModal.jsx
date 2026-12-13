import React, { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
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
  MessageSquare,
  Key,
  Shield,
  AlertCircle,
  CheckCircle,
  Loader2,
  Eye,
  EyeOff,
  ChevronLeft,
  ChevronRight,
  Settings,
  Send,
} from "lucide-react";
import { cn } from "@/lib/utils";
import SMSService from "@/services/api/SMSService";

const STEPS = [
  { id: 1, name: "Provider",    icon: MessageSquare },
  { id: 2, name: "Credentials", icon: Key           },
  { id: 3, name: "Settings",    icon: Settings      },
];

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
            <div className={cn(
              "mb-5 h-0.5 flex-1 mx-1.5 transition-colors",
              isDone ? "bg-brand-primary" : "bg-muted"
            )} />
          )}
        </React.Fragment>
      );
    })}
  </div>
);

const SMSConfigModal = ({ open, onClose, existingConfig, refresh }) => {
  const { register, handleSubmit, reset, trigger, formState: { errors } } = useForm();
  const [toast, setToast]             = useState(null);
  const [currentStep, setCurrentStep] = useState(1);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [showApiKey, setShowApiKey]   = useState(false);

  useEffect(() => {
    if (open) {
      setCurrentStep(1);
      reset(existingConfig ? {
        provider_name: existingConfig.provider_name || "",
        username:      existingConfig.username      || "",
        api_key:       "",
        sender_id:     existingConfig.sender_id     || "",
        api_endpoint:  existingConfig.api_endpoint  || "",
        callback_url:  existingConfig.callback_url  || "",
      } : {
        provider_name: "",
        username:      "",
        api_key:       "",
        sender_id:     "",
        api_endpoint:  "",
        callback_url:  "",
      });
    }
  }, [existingConfig, reset, open]);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  const validateStep = async (step) => {
    switch (step) {
      case 1: return await trigger(["provider_name", "username"]);
      case 2: return existingConfig ? true : await trigger(["api_key"]);
      case 3: return await trigger(["sender_id", "api_endpoint"]);
      default: return true;
    }
  };

  const handleNext = async (e) => {
    e.preventDefault();
    if (await validateStep(currentStep)) setCurrentStep((p) => Math.min(p + 1, STEPS.length));
  };
  const handlePrevious = () => setCurrentStep((p) => Math.max(p - 1, 1));

  const onSubmit = async (data) => {
    setIsSubmitting(true);
    try {
      if (existingConfig?.id) {
        const payload = { ...data };
        if (!payload.api_key) delete payload.api_key;
        await SMSService.updateSMSConfig(existingConfig.id, payload);
        showToast("success", "SMS configuration updated successfully");
      } else {
        await SMSService.createSMSConfig(data);
        showToast("success", "SMS configuration created successfully");
      }
      setTimeout(() => { refresh(); onClose(); }, 1500);
    } catch (err) {
      showToast(
        "error",
        err.response?.data?.detail ||
        err.response?.data?.message ||
        err.message ||
        "Failed to save configuration"
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  if (!open) return null;

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        {toast && (
          <div className="fixed top-4 right-4 z-[100]">
            <Alert className={cn(
              "flex items-center gap-3 shadow-lg max-w-md border",
              toast.type === "success"
                ? "bg-emerald-50 border-emerald-200"
                : "bg-red-50 border-red-200"
            )}>
              {toast.type === "success"
                ? <CheckCircle className="h-5 w-5 text-emerald-600 shrink-0" />
                : <AlertCircle className="h-5 w-5 text-red-600 shrink-0" />}
              <AlertDescription className={
                toast.type === "success" ? "text-emerald-800" : "text-red-800"
              }>{toast.message}</AlertDescription>
            </Alert>
          </div>
        )}

        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-foreground">
            {existingConfig ? "Edit SMS Configuration" : "Add SMS Configuration"}
          </DialogTitle>
          <DialogDescription className="text-sm text-muted-foreground">
            {existingConfig
              ? "Update your SMS gateway credentials."
              : "Configure your SMS gateway for branded messaging."}
          </DialogDescription>
        </DialogHeader>

        <Card className="border border-border mt-4">
          <CardContent className="pt-5 pb-4 px-5">
            <StepBar currentStep={currentStep} />
          </CardContent>
        </Card>

        <form onSubmit={handleSubmit(onSubmit)} className="space-y-5 mt-4">
          {/* ── Step 1: Provider ── */}
          {currentStep === 1 && (
            <Card className="border border-border">
              <CardContent className="pt-5 space-y-4">
                <div className="flex items-center gap-2 mb-3">
                  <MessageSquare className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  <h3 className="text-base font-semibold text-foreground">Provider Information</h3>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="provider_name" className="text-sm">
                    Provider Name <span className="text-red-500">*</span>
                  </Label>
                  <Input
                    id="provider_name"
                    placeholder="e.g. Mobitech, Robsearch, Africa's Talking"
                    className={cn("h-10", errors.provider_name && "border-red-500")}
                    {...register("provider_name", { required: "Provider name is required" })}
                  />
                  {errors.provider_name && (
                    <p className="flex items-center gap-1 text-xs text-red-600">
                      <AlertCircle className="h-3 w-3" />{errors.provider_name.message}
                    </p>
                  )}
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="username" className="text-sm">
                    Username <span className="text-red-500">*</span>
                  </Label>
                  <Input
                    id="username"
                    placeholder="API username or account name"
                    className={cn("h-10", errors.username && "border-red-500")}
                    {...register("username", { required: "Username is required" })}
                  />
                  {errors.username && (
                    <p className="flex items-center gap-1 text-xs text-red-600">
                      <AlertCircle className="h-3 w-3" />{errors.username.message}
                    </p>
                  )}
                </div>
              </CardContent>
            </Card>
          )}

          {/* ── Step 2: API Key ── */}
          {currentStep === 2 && (
            <Card className="border border-border">
              <CardContent className="pt-5 space-y-4">
                <div className="flex items-center gap-2 mb-3">
                  <Key className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  <h3 className="text-base font-semibold text-foreground">API Credentials</h3>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="api_key" className="text-sm">
                    API Key{" "}
                    {existingConfig
                      ? <span className="text-muted-foreground font-normal">(leave blank to keep current)</span>
                      : <span className="text-red-500">*</span>}
                  </Label>
                  <div className="relative">
                    <Input
                      id="api_key"
                      type={showApiKey ? "text" : "password"}
                      placeholder={existingConfig ? "Enter new key or leave blank" : "Enter API key"}
                      className={cn("h-10 pr-10", errors.api_key && "border-red-500")}
                      {...register("api_key", {
                        required: !existingConfig ? "API key is required" : false,
                      })}
                    />
                    <button
                      type="button"
                      onClick={() => setShowApiKey((v) => !v)}
                      className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                    >
                      {showApiKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                  {errors.api_key && (
                    <p className="flex items-center gap-1 text-xs text-red-600">
                      <AlertCircle className="h-3 w-3" />{errors.api_key.message}
                    </p>
                  )}
                </div>

                <Alert className="bg-brand-primary/5 border-brand-primary/20">
                  <Shield className="h-4 w-4 text-brand-primary" />
                  <AlertDescription className="text-brand-primary text-xs">
                    Your API key is encrypted with AES-256 before storage.
                  </AlertDescription>
                </Alert>
              </CardContent>
            </Card>
          )}

          {/* ── Step 3: Gateway Settings ── */}
          {currentStep === 3 && (
            <Card className="border border-border">
              <CardContent className="pt-5 space-y-4">
                <div className="flex items-center gap-2 mb-3">
                  <Settings className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  <h3 className="text-base font-semibold text-foreground">Gateway Settings</h3>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="sender_id" className="text-sm">
                    Sender ID <span className="text-red-500">*</span>
                  </Label>
                  <Input
                    id="sender_id"
                    placeholder="e.g. LENDPRO (your branded name)"
                    className={cn("h-10", errors.sender_id && "border-red-500")}
                    {...register("sender_id", { required: "Sender ID is required" })}
                  />
                  {errors.sender_id && (
                    <p className="flex items-center gap-1 text-xs text-red-600">
                      <AlertCircle className="h-3 w-3" />{errors.sender_id.message}
                    </p>
                  )}
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="api_endpoint" className="text-sm">
                    API Endpoint <span className="text-red-500">*</span>
                  </Label>
                  <Input
                    id="api_endpoint"
                    placeholder="https://api.yourprovider.com/sms/v1/send"
                    className={cn("h-10", errors.api_endpoint && "border-red-500")}
                    {...register("api_endpoint", { required: "API endpoint is required" })}
                  />
                  {errors.api_endpoint && (
                    <p className="flex items-center gap-1 text-xs text-red-600">
                      <AlertCircle className="h-3 w-3" />{errors.api_endpoint.message}
                    </p>
                  )}
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="callback_url" className="text-sm">
                    Callback URL <span className="text-muted-foreground font-normal">(optional)</span>
                  </Label>
                  <Input
                    id="callback_url"
                    placeholder="https://yourapp.com/sms/callback"
                    className="h-10"
                    {...register("callback_url")}
                  />
                </div>

                <Alert className="bg-brand-primary/5 border-brand-primary/20">
                  <Send className="h-4 w-4 text-brand-primary" />
                  <AlertDescription className="text-brand-primary text-xs">
                    Messages will be sent from your Sender ID — recipients see your brand name.
                  </AlertDescription>
                </Alert>
              </CardContent>
            </Card>
          )}

          {/* ── Navigation ── */}
          <div className="flex items-center justify-between pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={onClose}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <div className="flex gap-3">
              {currentStep > 1 && (
                <Button
                  type="button"
                  variant="outline"
                  onClick={handlePrevious}
                  disabled={isSubmitting}
                >
                  <ChevronLeft className="mr-1.5 h-4 w-4" /> Back
                </Button>
              )}
              {currentStep < STEPS.length ? (
                <Button
                  type="button"
                  onClick={handleNext}
                  className="bg-brand-primary text-white hover:bg-brand-primary/90"
                >
                  Next <ChevronRight className="ml-1.5 h-4 w-4" />
                </Button>
              ) : (
                <Button
                  type="submit"
                  disabled={isSubmitting}
                  className="bg-brand-primary text-white font-semibold hover:bg-brand-primary/90 min-w-[160px]"
                >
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

export default SMSConfigModal;
