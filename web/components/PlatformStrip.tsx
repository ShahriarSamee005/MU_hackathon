// PlatformStrip (DESIGN.md §3): API ● DB ● AI ● Mode.
// Placeholder for P0: static "unknown" dots. P1 wires it to GET /health.

const items = ["API", "DB", "AI"] as const;

export default function PlatformStrip() {
  return (
    <div className="flex items-center gap-3 font-mono text-xs text-muted" aria-label="Platform health">
      {items.map((name) => (
        <span key={name} className="flex items-center gap-1">
          {name}
          <span className="inline-block h-2 w-2 rounded-full bg-muted/50" title="not connected yet" />
        </span>
      ))}
      <span>
        Mode: <span className="text-text">—</span>
      </span>
    </div>
  );
}
