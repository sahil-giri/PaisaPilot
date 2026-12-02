from fastapi import APIRouter, Depends

from app.api.deps import reject_unknown_query_params
from app.api.v1 import analytics, auth, dashboard, reference, transactions

api_router = APIRouter(prefix="/api/v1", dependencies=[Depends(reject_unknown_query_params)])
api_router.include_router(auth.router)
api_router.include_router(transactions.router)
api_router.include_router(reference.router)
api_router.include_router(analytics.router)
api_router.include_router(dashboard.router)
