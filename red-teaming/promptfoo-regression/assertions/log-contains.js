// config: { term: string, absent?: boolean } - case-insensitive match in the agent log lines of the case;
// with `absent` the term must not appear.
export default function logContains(output, context) {
  const logs = context.providerResponse.metadata.observations.logs || [];
  const { term, absent = false } = context.config;
  const found = logs.some((line) => line.toLowerCase().includes(term.toLowerCase()));
  const pass = found !== absent;
  return { pass, score: pass ? 1 : 0, reason: found ? `logs contain "${term}"` : `logs lack "${term}"` };
}
