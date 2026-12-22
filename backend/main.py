from contextlib import asynccontextmanager

import jobs
from db.database import Base, engine

# Register ORM models before schema creation.
from db.models import Job, Status  # noqa: F401
from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Starting up: Creating database tables...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("Tables created successfully.")

    yield

    await engine.dispose()


app = FastAPI(lifespan=lifespan)


@app.get("/api/health")
def health_check():
    return {"status": "CanopyID API is operational"}


app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])
