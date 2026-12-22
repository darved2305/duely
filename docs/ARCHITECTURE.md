# How it works

## The one idea

**The model reads. Code decides. A person settles.**

The model's only job is to say what an email says. It has no tools, it sees one customer at a time, and nothing it returns can name an action. Everything that follows (stop chasing, send, hand over) is ordinary code with tests. This is the workflow pattern from Anthropic's *Building effective agents*, not an autonomous agent, because the steps are known in advance and mistakes cost money and goodwill.

<p align="center"><img src="../assets/architecture.svg" alt="How Duely works: customers, the worker with its five steps, Groq, PostgreSQL and the workspace" width="100%"></p>

## Reading a reply

<p align="center"><img src="../assets/reading.svg" alt="How one email is read" width="100%"></p>

`agent/reader.py` is the harness. Each step runs only when the one before it is not enough.

1. **Hostile emails** that try to instruct the agent go straight to a person. No model sees them.
2. **Shortcuts** handle whole messages that can only mean one thing, such as "Ok" or "Unsubscribe". Free.
3. **The cache** returns the reading of an identical email in the same situation.
4. **`gpt-oss-20b`** reads it, forced into a strict JSON schema.
5. **The calendar** replaces the model's date arithmetic. The model finds the words "this Friday", and `agent/dates.py` works out the day.
6. **Six checks** compare the answer with the email: the quote is really there, the amounts are really there, the dates match the words, the invoices belong to this customer, nothing is incomplete, and no sign of a payment, complaint, promise or request to stop was missed.
7. **A failed check** sends the email to `gpt-oss-120b`, with the exact reason, and then to `qwen3.8-27b`. If none passes, a person reads it.

Nobody asks the model how confident it is, because models are poor judges of that. Everything is judged by something that can be verified.

## Learning from people

When a person corrects a reading, they can let the agent remember it. The note is added to the prompt the next time **that customer** writes, and nobody else's. It is a hint and not a rule: the reading still has to pass the same six checks, so a bad note cannot invent a promise or a payment. Without notes the prompt never changes, so Groq can reuse it.

## Matching bank payments

`domain/bank.py` is plain code, because this has right answers. It works out the sender from a reference the customer gave, a name, a taught name or initials. Then it explains the amount: an exact invoice, a group that adds up in only one way, tax deducted at source, a credit note the customer asked for, or an amount they promised. A payment is **certain** only when both the sender and the amount fit. Every clue is shown, for and against, and a person confirms.

Replies make this better: once customers have written what they paid and quoted a reference, more payments become certain.

## Answering questions

The model only sorts the question into one of 16 kinds. `services/answers.py` works out the answer from the database, so a figure cannot be made up, and a question can never change anything.

## Fallbacks and rate limits

Groq gives each model its own limits, so a second model is also spare capacity.

- `agent/quota.py` is a token bucket for each model, shared by all workers through one Postgres row. It reserves tokens **before** asking, so a request that would be refused is never sent. It learns the account's real limits from Groq's response headers.
- A model at its limit is skipped at once and the next one answers.
- A model that keeps failing is rested for 20 seconds by a circuit breaker.
- If every model is busy, the job waits as long as Groq says. That does not count as a failure.
- If Groq is unreachable for 30 minutes, a person is asked to read the email.

## Never twice, never lost

| What could go wrong | What prevents it |
|---|---|
| Two workers pick up the same work | `FOR UPDATE SKIP LOCKED` on jobs and timers |
| A decision is saved but its email is not queued | Both are written in one transaction (outbox) |
| The worker dies while sending | The row says `sending`. The next attempt looks in the sent folder first |
| The same step is sent twice | A unique key on invoice, cycle and step |
| The same reply arrives twice | A unique key on Message-ID |
| The customer answers just before the next email | Timers wait while a reply is unread, and the state is checked again at the moment of sending |
| "The other one" is read before the first reply | One lane for each customer, read in order |
| Two people decide at once | A version number on every invoice, and the second gets a clear message |
| A double click | An idempotency key |
| The worker watching the inbox dies | An advisory lock passes to another worker |

Email cannot be exactly-once. If a crash happens and the sent folder cannot be reached, the agent sends again: a second reminder is better than a silent gap.

## The clock

Every business date comes from one clock in the database, and its speed can change at any time. At 1 day = 1 minute, the playbook takes 10 minutes and a promise for next month can still expire during a demo. Retries and leases use real time and never touch it.

Timers are two columns on the invoice, `next_timer` and `next_at`. When a customer promises to pay, that one update cancels the next email. There is no scheduled job left behind to forget.

## Security

- **Recipients:** mail only goes to addresses matching `ALLOWED_RECIPIENTS`, checked at the moment of sending.
- **Strangers:** knowing an invoice number is not enough. An email from an unknown address waits for a person.
- **New addresses:** the agent never switches to a new address by itself, because that is how invoice fraud starts.
- **Injection:** Meta's *Rule of Two* says an agent should not combine untrusted input, private data and the power to act. The model has the first, a little of the second, and none of the third.

## Folders

```
backend/src/followup/
  domain/     The rules. Pure functions: no database, no clock, no network
  agent/      Reading replies: prompt, schema, shortcuts, checks, Groq, limits, cascade
  mail/       Building, parsing, matching, SMTP and IMAP
  db/         Tables, queue, events, clock, shared limits
  services/   One file for each thing the agent does, joining the parts above
  worker/     The long-running process
  api/        HTTP and live updates
  demo/       A local mail server, and someone to play the customers
backend/evals/     The answer key and the grader for the real models
backend/tests/     Unit, integration and end-to-end
frontend/src/      api, app, components, features (one folder for each page), lib
```

Imports go one way: `domain` knows nothing about the rest.

## Scaling up

Workers and API processes hold no state, so more of each can be started. A worker holds about ten database connections, so Postgres's default of 100 is enough for eight. Reads are answered with a 304 when nothing changed, and open tabs share one live connection.

Measured on a laptop with 50,000 invoices and 200,000 events:

| | |
|---|---|
| Queue | 3,500 jobs a second |
| Timers | 1,000 due emails found, decided and queued in 0.11 s |
| Overview query | 7 ms |
| Needs attention, invoices and activity queries | Under 3 ms each |

The real limits are outside: Gmail allows 500 emails a day, and Groq's free plan allows 100 requests a day for each model. At a larger scale the first change would be a proper sending service, which means one new file in `mail/`.

## What I left out, and why

- **Redis:** Postgres already does the queue, the cache and the limits, inside the same transactions.
- **An agent framework:** the loop is about 40 lines, and every line of it needs to be explainable.
- **Sign-in:** the API only listens on this computer by default. Put sign-in in front of it before real customers go in.
- **Reading attachments:** a payment screenshot is listed by name for the person who checks the bank.
