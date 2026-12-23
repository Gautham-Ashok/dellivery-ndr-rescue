# Development instructions

## Scope and clarity

- Implement only the phase the user explicitly requests. Leave future phases untouched.
- Build incrementally in small modules that the solo developer can explain.
- Explain code and engineering decisions in beginner-friendly language.
- Avoid unnecessary abstractions and dependencies.
- Never commit or push automatically.

## Privacy and customer care

- Configure the pilot dataset directory through `PILOT_DATA_DIR` in the ignored
  local `.env`. Leave the template value blank. Never hardcode personal filesystem
  paths in tracked files. Read original pilot files in place without modifying them.
- Never commit API keys, credentials, private reference materials or customer datasets.
- Never include customer personally identifiable information (PII) in logs or LLM prompts.
- Never promise refunds, discounts or free delivery.
- Honor STOP immediately. Stop customer outreach without asking for confirmation.

## Correctness

- Require explicit confirmation before modifying a shipment. STOP is the exception
  to confirmation and does not authorize unrelated shipment changes.
- Use deterministic business rules for irreversible actions. A model response
  alone must never trigger one.
- Make TMS writes idempotent so retrying the same operation has no additional effect.
- Preserve the exact required evaluation endpoint contracts. Verify them against
  the original specifications before implementation.
- Write tests for every implemented business rule, including failure cases.

## Documentation

- Update README.md as the project changes. Separate planned work from working features.
- Maintain an honest AI assistance log in README.md describing contributions and checks.
- Never fabricate performance metrics or test results.
