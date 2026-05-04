import type { Metadata } from "next";
import "./global.css";

export const metadata: Metadata = {
  title: "SAHARA Tax AI",
  description: "Your AI-powered tax consultant and advisor",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}