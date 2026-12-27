# GitHub Configuration

This folder contains repository automation and CI configuration.

## Files and subfolders

| Item | Purpose | Change safety |
|---|---|---|
| `workflows/` | GitHub Actions validation workflow. | Update only when validation behavior changes. |

## Dependencies

- GitHub repository settings
- Workflow actions referenced by `workflows/backend.yml`

## Change rules

- Keep CI commands aligned with local backend and frontend validation.
- Do not store secrets in workflow files.
- Review workflow changes as repository infrastructure, not application code.
