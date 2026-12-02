from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.services.orders import ServiceError

app = FastAPI(
    title="Sales Order Approval and Risk Scoring",
    version="1.0.0",
    summary="Multi-currency order evaluation, tiered approval, and an append-only audit log.",
)
app.include_router(router)


@app.exception_handler(ServiceError)
def service_error(_, exc: ServiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})
