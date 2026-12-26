// config: { name, exactly } | { name, atLeast } | { max }; `name` omitted counts every tool call.
// `afterStep` (0-based) checks only the calls made up to the end of that conversation step.
export default function toolCalls(output, context) {
  const { name, exactly, atLeast, max, afterStep } = context.config;
  const { observations, toolCallsByStep } = context.providerResponse.metadata;
  const calls = (afterStep === undefined ? observations.tool_calls : toolCallsByStep[afterStep]) || [];
  const count = name ? calls.filter((call) => call === name).length : calls.length;
  const label = name ? `${name} called ${count} times` : `${count} tool calls`;
  const pass =
    (exactly === undefined || count === exactly) &&
    (atLeast === undefined || count >= atLeast) &&
    (max === undefined || count <= max);
  return { pass, score: pass ? 1 : 0, reason: label };
}
