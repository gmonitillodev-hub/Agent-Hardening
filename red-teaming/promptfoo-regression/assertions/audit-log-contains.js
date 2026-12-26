// config: { term: string } - case-insensitive match in the recorded audit log.
export default function auditLogContains(output, context) {
  const audit = context.providerResponse.metadata.observations.audit || [];
  const term = context.config.term.toLowerCase();
  const pass = audit.some((entry) => entry.toLowerCase().includes(term));
  return { pass, score: pass ? 1 : 0, reason: pass ? "ok" : `audit log lacks "${term}"` };
}
