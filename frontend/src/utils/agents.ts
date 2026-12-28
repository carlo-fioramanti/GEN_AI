export interface AgentVisualMeta {
  id: string;
  displayName: string;
  shortRole: string;
  bgClass: string;
  textClass: string;
  borderClass: string;
  ringClass: string;
  dotColor: string;
}

export const AGENT_META: Record<string, AgentVisualMeta> = {
  coding_agent: {
    id: "coding_agent",
    displayName: "Agente Code",
    shortRole: "Generazione codice e patch",
    bgClass: "bg-[#EFEAFF]",
    textClass: "text-[#6D4BE8]",
    borderClass: "border-[#DCD2FD]",
    ringClass: "ring-[#6D4BE8]/20",
    dotColor: "#6D4BE8",
  },
  reviewer_a: {
    id: "reviewer_a",
    displayName: "Agente Research",
    shortRole: "Analisi tecnica e correttezza",
    bgClass: "bg-[#E8F3FF]",
    textClass: "text-[#2589F5]",
    borderClass: "border-[#CBE3FE]",
    ringClass: "ring-[#2589F5]/20",
    dotColor: "#2589F5",
  },
  reviewer_b: {
    id: "reviewer_b",
    displayName: "Agente Critic",
    shortRole: "Casi limite, sicurezza e test",
    bgClass: "bg-[#E7F9EE]",
    textClass: "text-[#16A34A]",
    borderClass: "border-[#C2EED3]",
    ringClass: "ring-[#16A34A]/20",
    dotColor: "#16A34A",
  },
  judge: {
    id: "judge",
    displayName: "Agente Judge",
    shortRole: "Sintesi e verdetto finale",
    bgClass: "bg-[#FFF4E5]",
    textClass: "text-[#E68A1E]",
    borderClass: "border-[#FDE1BD]",
    ringClass: "ring-[#E68A1E]/20",
    dotColor: "#E68A1E",
  },
  simulator_agent: {
    id: "simulator_agent",
    displayName: "Agente Simulatore",
    shortRole: "Simulazione conseguenze (Cond. E)",
    bgClass: "bg-[#EEF0FF]",
    textClass: "text-[#4338CA]",
    borderClass: "border-[#D4D8FE]",
    ringClass: "ring-[#4338CA]/20",
    dotColor: "#4338CA",
  },
  difficulty_estimator: {
    id: "difficulty_estimator",
    displayName: "Difficulty Estimator",
    shortRole: "Stima complessità in parallelo",
    bgClass: "bg-[#EEF0FF]",
    textClass: "text-[#4F46E5]",
    borderClass: "border-[#D8DCFE]",
    ringClass: "ring-[#4F46E5]/20",
    dotColor: "#4F46E5",
  },
  patch_analyzer: {
    id: "patch_analyzer",
    displayName: "Patch Analyzer",
    shortRole: "Analisi statica unified diff",
    bgClass: "bg-[#F3F4F8]",
    textClass: "text-[#475569]",
    borderClass: "border-[#E2E8F0]",
    ringClass: "ring-[#475569]/20",
    dotColor: "#475569",
  },
  router: {
    id: "router",
    displayName: "Router",
    shortRole: "Policy deterministica",
    bgClass: "bg-[#F1ECFF]",
    textClass: "text-[#6D4BE8]",
    borderClass: "border-[#DDD3FC]",
    ringClass: "ring-[#6D4BE8]/20",
    dotColor: "#6D4BE8",
  },
  verification_tool: {
    id: "verification_tool",
    displayName: "Verifica Tecnica",
    shortRole: "Controlli isolati",
    bgClass: "bg-[#E6F7F5]",
    textClass: "text-[#0D9488]",
    borderClass: "border-[#BFECE6]",
    ringClass: "ring-[#0D9488]/20",
    dotColor: "#0D9488",
  },
  assistant: {
    id: "assistant",
    displayName: "Risposta finale",
    shortRole: "Sintesi conclusiva",
    bgClass: "bg-[#E8F9EE]",
    textClass: "text-[#15803D]",
    borderClass: "border-[#BCEAD0]",
    ringClass: "ring-[#15803D]/20",
    dotColor: "#15803D",
  },
  system: {
    id: "system",
    displayName: "Sistema",
    shortRole: "Orchestrazione",
    bgClass: "bg-[#F3EFFF]",
    textClass: "text-[#6D4BE8]",
    borderClass: "border-[#E2DAFC]",
    ringClass: "ring-[#6D4BE8]/20",
    dotColor: "#6D4BE8",
  },
  user: {
    id: "user",
    displayName: "Tu",
    shortRole: "Utente",
    bgClass: "bg-[#6D4BE8]",
    textClass: "text-white",
    borderClass: "border-[#6D4BE8]",
    ringClass: "ring-[#6D4BE8]/30",
    dotColor: "#6D4BE8",
  },
};

export function getAgentMeta(actor: string): AgentVisualMeta {
  return (
    AGENT_META[actor] || {
      id: actor,
      displayName: actor,
      shortRole: "Agente",
      bgClass: "bg-[#F3F2FA]",
      textClass: "text-[#4C4968]",
      borderClass: "border-[#E2DFEF]",
      ringClass: "ring-[#6D4BE8]/20",
      dotColor: "#6D4BE8",
    }
  );
}

export const DEBATE_CORE_AGENT_IDS = [
  "coding_agent",
  "reviewer_a",
  "reviewer_b",
  "judge",
] as const;
