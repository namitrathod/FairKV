from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

from fairkv.api import api_router


def create_app() -> FastAPI:
    app = FastAPI(title="FairKV - Fair KV-Cache Management API")
    app.include_router(api_router)

    # Expose Prometheus metrics at /metrics
    Instrumentator().instrument(app).expose(app)

    return app


app = create_app()

