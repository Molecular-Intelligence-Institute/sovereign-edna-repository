/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        serif: ['"Newsreader"', 'Georgia', 'serif'],
        sans: ['"IBM Plex Sans"', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'monospace'],
      },
      colors: {
        stonebg: '#F7F5F0',
        cedar: {
          50: '#F1F6F3',
          100: '#DCE9E1',
          700: '#244A37',
          800: '#1C3829',
          900: '#13271C',
        },
        ochre: {
          50: '#FDF7ED',
          100: '#F8E7CA',
          700: '#8C521E',
          800: '#6E3E14',
        },
      },
    },
  },
  plugins: [],
};
