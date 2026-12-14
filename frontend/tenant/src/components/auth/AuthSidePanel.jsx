import { Building2, ShieldCheck, Users2, BarChart3, Smartphone, Timer, PieChart, Coins } from 'lucide-react';

/* The staff site is admin.<domain>; everything else (clients.<domain>, localhost) is the client portal. */
export const isStaffSite = () => window.location.hostname.startsWith('admin.');
/* shareholders.<domain>: the owners' portal (role "investor"). */
export const isShareholderSite = () => window.location.hostname.startsWith('shareholders.');

const COPY = {
  staff: {
    tag: 'Institutional Core',
    title: 'Architecting', accent: 'Financial Resilience',
    text: 'Professional infrastructure for credit lifecycle management and institutional scaling.',
    points: [
      [ShieldCheck, 'Fiduciary Safeguarding', 'Enterprise-grade encryption protecting institutional capital reserves.'],
      [Users2, 'Equity Administration', 'Centralized stakeholder management and credit risk assessment.'],
      [BarChart3, 'Operational Yields', 'Real-time portfolio analytics and automated distribution logic.'],
    ],
    footer: 'Authorized Personnel Only',
  },
  client: {
    tag: 'Client Portal',
    title: 'Loans for your business', accent: 'and your payday',
    text: 'Apply, track your loan and see every payment, from your phone or computer.',
    points: [
      [Timer, 'Quick decisions', 'Apply online and follow your application as it moves.'],
      [Smartphone, 'Mobile Money or cash', 'Receive your loan and repay by MoMo or at our office.'],
      [ShieldCheck, 'Private and secure', 'Your account and records are seen only by you and our team.'],
    ],
    footer: 'Secure client portal',
  },
  shareholder: {
    tag: 'Shareholder Portal',
    title: 'Your stake in', accent: 'Angaba Credit',
    text: 'See your shares, the dividends declared to you and every payment made.',
    points: [
      [PieChart, 'Your holding', 'Shares held and your share of the company.'],
      [Coins, 'Dividends', 'What has been declared, paid and is still owed to you.'],
      [ShieldCheck, 'Private and secure', 'Only you and our management see your records.'],
    ],
    footer: 'Secure shareholder portal',
  },
};

/* The red branding half of the sign-in and registration pages (large screens only). */
export default function AuthSidePanel({ variant = isStaffSite() ? 'staff' : isShareholderSite() ? 'shareholder' : 'client' }) {
  const c = COPY[variant];
  return (
    <div className="hidden lg:flex lg:w-5/12 bg-gradient-to-br from-[#b3191c] via-[#8c1215] to-[#4a0809] p-10 pl-16 xl:pl-24 flex-col items-start justify-center relative overflow-hidden">
      <div className="absolute top-0 right-0 w-80 h-80 bg-[#ff9a9c] rounded-full mix-blend-multiply filter blur-3xl opacity-10 animate-pulse"></div>

      <div className="relative z-10 w-full max-w-md">
        <div className="flex items-center gap-4 mb-12">
          <Building2 className="w-8 h-8 shrink-0 text-[#ff9a9c]" />
          <div>
            <h1 className="text-2xl font-bold text-white tracking-tight">Angaba <span className="text-[#ff9a9c]">Credit</span></h1>
            <p className="text-[#ff9a9c] text-[10px] uppercase font-bold tracking-widest">{c.tag}</p>
          </div>
        </div>

        <div className="space-y-6">
          <h2 className="text-3xl lg:text-4xl font-bold text-white leading-tight">
            {c.title}
            <span className="block text-[#ff9a9c]">{c.accent}</span>
          </h2>

          <p className="text-base text-blue-50/70">{c.text}</p>

          <div className="space-y-6 pt-6">
            {c.points.map(([icon, title, text]) => <Feature key={title} icon={icon} title={title} text={text} />)}
          </div>
        </div>
      </div>

      <div className="absolute bottom-8 left-0 right-0 flex justify-center z-10">
        <p className="text-blue-50/40 text-[10px] uppercase tracking-widest font-bold">{c.footer}</p>
      </div>
    </div>
  );
}

function Feature({ icon: Icon, title, text }) {
  return (
    <div className="flex items-start gap-4">
      <Icon className="w-8 h-6 shrink-0 mt-0.5 text-[#ff9a9c]" />
      <div>
        <h3 className="text-white font-semibold text-base">{title}</h3>
        <p className="text-blue-50/60 text-sm leading-relaxed mt-0.5">{text}</p>
      </div>
    </div>
  );
}
