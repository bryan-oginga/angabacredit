// OrganizationSettingsPage.jsx
import { apiErrorMessage } from "@/utils/apiError";
import React, { useState, useEffect } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useSearchParams } from "react-router-dom";
import OrganizationSettingsModal from "./OrganizationSettingsModal";
import AutomationsPage from "@/pages/staff/automations/AutomationsPage";
import Integrations from "@/pages/staff/integrations/Integrations";
import NotificationEventSettings from "./NotificationEventSettings";
import DataExportCard from "./DataExportCard";
import ClientRegistrationCard from "./ClientRegistrationCard";
import GuarantorDetailsCard from "./GuarantorDetailsCard";
import AccountTypesCard from "./AccountTypesCard";
import PaymentAccountsCard from "./PaymentAccountsCard";
import OrganizationSettingsService from "@/services/api/SettingsService";
import { CLIENT_LANGUAGES, timezoneLabel } from "@/utils/localization";
import {
  Settings, Loader2, Edit, CheckCircle2, AlertCircle, X, Building2, Mail, MessageSquare, Phone, Globe, Coins, Bell, Clock,
  Users, Workflow, Plug, DatabaseBackup, Wallet,
} from "lucide-react";
import { cn } from "@/lib/utils";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July",
  "August", "September", "October", "November", "December"];

// Card chrome for the General tab: dark green header strip, lean body.
const CARD = "overflow-hidden border-border shadow-sm";
const HEAD = "bg-brand-primary px-5 py-3 space-y-0";
const TITLE = "text-sm font-semibold text-white flex items-center gap-2";

