export function formatTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" });
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("it-IT", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatLatency(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(1).replace(".", ",")} s`;
}

export function formatTokens(
  tokens: number | null | undefined,
  source?: string
): string {
  if (tokens === null || tokens === undefined) return "—";
  const formatted = Math.round(tokens).toLocaleString("it-IT");
  if (source === "mock") return `${formatted} (demo)`;
  if (source === "estimated") return `≈ ${formatted} (stima)`;
  return formatted;
}

export function formatCost(cost: number | null | undefined, source?: string): string {
  if (cost === null || cost === undefined) {
    if (source === "mock") return "N/D (demo)";
    return "N/D";
  }
  return `$${cost.toFixed(4).replace(".", ",")}`;
}

export function formatDifficultyLabel(diff: string | null | undefined): {
  label: string;
  tone: "green" | "amber" | "red" | "neutral";
} {
  switch ((diff || "").toLowerCase()) {
    case "low":
      return { label: "Bassa", tone: "green" };
    case "medium":
      return { label: "Media", tone: "amber" };
    case "high":
      return { label: "Alta", tone: "red" };
    case "unknown":
      return { label: "Sconosciuta", tone: "neutral" };
    default:
      return { label: "—", tone: "neutral" };
  }
}

export function formatStrategyLabel(strategy: string | null | undefined): {
  label: string;
  shortLabel: string;
  tone: "green" | "purple" | "blue" | "neutral";
} {
  switch (strategy) {
    case "direct":
      return { label: "Nessun dibattito", shortLabel: "Diretto (A)", tone: "neutral" };
    case "debate_judge":
      return { label: "Attiva dibattito", shortLabel: "Dibattito + Judge", tone: "green" };
    case "debate_judge_verify":
      return {
        label: "Dibattito + Verifica",
        shortLabel: "Dibattito + Verifica",
        tone: "purple",
      };
    case "simulate_judge":
      return {
        label: "Simulazione + Judge",
        shortLabel: "Simulazione (E)",
        tone: "blue",
      };
    case "always":
      return { label: "Always (B)", shortLabel: "Always (B)", tone: "purple" };
    case "adaptive_no_verify":
      return {
        label: "Adattiva senza verifica (C)",
        shortLabel: "Adattiva no ver. (C)",
        tone: "blue",
      };
    case "adaptive":
      return { label: "Adaptiva (D)", shortLabel: "Adaptiva (D)", tone: "blue" };
    case "simulate":
      return { label: "Simulazione (E)", shortLabel: "Simulazione (E)", tone: "blue" };
    case "verify":
      return { label: "Verifica (tutti)", shortLabel: "Verifica", tone: "purple" };
    default:
      return { label: "In attesa", shortLabel: "—", tone: "neutral" };
  }
}

export function formatOriginBadge(origin: string | null | undefined): {
  label: string;
  tone: "green" | "purple" | "amber" | "neutral";
} {
  if (origin === "experiment") return { label: "Esperimento", tone: "purple" };
  if (origin === "chat") return { label: "Chat manuale", tone: "green" };
  if (origin === "ambiguous") return { label: "Origine ambigua", tone: "amber" };
  return { label: "Origine N/D", tone: "neutral" };
}

export function formatRunStatus(status: string | null | undefined): {
  label: string;
  tone: "green" | "purple" | "amber" | "red" | "neutral";
} {
  switch (status) {
    case "completed":
      return { label: "Completato", tone: "green" };
    case "failed":
      return { label: "Errore", tone: "red" };
    case "cancelled":
      return { label: "Annullato", tone: "neutral" };
    case "debating":
      return { label: "Dibattito", tone: "purple" };
    case "verifying":
      return { label: "Verifica", tone: "amber" };
    case "judging":
      return { label: "Valutazione Judge", tone: "amber" };
    case "coding":
    case "analyzing":
    case "routing":
    case "finalizing":
    case "queued":
    case "running":
      return { label: "In corso", tone: "purple" };
    default:
      return { label: status || "Pronto", tone: "neutral" };
  }
}

export function formatVerdict(verdict: string | null | undefined): {
  label: string;
  tone: "green" | "amber" | "neutral";
} {
  switch (verdict) {
    case "approved":
      return { label: "Soluzione approvata", tone: "green" };
    case "changes_requested":
      return { label: "Modifiche richieste", tone: "amber" };
    default:
      return { label: "Valutazione incerta", tone: "neutral" };
  }
}
