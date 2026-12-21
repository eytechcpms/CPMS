/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Outfit', 'Plus Jakarta Sans', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
        brand: ['Outfit', 'sans-serif'],
      },
      colors: {
        genus: {
          blue: '#026bb3',
          blueHover: '#015590',
          orange: '#f37d32',
          orangeHover: '#d9641d',
          navy: '#0b3558',
          darkNavy: '#07243c',
          lightBlue: '#e8f3fb',
          accent: '#3888d8'
        },
        pulse: {
          navy: '#0b3252',
          dark: '#07243c',
          blue: '#195584',
          lightBlue: '#eaf3fc',
          sky: '#3888d8',
          orange: '#f26522',
          orangeHover: '#d95314',
          orangeLight: '#fff2ea',
          gray: '#55697a',
          border: '#dce5ed'
        }
      }
    },
  },
  plugins: [],
}