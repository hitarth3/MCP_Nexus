import asyncio

from app.db.seed import seed_database
from app.db.session import close_mongo_clients, open_db_session


async def init_and_seed() -> None:
    try:
        async with open_db_session() as db:
            await seed_database(db)
    finally:
        await close_mongo_clients()


if __name__ == "__main__":
    asyncio.run(init_and_seed())
    print("MCP Nexus MongoDB database initialized and seeded.")
