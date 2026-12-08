# AI providers and failover

GrowthOS uses one provider-independent AI interface (`app/ai/`) with ordered,
capability-aware failover. It never claims unlimited free usage: every provider
is subject to its own quota, and GrowthOS additionally meters AI requests per
workspace (`AI_REQUESTS_PER_WORKSPACE_PER_DAY`).

## Provider eligibility

Eligibility is about genuine ongoing no-cost access, not adapter support.
`AI_FALLBACK_ORDER` defaults to the production pool only:
`gemini,groq,cloudflare`.

| Provider | Eligibility | Adapter | Endpoint | Key variable | Model variable | Structured output |
| --- | --- | --- | --- | --- | --- | --- |
| Google Gemini | **production pool** (free-tier limits) | `GeminiClient` | `generativelanguage.googleapis.com` | `GEMINI_API_KEY` | `GEMINI_MODEL` | native JSON + response schema |
| Groq | **production pool** (free-tier limits) | `GroqClient` | `https://api.groq.com/openai/v1` | `GROQ_API_KEY` | `GROQ_MODEL` | JSON mode + local validation |
| Cloudflare Workers AI | **production pool** (free daily allocation) | `CloudflareClient` | `.../accounts/<id>/ai/v1` | `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` | `CLOUDFLARE_MODEL` | JSON mode/prompt + local validation |
| NVIDIA NIM | development/prototyping only | `NvidiaClient` | `https://integrate.api.nvidia.com/v1` | `NVIDIA_API_KEY` | `NVIDIA_MODEL` | JSON mode + local validation |
| Cohere | trial/testing only (not a production fallback) | `CohereClient` | `https://api.cohere.com/v2/chat` | `COHERE_API_KEY` | `COHERE_MODEL` | JSON mode + local validation |
| SambaNova Cloud | **disabled** (no confirmed ongoing no-cost access) | `SambaNovaClient` | `https://api.sambanova.ai/v1` | `SAMBANOVA_API_KEY` | `SAMBANOVA_MODEL` | JSON mode + local validation |
| OpenAI | paid; not in the default pool | `OpenAIClient` | `https://api.openai.com/v1` | `OPENAI_API_KEY` | `OPENAI_MODEL` | strict JSON schema |
| Anthropic | paid; not in the default pool | `AnthropicClient` | `https://api.anthropic.com/v1` | `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL` | forced tool use |

In **production**, only the production pool is eligible and the chain fails
closed: no environment override (`AI_PROVIDER`, `AI_FALLBACK_ORDER`, model or
key variables) can activate a trial, development or paid provider. NVIDIA and
Cohere are eligible only outside production. SambaNova stays disabled unless
genuine no-cost access is established in code and configuration.

### Model verification

Model catalogues change; ids are environment-driven and never invented.

- **Gemini:** existing default `gemini-3.6-flash` (retired ids are remapped).
- **Groq:** default `openai/gpt-oss-120b`, verified on Groq's official
  supported-models page (production text model, 131,072-token context) and
  live-tested through this adapter with JSON output on 2026-12-09.
