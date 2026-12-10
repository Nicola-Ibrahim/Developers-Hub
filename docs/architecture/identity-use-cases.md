# Identity use cases

Identity owns accounts and browser sessions. A protected use case gets an immutable
`AuthenticatedPrincipal` from its Dishka `Scope.ACTION` context. IdentityFacade validates
the signed token, revalidates the database session and credential version in the action's
Unit of Work, checks CSRF for browser mutations, asks OPA, then resolves the handler. Project
selection and project membership are not part of Identity; Hub authorizes each project target.

The API tree has no frontend application. API consumers should remove login project fields,
stop calling the removed active-project endpoint, and read project membership from Hub. The
browser principal no longer contains project memberships or a CSRF secret. OpenAPI is the
updated public contract.

## CQRS operations

| Operation | Inputs | Handler dependencies and result | Authorization | Disposition |
| --- | --- | --- | --- | --- |
| `LoginCommand` | `user_name`, `password` | User and session repositories, password/token services; `LoginResult` | Public login; throttling and rejected attempts persist | Retained. Facade coordinates credential read, password verification outside the transaction, and atomic throttle/session persistence. |
| `LogoutCommand` | None | Session repository and principal; `None` | OPA: authenticated user owns the current session | Retained. |
| `GetProfileQuery` | None | User repository and principal; `AccountProfile` | OPA: authenticated user owns the profile | Renamed from `ProfileQuery` / `ReadProfileHandler`. |
| `UpdateProfileCommand` | Nullable `display_name` | User repository and principal; `AccountProfile` | OPA: authenticated user owns the profile; valid CSRF | Retained. Null clears the display name. |
| `ChangePasswordCommand` | `current_password`, `new_password` | User/session repositories, password hasher and principal; `None` | OPA: authenticated user owns the account; valid CSRF; credential version is rechecked before persistence | Retained. Password verification and hashing occur between short read and write transactions. |
| `CreateUserCommand` | `user_name`, `password` | User repository and password hasher; `UserCreated` | Internal Facade entry point; OPA system action | Retained. Removed caller/actor ID. |
| `SetUserStatusCommand` | `user_id`, `active` | User, session and project-access repositories; `UserStatusChanged` | Internal Facade entry point; OPA system action; last-admin rule remains | Retained. Removed caller/actor ID. |
| `ListSessionsQuery` | `limit`, nullable cursor, nullable current-session filter | Session repository and principal; tuple of `SessionDetails` | OPA: authenticated user owns the session collection | Retained. Removed actor and current-session IDs from the query. |
| `RevokeSessionCommand` | `session_id` | Session repository and principal; `None` | OPA checks confirmed target existence and session ownership; valid CSRF | Retained. |
| `RevokeAllSessionsCommand` | None | Session repository and principal; revoked count (`int`) | OPA: authenticated user owns the session collection; valid CSRF | Retained. Removed actor ID and wrapper result. |
| `StartPasswordSetupCommand` | `user_id` | User repository, token generator and hasher; `PasswordSetupStarted` | Internal Facade entry point; OPA system action | Retained as an internal setup capability. The current create-user command already sets a password; no API consumer exists in this repository, so this is a removal candidate if no external administrative workflow consumes setup links. |
| `CompletePasswordSetupCommand` | Secret, new password | User/session repositories, password hasher and token hasher; `None` | Public possession-of-secret flow | Retained because no replacement recovery workflow is established. |

## Consolidated session-security operations

| Former CQRS operation | Replacement | Inputs / result | Authorization and disposition |
| --- | --- | --- | --- |
| `AuthenticateSessionQuery` / `AuthenticateSessionHandler` | `IdentityFacade.authenticate()` | Raw session token and transport CSRF facts at the trusted boundary; `AuthenticatedPrincipal` | No longer a business message. Signed JWT, active account, session expiry/revocation, credential version, session refresh, and CSRF are checked in one ACTION transaction. |
| `RotateCsrfCommand` / `RotateCsrfHandler` | `IdentityFacade.recover_csrf()` | Cookie-backed session and validated request origin; new CSRF token | No general CSRF bypass. OPA requires the authenticated owner of the existing session; the session is locked and the digest is rotated atomically. |
| `SelectActiveProjectCommand` | Removed | None | Frontend-managed project selection replaces server-side session state. Hub independently authorizes each project request. |

## Persistence and migration

The new Alembic revision `91dc3a7b2f10` drops `browser_sessions.selected_project_id` and its
foreign key. Existing migration history is unchanged. Login tokens now carry a UUID session ID
in the signed `jti`; the repository requires both that ID and the token digest when loading a
session, so contextual identity is verified again against persistent session state. Existing
browser tokens used a random non-UUID `jti` and will fail validation after this deployment;
users will need to sign in again. This is the compatibility cost of establishing the trusted
user/session pair before resolving ACTION-scoped handlers without a preliminary database
transaction.
