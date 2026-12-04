"use client";

// Command Center (DESIGN.md §4.1, APPFLOW.md §3).
import BudgetStrip from "@/components/command/BudgetStrip";
import IncidentList from "@/components/command/IncidentList";
import ScenarioRunner from "@/components/command/ScenarioRunner";
import { Section } from "@/components/ui";
import { getIncidents } from "@/lib/data";
import { usePoll } from "@/lib/usePoll";

export default function CommandCenterPage() {
  const { data: incidents, loading, error } = usePoll("incidents", getIncidents);

  return (
    <div className="space-y-4">
      <h1 className="text-lg font-semibold">Command Center</h1>
      <Section title="Run scenario">
        <ScenarioRunner />
      </Section>
      <Section
        title="Incidents"
        right={error && incidents ? <span className="text-xs text-warn">refresh failed · showing last data</span> : null}
      >
        {error && !incidents ? (
          <p className="text-bad">Could not load incidents.</p>
        ) : (
          <IncidentList incidents={incidents} loading={loading} />
        )}
      </Section>
      <Section title="Error budget">
        <BudgetStrip incidents={incidents} />
      </Section>
    </div>
  );
}
