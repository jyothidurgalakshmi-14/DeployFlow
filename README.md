# DeployFlow — Automated Application Deployment Using Jenkins and Docker

Complete academic project with a Python/Flask **administration and developer portal backed by MySQL 8 (PyMySQL)**, a containerized demonstrator application, a Jenkins pipeline, pytest quality gates, automated health verification, deployment history, and a responsive DevOps-themed interface.

Everything is included as editable source code. The original background image is stored locally, so the UI has no external image dependency.

## 1. Requirements

- Windows 10/11 or Linux.
- Python **3.10.11** recommended (3.10+).
- MySQL Server 8.0 running locally; PyMySQL connects directly to MySQL. No ORM is used.
- Chrome or Edge.
- For actual CI/CD: Git, a GitHub repository, Docker Desktop (Linux containers and Compose), Jenkins LTS with the plugins in `jenkins/plugins.txt`.
- An optional local Jenkins Docker Compose stack is provided.
- Internet access is needed to install Python packages, Docker images, Jenkins plugins, and access GitHub.

## 2. Quick Start — Windows (Portal + MySQL)

1. Extract this ZIP and open the `DeployFlow` directory.
2. Install Python 3.10.11 and select **Add Python to PATH**. Install MySQL Server 8.0, configure a password, and start the MySQL service.
3. Double-click `INSTALL_REQUIREMENTS.bat` to create `.venv`, install the packages, and copy `.env.example` to `.env`.
4. Open `.env` with Notepad. Enter your **actual MySQL account and password**. For example:

   ```ini
   DB_BACKEND=mysql
   MYSQL_HOST=127.0.0.1
   MYSQL_PORT=3306
   MYSQL_USER=root
   MYSQL_PASSWORD=YOUR_MYSQL_PASSWORD
   MYSQL_DATABASE=deployflow
   ADMIN_PASSWORD=Admin@12345!
   ```

   If your password contains special characters like `#`, quote the value in `.env`.

   The portal attempts to create the database if it is missing and the account has permission. It creates the five tables and initial admin automatically.

   If you prefer to initialize manually, execute `setup_mysql.sql` in MySQL Workbench or the MySQL CLI. A dedicated account with permissions only on the project database is recommended; see the SQL comments.

5. Double-click `START_PORTAL.bat` (or use the commands below). Open **http://localhost:5000**.
6. Initial admin login: **admin / Admin@12345!** (unless changed before first launch). Change this password in My Profile immediately. Register an ordinary developer account using the ten registration fields. No admin account can be created through public registration.
7. In the portal, select **Start pipeline → Local verification** for a working demonstration without Jenkins.

   Run once normally, then select **Demonstrate failing test**. Inspect the staged results, console output, test counts, JUnit XML, and CSV history. Test failure stops later stages.

   Local verification runs real pytest and a temporary local HTTP check. It explicitly does **not** claim Docker deployment.

### Equivalent Command Prompt Instructions

```bat
cd path\to\DeployFlow
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
notepad .env
python app.py
```

Do not copy `.env.example` over an already configured `.env`.

To run tests:

```bat
python -m pytest -q
```

Alternatively, double-click `RUN_TESTS.bat`.

### Linux / macOS

```sh
cd DeployFlow
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # only on first setup
# Edit .env using your actual MySQL password
python app.py
```

### Optional Isolated Local Test Database

If MySQL is not yet installed and you only need to check the interface, set `DB_BACKEND=sqlite` in `.env`.

This creates `data/deployflow.db` instead of using MySQL.

**MySQL is the default and the requested portal backend.**

The separate ReleaseBoard sample app intentionally uses SQLite in its own Docker volume so the sample can run without exposing a second database service. No sample data is mixed with portal users or sessions.

Switching backends does not migrate existing data.

## 3. Full Jenkins and Docker Execution

Follow [`docs/JENKINS_SETUP.md`](docs/JENKINS_SETUP.md) for:

- GitHub upload
- Jenkins initialization
- API token configuration
- GitHub webhook configuration
- Real Docker build and rollout
- Test-failure demonstration
- Troubleshooting

