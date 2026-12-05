"use client";

// Kill switch on (DESIGN.md §5): full-width amber bar on every page.
import Link from "next/link";
import { useConfig } from "./ConfigProvider";
import { IconPower } from "./icons";

export default function KillSwitchBanner() {
  const { data } = useConfig();
  if (!data?.agent.kill_switch) return null;
  return (
    <div role="status" className="flex items-center justify-center gap-2 bg-warn px-4 py-2 text-center text-sm font-semibold text-bg animate-fade">
      <IconPower className="h-4 w-4" />
      <span>
        Kill switch ON: agent observe-only (L0). Nothing will be executed.{" "}
        <Link href="/settings#kill-switch" className="underline underline-offset-2">
          Turn it off in Settings
        </Link>
      </span>
    </div>
  );
}
