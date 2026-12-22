import type { MetadataRoute } from "next";

const NAME = process.env.NEXT_PUBLIC_PRODUCT_NAME || "HarSadak";

/** Makes the citizen pages installable: "Add to home screen" opens the report page
 *  full screen, like an app. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/report",
    name: `${NAME}: report a traffic violation`,
    short_name: NAME,
    description: "Report helmetless, triple or wrong-side riding. An officer checks every report; owners get a warning, never a fine.",
    start_url: "/report",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    background_color: "#f3f2ee",
    theme_color: "#10182b",
    lang: "en-IN",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    shortcuts: [
      { name: "Check a report", url: "/report/status" },
      { name: "Pay or appeal a challan", url: "/challan" },
    ],
  };
}
