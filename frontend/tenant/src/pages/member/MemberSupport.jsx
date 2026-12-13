import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Phone, Mail, ChevronDown, ChevronRight, Building2 } from "lucide-react";
import { useAuth } from "@/hooks/auth/useAuth";
import { useFeatures } from "@/contexts/features/FeaturesContext";
import MemberPortalService from "@/services/api/MemberPortalService";

const PLAY_STORE_URL = "https://play.google.com/store/apps/details?id=com.lendpoint.mobile";

const faqs = [
  { q: "How is my loan limit calculated?", a: "Your loan limit is based on your credit score and repayment history. Consistent, on-time repayments can increase your limit over time." },
  { q: "What happens if I miss a repayment?", a: "A late payment penalty may apply after the grace period. Contact your lender as soon as possible if you're unable to pay on time." },
  { q: "Why was my loan application not approved?", a: "Your lender reviews every application. If yours wasn't approved, contact them using the details above to find out why and what you can do next." },
];

// Step-by-step guides for what this portal actually does. Each one only shows
// when the lender has that part switched on, so a client never follows steps
// to a page they can't open.
function buildGuides({ orgName, canApply, hasApp, hasLoans }) {
  const guides = [];
  if (canApply) {
    guides.push({
      title: "How to apply for a loan",
      steps: [
        "Open Apply for a Loan in the menu.",
        "Choose the loan you want. Your loan limit is shown at the top.",
        "Enter the amount (and the repayment period, if the loan lets you choose).",
        "Check the summary and submit.",
        `Your application shows under My Loans as Pending while ${orgName} reviews it. You'll get an SMS when it's approved.`,
      ],
      action: { label: "Apply for a loan", to: "/member/apply" },
    });
  }
  if (hasLoans) {
    guides.push({
      title: "How to repay your loan",
      steps: hasApp
        ? [
            "Download the mobile app and sign in with your phone number and password.",
            "Open your loan and tap Repay.",
            "Enter the amount. A payment prompt appears on your registered phone.",
            "Enter your mobile money PIN to confirm. The payment shows on your loan within a few minutes.",
            `You can also pay to ${orgName}'s mobile money or bank account. Ask them for the number and account reference to use.`,
          ]
        : [
            `Pay to ${orgName}'s mobile money or bank account. Ask them for the number and account reference to use.`,
            "Keep the payment confirmation message.",
            "The payment shows under My Loans once it's received.",
          ],
      action: hasApp ? { label: "Get the app", href: PLAY_STORE_URL } : null,
    });
    guides.push({
      title: "How to check your loan balance",
      steps: [
        "Open My Loans in the menu.",
        "Each loan shows the amount borrowed, what you've paid and what's left.",
        "Your Dashboard shows your total outstanding balance at a glance.",
      ],
      action: { label: "Go to My Loans", to: "/member/loans" },
    });
  }
  guides.push(
    {
      title: "How to get your statement",
      steps: [
        "Open Statement in the menu.",
        "Pick the dates you want.",
        "Tap Print. To keep a copy, choose Save as PDF in the print window.",
      ],
      action: { label: "Open Statement", to: "/member/statement" },
    },
    {
      title: "How to change your password",
      steps: [
        "Open My Profile from the menu under your name.",
        "Enter your current password and your new one, then save.",
        "Forgot your password? On the sign-in page, tap Forgot password? and follow the steps.",
      ],
      action: { label: "Open My Profile", to: "/member/profile" },
    },
    {
      title: "How to update your phone number or details",
      steps: [
        `For your security, only ${orgName} can change your phone number, ID or name.`,
        "Call or email them using the details above, or visit their office with your ID.",
      ],
      action: null,
    },
  );
  return guides;
}

