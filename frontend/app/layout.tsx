import type { Metadata } from "next";
import "./globals.css";
import { AppHeader } from "@/components/AppHeader";
import { PersonaProvider } from "@/lib/persona";

export const metadata: Metadata = {
  title: "WarmChain AI",
  description:
    "Turn donated blankets and jackets into confirmed, tracked deliveries for winter shelters.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="min-h-screen">
        <PersonaProvider>
          <AppHeader />
          <main className="mx-auto max-w-6xl px-6 py-8">{children}</main>
        </PersonaProvider>
      </body>
    </html>
  );
}
