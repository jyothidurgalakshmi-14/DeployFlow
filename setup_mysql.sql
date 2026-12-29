-- Optional manual setup as MySQL root (the portal can also create its database automatically).
CREATE DATABASE IF NOT EXISTS deployflow CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
-- Recommended dedicated database account: uncomment and set your own strong password.
-- CREATE USER IF NOT EXISTS 'deployflow_app'@'localhost' IDENTIFIED BY 'REPLACE_WITH_YOUR_OWN_PASSWORD';
-- GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, INDEX, REFERENCES ON deployflow.* TO 'deployflow_app'@'localhost';
-- Set matching MYSQL_USER / MYSQL_PASSWORD in .env. Tables and admin are created by app.py.
