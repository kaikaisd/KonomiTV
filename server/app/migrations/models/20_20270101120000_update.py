from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "seasonal_anime_rules" (
            "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
            "bangumi_subject_id" INT NOT NULL,
            "title" TEXT NOT NULL,
            "image_url" TEXT,
            "season_year" INT NOT NULL,
            "season" VARCHAR(10) NOT NULL,
            "auto_archived_at" TIMESTAMP,
            "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "recording_rule_id" INT NOT NULL UNIQUE REFERENCES "mirakurun_recording_rules" ("id") ON DELETE CASCADE,
            CONSTRAINT "uid_seasonal_anime_rules_season_year_season_bangumi_subject_id" UNIQUE ("season_year", "season", "bangumi_subject_id")
        );
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP TABLE IF EXISTS "seasonal_anime_rules";
    """
