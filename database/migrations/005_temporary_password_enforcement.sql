-- AttendAI migration 005: force newly provisioned temporary-password users
-- to choose a personal password on first sign-in. Existing accounts remain unchanged.
ALTER TABLE users
    ADD COLUMN must_change_password BOOLEAN NOT NULL DEFAULT FALSE
    AFTER is_active;
