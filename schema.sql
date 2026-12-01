PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE COLLATE NOCASE, class_name TEXT NOT NULL DEFAULT '', role TEXT NOT NULL CHECK(role IN ('student','staff')), password_hash TEXT NOT NULL, avatar BLOB, avatar_type TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS password_resets (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, location TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', found_at TEXT NOT NULL, pickup TEXT NOT NULL, photo BLOB NOT NULL, photo_type TEXT NOT NULL, created_by INTEGER NOT NULL REFERENCES users(id), status TEXT NOT NULL DEFAULT 'available' CHECK(status IN ('available','reserved','delivered')), created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS requests (id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id), user_id INTEGER NOT NULL REFERENCES users(id), proof TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','denied','delivered')), created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, decided_by INTEGER REFERENCES users(id));
CREATE UNIQUE INDEX IF NOT EXISTS request_active ON requests(item_id,user_id) WHERE status IN ('pending','approved','delivered');
CREATE UNIQUE INDEX IF NOT EXISTS request_winner ON requests(item_id) WHERE status IN ('approved','delivered');
CREATE TABLE IF NOT EXISTS favorites (user_id INTEGER NOT NULL REFERENCES users(id), item_id INTEGER NOT NULL REFERENCES items(id), PRIMARY KEY(user_id,item_id));
CREATE TABLE IF NOT EXISTS notifications (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), message TEXT NOT NULL, request_id INTEGER REFERENCES requests(id), read_at TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS rate_limits (key TEXT PRIMARY KEY, count INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS request_user ON requests(user_id,created_at);
CREATE INDEX IF NOT EXISTS notification_user ON notifications(user_id,created_at);
