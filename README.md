# Muse Coding Harness

A small open source coding harness for Muse AI users who want to save
their Muse usage limit.

## Purpose

Muse is a great planner and reviewer, but reading a whole repository,
writing code, running tests and fixing errors burns a lot of tokens.
This harness moves that heavy execution loop to any OpenAI compatible
model endpoint you already have access to, for example NVIDIA NIM or
OpenRouter free models.

The flow stays supervised and safe:

1. Muse, or you, writes one clear task with a check command.
2. The worker model reads files, makes the smallest change, and runs
   the check inside a jailed workspace directory.
3. Errors go back to the worker model until the check passes.
4. Muse reviews the final diff. Nothing is merged, deployed or
   published by this harness.

## Safety rules built in

- The worker can only touch files inside the workspace you give it.
- Secret files such as env files and private keys are blocked.
- The worker cannot merge, deploy, publish or change billing.
- Every step is logged, so the supervisor can audit the work.
- API keys come from your environment variable and are never printed
  or written to disk by this harness.

## Quick start

Python 3.10 or newer, no dependencies.

```bash
export HARNESS_BASE_URL=https://integrate.api.nvidia.com/v1
export HARNESS_MODEL=<model id from your provider>
export HARNESS_API_KEY=<your key, keep it secret>

python3 harness.py \
  --workspace /path/to/your/repo \
  --task "Fix the failing test in tests/test_login.py" \
  --check "python3 -m pytest tests/test_login.py -q"
```

OpenRouter works the same way with
`HARNESS_BASE_URL=https://openrouter.ai/api/v1` and a free model id.

## Tests

```bash
python3 -m pytest tests/ -q
```

The tests use a fake model, so they need no API key and no network.

## Credits

Created by BitsServer IT Lab and Kamran Ahmad, with Tony, a Muse AI
assistant, as the supervising planner and reviewer.

Inspired by the harness design ideas in Google Research Harness2:
system prompt, guardrails, memory, skills, scripts and lessons after
every task. This project is an independent small implementation and
is not affiliated with Google or Meta.

## License

MIT. Use it, fork it, and help the Muse community save tokens.
