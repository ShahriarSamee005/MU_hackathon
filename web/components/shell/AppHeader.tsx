"use client";

// Sticky app header: brand, main navigation (on liquid glass), platform health and who you are acting as.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";
import Glass from "./Glass";
import PlatformStrip from "../PlatformStrip";
import RoleSwitcher from "../RoleSwitcher";
import { IconGrid, IconLogo, IconSliders } from "../icons";

const NAV = [
  { href: "/", label: "Command Center", hint: "run scenarios and follow incidents", icon: IconGrid, match: (p: string) => p === "/" || p.startsWith("/incidents") },
  { href: "/settings", label: "Settings", hint: "objective, kill switch, AI brain, autonomy", icon: IconSliders, match: (p: string) => p.startsWith("/settings") },
];

function NavLinks({ path }: { path: string | null }) {
  return (
    <nav aria-label="Main" className="flex items-center gap-1 p-1">
      {NAV.map((n) => {
        const active = path !== null && n.match(path);
        const Icon = n.icon;
        return (
          <Link
            key={n.href}
            href={n.href}
            aria-current={active ? "page" : undefined}
            className={`flex items-center gap-2 rounded-[10px] px-3.5 py-1.5 text-[13px] font-medium transition-colors duration-200 ${
              active ? "bg-white/12 text-text shadow-[0_1px_0_rgb(255_255_255/0.12)_inset]" : "text-muted hover:bg-white/6 hover:text-text"
            }`}
          >
            <Icon className={`h-4 w-4 ${active ? "text-accent" : ""}`} />
            {n.label}
          </Link>
        );
      })}
    </nav>
  );
}

// usePathname is runtime data: inside Suspense so the route can prerender (cacheComponents).
function ActiveNav() {
  return <NavLinks path={usePathname() ?? "/"} />;
}

export default function AppHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-white/5 bg-bg/55 backdrop-blur-xl backdrop-saturate-150">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-5 gap-y-3 px-4 py-3 sm:px-6">
        <Link href="/" className="group flex items-center gap-2.5" aria-label="Sardar home: Command Center">
          <span className="flex h-9 w-9 items-center justify-center rounded-[11px] border border-accent/40 bg-accent/10 text-accent transition-transform duration-300 group-hover:scale-105">
            <IconLogo className="h-5 w-5" />
          </span>
          <span className="leading-tight">
            <span className="block text-[15px] font-semibold tracking-wide text-text">Sardar</span>
            <span className="block text-[11px] text-muted">AI incident commander · Kolapata Pay</span>
          </span>
        </Link>

        <Glass radius={14} className="order-3 w-full justify-center sm:order-none sm:w-auto">
          <Suspense fallback={<NavLinks path={null} />}>
            <ActiveNav />
          </Suspense>
        </Glass>

        <div className="ml-auto flex flex-wrap items-center gap-3">
          <PlatformStrip />
          <RoleSwitcher />
        </div>
      </div>
    </header>
  );
}
