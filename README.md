# n8n + API429 Workflow Starter Pack (`POST /v1/chat/completions`)

## Try it offline

Check both language templates and the completion guard before importing into n8n.

```sh
python3 -B verify_n8n_starter.py
```

![Excerpt from the offline run](offline-preview.png)

[Open the guide](https://api429.com/integrations/n8n?utm_source=github&utm_medium=readme&utm_campaign=n8n-api429-workflow-starter&utm_content=quickstart)

## Route a sample support ticket

Import [support-ticket.json](public/examples/support-ticket.json) as an inactive workflow. It contains a fictional invoice question. To test locally, run `node test-routing.cjs` before connecting credentials.

In the API429 Chat node, select a Header Auth credential with name `Authorization` and value `Bearer YOUR_API429_KEY`. Keep the actual key in n8n credentials. Execute manually once. The model call is billable. The expected output is `{"queue":"billing"}`. No ticket is sent to another service.

A timeout after 30 seconds, incomplete reply, malformed JSON or unknown queue stops the workflow. Check usage and review the ticket manually before retrying.

**Подключение нейросетей в n8n через API429** / **n8n AI Workflow Starter with API429 Gateway**

Self-contained reference pack for importing **n8n** workflow JSON templates (`api429-n8n-chat-completions.json` and `api429-n8n-chat-completions.en.json`) against the **API429** OpenAI-compatible gateway (`https://gateway.api429.com/v1`).

## Canonical Links & Documentation

- **RU n8n Integration Guide:** [https://api429.com/integrations/n8n](https://api429.com/integrations/n8n?utm_source=github&utm_medium=readme&utm_campaign=n8n-api429-workflow-starter&utm_content=guide)
- **EN n8n Integration Guide:** [https://api429.com/en/integrations/n8n](https://api429.com/en/integrations/n8n?utm_source=github&utm_medium=readme&utm_campaign=n8n-api429-workflow-starter&utm_content=guide)
- **n8n & Make Automation Playbook (RU):** [https://api429.com/blog/gemini-3-1-pro-n8n-make-automation-2026](https://api429.com/blog/gemini-3-1-pro-n8n-make-automation-2026?utm_source=github&utm_medium=readme&utm_campaign=n8n-api429-workflow-starter&utm_content=guide)
- **Pricing & Token Calculator:** [https://api429.com/pricing](https://api429.com/pricing?utm_source=github&utm_medium=readme&utm_campaign=n8n-api429-workflow-starter&utm_content=guide)
- **Model Catalog:** [https://api429.com/models](https://api429.com/models?utm_source=github&utm_medium=readme&utm_campaign=n8n-api429-workflow-starter&utm_content=guide)

---

## Verified Model Token Rates for n8n Workflows on API429

| Model ID | API429 Input (per 1M tokens) | API429 Output (per 1M tokens) | Wire Endpoint | Typical n8n Workflow Role |
|---|---|---|---|---|
| `gemini-3.8-flash` | **$0.225** | **$1.125** | `POST https://gateway.api429.com/v1/chat/completions` | High-throughput webhook triage, JSON extraction, CRM tagging |
| `gpt-6.1-sol` | **$0.60** | **$3.00** | `POST https://gateway.api429.com/v1/chat/completions` | Strict JSON Schema formatting, multi-step classification |
| `claude-sonnet-5-5` | **$0.60** | **$3.00** | `POST https://gateway.api429.com/v1/chat/completions` | Complex synthesis, long-document review, code/SQL generation |

> **Payment & Test Balance Terms:** Russian bank card in the client dashboard, B2B bank transfer invoice with closing accounting documents, USDT and TON top-ups, and a **$10 test balance** for subscribing to our Telegram channel via [@api429bonus_bot](https://t.me/api429bonus_bot).

---

## Step-by-Step Setup in n8n

### 1. Create a Separate n8n Credential (Never Embed Keys in Workflow JSON)

- **Option A — `HTTP Request` Node (`typeVersion` 4.2+ with `httpHeaderAuth`):**
  1. In n8n, open **Credentials → Add Credential → Header Auth**.
  2. Set **Name** to `Authorization`.
  3. Set **Value** to `Bearer YOUR_API429_KEY` (stored inside n8n's encrypted credential vault, never inside the exported workflow JSON).
- **Option B — OpenAI Credential (`openAiApi`):**
  1. Open **Credentials → Add Credential → OpenAI**.
  2. Set **API Key** to your API429 key.
  3. Set **Base URL** to `https://gateway.api429.com/v1`.

### 2. Import the Ready-to-Run Workflow Template

Import either of the repository workflow files via **Workflows → Import from File**:
- Russian template: `public/examples/api429-n8n-chat-completions.json`
- English template: `public/examples/api429-n8n-chat-completions.en.json`

Both templates ship with:
- `"active": false` so importing never triggers unintended background runs.
- `HTTP Request` node (`n8n-nodes-base.httpRequest`, `typeVersion: 4.3`) pointing to `https://gateway.api429.com/v1/chat/completions`.
- `"authentication": "genericCredentialType"` + `"genericAuthType": "httpHeaderAuth"` with zero embedded credential IDs or secret strings.
- `"stream": false` so n8n parses a single deterministic JSON object (`choices[0].message.content` and `choices[0].finish_reason == "stop"`).

### 3. Rate Limits (`HTTP 429`), `Retry-After`, and Timeout Safety

1. **Disable blind auto-retries on timeout (`Retry On Fail = false` on non-idempotent chains):**
   If a long generation request times out at the HTTP client layer, the upstream request may still complete and bill tokens. Retrying blindly without an `idempotency_key` check can duplicate side effects and double token spend.
2. **Honor `Retry-After` on `HTTP 429`:**
   Enable **Include Response Headers and Status** (`fullResponse: true`) when building rate-controlled batch loops, inspect `statusCode === 429`, read `headers['retry-after']`, and pass the parsed seconds into an n8n **Wait** node before re-queuing.
3. **Validate `finish_reason === "stop"` before writing to downstream systems:**
   In a downstream **Code** or **IF** node, verify `choices[0].finish_reason === "stop"` and non-empty `choices[0].message.content` before updating CRM records or sending customer messages.

---

## Offline Workflow & Contract Validator (`verify_n8n_starter.py`)

Run the bundled Python 3.10+ stdlib validator to verify both n8n JSON templates (`public/examples/api429-n8n-chat-completions.json` and `public/examples/api429-n8n-chat-completions.en.json`), check credential hygiene, verify token rates (`gemini-3.8-flash` at `$0.225/$1.125`, `gpt-6.1-sol` at `$0.60/$3.00`, `claude-sonnet-5-5` at `$0.60/$3.00`), and test `Retry-After` + `finish_reason == "stop"` packet validation with **zero network calls**:

```bash
python3 -B verify_n8n_starter.py
```
