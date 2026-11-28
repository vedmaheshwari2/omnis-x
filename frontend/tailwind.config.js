/** OMNIS X design tokens — colours are CSS variables so dark/light themes share one system. */
const v = (n) => `rgb(var(--${n}) / <alpha-value>)`
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        bg: v('bg'), surface: v('surface'), panel: v('panel'), raised: v('raised'), line: v('line'), linestrong: v('linestrong'),
        ink: v('ink'), muted: v('muted'), faint: v('faint'),
        cyan: v('cyan'), violet: v('violet'), amber: v('amber'), danger: v('danger'), ok: v('ok'), info: v('info'),
      },
      fontFamily: { sans: ['"IBM Plex Sans"', 'system-ui', 'sans-serif'], mono: ['"IBM Plex Mono"', 'ui-monospace', 'monospace'] },
      fontSize: { '2xs': ['10.5px', '14px'] },
      boxShadow: { glow: '0 0 0 1px rgb(var(--cyan) / 0.25), 0 0 24px -8px rgb(var(--cyan) / 0.45)', panel: '0 1px 0 0 rgb(255 255 255 / 0.03) inset, 0 12px 32px -18px rgb(0 0 0 / 0.6)' },
      borderRadius: { DEFAULT: '6px' },
    },
  },
  plugins: [],
}
