/** @type {import('tailwindcss').Config} */
// Cinematic palette: colour values estimated from the reference screens (peach sunset backdrop,
// charcoal panels, mint-grey light cards, coral-to-pink accent). Names and layout are ClipFlow's own.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#1d1b1e",        // dark panels
        ink2: "#2a272b",       // raised dark surfaces
        mist: "#e2ece9",       // light cards
        sand: "#eec3a0",       // warm highlight
        peach: "#e9a48a",      // backdrop start
        coral: "#f2a06c",      // accent start
        orchid: "#d983b8",     // accent end
      },
      backgroundImage: {
        sunset: "linear-gradient(160deg, #dd9d93 0%, #eeaf8a 45%, #e4c08e 100%)",
        accent: "linear-gradient(90deg, #f2a06c 0%, #d983b8 100%)",
      },
      borderRadius: {
        panel: "2rem",
        pill: "9999px",
      },
      boxShadow: {
        float: "0 18px 40px rgba(29,27,30,.28)",
      },
    },
  },
  plugins: [],
};
