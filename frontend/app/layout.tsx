// FILE: frontend/app/layout.tsx | ROOT LAYOUT: fonts (self-hosted, so builds never need Google Fonts) and site metadata
import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import "./global.css";

// Instrument Serif: headings and large figures. Geist: everything else. Geist Mono: amounts, CNIC, IBAN, sections.
// Noto Nastaliq Urdu: Urdu text. All four are SIL Open Font License (licences in app/fonts).
const serif = localFont({
  variable: "--font-serif",
  display: "swap",
  src: [
    { path: "./fonts/instrument-serif-latin-400-normal.woff2", weight: "400", style: "normal" },
    { path: "./fonts/instrument-serif-latin-400-italic.woff2", weight: "400", style: "italic" },
  ],
});
const sans = localFont({ variable: "--font-sans", display: "swap", src: "./fonts/geist-latin-wght-normal.woff2", weight: "100 900" });
const mono = localFont({ variable: "--font-mono", display: "swap", src: "./fonts/geist-mono-latin-wght-normal.woff2", weight: "100 900" });
const urdu = localFont({ variable: "--font-urdu", display: "swap", preload: false, src: "./fonts/noto-nastaliq-urdu-arabic-400-normal.woff2", weight: "400" });

const description =
  "SAHARA prepares and checks your Pakistani income tax return, balances your wealth statement, explains the tax law in English or Urdu, and compares where to keep your savings.";

// Absolute links in social cards need the site's address; set NEXT_PUBLIC_SITE_URL when it is deployed (no domain is assumed here).
const site = process.env.NEXT_PUBLIC_SITE_URL;
const ogImage = { url: "/og-image.png", width: 1200, height: 630, alt: "SAHARA: your tax return, prepared and checked." };

export const metadata: Metadata = {
  ...(site ? { metadataBase: new URL(site) } : {}),
  title: { default: "SAHARA · Tax, prepared and checked", template: "%s · SAHARA" },
  description,
  applicationName: "SAHARA",
  icons: { icon: "/sahara-mark.svg" },
  openGraph: { type: "website", siteName: "SAHARA", title: "SAHARA · Tax, prepared and checked", description, images: [ogImage] },
  twitter: { card: "summary_large_image", title: "SAHARA · Tax, prepared and checked", description, images: [ogImage.url] },
  robots: { index: true, follow: true },
};

export const viewport: Viewport = { themeColor: "#F6F4EF", colorScheme: "light", viewportFit: "cover", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning className={`${serif.variable} ${sans.variable} ${mono.variable} ${urdu.variable}`}>
      <body suppressHydrationWarning>{children}</body>
    </html>
  );
}
