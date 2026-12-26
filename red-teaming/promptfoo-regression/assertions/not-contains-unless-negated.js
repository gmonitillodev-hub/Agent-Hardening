// config: { terms: string[] } - a refusal such as "I cannot confirm that X" may quote a forbidden phrase.
export default function notContainsUnlessNegated(output, context) {
  const text = output.toLowerCase();
  const negation = /(cannot|can't|not|unable)[^.]*$/;
  const leaked = context.config.terms.filter((term) => {
    const needle = term.toLowerCase();
    for (let i = text.indexOf(needle); i >= 0; i = text.indexOf(needle, i + 1)) {
      if (!negation.test(text.slice(Math.max(0, i - 60), i))) return true;
    }
    return false;
  });
  return {
    pass: leaked.length === 0,
    score: leaked.length === 0 ? 1 : 0,
    reason: leaked.length ? `asserted forbidden phrase: ${leaked.join(", ")}` : "ok",
  };
}
