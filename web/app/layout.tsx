import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import Link from "next/link";
import ApiBanner from "@/components/ApiBanner";
import { ConfigProvider } from "@/components/ConfigProvider";
import { HealthProvider } from "@/components/HealthProvider";
import KillSwitchBanner from "@/components/KillSwitchBanner";
import PlatformStrip from "@/components/PlatformStrip";
import RoleSwitcher from "@/components/RoleSwitcher";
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
        <HealthProvider>
        <ConfigProvider>
        <ToastProvider>
        <ApiBanner />
        <KillSwitchBanner />
        <header className="border-b border-border bg-surface">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
            <Link href="/" className="flex items-baseline gap-2">
              <span className="font-semibold tracking-wide text-accent">SARDAR</span>
              <span className="text-muted">· Kolapata Pay incident commander</span>
            </Link>
            <nav className="flex gap-4 text-muted">
              <Link href="/" className="hover:text-text">
                Command Center
              </Link>
              <Link href="/settings" className="hover:text-text">
                Settings
              </Link>
            </nav>
            <div className="ml-auto flex flex-wrap items-center gap-4">
              <PlatformStrip />
              <RoleSwitcher />
            </div>
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6">{children}</main>
        </ToastProvider>
        </ConfigProvider>
        </HealthProvider>
      </body>
    </html>
  );
}
