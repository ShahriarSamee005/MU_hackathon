import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import ApiBanner from "@/components/ApiBanner";
import { ConfigProvider } from "@/components/ConfigProvider";
import { HealthProvider } from "@/components/HealthProvider";
import KillSwitchBanner from "@/components/KillSwitchBanner";
import AppHeader from "@/components/shell/AppHeader";
import Backdrop from "@/components/shell/Backdrop";
import { ToastProvider } from "@/components/Toast";
import "./globals.css";

const inter = Inter({ variable: "--font-inter", subsets: ["latin"] });
const jetbrainsMono = JetBrains_Mono({
  variable: "--font-jetbrains-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Sardar · Kolapata Pay incident commander",
  description: "Bounded AI incident commander for the CHA-BAGAN OPS AI challenge",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${inter.variable} ${jetbrainsMono.variable} h-full antialiased`}
    >
      <body className="flex min-h-full flex-col bg-bg text-text">
        <Backdrop />
        <HealthProvider>
        <ConfigProvider>
        <ToastProvider>
        <div className="relative z-10 flex min-h-full flex-1 flex-col">
          <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-surface focus:px-3 focus:py-2">
            Skip to content
          </a>
          <ApiBanner />
          <KillSwitchBanner />
          <AppHeader />
          <main id="main" className="mx-auto w-full max-w-7xl flex-1 px-4 pb-16 pt-6 sm:px-6">{children}</main>
          <footer className="mx-auto w-full max-w-7xl px-4 pb-6 text-xs text-faint sm:px-6">
            Sardar · times in BST · every executed action is simulated · the AI only reads and can add caution; code decides
          </footer>
        </div>
        </ToastProvider>
        </ConfigProvider>
        </HealthProvider>
      </body>
    </html>
  );
}
