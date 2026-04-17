/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: {
          DEFAULT: '#0b0e12',
          raised: '#131722',
          elevated: '#1b2030',
          hover: '#1e2535',
        },
        line: {
          DEFAULT: 'rgba(255,255,255,0.06)',
          strong: 'rgba(255,255,255,0.10)',
          muted: 'rgba(255,255,255,0.04)',
        },
        ink: {
          DEFAULT: '#d1d4dc',
          bright: '#ffffff',
          mute: '#787b86',
          faint: '#50535e',
        },
        bull: {
          DEFAULT: '#26a69a',
          soft: 'rgba(38,166,154,0.12)',
          glow: 'rgba(38,166,154,0.28)',
        },
        bear: {
          DEFAULT: '#ef5350',
          soft: 'rgba(239,83,80,0.12)',
          glow: 'rgba(239,83,80,0.28)',
        },
        brand: {
          DEFAULT: '#2962ff',
          soft: 'rgba(41,98,255,0.12)',
        },
        amber: {
          flag: '#ffb74d',
        },
      },
      fontFamily: {
        sans: [
          'Inter',
          '-apple-system',
          'BlinkMacSystemFont',
          'Segoe UI',
          'Roboto',
          'sans-serif',
        ],
        mono: ['JetBrains Mono', 'SF Mono', 'Menlo', 'Consolas', 'monospace'],
      },
      fontSize: {
        '2xs': ['0.6875rem', { lineHeight: '1rem' }],
      },
      boxShadow: {
        pop: '0 8px 32px -6px rgba(0,0,0,0.6), 0 2px 6px -2px rgba(0,0,0,0.5)',
        inset: 'inset 0 1px 0 rgba(255,255,255,0.04)',
      },
      keyframes: {
        pulseDot: {
          '0%, 100%': { opacity: '1', transform: 'scale(1)' },
          '50%': { opacity: '0.5', transform: 'scale(1.3)' },
        },
        shimmer: {
          '0%': { backgroundPosition: '-200% 0' },
          '100%': { backgroundPosition: '200% 0' },
        },
        flashGreen: {
          '0%': { backgroundColor: 'rgba(38,166,154,0.35)' },
          '100%': { backgroundColor: 'transparent' },
        },
        flashRed: {
          '0%': { backgroundColor: 'rgba(239,83,80,0.35)' },
          '100%': { backgroundColor: 'transparent' },
        },
        fadeIn: {
          '0%': { opacity: '0', transform: 'translateY(4px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
      },
      animation: {
        'pulse-dot': 'pulseDot 1.6s ease-in-out infinite',
        shimmer: 'shimmer 1.8s linear infinite',
        'flash-green': 'flashGreen 0.8s ease-out',
        'flash-red': 'flashRed 0.8s ease-out',
        'fade-in': 'fadeIn 0.18s ease-out',
      },
    },
  },
  plugins: [],
}
