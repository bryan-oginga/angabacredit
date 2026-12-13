import React, { useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  CreditCard,
  MessageSquare,
  MessageCircle,
  Building2,
  Phone,
  Settings,
  ArrowRight,
  Check,
  Lock,
  CheckCircle2,
  AlertTriangle,
  AlertCircle,
  Clock,
  KeyRound,
  Wallet,
  FileSearch,
  SmartphoneNfc,
  BadgeCheck,
  Plus,
  Star,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useNavigate, useSearchParams } from "react-router-dom";
import IntegrationsService from "@/services/api/IntegrationsService";
import CrbConfig from "./CrbConfig";
import PaymentProviderDialog from "./PaymentProviderDialog";
import { useLocalization } from "@/contexts/localization/LocalizationContext";

const STATUS_BADGES = {
  active: {
    label: "Active",
    icon: CheckCircle2,
    className: "bg-brand-primary text-white",
  },
  inactive: {
    label: "Inactive",
    icon: AlertTriangle,
    className: "bg-amber-100 text-amber-700",
  },
  not_configured: {
    label: "Not configured",
    icon: AlertCircle,
    className: "px-0 text-brand-primary dark:text-brand-secondary",
  },
  not_available: {
    label: "Not available yet",
    icon: Clock,
    className: "bg-muted text-muted-foreground",
  },
};

const resolveStatusKey = (status) => {
  if (!status) return null;
  if (status.available === false) return "not_available";
  if (status.configured && status.active) return "active";
  if (status.configured && !status.active) return "inactive";
  return "not_configured";
};

const StatusBadge = ({ status }) => {
  const key = resolveStatusKey(status);
  if (!key) return null;
  // Configured and on: just a filled verified tick, no pill or text.
  if (key === "active") {
    return (
      <BadgeCheck
        className="h-4 w-4 shrink-0 fill-brand-primary text-white dark:fill-brand-secondary"
        aria-label="Configured" title="Configured"
      />
    );
  }
  const { label, icon: Icon, className } = STATUS_BADGES[key];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full text-[10px] font-semibold px-2 py-0.5 shrink-0",
        className
      )}
    >
      <Icon className="h-3 w-3" />
      {label}
    </span>
  );
};

