// Incident page (DESIGN.md §4.2). The view is a client component that polls every 2 s.
import { Suspense } from "react";
import IncidentView from "@/components/incident/IncidentView";
import { SkeletonRows } from "@/components/ui";

async function IncidentFromParams({ params }: { params: PageProps<"/incidents/[id]">["params"] }) {
  const { id } = await params;
  return <IncidentView id={decodeURIComponent(id)} />;
}

export default function IncidentPage({ params }: PageProps<"/incidents/[id]">) {
  return (
    // cacheComponents: awaiting params must sit inside <Suspense>
    <Suspense fallback={<SkeletonRows rows={8} />}>
      <IncidentFromParams params={params} />
    </Suspense>
  );
}
