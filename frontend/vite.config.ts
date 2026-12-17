import { defineConfig } from "vite";
export default defineConfig({
  server: {
    proxy: {
      "^/(accounts|auth|security|transactions|deposits|transfers|health|config|openapi.json|docs)(/|$)":
        "http://127.0.0.1:8000",
    },
  },
});
