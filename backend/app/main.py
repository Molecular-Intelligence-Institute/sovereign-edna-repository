from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
import app.database as db_module
from app.routers import (
    catalogue_and_auth,
    ecosystem_governance,
    governance_and_datasets,
    ledger_router,
    workflow_and_publishing,
)
from app.seed import seed_if_empty


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db_module.Base.metadata.create_all(bind=db_module.engine)
    if get_settings().auto_seed:
        with db_module.SessionLocal() as db:
            seed_if_empty(db)
    yield


app = FastAPI(
    title="Sovereign eDNA Data Repository (Reference Proof of Concept)",
    description=(
        "Un-adopted reference implementation adapting the D4I Tribal Data Repository "
        "(Anderson, Tsosie et al., Nature Genetics 2025) to environmental DNA."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(catalogue_and_auth.router)
app.include_router(governance_and_datasets.router)
app.include_router(workflow_and_publishing.router)
app.include_router(ledger_router.router)
app.include_router(ecosystem_governance.router)
