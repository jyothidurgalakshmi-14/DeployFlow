# Requirements traceability

Based on the supplied academic project document, with the requested MySQL backend and expanded account/session interface. The separate sample app uses SQLite for self-contained container testing and persistence.

| Requirement | Implementation |
|---|---|
| Source management | GitHub repo and SCM checkout in Jenkinsfile; documented setup |
| Automatic pipeline | GitHub push trigger with SCM polling fallback |
| Jenkins continuous integration | Declarative seven-stage Jenkinsfile |
| Install dependencies | Pinned requirements, isolated test image |
| Automated build | Python compileall in local verification and container test image |
| Unit and integration tests | pytest tests, JUnit XML, actual failure exit code |
| Gate release on successful tests | Docker production build and deploy stages are after test gate |
| Docker image | Separate production target, nonroot app user, healthcheck |
| Automated container deployment | ci/deploy.sh candidate, promote, verify |
| Deployment health verification | Actual HTTP status, DB query and build version |
| Failed test prevents deployment | Explicit demo failure parameter plus verified local failure path |
| Previous deployment remains on test failure | Production/deployment stages never execute on a failing test |
| Rollout recovery | Previous managed container retained through final verification; best-effort rollback |
| Monitoring and logs | Jenkins APIs, queue/build IDs, progressive logs, optional stage API |
| Web UI | Responsive local CSS and JavaScript; original project-themed background |
| User registration | Full name, username, email, phone, organization, department, city, state, password, confirm password |
| Secure sessions | Hashed opaque ID persisted in DB, idle expiry, POST logout, CSRF |
| Admin login and role | Automatically seeded admin, role-restricted pages |
| User isolation | Owner checks on records, reports, logs, and scoped dashboard |
| Admin users | User directory, global pipeline records, audit, Jenkins settings |
| Pipeline reports | Live status, stage details, test counts, JUnit XML (local), CSV and logs |
| Automatic build visibility | Jenkins recent builds, including webhook/poll-triggered builds |
| Database | MySQL 8 via PyMySQL for portal; schema and optional setup SQL; SQLite fallback/test |
| Sample application | ReleaseBoard task add/toggle/delete, persistent data, health/version API |
| Installation | Windows batch files, shell launch script, `.env.example` |
| Documentation | Setup, operation, test evidence and limitations |

## Data model

- `users`: identity, profile, password hash, role.
- `sessions`: SHA-256 token digest, user foreign key, expiry.
- `runs`: owner, mode, title, status, timestamps, remote job IDs, test summary, log.
- `stages`: run foreign key, order, name, state, details and timestamps.
- `audit`: actor foreign key, event and timestamp.

MySQL uses `BIGINT` millisecond timestamps, InnoDB tables, unique usernames/emails, bounded field lengths and parameterized queries. Passwords, session tokens and integration API token are not displayed in the admin or reporting interface.
