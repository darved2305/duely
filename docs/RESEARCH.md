# What I read, and what I took from it

Each source is here because it changed something in the code.

## Building agents

| Source | What I used |
|---|---|
| Anthropic, [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) | A workflow with fixed steps, not an autonomous agent. Routing, and programmatic checks between steps |
| Anthropic, [Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) | The model gets one email and one customer's open invoices, and nothing else |
| Anthropic, [Writing tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents) | Errors that say what to fix. A failed check is passed to the next model in plain words |
| Anthropic, [Multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system) | Durable state and resuming after errors. Grading the end state, not the path |
| Anthropic, [Harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents) | Every step leaves a record that the next one can pick up |
| Anthropic, [Trustworthy agents](https://www.anthropic.com/research/trustworthy-agents) | People approve what matters and are not asked about the rest |
| OpenAI, [A practical guide to building agents](https://openai.com/business/guides-and-resources/a-practical-guide-to-building-ai-agents/) | Hand over after repeated failure and for high-stakes actions. Smaller models for simple tasks |
| OpenAI, [Guardrails and human review](https://developers.openai.com/api/docs/guides/agents/guardrails-approvals) | Checks run automatically, decisions wait for a person |
| Google Cloud, [Agentic design patterns](https://docs.cloud.google.com/architecture/choose-design-pattern-agentic-ai-system) | The human-in-the-loop pattern |
| HumanLayer, [12-factor agents](https://github.com/humanlayer/12-factor-agents) | Own the control flow. The rules are a stateless function of state and event |

## Security

| Source | What I used |
|---|---|
| Meta, [Agents Rule of Two](https://ai.meta.com/blog/practical-ai-agent-security/) | The part that reads untrusted email cannot act |
| Google DeepMind and ETH Zurich, [CaMeL](https://arxiv.org/abs/2503.18813) | Keep untrusted text away from control flow by design, not by asking the model nicely |
| [Design patterns for securing LLM agents](https://arxiv.org/abs/2506.08837) | The model picks from a fixed set of answers |
| Anthropic, [Prompt injection defences](https://www.anthropic.com/research/prompt-injection-defenses) | No model is immune, so the design assumes one will be fooled |

## Speed, cost and accuracy

| Source | What I used |
|---|---|
| [FrugalGPT](https://arxiv.org/abs/2305.05176) | Cheap model first, stronger one only when needed |
| [RouteLLM](https://arxiv.org/abs/2406.18665) | Compared with routing up front. A cascade fits better here, because answers can be checked |
| Google Research, [Speculative cascades](https://research.google/blog/speculative-cascades-a-hybrid-approach-for-smarter-faster-llm-inference/) | How the rule for passing work on decides the quality |
| [Can LLMs express their uncertainty?](https://arxiv.org/abs/2306.13063) | Never ask the model how sure it is |
| [Let me speak freely?](https://arxiv.org/abs/2408.02442) | Strict formats can hurt reasoning, so the arithmetic moved into code |
| OpenAI, [Latency optimisation](https://developers.openai.com/api/docs/guides/latency-optimization) | "Don't default to an LLM": the shortcuts and the calendar |
| Groq, [Structured outputs](https://console.groq.com/docs/structured-outputs), [prompt caching](https://console.groq.com/docs/prompt-caching), [rate limits](https://console.groq.com/docs/rate-limits) | Strict schemas, a fixed prompt prefix, and limits learned from response headers |
| Anthropic, [Demystifying evals](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) | Real cases, code graders, both sides tested, and reading every failure |
| OpenAI, [Evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices) | Typical, edge and adversarial cases in one set |

## The backend

| Source | What I used |
|---|---|
| Stripe, [Idempotency](https://stripe.com/blog/idempotency) | Idempotency keys, and backing off with jitter |
| Brandur Leach, [Idempotency keys in Postgres](https://brandur.org/idempotency-keys) | Commit before and after every outside call, never during |
| Brandur Leach, [Postgres job queues](https://brandur.org/postgres-queues) | Short claims and partial indexes, so the queue stays fast |
| AWS, [Timeouts, retries and backoff](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/) | Retry in one place only: the queue |
| AWS, [Safe retries](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) | The same key with a different request is refused |
| Chris Richardson, [Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html) | The email is saved with the decision that caused it |
| Prisma, [Postgres already has SKIP LOCKED](https://www.prisma.io/blog/you-dont-need-a-job-queue-postgres-already-has-skip-locked) | Leases instead of long locks. NOTIFY only wakes workers |
| Martin Fowler, [Circuit breaker](https://martinfowler.com/bliki/CircuitBreaker.html) | Resting a failing model, then trying it once |
| Alistair Cockburn, [Hexagonal architecture](https://alistair.cockburn.us/hexagonal-architecture) | The rules run without a database, a network or a clock |
| [The twelve-factor app](https://12factor.net/) | Settings in the environment, stateless processes |
| [RFC 5322](https://www.rfc-editor.org/rfc/rfc5322) and [RFC 3834](https://www.rfc-editor.org/rfc/rfc3834) | Matching replies by Message-ID, and recognising automatic replies |

For the long pages I read the sections that affect this design. For the papers I relied on the abstracts.
