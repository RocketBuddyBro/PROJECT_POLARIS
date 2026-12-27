# Security Placeholder

This folder is reserved for HMAC signing, replay protection, trust scoring,
authentication helpers, and RBAC.

## Current files

- `__init__.py`: package marker only.

## Dependencies

- None currently.
- `python-jose`, `passlib`, and `python-multipart` are present in
  `requirements.txt` for future authentication work.

## Change rules

- Never commit real signing keys or JWT secrets.
- Keep cryptographic operations deterministic and testable.
- Do not weaken verification to make demos pass.
