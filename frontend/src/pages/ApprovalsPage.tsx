import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import { DataState, PageHeader, StatusBadge } from "../components/ui/Common";
import { useToast } from "../context/ToastContext";
import type { HumanReview, PaginatedResponse } from "../types/api";

export function ApprovalsPage() {
  const qc = useQueryClient();
  const { addToast } = useToast();
  const [edits, setEdits] = useState<Record<string, string>>({});

  const query = useQuery({
    queryKey: ["reviews", "pending"],
    queryFn: () => api.get<PaginatedResponse<HumanReview>>("/reviews/pending/"),
  });

  const approveMut = useMutation({
    mutationFn: (id: string) => api.post(`/reviews/${id}/approve/`),
    onSuccess: () => {
      addToast("success", "Approved and workflow resumed.");
      void qc.invalidateQueries({ queryKey: ["reviews", "pending"] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  const editMut = useMutation({
    mutationFn: ({ id, final_response }: { id: string; final_response: string }) =>
      api.post(`/reviews/${id}/edit/`, { final_response }),
    onSuccess: () => {
      addToast("success", "Edited response approved and resumed.");
      void qc.invalidateQueries({ queryKey: ["reviews", "pending"] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  const rejectMut = useMutation({
    mutationFn: ({ id, request_regeneration }: { id: string; request_regeneration: boolean }) =>
      api.post(`/reviews/${id}/reject/`, {
        reason: request_regeneration ? "Regenerate" : "Rejected by reviewer",
        request_regeneration,
      }),
    onSuccess: () => {
      addToast("info", "Review decision recorded.");
      void qc.invalidateQueries({ queryKey: ["reviews", "pending"] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  return (
    <div>
      <PageHeader
        title="Human Approval Queue"
        subtitle="Review, edit, approve, or reject sensitive AI-drafted customer replies"
      />

      <DataState
        isLoading={query.isLoading}
        error={query.error as Error | null}
        isEmpty={!query.data?.results.length}
        emptyMessage="No pending human approvals."
      >
        <div className="space-y-4">
          {query.data?.results.map((rev) => {
            const text = edits[rev.id] ?? rev.drafted_response;
            return (
              <div
                key={rev.id}
                className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
              >
                <div className="mb-3 flex items-center justify-between">
                  <div>
                    <p className="text-sm font-semibold">Reason: {rev.reason}</p>
                    <p className="font-mono text-xs text-slate-500">{rev.id}</p>
                  </div>
                  <StatusBadge status={rev.status} />
                </div>

                <textarea
                  aria-label={`Response draft for ${rev.id}`}
                  rows={3}
                  value={text}
                  onChange={(e) => setEdits((prev) => ({ ...prev, [rev.id]: e.target.value }))}
                  className="w-full rounded-lg border border-slate-300 bg-slate-50 p-3 text-sm dark:border-slate-700 dark:bg-slate-800"
                />

                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => approveMut.mutate(rev.id)}
                    className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
                  >
                    Approve As-Is
                  </button>
                  <button
                    type="button"
                    onClick={() => editMut.mutate({ id: rev.id, final_response: text })}
                    className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
                  >
                    Save Edit & Approve
                  </button>
                  <button
                    type="button"
                    onClick={() => rejectMut.mutate({ id: rev.id, request_regeneration: true })}
                    className="rounded-lg border border-amber-400 px-3 py-1.5 text-xs font-semibold text-amber-600 dark:text-amber-400"
                  >
                    Request Regeneration
                  </button>
                  <button
                    type="button"
                    onClick={() => rejectMut.mutate({ id: rev.id, request_regeneration: false })}
                    className="rounded-lg border border-rose-300 px-3 py-1.5 text-xs font-semibold text-rose-600 dark:border-rose-800 dark:text-rose-400"
                  >
                    Reject & Handover
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </DataState>
    </div>
  );
}
