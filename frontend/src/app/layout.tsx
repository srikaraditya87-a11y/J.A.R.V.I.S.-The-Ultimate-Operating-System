import type { Metadata } from "next";
import React from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "J.A.R.V.I.S. — Command Deck",
  description: "Local-first reactive 3D intelligent computing environment.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark bg-black">
      <body className="bg-black text-slate-100 antialiased">{children}</body>
    </html>
  );
}
