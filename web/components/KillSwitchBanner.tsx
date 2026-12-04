"use client";

// Kill switch on (DESIGN.md §5): full-width amber bar on every page.
import Link from "next/link";
import { useConfig } from "./ConfigProvider";

export default function KillSwitchBanner() {
  const { data } = useConfig();
  if (!data?.agent.kill_switch) return null;
  return (
    <div role="status" className="bg-warn px-4 py-1.5 text-center text-sm font-semibold text-bg">
      Kill switch ON: agent observe-only (L0). Nothing will be executed.{" "}
      <Link href="/settings#kill-switch" className="underline underline-offset-2">
        Settings
      </Link>
    </div>
  );
}
