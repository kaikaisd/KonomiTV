from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "recorded_videos" ADD COLUMN "packet_drop_count" INT;
        ALTER TABLE "recorded_videos" ADD COLUMN "packet_error_count" INT;
        ALTER TABLE "recorded_videos" ADD COLUMN "packet_scramble_count" INT;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "recorded_videos" DROP COLUMN "packet_scramble_count";
        ALTER TABLE "recorded_videos" DROP COLUMN "packet_error_count";
        ALTER TABLE "recorded_videos" DROP COLUMN "packet_drop_count";
    """
