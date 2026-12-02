from collections.abc import Callable

from fastapi import APIRouter, Depends, Response
from pydantic import ValidationError

from app.api.deps import CurrentCalculation
from app.core.errors import AppError
from app.schemas.common import error_responses
from app.schemas.simulations import (
    CompareRequest,
    CompareResponse,
    StressRequest,
    StressResponse,
    WhatIfRequest,
    WhatIfResponse,
)
from app.services import simulations as service


def _private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(tags=["simulations"], dependencies=[Depends(_private_response)])


def _calculate[T](operation: Callable[..., T], context: CurrentCalculation, body) -> T:
    try:
        return operation(context.db, context.user_id, body)
    except ValidationError as exc:
        if any("money cannot exceed" in error["msg"] for error in exc.errors(include_input=False)):
            raise AppError(
                422,
                "SIMULATION_AMOUNT_OUT_OF_RANGE",
                "A calculated amount exceeds the supported money range",
            ) from None
        raise


@router.post(
    "/stress-test", response_model=StressResponse, responses=error_responses(401, 404, 422, 503)
)
def stress(context: CurrentCalculation, body: StressRequest) -> StressResponse:
    return _calculate(service.stress, context, body)


@router.post(
    "/stress-test/compare",
    response_model=CompareResponse,
    responses=error_responses(401, 404, 422, 503),
)
def compare(context: CurrentCalculation, body: CompareRequest) -> CompareResponse:
    return _calculate(service.compare, context, body)


@router.post(
    "/simulations/what-if", response_model=WhatIfResponse, responses=error_responses(401, 422, 503)
)
def what_if(context: CurrentCalculation, body: WhatIfRequest) -> WhatIfResponse:
    return _calculate(service.what_if, context, body)
