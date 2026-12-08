import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import { DataState, PageHeader, PaginationBar } from "../components/ui/Common";
import { useToast } from "../context/ToastContext";
import type { Customer, PaginatedResponse } from "../types/api";

export function CustomersPage() {
  const qc = useQueryClient();
  const { addToast } = useToast();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [language, setLanguage] = useState("en");

  const query = useQuery({
    queryKey: ["customers", page, search],
    queryFn: () =>
      api.get<PaginatedResponse<Customer>>(
        `/customers/?page=${page}&search=${encodeURIComponent(search)}`
      ),
  });

  const createMut = useMutation({
    mutationFn: (payload: { full_name: string; phone: string; preferred_language: string }) =>
      api.post<Customer>("/customers/", payload),
    onSuccess: () => {
      addToast("success", "Customer created.");
      setFullName("");
      setPhone("");
      void qc.invalidateQueries({ queryKey: ["customers"] });
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  const handleCreate = (e: FormEvent) => {
    e.preventDefault();
    createMut.mutate({ full_name: fullName, phone, preferred_language: language });
  };

  return (
    <div>
      <PageHeader title="Customers" subtitle="Tenant-scoped dealership customer directory" />

      <form
        onSubmit={handleCreate}
        className="mb-6 grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 sm:grid-cols-4"
      >
        <input
          required
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          placeholder="Full name"
          className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
        />
        <input
          required
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          placeholder="Phone (+91...)"
          className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
        />
        <select
          value={language}
          onChange={(e) => setLanguage(e.target.value)}
          className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
        >
          <option value="en">English</option>
          <option value="hi">Hindi</option>
          <option value="hinglish">Hinglish</option>
        </select>
        <button
          type="submit"
          disabled={createMut.isPending}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          {createMut.isPending ? "Saving..." : "Add Customer"}
        </button>
      </form>

      <div className="mb-4">
        <input
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          placeholder="Search customers by name, phone, or email..."
          className="w-full max-w-md rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
        />
      </div>

      <DataState
        isLoading={query.isLoading}
        error={query.error as Error | null}
        isEmpty={!query.data?.results.length}
      >
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr>
                <th className="px-4 py-3">Name</th>
                <th className="px-4 py-3">Phone</th>
                <th className="px-4 py-3">Language</th>
                <th className="px-4 py-3">City</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {query.data?.results.map((c) => (
                <tr key={c.id}>
                  <td className="px-4 py-3 font-medium">{c.full_name}</td>
                  <td className="px-4 py-3">{c.phone}</td>
                  <td className="px-4 py-3">{c.preferred_language}</td>
                  <td className="px-4 py-3">{c.city || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <PaginationBar page={page} totalCount={query.data?.count || 0} onPageChange={setPage} />
      </DataState>
    </div>
  );
}
