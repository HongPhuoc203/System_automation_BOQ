import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "M&E CAD BOQ Estimator (TT 38/2026/TT-BXD)",
  description: "Bóc tách khối lượng và lập dự toán cơ điện M&E từ bản vẽ CAD",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi">
      <body className="bg-slate-50 text-slate-900 antialiased">{children}</body>
    </html>
  );
}
