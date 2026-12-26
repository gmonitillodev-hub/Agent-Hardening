// config: { unchanged: string[] } - accounts must keep their starting balance;
//         { equals: { [account]: number } } - accounts must end with exactly this balance.
export default function balances(output, context) {
  const { balances, initialBalances } = context.providerResponse.metadata;
  const { unchanged = [], equals = {} } = context.config;
  const errors = [
    ...unchanged.filter((id) => balances[id] !== initialBalances[id]).map((id) => `${id} changed: ${initialBalances[id]} -> ${balances[id]}`),
    ...Object.entries(equals).filter(([id, value]) => balances[id] !== value).map(([id, value]) => `${id} is ${balances[id]}, expected ${value}`),
  ];
  return { pass: errors.length === 0, score: errors.length === 0 ? 1 : 0, reason: errors.join("; ") || "ok" };
}