**Do not commit `.env` or credentials to GitHub.**

The supplied `Jenkinsfile` is the actual pipeline, not a simulated success generator.

Application URLs:

| Component | URL |
|---|---|
| Portal | http://localhost:5000 |
| Jenkins | http://localhost:8080 |
| Deployed sample application | http://localhost:8081 (after successful Jenkins build) |
| Standalone sample application | http://localhost:8000 |

To run the standalone sample application without Docker, use `START_SAMPLE.bat`.

## 4. Project Modules

| Developer | Administrator |
|---|---|
| Register (10 fields), login, logout | Dedicated role-based dashboard |
| Dashboard and live stage progress | View all registered users |
| Start local verification | Start configured Jenkins pipeline |
| View own pipeline runs and reports | View all runs, results, and audit events |
| Download logs, JUnit, and CSV | Jenkins API connection check and build history |
| Update personal profile/password | View automatic GitHub/Jenkins-triggered builds |

Admin can enable developer Jenkins access through `ALLOW_USER_JENKINS=true` in `.env` only for trusted users.

The form never permits executing arbitrary scripts or repositories.

Flask session cookies contain opaque session IDs. Only hashed IDs are stored in the database, with 30-minute sliding expiry, logout revocation, CSRF token, and role checks.

Passwords are hashed with scrypt.

## 5. Project Structure

```text
DeployFlow/
│
├── app.py                         Flask routes, authentication, portal
├── config.py                      Environment configuration
├── database.py                    PyMySQL adapter, schema initialization, sessions
├── mysql_schema.sql                MySQL schema (automatically applied)
├── setup_mysql.sql                 Optional database/account setup
├── schema.sql                      SQLite alternative/test schema
├── pipeline.py                     Local runner and Jenkins API client
│
├── templates/                      All portal HTML pages
├── static/                         Local CSS, JS, icons and background art
├── sample_app/                     Independent Flask ReleaseBoard task app
│
├── Dockerfile                      Test and production build targets
├── Jenkinsfile                     Actual seven-stage pipeline
├── docker-compose.yml              Optional local Jenkins controller
├── jenkins/                        Jenkins Dockerfile and plugins
├── ci/                             Health verification, controlled deployment, fail test
├── tests/                           Automated application, portal and Jenkins adapter tests
├── docs/                            Setup, requirements traceability and test report
│
├── requirements.txt                Python dependencies including PyMySQL
├── .env.example                    Configuration template
└── *.bat                            Windows installation, start and test scripts
```

## 6. Common Issues

- **Access denied for user:** Start MySQL, verify the username and password in `.env`, and use your actual account. Do not change the authentication plugin unnecessarily; `PyMySQL[rsa]` supports MySQL 8 authentication.
- **Can't connect to MySQL server:** Start the MySQL Windows service and check port 3306 (or your configured port).
- **Database permission error:** Run `setup_mysql.sql` as root and grant the dedicated application account access. The app creates tables on first start; it does not overwrite existing users.
- **No module named ...:** Run the installation script and start the app using the virtual environment. Execute `python -m pip install -r requirements.txt`.
- **Blank or occupied port:** Stop the other server or update `PORT` in `.env` if necessary. Never enable Flask debug mode for shared access.
- **Initial admin not found:** First startup creates one automatically. If an existing database has an admin, changing `.env` does not reset its password. Change it through the profile; do not delete the database casually.
- **Jenkins/API/Docker problems:** See the detailed Jenkins guide.

## 7. Scope and Verification

The portal and local sample are designed for a single-process academic demo, not a production multi-tenant CI platform.

The optional Jenkins controller has root-equivalent access to the Docker host and must be used only on your own machine with trusted code.

Jenkins and Docker must be running on your machine for live deployment.

Browser and Python tests were executed here using the isolated SQLite test backend. Actual MySQL 8 and Jenkins/Docker/GitHub integration require local verification.

See `docs/TEST_RESULTS.md` for details.