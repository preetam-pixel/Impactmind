/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#F7F8FC',
        sidebar: '#F1F2F8',
        surface: '#FFFFFF',
        raised: '#FBFAFF',
        line: '#E8E9F0',
        'line-strong': '#D5D8E4',
        ink: '#273149',
        muted: '#81869A',
        accent: {
          DEFAULT: '#557DEB',
          soft: '#8EB8F5',
          deep: '#4168D6',
        },
        pastel: {
          powder: '#8EB8F5',
          lavender: '#B6A6F5',
          mint: '#91D9BD',
          peach: '#F5B99D',
        },
        risk: {
          low: '#16A34A',
          medium: '#D97706',
          high: '#DC2626',
        },
      },
      fontFamily: {
        sans: [
          'Inter',
          'ui-sans-serif',
          'system-ui',
          '-apple-system',
          '"Segoe UI"',
          'Roboto',
          'sans-serif',
        ],
        mono: [
          '"JetBrains Mono"',
          'ui-monospace',
          'SFMono-Regular',
          'Menlo',
          'Consolas',
          'monospace',
        ],
      },
      borderRadius: {
        card: '16px',
        control: '10px',
      },
      boxShadow: {
        card: '0 1px 3px rgba(39, 49, 73, 0.05), 0 8px 24px -16px rgba(39, 49, 73, 0.08)',
        elevated: '0 4px 16px -6px rgba(39, 49, 73, 0.1), 0 1px 2px rgba(39, 49, 73, 0.04)',
      },
      keyframes: {
        'fade-in': {
          from: { opacity: '0' },
          to: { opacity: '1' },
        },
        'page-enter': {
          from: { opacity: '0', transform: 'translateY(10px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        rise: {
          from: { opacity: '0', transform: 'translateY(8px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        'scale-in': {
          from: { opacity: '0', transform: 'scale(0.97) translateY(4px)' },
          to: { opacity: '1', transform: 'scale(1) translateY(0)' },
        },
        'slide-in': {
          from: { opacity: '0', transform: 'translateX(-12px)' },
          to: { opacity: '1', transform: 'translateX(0)' },
        },
        'header-drop': {
          from: { opacity: '0', transform: 'translateY(-8px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        'draw-line': {
          from: { strokeDashoffset: '48' },
          to: { strokeDashoffset: '0' },
        },
        'bar-grow': {
          from: { transform: 'scaleX(0)' },
          to: { transform: 'scaleX(1)' },
        },
        'flow-dash': {
          from: { strokeDashoffset: '24' },
          to: { strokeDashoffset: '0' },
        },
        'halo-pulse': {
          '0%, 100%': { opacity: '0.55', transform: 'scale(1)' },
          '50%': { opacity: '0.15', transform: 'scale(1.06)' },
        },
        float: {
          '0%, 100%': { transform: 'translate3d(0, 0, 0)' },
          '50%': { transform: 'translate3d(0, -10px, 0)' },
        },
        'pulse-soft': {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0.4' },
        },
      },
      animation: {
        'fade-in': 'fade-in 180ms ease-out both',
        'page-enter': 'page-enter 280ms cubic-bezier(0.16, 1, 0.3, 1) both',
        rise: 'rise 240ms cubic-bezier(0.16, 1, 0.3, 1) both',
        'scale-in': 'scale-in 210ms cubic-bezier(0.16, 1, 0.3, 1) both',
        'slide-in': 'slide-in 240ms cubic-bezier(0.16, 1, 0.3, 1) both',
        'header-drop': 'header-drop 260ms cubic-bezier(0.16, 1, 0.3, 1) 60ms both',
        'draw-line': 'draw-line 520ms cubic-bezier(0.22, 1, 0.36, 1) both',
        'bar-grow': 'bar-grow 520ms cubic-bezier(0.16, 1, 0.3, 1) both',
        'flow-dash': 'flow-dash 1.2s linear infinite',
        'halo-pulse': 'halo-pulse 2.4s ease-in-out infinite',
        float: 'float 8s ease-in-out infinite',
        'pulse-soft': 'pulse-soft 1.6s ease-in-out infinite',
      },
    },
  },
  plugins: [],
};
