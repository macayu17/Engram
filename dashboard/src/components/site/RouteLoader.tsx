"use client";

import { useAsciiScene } from "@/components/site/AsciiScene";

export function RouteLoader() {
  const { preRef } = useAsciiScene("torus", { padding: 0, onPaper: true });

  return (
    <div role="status" className="grid min-h-80 place-items-center bg-paper">
      <div className="w-[min(440px,86vw)] text-center">
        <pre ref={preRef} aria-hidden="true" className="m-0 whitespace-pre font-mono leading-[1.38] text-line motion-reduce:hidden" />
        <p className="mt-1.5 font-mono text-xs text-ink-muted">Loading page…</p>
      </div>
    </div>
  );
}
