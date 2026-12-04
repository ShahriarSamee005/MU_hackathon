// Command Center (DESIGN.md §4.1). P0 placeholder: no real data yet.

const sections = ["Run scenario", "Incidents", "Error budget"];

export default function CommandCenterPage() {
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-semibold">Command Center</h1>
      {sections.map((title) => (
        <section key={title} className="rounded-[8px] border border-border bg-surface p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">{title}</h2>
          <p className="mt-2 text-muted">Placeholder: wired up in P1.</p>
        </section>
      ))}
    </div>
  );
}
