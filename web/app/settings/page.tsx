// Settings (DESIGN.md §4.3). P0 placeholder: no real data yet.

const groups = ["Objective & reading", "Exclusions", "AI brain", "Autonomy", "Kill switch"];

export default function SettingsPage() {
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-semibold">Settings</h1>
      {groups.map((title) => (
        <section key={title} className="rounded-[8px] border border-border bg-surface p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-muted">{title}</h2>
          <p className="mt-2 text-muted">Placeholder: wired up in P4.</p>
        </section>
      ))}
    </div>
  );
}
