// The organisation's name and mark, for the client portal.
import { useEffect } from 'react';
import { useTheme } from '@/contexts/theme/ThemeContext';
import './portal.css';

export const ORG_FALLBACK = 'Angaba Credit';

// The logo from Organization settings, else the first letter on red.
export function Mark({ white, className = 'h-9 w-9' }) {
  const logoUrl = useTheme()?.brand?.logoUrl;
  if (logoUrl) return <img src={logoUrl} alt="" className={`${className} rounded-lg object-contain`} />;
  return (
    <span aria-hidden="true" className={`${className} flex shrink-0 items-center justify-center rounded-xl text-lg font-extrabold ${white ? 'bg-white text-cp' : 'bg-cp text-white'}`}>
      {ORG_FALLBACK[0]}
    </span>
  );
}

export const Logo = ({ white, name = ORG_FALLBACK, className = '' }) => (
  <span className={`flex items-center gap-2.5 text-xl font-bold tracking-tight ${className}`}>
    <Mark white={white} /> {name}
  </span>
);

// The portal is full size and always light; the staff app is drawn at 80%
// (index.css) and may be dark. Staff's dark mode comes back on leaving.
export function useFullSize() {
  useEffect(() => {
    const html = document.documentElement;
    const dark = html.classList.contains('dark');
    html.classList.add('client-portal-root');
    html.classList.remove('dark');
    return () => {
      html.classList.remove('client-portal-root');
      if (dark) html.classList.add('dark');
    };
  }, []);
}
