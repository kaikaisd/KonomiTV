from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "recording_backups" (
            "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
            "target_name" VARCHAR(255) NOT NULL,
            "file_path" TEXT NOT NULL,
            "file_hash" VARCHAR(255) NOT NULL,
            "file_size" BIGINT NOT NULL,
            "remote_path" TEXT NOT NULL,
            "status" VARCHAR(255) NOT NULL,
            "attempt_count" INT NOT NULL DEFAULT 0,
            "error_message" TEXT,
            "next_retry_at" TIMESTAMP,
            "uploaded_at" TIMESTAMP,
            "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "updated_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "recorded_video_id" INT REFERENCES "recorded_videos" ("id") ON DELETE SET NULL,
            CONSTRAINT "uid_recording_backups_target_name_file_hash" UNIQUE ("target_name", "file_hash")
        );
        CREATE INDEX IF NOT EXISTS "idx_recording_backups_target_name" ON "recording_backups" ("target_name");
        CREATE INDEX IF NOT EXISTS "idx_recording_backups_status" ON "recording_backups" ("status");
        CREATE TABLE IF NOT EXISTS "recording_backup_targets" (
            "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
            "name" VARCHAR(255) NOT NULL UNIQUE,
            "first_enabled_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP TABLE IF EXISTS "recording_backup_targets";
        DROP INDEX IF EXISTS "idx_recording_backups_status";
        DROP INDEX IF EXISTS "idx_recording_backups_target_name";
        DROP TABLE IF EXISTS "recording_backups";
    """
