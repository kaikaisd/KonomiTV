from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "reservation_condition_archives" (
            "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
            "backend" VARCHAR(20) NOT NULL,
            "reservation_condition_id" INT NOT NULL,
            "archived_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT "uid_reservation_condition_archives_backend_reservation_condition_id" UNIQUE ("backend", "reservation_condition_id")
        );
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP TABLE IF EXISTS "reservation_condition_archives";
    """
