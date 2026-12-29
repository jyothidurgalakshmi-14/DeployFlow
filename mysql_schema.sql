-- MySQL 8 schema; used automatically at portal startup.
CREATE TABLE IF NOT EXISTS users (
 id CHAR(36) PRIMARY KEY, username VARCHAR(40) UNIQUE NOT NULL, email VARCHAR(120) UNIQUE NOT NULL,
 full_name VARCHAR(100) NOT NULL, phone VARCHAR(24) NOT NULL, organization VARCHAR(100) NOT NULL,
 department VARCHAR(80) NOT NULL, city VARCHAR(80) NOT NULL, state VARCHAR(80) NOT NULL,
 password_hash VARCHAR(255) NOT NULL, role ENUM('ADMIN','USER') NOT NULL, created_at BIGINT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS sessions (
 sid_hash CHAR(64) PRIMARY KEY, user_id CHAR(36) NOT NULL, expires_at BIGINT NOT NULL,
 FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE, INDEX sessions_expiry_idx(expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS runs (
 id CHAR(36) PRIMARY KEY, owner_id CHAR(36) NOT NULL, mode ENUM('LOCAL','JENKINS') NOT NULL,
 title VARCHAR(100) NOT NULL, demo_failure TINYINT NOT NULL DEFAULT 0, status VARCHAR(20) NOT NULL,
 created_at BIGINT NOT NULL, started_at BIGINT, finished_at BIGINT, queue_id BIGINT, build_number BIGINT,
 commit_sha VARCHAR(64), log MEDIUMTEXT NOT NULL, error TEXT, total_tests INT, failed_tests INT,
 skipped_tests INT, deployed_url TEXT, FOREIGN KEY(owner_id) REFERENCES users(id), INDEX runs_owner_idx(owner_id,created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS stages (
 run_id CHAR(36) NOT NULL, ordinal INT NOT NULL, name VARCHAR(100) NOT NULL,
 status VARCHAR(20) NOT NULL DEFAULT 'PENDING', detail VARCHAR(400) NOT NULL DEFAULT '', started_at BIGINT, finished_at BIGINT,
 PRIMARY KEY(run_id,ordinal), FOREIGN KEY(run_id) REFERENCES runs(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS audit (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, actor_id CHAR(36), event VARCHAR(100) NOT NULL,
 detail VARCHAR(500) NOT NULL, created_at BIGINT NOT NULL,
 FOREIGN KEY(actor_id) REFERENCES users(id), INDEX audit_actor_idx(actor_id,created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
