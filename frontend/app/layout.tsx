import type { Metadata, Viewport } from "next";
import { Suspense, type ReactNode } from "react";
import { Anton, Archivo } from "next/font/google";
import { AppGate } from "@/components/auth/app-gate";
import { AuthProvider } from "@/components/auth/auth-provider";
import { BrandLoader } from "@/components/shared/brand";
import { ToastProvider } from "@/components/ui/toast";
import "./globals.css";

const anton = Anton({
  variable: "--font-anton",
  subsets: ["latin"],
  weight: "400",
  display: "swap",
});

const archivo = Archivo({
  variable: "--font-archivo",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
});

export const metadata: Metadata = {
  title: {
    default: "GrowthOS — Growth operating system",
    template: "%s",
  },
  description: "An evidence-led growth operating system for digital-first businesses.",
  applicationName: "GrowthOS",
};

export const viewport: Viewport = {
  themeColor: "#121212",
  colorScheme: "dark",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" data-scroll-behavior="smooth" className={`${anton.variable} ${archivo.variable} h-full`}>
      <body className="flex min-h-full flex-col bg-bg font-sans text-fg">
        <AuthProvider>
          <ToastProvider>
            <Suspense
              fallback={
                <div className="flex min-h-screen items-center justify-center bg-bg px-6">
                  <BrandLoader />
                </div>
              }
            >
              <AppGate>{children}</AppGate>
            </Suspense>
          </ToastProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
