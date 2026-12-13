import React from "react";
import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";

// Integrations live inside Organization Settings → API Integrations. Each
// config page links back to the sub-tab it was opened from.
export const integrationsHref = (section = "payments") =>
  `/settings?tab=integrations&section=${section}`;

const BackToIntegrations = ({ section = "payments" }) => (
  <Link
    to={integrationsHref(section)}
    className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground transition-colors hover:text-brand-primary dark:hover:text-brand-secondary"
  >
    <ArrowLeft className="h-4 w-4" />
    Back to integrations
  </Link>
);

export default BackToIntegrations;
