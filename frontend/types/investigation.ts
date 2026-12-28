export type Diagnosis = {
  root_cause: string;
  explanation: string;
  fix: string;
  kubectl_commands: string[];
  prevention: string;
  confidence: number;
  confidence_reason: string;
};

export type InvestigationResult = {
  status: "success" | "partial";
  no_issues_detected?: boolean;
  diagnosis: Diagnosis | null;
  diagnosis_error: string | null;
  history_error: string | null;
};

export type HistoryItem = {
  id: string;
  created_at: string;
  namespace: string;
  root_cause: string | null;
  confidence: number | null;
  status: string;
};

export type ClusterContext = { context: string | null; cluster: string; current: boolean };
