import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { DataState, PageHeader, StatusBadge } from "../components/ui/Common";
import type { AuditLog, PaginatedResponse, SecurityEvent, SecurityPolicy } from "../types/api";

export function SecurityAuditPage() {
  const eventsQ = useQuery({
    queryKey: ["security", "events"],
    queryFn: () => api.get<PaginatedResponse<SecurityEvent>>("/security/events/"),
  });
  const policiesQ = useQuery({
    queryKey: ["security", "policies"],
    queryFn: () => api.get<PaginatedResponse<SecurityPolicy>>("/security/policies/"),
  });
  const auditQ = useQuery({
    queryKey: ["audit", "logs"],
    queryFn: () => api.get<PaginatedResponse<AuditLog>>("/audit/logs/"),
  });

  return (
    <div>
      <PageHeader
        title="Security & Audit"
        subtitle="AutoGuard incidents, active policies, and immutable audit logs"
      />

      <DataState
        isLoading={eventsQ.isLoading || policiesQ.isLoading || auditQ.isLoading}
        error={(eventsQ.error || policiesQ.error || auditQ.error) as Error | null}
      >
        <div className="mb-6 rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-3 text-sm font-semibold">AutoGuard Security Events</h2>
          {eventsQ.data?.results.length === 0 ? (
            <p className="text-sm text-slate-500">No security events recorded.</p>
          ) : (
            <div className="space-y-2">
              {eventsQ.data?.results.map((ev) => (
                <div
                  key={ev.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-100 p-3 text-xs dark:border-slate-800"
                >
                  <div>
                    <span className="font-semibold">{ev.event_type}</span> ·{" "}
                    <span className="text-slate-500">{ev.redacted_excerpt || "—"}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={ev.severity} />
                    <StatusBadge status={ev.blocked ? "BLOCKED" : "ALLOWED"} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-3 text-sm font-semibold">Recent Audit Trail</h2>
          {auditQ.data?.results.length === 0 ? (
            <p className="text-sm text-slate-500">No audit entries recorded.</p>
          ) : (
            <div className="space-y-2">
              {auditQ.data?.results.slice(0, 15).map((log) => (
                <div
                  key={log.id}
                  className="flex items-center justify-between border-b border-slate-100 py-2 text-xs last:border-0 dark:border-slate-800"
                >
                  <span className="font-medium">{log.action}</span>
                  <span className="font-mono text-slate-500">{log.resource_type}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </DataState>
    </div>
  );
}