function Accordion({ items, renderBody }) {
  const [open, setOpen] = useState(null);
  return (
    <Card className="border-border bg-card shadow-sm">
      <CardContent className="p-0">
        {items.map((item, i) => (
          <div key={item.title} className={i < items.length - 1 ? "border-b border-border" : ""}>
            <button
              onClick={() => setOpen(open === i ? null : i)}
              className="w-full flex items-center justify-between px-6 py-4 text-left hover:bg-accent transition-colors"
            >
              <span className="text-sm font-semibold text-foreground pr-4">{item.title}</span>
              {open === i
                ? <ChevronDown className="h-4 w-4 text-brand-primary dark:text-brand-secondary flex-shrink-0" />
                : <ChevronRight className="h-4 w-4 text-muted-foreground flex-shrink-0" />}
            </button>
            {open === i && <div className="px-6 pb-4">{renderBody(item)}</div>}
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

export default function MemberSupportPage() {
  const { user } = useAuth();
  const { isFeatureEnabled } = useFeatures();
  const navigate = useNavigate();

  // The institution's own support desk (Settings → Organization), never LendPoint's.
  const orgName = user?.organization_name || "your lender";
  const phone = user?.organization_support_phone;
  const email = user?.organization_support_email;

  const hasLoans = isFeatureEnabled("loans");
  const hasApp = isFeatureEnabled("mobile_app");
  // Online applications can be switched off by the lender (Governance), so ask
  // the apply endpoint rather than assume — no guide to a closed page.
  const [canApply, setCanApply] = useState(false);
  useEffect(() => {
    if (!hasLoans) return;
    MemberPortalService.getApplyOptions()
      .then((res) => setCanApply(res?.applications_open !== false))
      .catch(() => setCanApply(false));
  }, [hasLoans]);

  const guides = buildGuides({ orgName, canApply, hasApp, hasLoans });

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      <div className="max-w-5xl mx-auto space-y-6">

        {/* Header */}
        <div className="border-b border-border pb-5 flex items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-brand-primary dark:text-brand-secondary mb-1">Client Portal</p>
            <h1 className="text-2xl font-bold text-foreground">Support</h1>
            <p className="text-sm text-muted-foreground mt-0.5">Step-by-step guides, or reach {orgName} directly</p>
          </div>
          {email && (
            <Button asChild className="bg-brand-primary hover:bg-brand-primary/90 text-white gap-2">
              <a href={`mailto:${email}`}>
                <Mail className="h-4 w-4" />
                Email us
              </a>
            </Button>
          )}
        </div>

        {/* Contact */}
        <div>
          <h2 className="text-sm font-bold text-muted-foreground uppercase tracking-wide mb-3">Contact {orgName}</h2>
          <Card className="border-border bg-card shadow-sm">
            <CardContent className="p-5">
              {phone || email ? (
                <div className="grid sm:grid-cols-2 gap-4">
                  {phone && (
                    <a href={`tel:${phone}`} className="flex items-start gap-3 group">
                      <Phone className="h-4 w-4 mt-0.5 text-brand-primary dark:text-brand-secondary" />
                      <div>
                        <p className="text-xs font-semibold text-muted-foreground uppercase">Phone</p>
                        <p className="text-sm font-semibold text-foreground mt-0.5 group-hover:text-brand-primary">{phone}</p>
                      </div>
                    </a>
                  )}
                  {email && (
                    <a href={`mailto:${email}`} className="flex items-start gap-3 group min-w-0">
                      <Mail className="h-4 w-4 mt-0.5 text-brand-primary dark:text-brand-secondary" />
                      <div className="min-w-0">
                        <p className="text-xs font-semibold text-muted-foreground uppercase">Email</p>
                        <p className="text-sm font-semibold text-foreground mt-0.5 break-all group-hover:text-brand-primary">{email}</p>
                      </div>
                    </a>
                  )}
                </div>
              ) : (
                <div className="flex items-start gap-3">
                  <Building2 className="h-4 w-4 mt-0.5 text-brand-primary dark:text-brand-secondary" />
                  <p className="text-sm text-muted-foreground">
                    Please contact {orgName} at their office for help with your account.
                  </p>
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        {/* How-to guides */}
        <div>
          <h2 className="text-sm font-bold text-muted-foreground uppercase tracking-wide mb-3">How-to Guides</h2>
          <Accordion
            items={guides}
            renderBody={(guide) => (
              <>
                <ol className="list-decimal pl-5 space-y-1.5 text-sm text-muted-foreground leading-relaxed">
                  {guide.steps.map((step) => <li key={step}>{step}</li>)}
                </ol>
                {guide.action && (
                  guide.action.href ? (
                    <Button asChild size="sm" className="mt-3 bg-brand-primary hover:bg-brand-primary/90 text-white">
                      <a href={guide.action.href} target="_blank" rel="noopener noreferrer">{guide.action.label}</a>
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      className="mt-3 bg-brand-primary hover:bg-brand-primary/90 text-white"
                      onClick={() => navigate(guide.action.to)}
                    >
                      {guide.action.label}
                    </Button>
                  )
                )}
              </>
            )}
          />
        </div>

        {/* FAQ */}
        <div>
          <h2 className="text-sm font-bold text-muted-foreground uppercase tracking-wide mb-3">Frequently Asked Questions</h2>
          <Accordion
            items={faqs.map((f) => ({ title: f.q, a: f.a }))}
            renderBody={(faq) => <p className="text-sm text-muted-foreground leading-relaxed">{faq.a}</p>}
          />
        </div>

      </div>
    </div>
  );
}
