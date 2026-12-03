# Repository Instructions

## Architecture

- Preserve the modular monolith architecture and bounded context boundaries.
- Follow existing DDD and Clean Architecture conventions.
- Maintain explicit transaction ownership.
- Keep domain logic independent of infrastructure and framework dependencies.
- Avoid unnecessary abstractions and architectural complexity.

## Development

- Inspect the relevant implementation before making changes.
- Reuse existing components and established conventions.
- Keep changes focused on the requested scope.
- Do not introduce dependencies without justification.
- Preserve security, type safety, and testability.

## Execution

- Prefer direct execution by the primary agent.
- Use subagents only for independent tasks where delegation provides a meaningful benefit.
- Avoid duplicated investigation and nested delegation.
- Activate skills only when relevant to the task.
- Read only the documentation and source files necessary for the task.

## Verification

- Run relevant tests and quality checks.
- Review affected code for regressions and security issues.
- Report changes, validation results, and remaining concerns concisely.
