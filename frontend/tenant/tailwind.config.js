/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
  	extend: {
  		fontFamily: {
  			sans: ['Manrope', 'ui-sans-serif', 'system-ui', 'sans-serif'],
  		},
  		boxShadow: {
  			// Client portal (Coffers Credit look)
  			soft: '0 1px 2px rgba(16,24,40,.04), 0 12px 32px -12px rgba(16,24,40,.10)',
  			pop: '0 4px 8px -2px rgba(16,24,40,.06), 0 20px 40px -12px rgba(16,24,40,.22)',
  			brand: 'var(--shadow-brand)',
  			'brand-lg': 'var(--shadow-brand-lg)',
  		},
  		borderRadius: {
  			lg: 'var(--radius)',
  			md: 'calc(var(--radius) - 2px)',
  			sm: 'calc(var(--radius) - 4px)'
  		},
  		colors: {
  			background: 'hsl(var(--background))',
  			foreground: 'hsl(var(--foreground))',
  			card: {
  				DEFAULT: 'hsl(var(--card))',
  				foreground: 'hsl(var(--card-foreground))'
  			},
  			popover: {
  				DEFAULT: 'hsl(var(--popover))',
  				foreground: 'hsl(var(--popover-foreground))'
  			},
  			primary: {
  				DEFAULT: 'hsl(var(--primary))',
  				foreground: 'hsl(var(--primary-foreground))'
  			},
  			secondary: {
  				DEFAULT: 'hsl(var(--secondary))',
  				foreground: 'hsl(var(--secondary-foreground))'
  			},
  			muted: {
  				DEFAULT: 'hsl(var(--muted))',
  				foreground: 'hsl(var(--muted-foreground))'
  			},
  			accent: {
  				DEFAULT: 'hsl(var(--accent))',
  				foreground: 'hsl(var(--accent-foreground))'
  			},
  			destructive: {
  				DEFAULT: 'hsl(var(--destructive))',
  				foreground: 'hsl(var(--destructive-foreground))'
  			},
  			border: 'hsl(var(--border))',
  			input: 'hsl(var(--input))',
  			ring: 'hsl(var(--ring))',
  			chart: {
  				'1': 'hsl(var(--chart-1))',
  				'2': 'hsl(var(--chart-2))',
  				'3': 'hsl(var(--chart-3))',
  				'4': 'hsl(var(--chart-4))',
  				'5': 'hsl(var(--chart-5))'
  			},
  			sidebar: {
  				DEFAULT: 'hsl(var(--sidebar-background))',
  				foreground: 'hsl(var(--sidebar-foreground))',
  				primary: 'hsl(var(--sidebar-primary))',
  				'primary-foreground': 'hsl(var(--sidebar-primary-foreground))',
  				accent: 'hsl(var(--sidebar-accent))',
  				'accent-foreground': 'hsl(var(--sidebar-accent-foreground))',
  				border: 'hsl(var(--sidebar-border))',
  				ring: 'hsl(var(--sidebar-ring))'
  			},
  			// Client portal: the landing site's red (staticfiles/angaba/css/style.css --theme-color).
  			cp: { DEFAULT: '#eb292c', dark: '#c81e21', deep: '#8c1215', soft: '#fdf1f1', tint: '#fad4d5' },
  			ink: '#1a1c23',
  			brand: {
  				// Per-tenant brand colors — ThemeProvider writes the
  				// "R G B" channel variables onto :root from Organization
  				// Settings, so `bg-brand-primary/20` etc. pick up the
  				// tenant's colors AND respect Tailwind opacity modifiers.
  				primary: 'rgb(var(--brand-primary-rgb) / <alpha-value>)',
  				secondary: 'rgb(var(--brand-secondary-rgb) / <alpha-value>)',
  				accent: 'rgb(var(--brand-accent-rgb) / <alpha-value>)'
  			}
  		}
  	}
  },
  plugins: [require("tailwindcss-animate")],
}