const Integrations = ({ embedded = false }) => {
  const navigate = useNavigate();
  // Sub-tab lives in the URL (?section=) so "Back to integrations" lands on it.
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get("section") || "payments";
  const setActiveTab = (section) => {
    const next = new URLSearchParams(searchParams);
    next.set("section", section);
    setSearchParams(next, { replace: true });
  };
  const [status, setStatus] = useState(null);
  const [reload, setReload] = useState(0);
  const [providerDialog, setProviderDialog] = useState(null);   // null | "new" | provider row
  const { countryCode } = useLocalization();

  useEffect(() => {
    let cancelled = false;
    IntegrationsService.getStatus()
      .then((data) => {
        if (!cancelled) setStatus(data);
      })
      .catch(() => {
        if (!cancelled) setStatus(null);
      });
    return () => {
      cancelled = true;
    };
  }, [reload]);

  const integrationSections = {
    payments: {
      title: "Payments",
      icon: CreditCard,
      items: [
        {
          id: "mpesa",
          kenyaOnly: true,
          title: "M-Pesa",
          description: "Daraja paybills and Buy Goods tills",
          icon: SmartphoneNfc,
          route: "/integrations/mpesa-config",
          features: ["Paybill & till collections", "STK Push", "B2C Payments", "Status Check"],
        },
        {
          id: "bank",
          kenyaOnly: true,
          title: "Bank Integration",
          description: "Automatic bank feeds: repayments in, loan payouts out (Equity, Absa)",
          icon: Building2,
          route: "/integrations/bank-config",
          features: ["Paybill repayments", "Auto-posting to loans", "Loan payouts", "Unmatched to Reconciliation"],
        },
        {
          id: "kopokopo",
          kenyaOnly: true,
          // Added from "Add payment provider"; a card only once it's set up.
          onlyWhenConnected: true,
          title: "Kopo Kopo",
          description: "M-Pesa till, repayment prompts and payouts through Kopo Kopo",
          icon: Wallet,
          route: "/integrations/kopokopo",
          features: ["Till repayments", "STK Push", "Loan payouts", "School & supplier paybills"],
        },
      ],
    },
    credit: {
      title: "Credit bureaus",
      icon: FileSearch,
      // Bureaus are listed straight in the tab; clicking one opens its detail.
      render: () => <CrbConfig embedded />,
      items: [],
    },
    channels: {
      title: "Channels",
      icon: MessageSquare,
      items: [
        {
          id: "sms",
          title: "SMS Gateway",
          description: "SMS notifications and campaigns",
          icon: MessageSquare,
          route: "/integrations/sms-config",
          features: ["Bulk SMS", "Delivery Reports", "Two-way", "Templates"],
        },
        {
          id: "ussd",
          title: "USSD",
          description: "USSD menu and sessions",
          icon: Phone,
          route: "/integrations/ussd-config",
          features: ["Menu Builder", "Sessions", "Analytics", "Multi-lang"],
        },
        {
          id: "whatsapp",
          title: "WhatsApp",
          description: "WhatsApp Business messaging",
          icon: MessageCircle,
          comingSoon: true,
          features: ["Reminders", "Receipts", "Approved templates", "Opt-out handling"],
        },
      ],
    },
    developers: {
      title: "Developers",
      icon: KeyRound,
      items: [
        {
          id: "partner_api",
          title: "API & Webhooks",
          description: "API keys, webhooks and request log",
          icon: KeyRound,
          route: "/integrations/api",
          features: ["Register clients", "Loan applications", "Post repayments", "Signed webhooks"],
        },
      ],
    },
  };

  // Payments: M-Pesa (Daraja), Equity and Kopo Kopo are Kenyan, so other
  // countries only see them once set up; the lender's own providers (MTN MoMo,
  // Airtel Money…) follow as cards.
  const visibleItems = (key, items) => {
    if (key !== "payments") return [...items];
    const connected = (i) => resolveStatusKey(status?.[i.id]) === "active";
    const kenyan = items.filter((i) => (i.onlyWhenConnected ? connected(i) : countryCode === "KE" || connected(i)));
    const providers = (status?.payment_providers ?? []).map((p) => ({
      id: `provider-${p.id}`,
      provider: true,
      title: p.name,
      description: p.instructions,
      isPrimary: p.is_primary,
      onClick: () => setProviderDialog(p),
    }));
    return [...kenyan, ...providers];
  };

  const IntegrationCard = ({ item }) => {
    const itemStatus = status?.[item.id] ?? null;

    return (
      <Card
        className={cn(
          "group border-border hover:border-brand-primary transition-all cursor-pointer hover:shadow-md relative overflow-hidden",
          item.comingSoon && "opacity-60 cursor-not-allowed"
        )}
        onClick={() => !item.comingSoon && (item.onClick ? item.onClick() : navigate(item.route))}
      >
        {item.comingSoon && (
          <div className="absolute top-3 right-3 z-10">
            <span className="bg-brand-primary text-white text-[10px] font-bold px-2 py-0.5 rounded-full">
              SOON
            </span>
          </div>
        )}

        <CardHeader className="p-4">
          <div className="flex items-start justify-between">
            <div className="flex items-start gap-3 flex-1">
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <CardTitle className="truncate text-sm font-semibold text-foreground">
                    {item.title}
                  </CardTitle>
                  {item.isPrimary && (
                    <Star className="h-3.5 w-3.5 shrink-0 fill-brand-primary text-brand-primary dark:fill-brand-secondary dark:text-brand-secondary"
                      aria-label="Used in client reminders" title="Used in client reminders" />
                  )}
                  {!item.comingSoon && !item.provider && <StatusBadge status={itemStatus} />}
                </div>
                <p className="line-clamp-2 text-xs text-muted-foreground">
                  {item.description}
                </p>
              </div>
            </div>
            {!item.comingSoon && (
              <ArrowRight className="h-4 w-4 text-muted-foreground group-hover:text-brand-primary group-hover:translate-x-0.5 transition-all shrink-0 mt-0.5" />
            )}
          </div>
        </CardHeader>

      </Card>
    );
  };

  const content = (
      <div className={embedded ? "space-y-6" : "max-w-7xl mx-auto p-6 space-y-6"}>
        {/* Header — skipped when embedded in Organization Settings, which
            already has its own page header directly above this tab. */}
        {!embedded && (
          <div className="flex items-center justify-between">
            <div className="space-y-1">
              <div className="flex items-center gap-3">
                <Settings className="h-6 w-6 text-white" />
                <div>
                  <h1 className="text-2xl font-bold text-foreground tracking-tight">
                    Integrations
                  </h1>
                  <p className="text-sm text-muted-foreground mt-0.5">
                    Payment gateways, channels & services
                  </p>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Tabs */}
        <Tabs value={activeTab} onValueChange={setActiveTab} className="space-y-6">
          {/* Underlined like the settings tabs above, one size smaller so the two levels read apart. */}
          <TabsList className="flex h-auto w-full justify-start gap-6 overflow-x-auto rounded-none border-b border-border bg-transparent p-0">
            {Object.entries(integrationSections).map(([key, section]) => {
              const Icon = section.icon;
              return (
                <TabsTrigger
                  key={key}
                  value={key}
                  className="-mb-px inline-flex items-center gap-1.5 whitespace-nowrap rounded-none border-b-2 border-transparent bg-transparent px-0.5 pb-2.5 pt-1 text-sm font-semibold text-muted-foreground shadow-none transition-colors hover:text-brand-primary data-[state=active]:border-brand-primary data-[state=active]:bg-transparent data-[state=active]:text-brand-primary data-[state=active]:shadow-none dark:data-[state=active]:border-brand-secondary dark:data-[state=active]:text-brand-secondary"
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span>{section.title}</span>
                </TabsTrigger>
              );
            })}
          </TabsList>

          {Object.entries(integrationSections).map(([key, section]) => {
            return (
              <TabsContent key={key} value={key} className="space-y-6 mt-6">
                {section.render ? section.render() : (
                  <div className={cn("grid gap-3 sm:grid-cols-2", key === "payments" ? "lg:grid-cols-3" : "lg:grid-cols-4")}>
                    {/* Live cards first, "coming soon" ones last. */}
                    {visibleItems(key, section.items).sort((a, b) => Number(!!a.comingSoon) - Number(!!b.comingSoon)).map((item) => (
                      <IntegrationCard key={item.id} item={item} />
                    ))}
                    {key === "payments" && (
                      <button type="button" onClick={() => setProviderDialog("new")}
                        className="flex min-h-[76px] items-center justify-center gap-2 rounded-xl border border-dashed border-border text-sm font-medium text-muted-foreground transition-colors hover:border-brand-primary hover:text-brand-primary">
                        <Plus className="h-4 w-4" /> Add payment provider
                      </button>
                    )}
                  </div>
                )}

                {/* Security Notice */}
                <Card className="border-brand-primary/20 bg-brand-primary/5">
                  <CardContent className="pt-4 pb-4">
                    <div className="flex items-center gap-3">
                      <Lock className="h-4 w-4 text-brand-primary" />
                      <div className="flex-1">
                        <p className="text-sm text-foreground">
                          <strong className="font-semibold text-brand-primary">Secure:</strong>{" "}
                          All credentials are encrypted with AES-256 before storage
                        </p>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </TabsContent>
            );
          })}
        </Tabs>
      </div>
  );

  const page = (
    <>
      {content}
      <PaymentProviderDialog
        open={!!providerDialog}
        existing={providerDialog && providerDialog !== "new" ? providerDialog : null}
        onClose={() => setProviderDialog(null)}
        onSaved={() => setReload((n) => n + 1)}
      />
    </>
  );

  if (embedded) return page;

  return <div className="min-h-screen bg-background">{page}</div>;
};

export default Integrations;