const OrganizationSettingsPage = () => {
  const [settings, setSettings] = useState(null);
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [toast, setToast] = useState(null);
  // Active tab lives in the URL (?tab=) so integration pages can link back
  // to it and the browser Back button returns to the same tab.
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get("tab") || "general";
  const setActiveTab = (tab) => {
    const next = new URLSearchParams(searchParams);
    if (tab === "general") next.delete("tab"); else next.set("tab", tab);
    next.delete("section");
    setSearchParams(next, { replace: true });
  };

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 5000);
  };

  const loadSettings = async () => {
    setLoading(true);
    try {
      // One quiet retry: a dropped mobile connection is usually back within seconds.
      const res = await OrganizationSettingsService.getSettings().catch(async () => {
        await new Promise((r) => setTimeout(r, 2000));
        return OrganizationSettingsService.getSettings();
      });
      setSettings(res);
    } catch (err) {
      console.error("Failed to load settings:", err);
      showToast("error", apiErrorMessage(err, "Failed to load organization settings"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSettings();
  }, []);

  if (loading) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-brand-primary mb-3" />
        <span className="text-sm text-muted-foreground">Loading settings...</span>
      </div>
    );
  }

  // Never show the page, or its edit form, on made-up defaults: a Ugandan workspace looked set to
  // Kenya with no timezones (Basiima, 2026-12-08), and saving would have blanked real settings.
  if (!settings) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center gap-3 text-center">
        <AlertCircle className="h-8 w-8 text-brand-primary dark:text-brand-secondary" />
        <p className="text-sm text-muted-foreground">
          We couldn't load your settings. Nothing has changed. Check your connection and try again.
        </p>
        <Button onClick={loadSettings}>Try again</Button>
      </div>
    );
  }

  const profile = settings?.profile || {};
  const localization = settings?.localization || {};
  const financial = settings?.financial || {};
  const governance = settings?.governance || {};
  const notifications = settings?.notifications || {};
  const money = (v) =>
    `${localization?.currency_symbol || localization?.currency_code || ""} ${Number(v).toLocaleString()}`.trim();

  // Immediate PATCH, mirroring NotificationEventSettings' per-event toggles —
  // this is the tenant-wide master switch every per-event toggle is ANDed
  // against server-side (NotificationDispatcher._channel_flags()).
  const toggleMasterChannel = async (field) => {
    const nextValue = !notifications?.[field];
    setSettings((prev) => ({
      ...prev,
      notifications: { ...prev.notifications, [field]: nextValue },
    }));
    try {
      const updated = await OrganizationSettingsService.updateSettings({
        notifications: { [field]: nextValue },
      });
      setSettings(updated);
    } catch {
      setSettings((prev) => ({
        ...prev,
        notifications: { ...prev.notifications, [field]: !nextValue },
      }));
      showToast("error", "Failed to update notification channel");
    }
  };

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
            <AlertDescription
              className={toast.type === "success" ? "text-foreground" : "text-red-900"}
            >
              {toast.message}
            </AlertDescription>
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setToast(null)}
              className="ml-auto h-8 w-8"
            >
              <X className="h-4 w-4" />
            </Button>
          </Alert>
        </div>
      )}

      <div className="max-w-7xl mx-auto p-6 space-y-6">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="space-y-1">
            <div className="flex items-center gap-3">
              <Settings className="h-6 w-6 text-white" />
              <div>
                <h1 className="text-2xl font-bold text-foreground tracking-tight">
                  Organization Settings
                </h1>
                <p className="text-sm text-muted-foreground mt-0.5">
                  Manage configuration and preferences
                </p>
              </div>
            </div>
          </div>
          <Button
            onClick={() => setModalOpen(true)}
            className="bg-brand-primary text-white hover:bg-brand-accent font-semibold shadow-sm"
          >
            <Edit className="h-4 w-4 mr-2" />
            Edit Organization
          </Button>
        </div>

        {/* Status Alert */}
        {!settings?.is_configured && (
          <Alert className="bg-amber-50 border-amber-200/50 border-l-4 border-l-amber-500">
            <AlertCircle className="h-4 w-4 text-amber-600" />
            <AlertDescription className="text-amber-900 text-sm">
              <strong className="font-semibold">Setup Required:</strong> Complete your
              organization settings to enable all features.
            </AlertDescription>
          </Alert>
        )}

        {/* Tabs */}
        <Tabs value={activeTab} onValueChange={setActiveTab} className="space-y-6">
          {/* Same underlined tabs as the detail pages (components/detail/DetailTabs). */}
          <TabsList className="flex h-auto w-full justify-start gap-8 overflow-x-auto rounded-none border-b-2 border-border bg-transparent p-0">
            {[
              ["general", "General", Building2],
              ["clients", "Clients", Users],
              ["payments", "Payments", Wallet],
              ["automations", "Automations", Workflow],
              ["integrations", "API Integrations", Plug],
              ["notifications", "Notifications", Bell],
              ["data", "Your data", DatabaseBackup],
            ].map(([value, label, Icon]) => (
              <TabsTrigger
                key={value}
                value={value}
                className="-mb-0.5 inline-flex items-center gap-2 whitespace-nowrap rounded-none border-b-[3px] border-transparent bg-transparent px-1 pb-3 pt-1 text-[15px] font-semibold text-foreground/70 shadow-none transition-colors hover:border-brand-primary/30 hover:text-brand-primary data-[state=active]:border-brand-primary data-[state=active]:bg-transparent data-[state=active]:text-brand-primary data-[state=active]:shadow-none dark:data-[state=active]:border-brand-secondary dark:data-[state=active]:text-brand-secondary"
              >
                <Icon className="h-4 w-4" />
                {label}
              </TabsTrigger>
            ))}
          </TabsList>

          {/* ── General ─────────────────────────────────────────────────────── */}
          <TabsContent value="general">
            <div className="grid gap-4 lg:grid-cols-3 items-stretch">
              {/* Left Column - Organization & Contact */}
              <div className="lg:col-span-2">
                {/* Organization Info Card */}
                <Card className={`h-full ${CARD}`}>
                  <CardHeader className={HEAD}>
                    <div className="flex items-center justify-between">
                      <CardTitle className={TITLE}>
                        <Building2 className="h-4 w-4" />
                        Organization
                      </CardTitle>
                      {settings?.is_configured && (
                        <div className="flex items-center gap-1.5 text-xs text-white/90">
                          <div className="h-2 w-2 rounded-full bg-brand-secondary animate-pulse" />
                          Configured
                        </div>
                      )}
                    </div>
                  </CardHeader>
                  <CardContent className="pt-4 pb-4">
                    <div className="grid gap-x-6 gap-y-3 md:grid-cols-2">
                      {/* Logo + Name */}
                      <div className="md:col-span-2 flex items-start gap-4">
                        {profile?.logo ? (
                          <div className="flex h-12 w-12 items-center justify-center rounded-lg border border-border bg-card p-1.5 shrink-0">
                            <img
                              src={profile.logo}
                              alt="Logo"
                              className="h-full w-full object-contain"
                            />
                          </div>
                        ) : (
                          <Building2 className="shrink-0 h-6 w-6 text-muted-foreground" />
                        )}
                        <div className="flex-1 min-w-0">
                          <h3 className="text-base font-semibold text-foreground truncate">
                            {profile?.organization_name || "—"}
                          </h3>
                          {profile?.trading_name && (
                            <p className="text-xs text-muted-foreground mt-0.5">
                              Trading as {profile.trading_name}
                            </p>
                          )}
                          <div className="flex items-center gap-4 mt-1 text-xs text-muted-foreground">
                            {profile?.city && (
                              <span className="flex items-center gap-1">
                                <span className="h-1 w-1 rounded-full bg-border" />
                                {profile.city}, {profile.country}
                              </span>
                            )}
                            {profile?.registration_number && (
                              <span className="flex items-center gap-1">
                                <span className="h-1 w-1 rounded-full bg-border" />
                                Reg: {profile.registration_number}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>

                      {/* Contact Info */}
                      <div className="space-y-1">
                        <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                          Email
                        </p>
                        <div className="flex items-center gap-2 text-sm text-foreground">
                          <Mail className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                          <span className="truncate">{profile?.primary_email || "—"}</span>
                        </div>
                      </div>

                      <div className="space-y-1">
                        <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                          Phone
                        </p>
                        <div className="flex items-center gap-2 text-sm text-foreground">
                          <Phone className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                          <span>{profile?.primary_phone || "—"}</span>
                        </div>
                      </div>

                      <div className="space-y-1">
                        <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                          Physical Address
                        </p>
                        <p className="text-sm text-foreground">{profile?.physical_address || "—"}</p>
                      </div>

                      {/* Clients enter this code to sign up in the mobile app. */}
                      <div className="space-y-1">
                        <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                          Organization Code
                        </p>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-sm font-semibold tracking-widest text-foreground">
                            {profile?.organization_code || "—"}
                          </span>
                        </div>
                      </div>

                      {/* Email sender identity */}
                      <div className="space-y-1">
                        <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                          Email Sender Name
                        </p>
                        <p className="text-sm text-foreground">
                          {profile?.trading_name?.trim() || profile?.organization_name || "—"}
                        </p>
                      </div>
                      <div className="space-y-1">
                        <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                          Email Sender Address
                        </p>
                        <div className="flex items-center gap-2 text-sm text-foreground">
                          <Mail className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                          <span className="truncate">
                            {profile?.notification_from_email || "system default sender"}
                          </span>
                        </div>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </div>

              {/* Right Column - Quick Info */}
              <div>
                {/* Localization Card */}
                <Card className={`h-full flex flex-col ${CARD}`}>
                  <CardHeader className={HEAD}>
                    <CardTitle className={TITLE}>
                      <Globe className="h-4 w-4" />
                      Localization
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="pt-4 pb-4 space-y-3 flex-1">
                    <div className="space-y-1">
                      <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                        Country
                      </p>
                      <p className="text-sm font-semibold text-foreground">
                        {localization?.country_name || "—"}
                      </p>
                    </div>
                    <div className="space-y-1">
                      <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                        Currency
                      </p>
                      <p className="text-sm font-semibold text-foreground">
                        {localization?.currency_code || "—"}{" "}
                        <span className="text-muted-foreground font-normal">
                          ({localization?.currency_symbol})
                        </span>
                      </p>
                    </div>
                    <div className="space-y-1">
                      <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                        Timezone
                      </p>
                      <p className="text-sm text-foreground">
                        {localization?.timezone ? timezoneLabel(localization.timezone) : "—"}
                      </p>
                    </div>
                    <div className="space-y-1">
                      <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                        Language
                      </p>
                      <p className="text-sm text-foreground">
                        {CLIENT_LANGUAGES.find((l) => l.code === localization?.default_language)?.label || "English"}
                      </p>
                    </div>
                  </CardContent>

                  {/* System Info */}
                  <div className="border-t border-border px-6 py-3">
                    <div className="flex items-center gap-2 text-xs text-muted-foreground">
                      <Clock className="h-3.5 w-3.5 text-muted-foreground" />
                      <span>
                        Updated{" "}
                        {profile?.updated_at
                          ? new Date(profile.updated_at).toLocaleDateString("en-US", {
                              month: "short",
                              day: "numeric",
                              year: "numeric",
                            })
                          : "Never"}
                      </span>
                    </div>
                  </div>
                </Card>
              </div>
            </div>

            {/* Financial Settings — full width below the two-column row */}
            <Card className={`mt-4 ${CARD}`}>
              <CardHeader className={HEAD}>
                <CardTitle className={TITLE}>
                  <Coins className="h-4 w-4" />
                  Financial Configuration
                </CardTitle>
              </CardHeader>
              <CardContent className="pt-4 pb-4">
                <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-5">
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                      Loan Interest
                    </p>
                    <p className="text-sm font-semibold text-foreground">
                      {financial?.default_loan_interest_rate || "0"}%
                    </p>
                    <p className="text-xs text-muted-foreground">per annum</p>
                  </div>
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                      Processing Fee
                    </p>
                    <p className="text-sm font-semibold text-foreground">
                      {!financial?.processing_fee_enabled ? "Off"
                        : financial?.loan_processing_fee_type === "percent"
                        ? `${Number(financial?.loan_processing_fee ?? 0)}%`
                        : `${localization?.currency_symbol || localization?.currency_code || ""} ${Number(financial?.loan_processing_fee ?? 0).toLocaleString()}`}
                    </p>
                    {financial?.processing_fee_enabled && (
                      <p className="text-xs text-muted-foreground">
                        {financial?.loan_processing_fee_type === "percent" ? "of principal per loan" : "flat fee per loan"}
                      </p>
                    )}
                  </div>
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                      Registration / Acquisition Fee
                    </p>
                    <p className="text-sm font-semibold text-foreground">
                      {financial?.registration_fee_enabled
                        ? `${localization?.currency_symbol || localization?.currency_code || ""} ${Number(financial?.membership_registration_fee ?? 0).toLocaleString()}`
                        : "Off"}
                    </p>
                    {financial?.registration_fee_enabled && (
                      <p className="text-xs text-muted-foreground">one-time fee to activate a member</p>
                    )}
                  </div>
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                      Late Payment Penalty
                    </p>
                    <p className="text-sm font-semibold text-foreground">
                      {financial?.late_payment_penalty_type === "flat"
                        ? `${localization?.currency_symbol || localization?.currency_code || ""} ${Number(financial?.late_payment_penalty_rate ?? 0).toLocaleString()}`
                        : `${Number(financial?.late_payment_penalty_rate ?? 0)}%`}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {financial?.late_payment_penalty_type === "flat" ? "flat, per overdue instalment" : "of the overdue instalment"}
                    </p>
                  </div>
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">
                      Grace Period
                    </p>
                    <p className="text-sm font-semibold text-foreground">
                      {financial?.grace_period_enabled ? `${financial?.penalty_grace_period_days || 0} days` : "Off"}
                    </p>
                    {!financial?.grace_period_enabled && financial && (
                      <p className="text-xs text-muted-foreground">overdue from the day after due</p>
                    )}
                  </div>
                </div>

                {/* Second row — loan limits, interest method, legal fee, fiscal year. */}
                <div className="mt-4 grid gap-4 border-t border-border pt-4 sm:grid-cols-3 lg:grid-cols-5">
                  {[
                    {
                      label: "Interest Method",
                      value: financial?.interest_calculation_method === "reducing_balance" ? "Reducing balance" : "Flat rate",
                      hint: "all loan products",
                    },
                    {
                      label: "Legal Fee",
                      value: financial?.legal_fee_enabled ? `${financial?.default_legal_fee_rate || "0"}%` : "Off",
                      hint: financial?.legal_fee_enabled ? "of principal" : null,
                    },
                    {
                      label: "Minimum Loan",
                      value: governance?.min_loan_amount != null ? money(governance.min_loan_amount) : "No minimum",
                    },
                    {
                      label: "Maximum Loan",
                      value: governance?.max_loan_amount != null ? money(governance.max_loan_amount) : "No limit",
                    },
                    {
                      label: "Fiscal Year Starts",
                      value: MONTHS[(financial?.fiscal_year_start_month || 1) - 1],
                    },
                  ].map(({ label, value, hint }) => (
                    <div key={label} className="space-y-1">
                      <p className="text-xs font-medium text-muted-foreground capitalize tracking-wide">{label}</p>
                      <p className="text-sm font-semibold text-foreground">{value}</p>
                      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          </TabsContent>

          {/* ── Your data ───────────────────────────────────────────────────── */}
          <TabsContent value="data">
            <DataExportCard />
          </TabsContent>

          {/* ── Clients ─────────────────────────────────────────────────────── */}
          <TabsContent value="clients">
            <div className="space-y-6">
              <ClientRegistrationCard />
              <GuarantorDetailsCard />
              <AccountTypesCard />
            </div>
          </TabsContent>

          {/* ── Payments ────────────────────────────────────────────────────── */}
          <TabsContent value="payments">
            <PaymentAccountsCard />
          </TabsContent>

          {/* ── Automations ─────────────────────────────────────────────────── */}
          <TabsContent value="automations">
            <AutomationsPage />
          </TabsContent>

          {/* ── API Integrations ────────────────────────────────────────────── */}
          <TabsContent value="integrations">
            <Integrations embedded />
          </TabsContent>

          {/* ── Notifications ───────────────────────────────────────────────── */}
          <TabsContent value="notifications">
            <div className="space-y-6">

              {/* Every notification below is ANDed against these two — turning
                  a channel off here suppresses it everywhere, regardless of
                  that event's own toggle. */}
              <div className="flex items-center justify-between gap-4 rounded-lg border border-border bg-card px-4 py-3 max-w-2xl">
                <div className="flex items-center gap-2 text-sm text-foreground">
                  <Bell className="h-4 w-4 text-brand-primary shrink-0" />
                  <span>All notifications for this organization</span>
                </div>
                <div className="flex items-center gap-4 shrink-0">
                  <label className="flex items-center gap-1.5 cursor-pointer select-none">
                    <Mail className="h-3.5 w-3.5 text-muted-foreground" />
                    <span className="text-xs font-medium text-muted-foreground">Email</span>
                    <Switch
                      checked={!!notifications?.email_enabled}
                      onCheckedChange={() => toggleMasterChannel("email_enabled")}
                    />
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer select-none">
                    <MessageSquare className="h-3.5 w-3.5 text-muted-foreground" />
                    <span className="text-xs font-medium text-muted-foreground">SMS</span>
                    <Switch
                      checked={!!notifications?.sms_enabled}
                      onCheckedChange={() => toggleMasterChannel("sms_enabled")}
                    />
                  </label>
                </div>
              </div>

              <NotificationEventSettings />
            </div>
          </TabsContent>
        </Tabs>
      </div>

      {modalOpen && (
        <OrganizationSettingsModal
          open={modalOpen}
          onClose={() => setModalOpen(false)}
          existingSettings={settings}
          refresh={loadSettings}
        />
      )}
    </div>
  );
};

export default OrganizationSettingsPage;
