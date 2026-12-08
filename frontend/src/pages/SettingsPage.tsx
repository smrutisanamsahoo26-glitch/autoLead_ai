import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import { PageHeader } from "../components/ui/Common";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { useToast } from "../context/ToastContext";
import type { UserProfile } from "../types/api";

export function SettingsPage() {
  const { user, refreshProfile } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const { addToast } = useToast();
  const [fullName, setFullName] = useState(user?.full_name || "");

  const updateMut = useMutation({
    mutationFn: (name: string) => api.patch<UserProfile>("/auth/me/", { full_name: name }),
    onSuccess: async () => {
      await refreshProfile();
      addToast("success", "Profile updated.");
    },
    onError: (err: Error) => addToast("error", err.message),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    updateMut.mutate(fullName);
  };

  return (
    <div>
      <PageHeader title="Settings" subtitle="Profile, dealership membership, and appearance" />

      <div className="grid max-w-2xl gap-6">
        <form
          onSubmit={handleSubmit}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <h2 className="text-sm font-semibold">User Profile</h2>
          <div>
            <label className="block text-xs text-slate-500">Email</label>
            <input
              disabled
              value={user?.email || ""}
              className="mt-1 w-full rounded-lg border border-slate-200 bg-slate-100 px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-800"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-500">Full Name</label>
            <input
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white"
          >
            Save Profile
          </button>
        </form>

        <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <div>
            <h2 className="text-sm font-semibold">Appearance</h2>
            <p className="text-xs text-slate-500">Current theme: {theme}</p>
          </div>
          <button
            type="button"
            onClick={toggleTheme}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold dark:border-slate-700"
          >
            Switch to {theme === "dark" ? "Light" : "Dark"}
          </button>
        </div>
      </div>
    </div>
  );
}
