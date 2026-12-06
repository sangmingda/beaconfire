import type { Config } from 'tailwindcss';

const config: Config = {
  content: ['./app/**/*.{ts,tsx}', './components/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: 'var(--bg)',
        panel: 'var(--panel)',
        panel2: 'var(--panel-2)',
        line: 'var(--line)',
        ink: 'var(--text)',
        muted: 'var(--muted)',
        accent: 'var(--accent)',
        accentsoft: 'var(--accent-soft)',
        ok: 'var(--ok)',
        warn: 'var(--warn)',
        high: 'var(--high)',
        danger: 'var(--danger)',
      },
      borderRadius: {
        sm: '6px',
        md: '10px',
        lg: '14px',
      },
      spacing: {
        1.5: '6px',
        5.5: '22px',
      },
      fontFamily: {
        sans: ['Inter', 'Noto Sans SC', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        card: '0 1px 0 var(--line), 0 8px 24px rgba(0,0,0,.35)',
      },
    },
  },
  plugins: [],
};

export default config;
