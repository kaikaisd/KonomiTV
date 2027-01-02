from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "seasonal_anime_rules" ADD "air_date" DATE;
        ALTER TABLE "seasonal_anime_rules" ADD "is_channel_selection_pending" INT NOT NULL DEFAULT 0;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "seasonal_anime_rules" DROP COLUMN "air_date";
        ALTER TABLE "seasonal_anime_rules" DROP COLUMN "is_channel_selection_pending";
    """
