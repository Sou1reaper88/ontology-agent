import assert from "node:assert/strict";
import {
  getInferenceEvidenceBlocks,
  splitInferenceEvidenceBlocks,
} from "../src/features/chat/messagePresentation";

// Only the filled list survives, so the grid never reserves empty columns.
assert.deepEqual(
  getInferenceEvidenceBlocks({
    reasons: ["仅交付子需求“沉默 1 个月”清单"],
    unresolved_items: [],
    ontology_suggestions: [],
  }),
  [
    {
      key: "reasons",
      title: "为什么这样生成",
      items: ["仅交付子需求“沉默 1 个月”清单"],
    },
  ]
);

// Order stays stable when every list has content.
assert.deepEqual(
  getInferenceEvidenceBlocks({
    reasons: ["r"],
    unresolved_items: ["u"],
    ontology_suggestions: ["s"],
  }).map((block) => block.key),
  ["reasons", "unresolved", "suggestions"]
);

// Blank entries and missing lists are dropped instead of rendering empty bullets.
assert.deepEqual(
  getInferenceEvidenceBlocks({
    reasons: ["   ", ""],
    unresolved_items: ["口径需人工确认"],
    ontology_suggestions: null,
  }),
  [{ key: "unresolved", title: "尚未确认", items: ["口径需人工确认"] }]
);

// No evidence at all means the whole section is skipped.
assert.deepEqual(getInferenceEvidenceBlocks(null), []);
assert.deepEqual(getInferenceEvidenceBlocks(undefined), []);
assert.deepEqual(
  getInferenceEvidenceBlocks({
    reasons: [],
    unresolved_items: [],
    ontology_suggestions: [],
  }),
  []
);

// The reasoning list is split out so the timeline can collapse it, while the
// actionable blocks stay expanded.
const allBlocks = getInferenceEvidenceBlocks({
  reasons: ["r"],
  unresolved_items: ["u"],
  ontology_suggestions: ["s"],
});
const splitAll = splitInferenceEvidenceBlocks(allBlocks);
assert.equal(splitAll.reasons?.key, "reasons");
assert.deepEqual(
  splitAll.details.map((block) => block.key),
  ["unresolved", "suggestions"]
);

const splitNoReasons = splitInferenceEvidenceBlocks(
  getInferenceEvidenceBlocks({ unresolved_items: ["u"] })
);
assert.equal(splitNoReasons.reasons, null);
assert.deepEqual(
  splitNoReasons.details.map((block) => block.key),
  ["unresolved"]
);

assert.deepEqual(splitInferenceEvidenceBlocks([]), { reasons: null, details: [] });

console.log("chat inference evidence tests passed");