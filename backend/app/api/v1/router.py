from fastapi import APIRouter, Depends

from app.api.deps import reject_unknown_query_params
from app.api.v1 import (
    accounts,
    ai,
    analytics,
    auth,
    budgets,
    dashboard,
    forecast,
    health_score,
    insights,
    profile,
    recurring,
    reference,
    simulations,
    statement_imports,
    transactions,
)

api_router = APIRouter(prefix="/api/v1", dependencies=[Depends(reject_unknown_query_params)])
api_router.include_router(auth.router)
api_router.include_router(ai.router)
api_router.include_router(transactions.router)
api_router.include_router(statement_imports.router)
api_router.include_router(reference.router)
api_router.include_router(analytics.router)
api_router.include_router(dashboard.router)
api_router.include_router(profile.router)
api_router.include_router(accounts.router)
api_router.include_router(recurring.router)
api_router.include_router(budgets.router)
api_router.include_router(insights.router)
api_router.include_router(forecast.router)
api_router.include_router(health_score.router)
api_router.include_router(simulations.router)
