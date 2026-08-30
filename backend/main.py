from contextlib import asynccontextmanager

import jobs
from db.database import Base, engine

# imported for the side effect of registering the tables on Base.metadata,
# which is what create_all() below builds the schema from
from db.models import Job, Status  # noqa: F401
from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app: FastAPI):
    # run on startup
    print("Starting up: Creating database tables...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("Tables created successfully.")

    yield  # app running and accepting requests

    # run on shutdown
    await engine.dispose()  # clean up db connections


app = FastAPI(lifespan=lifespan)


@app.get("/api/health")
def health_check():
    return {"status": "CanopyID API is operational"}


app.include_router(jobs.router, prefix="/api/jobs", tags=["jobs"])