- **Cloudflare Workers AI:** default `@cf/openai/gpt-oss-120b`, verified live
  through this adapter with JSON output on 2026-12-09. Other ids come from the
  [model catalogue](https://developers.cloudflare.com/workers-ai/models/).
- **NVIDIA NIM, Cohere, SambaNova:** set `<PROVIDER>_MODEL` from that
  provider's catalogue.

Only providers with a key **and** a model are activated. Vision routing stays
conservative: only Gemini/OpenAI are marked vision-capable by the catalogue.

## Configuration

| Variable | Purpose |
| --- | --- |
| `AI_PROVIDER` | Preferred provider, tried first. |
| `AI_FALLBACK_ORDER` | Priority order for the rest (default: `gemini,groq,cloudflare`). |
| `AI_DISABLED_PROVIDERS` | Comma-separated providers to exclude entirely. |
| `AI_MODEL` | Model for the preferred provider (existing behaviour). |
| `<PROVIDER>_MODEL` | Per-provider model override. |
| `<PROVIDER>_STRUCTURED_MODE` | `json_schema`, `json_object` or `prompt` for OpenAI-compatible providers. Use `prompt` if a model rejects `response_format`. |
| `AI_MAX_PROVIDER_ATTEMPTS` | Bounded attempts per provider (default 2). |
| `CLOUDFLARE_ACCOUNT_ID` | Required for Cloudflare. |

A legacy `AI_API_KEY` applies to the preferred provider.

## Failover behaviour

`AIService` (`app/ai/registry.py`):

- Tries eligible providers in order for the requested capability.
- Retries transient failures (5xx, timeouts, connection errors) with jittered
  exponential backoff, bounded by `AI_MAX_PROVIDER_ATTEMPTS` and an overall
  deadline of 1.5× the request timeout.
- Does **not** hammer auth failures (401/403/404) or exhausted quota (429 with
  quota/billing text); it moves to the next provider.
- Opens a circuit breaker after 3 consecutive failures for 60 s, then retries
  (half-open behaviour) and closes on success.
- Validates every structured response with Pydantic before accepting it; invalid
  output moves to the next provider.
- Never silently downgrades a vision request to a text-only provider.

## Diagnostics

`GET /api/v1/ai/status` returns the configured provider order, each provider's
capabilities, circuit state, calls/failures, last failure kind, last latency and
a short sanitized error. It never returns keys, prompts or user data.

## Free-tier limits

Provider free tiers change without notice and often have per-minute,
per-day and token limits. GrowthOS therefore:

- does not claim unlimited or uninterrupted free usage;
- retries conservatively and fails over instead of hammering;
- keeps its own workspace AI meter;
- treats a provider outage as degraded service, not as fabricated output.

Eligibility-specific notes:

- **Gemini, Groq, Cloudflare Workers AI** are used only within their free
  allowances. Groq publishes paid per-token pricing as well; GrowthOS does not
  use a paid plan.
- **NVIDIA NIM** uses available credits for development/prototyping only.
- **Cohere** trial credits are for testing only and are not a production
  fallback.
- **SambaNova** remains disabled until genuine ongoing no-cost access exists.

Check each provider's current pricing/limits before relying on it.

## Account setup links

- Gemini: <https://aistudio.google.com/app/apikey> · docs <https://ai.google.dev/gemini-api/docs>
- Groq: <https://console.groq.com/keys> · docs <https://console.groq.com/docs>
- Cloudflare Workers AI: <https://dash.cloudflare.com/profile/api-tokens> · docs <https://developers.cloudflare.com/workers-ai/>
- SambaNova: <https://cloud.sambanova.ai/> · docs <https://docs.sambanova.ai/>
- NVIDIA NIM: <https://build.nvidia.com/> · docs <https://docs.nvidia.com/nim/>
- Cohere: <https://dashboard.cohere.com/api-keys> · docs <https://docs.cohere.com/>
- OpenAI: <https://platform.openai.com/api-keys>
- Anthropic: <https://console.anthropic.com/settings/keys>

## Troubleshooting

| Symptom | Meaning | Action |
| --- | --- | --- |
| `auth` | Invalid/missing key or model not available to the key | Check the key and model id. |
| `quota` | Free-tier quota exhausted | Wait for reset or rely on another provider. |
| `rate_limit` | Short-term limit | Backoff is automatic; add providers for resilience. |
| `transient` / timeout | Provider slow or down | Automatic retry/fallback; watch `/ai/status`. |
| `invalid_output` | Model returned non-conforming JSON | Next provider is tried; check the model's structured-output mode. |
| All providers failed | No usable provider | Check `/ai/status`, keys and provider status pages. |

## Known limitations

- Vision routing is conservative: only Gemini and OpenAI are marked
  vision-capable by the model catalogue; other providers are text-only until a
  specific model is verified.
- JSON-mode providers rely on the prompt plus local Pydantic validation rather
  than server-enforced schemas.
- Automated tests mock provider HTTP. Live calls require real credentials and
  are not part of CI.
- The Cohere adapter accepts text only.
