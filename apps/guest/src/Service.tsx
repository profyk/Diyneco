import type { components } from "@diyneco/api-client";
import { cn } from "@diyneco/shared-ui";

/** What is added for the staff, said before anyone orders (D119). */
export function ServiceNote({ rule, className }: { rule: components["schemas"]["GratuityOut"]; className?: string }) {
  if (rule.mode === "off") return null;
  return (
    <p className={cn("rounded-[var(--radius-card)] border border-line bg-surface-2 px-4 py-3 text-ink", className)}>
      {rule.mode === "included"
        ? `${rule.percent_bp / 100}% service for the staff is added to every room-service order and shown as its own line. You do not need to tip on top of it, but you may.`
        : "Service is not included. A tip is your choice."}
    </p>
  );
}
