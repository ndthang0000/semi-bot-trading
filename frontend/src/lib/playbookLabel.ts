// The stored strategy key remains stable across display name changes.
export const LINE_REACTION_LABEL = "Line Reaction V2";

export function displayPlaybook(key: string, fallback = key) {
  return key === "line_reaction_v1" ? LINE_REACTION_LABEL : fallback;
}
