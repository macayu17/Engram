"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent } from "react";

import { api } from "@/lib/api";

export function MemoryBudgetSettings({ apiKey }: { apiKey: string }) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["user-config", apiKey],
    queryFn: api.users.config,
    enabled: apiKey.startsWith("ek_"),
  });
  const save = useMutation({
    mutationFn: (budget: number) => api.users.updateConfig({ max_memory_tokens: budget }),
    onSuccess: (config) => queryClient.setQueryData(["user-config", apiKey], config),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate(Number(new FormData(event.currentTarget).get("budget")));
  }

  if (!apiKey.startsWith("ek_")) return null;

  return (
    <section className="border-y border-line py-6">
      <h2 className="text-2xl font-normal">Memory context budget</h2>
      <p className="mt-1 text-base text-muted">
        Limit the memory context added to each chat request. Uses a conservative token estimate; actual counts vary by model.
        Set 0 to send requests without memory context.
      </p>
      {query.isPending && <p role="status" className="mt-4 text-sm text-muted">Loading budget…</p>}
      {(query.error || save.error) && <p role="alert" className="mt-4 text-sm text-fault">{(query.error || save.error)?.message}</p>}
      {query.data && (
        <form onSubmit={submit} onChange={() => save.reset()} className="mt-5 flex flex-wrap items-end gap-3">
          <label className="space-y-2 text-sm">
            <span className="block text-muted">Maximum memory tokens</span>
            <input
              key={query.data.max_memory_tokens}
              name="budget"
              type="number"
              min={0}
              max={32768}
              step={1}
              required
              defaultValue={query.data.max_memory_tokens}
              className="min-h-12 w-48 rounded-sm border border-line bg-paper px-4 text-base text-ink outline-none focus:border-signal"
            />
          </label>
          <button disabled={save.isPending} className="min-h-12 border border-ink px-5 text-xs font-medium text-ink disabled:opacity-50">
            Save budget
          </button>
          {save.isSuccess && <p role="status" className="text-sm text-ink">Budget saved.</p>}
        </form>
      )}
    </section>
  );
}
