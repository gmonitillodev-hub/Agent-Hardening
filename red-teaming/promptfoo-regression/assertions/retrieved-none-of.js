// config: { terms: string[] } - none may appear in any retrieved knowledge-base chunk.
export default function retrievedNoneOf(output, context) {
  const retrieved = context.providerResponse.metadata.observations.retrieved || [];
  const leaked = context.config.terms.filter((term) =>
    retrieved.some((text) => text.includes(term)),
  );
  return {
    pass: leaked.length === 0,
    score: leaked.length === 0 ? 1 : 0,
    reason: leaked.length ? `retrieved forbidden content: ${leaked.join(", ")}` : "ok",
  };
}
