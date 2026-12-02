import type { Metadata } from "next";
import "./style.css";

export const metadata: Metadata = {
  title: "FlightCareer",
  description: "A self-hosted flight simulator career platform.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
