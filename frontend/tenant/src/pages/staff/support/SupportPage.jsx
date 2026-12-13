import { apiErrorMessage } from "@/utils/apiError";
import React, { useState, useEffect } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Separator } from "@/components/ui/separator";
import {
  HelpCircle, MessageSquare, Send, CheckCircle2, Clock,
  Mail, Phone, Book, FileQuestion, ChevronRight,
  ExternalLink, AlertCircle, Loader2,
} from "lucide-react";
import { cn } from "@/lib/utils";
import SupportService from "@/services/api/support.service";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Link } from "react-router-dom";
import { usePermissions } from "@/hooks/permissions/usePermissions";

// LendPoint's own support desk — this page is for the lender's staff.
const SUPPORT_PHONE = "+254799043853";
const SUPPORT_EMAIL = "info@briliotechnologies.com";
const SETUP_VIDEO = "https://www.youtube.com/watch?v=4xNkNdIq62Y";

const SupportPage = () => {
  const { hasRole } = usePermissions();
  const { countryCode } = useLocalization();
  const [tickets, setTickets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [toast, setToast] = useState(null);

  const [formData, setFormData] = useState({
    name: "",
    email: "",
    subject: "",
    category: "general",
    priority: "medium",
    description: "",
  });

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 10000 : 3000);
  };

  const loadTickets = async () => {
    setLoading(true);
    try {
      const data = await SupportService.getTickets();
      setTickets(data);
    } catch (err) {
      showToast("error", apiErrorMessage(err, "Failed to load support tickets"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTickets();
  }, []);

  const handleChange = (field) => (e) =>
    setFormData((prev) => ({ ...prev, [field]: e.target.value }));

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      await SupportService.createTicket(formData);
      showToast("success", "Ticket submitted! Our team will be in touch shortly.");
      setFormData({ name: "", email: "", subject: "", category: "general", priority: "medium", description: "" });
      setShowForm(false);
      loadTickets();
    } catch (err) {
      const data = err?.response?.data;
      let msg = "Failed to submit ticket. Please try again.";
      if (data) {
        if (data.detail) {
          msg = data.detail;
        } else {
          const fieldErrors = Object.entries(data)
            .map(([field, errs]) => `${field}: ${Array.isArray(errs) ? errs.join(" ") : errs}`)
            .join(" | ");
          if (fieldErrors) msg = fieldErrors;
        }
      }
      showToast("error", msg);
    } finally {
      setSubmitting(false);
    }
  };

  const getStatusBadge = (status) => {
    const config = {
      open:     { label: "Open",     className: "bg-blue-100 text-blue-700 border-blue-200",           icon: Clock },
      pending:  { label: "Pending",  className: "bg-amber-100 text-amber-700 border-amber-200",         icon: Clock },
      resolved: { label: "Resolved", className: "bg-brand-primary/10 text-brand-primary border-brand-primary/20", icon: CheckCircle2 },
      closed:   { label: "Closed",   className: "bg-muted text-muted-foreground border-border",         icon: CheckCircle2 },
    };
    const { label, className, icon: Icon } = config[status] || config.open;
    return (
      <Badge className={cn("gap-1.5", className)}>
        <Icon className="h-3 w-3" />
        {label}
      </Badge>
    );
  };

  const getPriorityBadge = (priority) => {
    const colors = {
      high:   "bg-red-100 text-red-700 border-red-200",
      medium: "bg-amber-100 text-amber-700 border-amber-200",
      low:    "bg-muted text-muted-foreground border-border",
    };
    return <Badge className={cn("capitalize", colors[priority])}>{priority}</Badge>;
  };

  // In-app pages open here; "href" ones open in a new tab. M-Pesa setup
  // is admin-only, so other staff don't get a link that bounces them.
  const faqItems = [
    { question: "How do I add new clients?", category: "Clients", to: "/members/add" },
    ...(hasRole("business_admin") && countryCode === "KE"
      ? [{ question: "How to configure M-Pesa integration?", category: "Integrations", to: "/integrations/mpesa-config" }]
      : []),
    { question: "Watch the setup walkthrough", category: "Video", href: SETUP_VIDEO },
  ];

  const quickActions = [
    { icon: Book,          title: "Setup Guide",    description: "Step-by-step video on setting up your workspace", action: "Watch Video",       href: SETUP_VIDEO },
    { icon: MessageSquare, title: "WhatsApp Chat",  description: "Chat with our support team",                     action: "Start Chat",        href: `https://wa.me/${SUPPORT_PHONE.replace("+", "")}` },
    { icon: Mail,          title: "Email Support",  description: SUPPORT_EMAIL,                                     action: "Send Email",        href: `mailto:${SUPPORT_EMAIL}` },
  ];

  const selectClass =
    "flex h-10 w-full rounded-md border border-border bg-card px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand-primary/40";

  return (
    <div className="min-h-screen bg-background">
      {/* Toast */}
      {toast && (
        <div className="fixed top-4 right-4 z-[100] animate-in slide-in-from-top-2">
          <Alert className={cn(
            "flex items-center gap-3 shadow-lg border-l-4",
            toast.type === "success" ? "border-l-brand-primary bg-card" : "border-l-red-500 bg-card"
          )}>
            {toast.type === "success"
              ? <CheckCircle2 className="h-5 w-5 text-brand-primary" />
              : <AlertCircle className="h-5 w-5 text-red-600" />}
            <AlertDescription>{toast.message}</AlertDescription>
          </Alert>
        </div>
      )}

      <div className="max-w-7xl mx-auto p-6 space-y-6">
        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <HelpCircle className="h-6 w-6 text-white" />
            <div>
              <h1 className="text-2xl font-bold text-foreground tracking-tight">Help & Support</h1>
              <p className="text-sm text-muted-foreground mt-0.5">Get help and manage support tickets</p>
            </div>
          </div>
          <Button
            onClick={() => setShowForm(!showForm)}
            className="bg-brand-primary text-white hover:bg-brand-primary/90 font-semibold"
          >
            <MessageSquare className="h-4 w-4 mr-2" />
            New Ticket
          </Button>
        </div>

        {/* Quick Actions */}
        <div className="grid gap-4 md:grid-cols-3">
          {quickActions.map((action, i) => {
            const Icon = action.icon;
            return (
              <a key={i} href={action.href} target={action.href.startsWith("mailto:") ? undefined : "_blank"} rel="noopener noreferrer" className="block h-full">
              <Card className="h-full flex flex-col border-border shadow-sm hover:shadow-md transition-all cursor-pointer group">
                <CardContent className="pt-6 flex flex-col flex-1">
                  <Icon className="h-7 w-7 mb-3 text-brand-primary dark:text-brand-secondary" />
                  <h3 className="font-semibold text-foreground mb-1">{action.title}</h3>
                  <p className="text-sm text-muted-foreground mb-3 flex-1">{action.description}</p>
                  <span className="self-start inline-flex items-center gap-1 text-sm text-brand-primary dark:text-brand-secondary font-medium">
                    {action.action}
                    <ChevronRight className="h-4 w-4 group-hover:translate-x-1 transition-transform" />
                  </span>
                </CardContent>
              </Card>
              </a>
            );
          })}
        </div>

        {/* New Ticket Form */}
        {showForm && (
          <Card className="border-brand-primary/20 shadow-sm">
            <CardHeader>
              <CardTitle className="text-base font-semibold flex items-center gap-2">
                <MessageSquare className="h-5 w-5 text-brand-primary" />
                Create Support Ticket
              </CardTitle>
            </CardHeader>
            <Separator />
            <CardContent className="pt-6">
              <form onSubmit={handleSubmit} className="space-y-4">
                {/* Name + Email */}
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="space-y-2">
                    <Label htmlFor="name">Full Name *</Label>
                    <Input
                      id="name"
                      placeholder="Jane Doe"
                      value={formData.name}
                      onChange={handleChange("name")}
                      required
                    />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="email">Email Address *</Label>
                    <Input
                      id="email"
                      type="email"
                      placeholder="jane@example.com"
                      value={formData.email}
                      onChange={handleChange("email")}
                      required
                    />
                  </div>
                </div>

                {/* Subject + Category */}
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="space-y-2">
                    <Label htmlFor="subject">Subject *</Label>
                    <Input
                      id="subject"
                      placeholder="Brief description of your issue"
                      value={formData.subject}
                      onChange={handleChange("subject")}
                      required
                      minLength={5}
                    />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="category">Category</Label>
                    <select
                      id="category"
                      className={selectClass}
                      value={formData.category}
                      onChange={handleChange("category")}
                    >
                      <option value="general">General</option>
                      <option value="technical">Technical</option>
                      <option value="billing">Billing</option>
                      <option value="feature">Feature Request</option>
                    </select>
                  </div>
                </div>

                {/* Priority */}
                <div className="space-y-2">
                  <Label htmlFor="priority">Priority</Label>
                  <select
                    id="priority"
                    className={selectClass}
                    value={formData.priority}
                    onChange={handleChange("priority")}
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                  </select>
                </div>

                {/* Description */}
                <div className="space-y-2">
                  <Label htmlFor="description">Description *</Label>
                  <Textarea
                    id="description"
                    placeholder="Provide detailed information about your issue..."
                    rows={5}
                    value={formData.description}
                    onChange={handleChange("description")}
                    required
                    minLength={10}
                  />
                </div>

                <div className="flex gap-3 pt-2">
                  <Button
                    type="submit"
                    disabled={submitting}
                    className="bg-brand-primary hover:bg-brand-primary/90"
                  >
                    {submitting ? (
                      <><Loader2 className="h-4 w-4 mr-2 animate-spin" />Submitting...</>
                    ) : (
                      <><Send className="h-4 w-4 mr-2" />Submit Ticket</>
                    )}
                  </Button>
                  <Button type="button" variant="outline" onClick={() => setShowForm(false)}>
                    Cancel
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>
        )}

        <div className="grid gap-6 lg:grid-cols-3">
          {/* Tickets list */}
          <div className="lg:col-span-2">
            <Card className="h-full flex flex-col border-border shadow-sm">
              <CardHeader>
                <CardTitle className="text-base font-semibold flex items-center gap-2">
                  <FileQuestion className="h-5 w-5 text-brand-primary" />
                  My Tickets
                </CardTitle>
              </CardHeader>
              <Separator />
              <CardContent className="p-0 flex-1 flex flex-col">
                {loading ? (
                  <div className="flex flex-1 items-center justify-center py-12">
                    <Loader2 className="h-6 w-6 animate-spin text-brand-primary" />
                  </div>
                ) : tickets.length === 0 ? (
                  <div className="flex flex-1 flex-col items-center justify-center py-12 px-4">
                    <FileQuestion className="h-10 w-10 text-muted-foreground mb-4" />
                    <p className="text-muted-foreground text-sm font-medium">No support tickets yet</p>
                    <p className="text-muted-foreground text-xs mt-1">Click "New Ticket" to get help</p>
                  </div>
                ) : (
                  <div className="divide-y divide-border">
                    {tickets.map((ticket) => (
                      <div
                        key={ticket.id}
                        className="p-4 hover:bg-accent transition-colors cursor-pointer"
                      >
                        <div className="flex items-start justify-between mb-2">
                          <div className="flex-1">
                            <h3 className="font-semibold text-foreground mb-1">{ticket.subject}</h3>
                            <div className="flex items-center gap-3 text-xs text-muted-foreground">
                              <span className="font-mono">{ticket.ticket_number}</span>
                              <span>•</span>
                              <span className="capitalize">{ticket.category}</span>
                              <span>•</span>
                              <span>Created {new Date(ticket.created_at).toLocaleDateString()}</span>
                            </div>
                          </div>
                          <div className="flex items-center gap-2 ml-4">
                            {getPriorityBadge(ticket.priority)}
                            {getStatusBadge(ticket.status)}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Sidebar */}
          <div className="space-y-6">
            <Card className="border-border shadow-sm">
              <CardHeader>
                <CardTitle className="text-base font-semibold flex items-center gap-2">
                  <Book className="h-5 w-5 text-brand-primary" />
                  Quick Links
                </CardTitle>
              </CardHeader>
              <Separator />
              <CardContent className="pt-4 space-y-2">
                {faqItems.map((item, i) => {
                  const Tag = item.to ? Link : "a";
                  const linkProps = item.to ? { to: item.to } : { href: item.href, target: "_blank", rel: "noopener noreferrer" };
                  return (
                  <Tag
                    key={i}
                    {...linkProps}
                    className="block w-full text-left p-3 rounded-lg hover:bg-accent transition-colors group"
                  >
                    <p className="text-sm font-medium text-foreground mb-1 group-hover:text-brand-primary">
                      {item.question}
                    </p>
                    <div className="flex items-center justify-between">
                      <span className="text-xs text-muted-foreground">{item.category}</span>
                      {item.href
                        ? <ExternalLink className="h-3 w-3 text-muted-foreground group-hover:text-brand-primary" />
                        : <ChevronRight className="h-3 w-3 text-muted-foreground group-hover:text-brand-primary" />}
                    </div>
                  </Tag>
                  );
                })}
              </CardContent>
            </Card>

            <Card className="border-border shadow-sm bg-brand-primary/5">
              <CardContent className="pt-6 space-y-4">
                <div className="flex items-start gap-3">
                  <Phone className="h-6 w-6 text-brand-primary shrink-0 mt-0.5" />
                  <div>
                    <p className="text-sm font-medium text-foreground mb-1">Need urgent help?</p>
                    <p className="text-sm text-muted-foreground mb-3">Call our support line</p>
                    <a href={`tel:${SUPPORT_PHONE}`} className="text-lg font-bold text-brand-primary hover:underline">{SUPPORT_PHONE}</a>
                    <p className="text-xs text-muted-foreground mt-1">Mon–Fri, 8am–6pm EAT</p>
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        </div>
      </div>
    </div>
  );
};

export default SupportPage;