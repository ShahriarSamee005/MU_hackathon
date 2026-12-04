// Incident page (DESIGN.md §4.2). P0 placeholder: no real data yet.
import { Suspense } from "react";

const sections = ["1 Observe", "2 Attribute", "3 Decide", "4 Act + Verify", "5 History"];

async function IncidentHeading({ params }: { params: PageProps<"/incidents/[id]">["params"] }) {
  const { id } = await params;
  return <h1 className="font-mono text-lg font-semibold">{decodeURIComponent(id)}</h1>;
}

export default function IncidentPage({ params }: PageProps<"/incidents/[id]">) {
  return (
    <div className="space-y-4">
      {/* cacheComponents: awaiting params must sit inside <Suspense> */}
      <Suspense fallback={<div className="h-7 w-32 animate-pulse rounded bg-surface-2" />}>
        <IncidentHeading params={params} />
      </Suspense>
      {sections.map((title) => (
        <section key={title} className="rounded-[8px] border border-border bg-surface p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">{title}</h2>
          <p className="mt-2 text-muted">Placeholder: wired up in P1–P3.</p>
        </section>
      ))}
    </div>
  );
}
