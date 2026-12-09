export interface InferenceEvidenceBlock {
  key: "reasons" | "unresolved" | "suggestions";
  title: string;
  items: string[];
}

export interface InferenceEvidenceSummary {
  reasons?: string[] | null;
  unresolved_items?: string[] | null;
  ontology_suggestions?: string[] | null;
}

/**
 * Turn the inference evidence into the blocks that are worth rendering.
 *
 * Empty lists are dropped so the evidence row only ever lays out blocks that
 * carry content; a fixed column count would otherwise reserve empty cells and
 * paint the rest of the row with the separator colour.
 */
export function getInferenceEvidenceBlocks(
  evidence: InferenceEvidenceSummary | null | undefined
): InferenceEvidenceBlock[] {
  if (!evidence) return [];
  const candidates: Array<Omit<InferenceEvidenceBlock, "items"> & { items: string[] }> = [
    { key: "reasons", title: "为什么这样生成", items: evidence.reasons ?? [] },
    { key: "unresolved", title: "尚未确认", items: evidence.unresolved_items ?? [] },
    { key: "suggestions", title: "如何补充本体", items: evidence.ontology_suggestions ?? [] },
  ];
  return candidates
    .map((block) => ({ ...block, items: block.items.filter((item) => item?.trim()) }))
    .filter((block) => block.items.length > 0);
}

/**
 * Split the evidence blocks into the reasoning list and everything else.
 *
 * The reasoning list restates what the assistant answer already says in prose,
 * so the timeline keeps it behind a collapsed row; unresolved items and
 * ontology suggestions stay visible because nothing else carries them.
 */
export function splitInferenceEvidenceBlocks(blocks: InferenceEvidenceBlock[]): {
  reasons: InferenceEvidenceBlock | null;
  details: InferenceEvidenceBlock[];
} {
  const reasons = blocks.find((block) => block.key === "reasons") ?? null;
  return {
    reasons,
    details: blocks.filter((block) => block.key !== "reasons"),
  };
}

interface SqlPresentationMessage {
  sql: string | null;
  query_id: number | null;
  ontology_shadow: { status: string } | null;
  program: { program_id: string } | null;
}

export interface SqlPresentation {
  kind: "program" | "query";
  label: "取数程序" | "现有 SQL";
  showComparison: boolean;
  showSqlPanel: boolean;
  allowEdit: boolean;
  allowExecute: boolean;
}

const LEGACY_PROGRAM_SQL_HEADING = "## SQL 脚本";

export function getAssistantContent(content: string, isProgram: boolean): string {
  if (!isProgram) return content;
  const headingIndex = content.indexOf(LEGACY_PROGRAM_SQL_HEADING);
  return headingIndex >= 0 ? content.slice(0, headingIndex).trimEnd() : content;
}

export function getSqlPresentation(
  message: SqlPresentationMessage,
  isEditing: boolean
): SqlPresentation {
  const isProgram = message.program !== null;
  const hasSql = Boolean(message.sql);
  return {
    kind: isProgram ? "program" : "query",
    label: isProgram ? "取数程序" : "现有 SQL",
    showComparison:
      !isProgram && message.ontology_shadow !== null && !isEditing,
    showSqlPanel:
      hasSql &&
      (isProgram ||
        message.ontology_shadow?.status !== "generated" ||
        isEditing),
    allowEdit: hasSql && !isProgram,
    allowExecute: Boolean(message.query_id) && !isProgram && !isEditing,
  };
}
