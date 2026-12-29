# Test results and verification

Testing environment: Python 3.12 (application source targets Python 3.10+), Flask and pytest, isolated test SQLite files, Chromium headless. No real MySQL 8 server, Docker daemon, Jenkins controller or GitHub credentials were available in the test environment.

| Verification | Result |
|---|---|
| Python pytest suite (sample app, portal, mocked Jenkins monitor) | 19 passed |
| Local normal build | 8 actual sample pytest cases passed, local HTTP health check passed; Docker stages skipped |
| Local failing demo | 9 actual sample tests, 1 intentional failure; later delivery stages skipped |
| Browser workflow | Registration, user/admin login and logout, actual local pipeline runs, live polling, history, admin settings/users, task create/toggle, mobile layout passed |
| Shell deployment script | Shell syntax check passed |
| MySQL backend | PyMySQL dependency installed; mocked parameterization, write transaction and rollback tests passed; real server integration not executed |
| Live Jenkins/Docker/GitHub | Not executed; configure and verify with the Jenkins setup guide |

Run your own local tests: `python -m pytest -q`. The intentional failure test is only run when selected; do not expect the default suite to fail. After configuring MySQL, verify registration, login and session persistence, create a local pipeline, inspect MySQL Workbench tables, restart the portal, and confirm history. Then follow the live Jenkins verification in `JENKINS_SETUP.md`.
