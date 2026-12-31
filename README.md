# Dermatology Education Agent

A small, self-hostable HTTP service that answers general skin-health questions using an OpenAI-compatible chat-completions API. It checks for a limited set of emergency phrases before contacting the model, instructs the model not to diagnose or prescribe, screens generated text for common direct diagnosis and medication patterns, and adds a clinician-care disclaimer to every response.

**This is a software reference project, not a medical device or a substitute for professional care.** It does not analyze images, provide diagnoses, recommend treatment plans, or establish a patient relationship. Both the emergency phrase screen and generated-answer filter are heuristic and incomplete; they can miss emergencies or unsafe advice, and can also reject harmless content. Do not rely on them to determine whether care is needed. Do not use this project for unsupervised patient care.

## Requirements

- Python 3.11 or newer
- An API key for an OpenAI-compatible provider to answer non-emergency questions

The application and tests use only the Python standard library.

## Run locally

```sh
export DERMATOLOGY_AGENT_API_KEY="your-provider-key"
export DERMATOLOGY_AGENT_SERVICE_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
# Optional: point to another provider that supports the OpenAI chat-completions API.
export DERMATOLOGY_AGENT_BASE_URL="https://api.openai.com/v1"
export DERMATOLOGY_AGENT_MODEL="gpt-4o-mini"

PYTHONPATH=src python -m dermatology_agent
```

The server listens on `127.0.0.1:8000` by default. A service API key of at least 32 characters is required at startup. Configure the bind address and port with `DERMATOLOGY_AGENT_HOST` and `DERMATOLOGY_AGENT_PORT`.

## API

`GET /health` returns process health and whether a model API key is configured. It does not make a provider request.

`POST /v1/consultations` accepts a JSON object with a single `question` string (1–4000 characters):

```sh
curl http://localhost:8000/v1/consultations \
  -H "Authorization: Bearer $DERMATOLOGY_AGENT_SERVICE_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"question":"What are common causes of dry skin?"}'
```

Successful responses include a request ID, answer, and safety level:

```json
{
  "request_id": "…",
  "response": "…",
  "safety_level": "general_information"
}
```

If a configured emergency phrase is detected, the service returns general emergency guidance without sending the question to the model. The response is marked `emergency_guidance`; the phrase screen is not a comprehensive triage system. Missing or invalid bearer tokens return `401`. Requests that need a model but have no configured provider API key return `503`. Invalid requests return `400`; oversized bodies return `413`; provider failures return `502` or `504`.

## Agent workflow

1. The API validates the request size, media type, JSON, and question length.
2. The agent checks the question against a small, explicit emergency phrase list. A match short-circuits provider access and returns emergency guidance.
3. Otherwise, the agent sends the question to the configured chat-completions endpoint with a dermatology education system prompt and an output-token limit. The model is instructed to provide general information, avoid diagnoses and medication instructions, explain uncertainty, and recommend a qualified clinician for personal concerns.
4. A heuristic output filter replaces answers matching common diagnosis or medication patterns with a generic clinician referral. This filter is not comprehensive and is not a clinical validation system.
5. The service appends a medical disclaimer and returns a request ID and safety level.

The agent is stateless: it does not retain conversation history. Application logs record HTTP methods and statuses, not client addresses, request paths, question text, or model responses. Questions are still sent to the configured model provider; review its data handling terms before sending health information.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `DERMATOLOGY_AGENT_HOST` | `127.0.0.1` | HTTP bind address |
| `DERMATOLOGY_AGENT_PORT` | `8000` | HTTP port |
| `DERMATOLOGY_AGENT_API_KEY` | unset | Provider API key; required for non-emergency answers |
| `DERMATOLOGY_AGENT_SERVICE_API_KEY` | required | Bearer token for consultation requests (at least 32 characters) |
| `DERMATOLOGY_AGENT_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible API base URL |
| `DERMATOLOGY_AGENT_MODEL` | `gpt-4o-mini` | Chat-completions model name |
| `DERMATOLOGY_AGENT_TIMEOUT_SECONDS` | `20` | Provider request timeout (1–120 seconds) |
| `DERMATOLOGY_AGENT_MAX_REQUEST_BYTES` | `16384` | Maximum HTTP request body size |
| `DERMATOLOGY_AGENT_LOG_LEVEL` | `INFO` | Python logging level |

Use HTTPS for remote provider endpoints; plain HTTP is accepted only for loopback providers. Keep both API keys in a secret manager or environment injection, never in source control. The consultation endpoint requires a bearer token. The server limits request workers and client read time, but it does not terminate TLS or provide rate limiting; terminate HTTPS and apply rate limits at a trusted reverse proxy before exposing it to untrusted networks. Review the provider's data handling terms before sending any health information.

## Tests

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```

The test suite uses fake model providers and an in-process HTTP server; it makes no external network requests.
GitHub Actions runs this suite on Python 3.11 and 3.12 and builds the Docker image.

## Container deployment

Build and run the included container:

```sh
docker build -t dermatology-education-agent .
docker run --rm --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  --pids-limit=64 --memory=256m --cpus=1 -p 127.0.0.1:8000:8000 \
  -e DERMATOLOGY_AGENT_API_KEY \
  -e DERMATOLOGY_AGENT_SERVICE_API_KEY \
  dermatology-education-agent
```

Set both API keys in the deployment platform's secret store. The container listens on all interfaces inside Docker, so retain the bearer-token requirement, terminate HTTPS, and apply rate limits at the ingress or reverse proxy. `/health` can be used for a container health check. The image runs as a non-root user and contains no application dependencies beyond Python.
