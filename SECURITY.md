# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's private vulnerability reporting
(**Security → Report a vulnerability** on this repository). We aim to acknowledge reports within 3 working days
and to agree on a fix and disclosure timeline with you.

Helpful details: affected endpoint or file, steps to reproduce, impact, and any proof of concept. Never include
real customer photos or personal data.

## Scope

In scope: the Django backend, the control console, the public website and its try-on JavaScript, the GPU
service, and the deployment configuration in `infra/`.

## Design commitments

- Camera frames and body/face landmarks stay on the shopper's device.
- Uploaded photos (photo try-on) need explicit consent, live in private storage, and are deleted automatically.
- Credentials are entered in the console and stored encrypted; they are never logged or returned by APIs.
- Dependencies are audited and secrets scanned in CI.
