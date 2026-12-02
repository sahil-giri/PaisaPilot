from collections.abc import AsyncIterator, Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.api.deps import CurrentUser, DbSession
from app.core.errors import AppError
from app.schemas.common import error_responses
from app.schemas.statement_import import ConfirmImport, ImportHistory, ImportPreview, ImportRecord
from app.services import statement_import as service
from app.services.statement_csv import MAX_FILE_BYTES


def _private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/statement-imports",
    tags=["statement imports"],
    dependencies=[Depends(_private_response)],
)
MAX_REQUEST_BYTES = MAX_FILE_BYTES + 16 * 1024
CSV_MEDIA_TYPES = {
    "text/csv",
    "application/csv",
    "text/plain",
    "application/vnd.ms-excel",
    "application/octet-stream",
}
UPLOAD_SCHEMA = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file", "accountId"],
                    "additionalProperties": False,
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "accountId": {"type": "string", "format": "uuid"},
                    },
                },
            },
        },
    },
}


async def _bounded_body(request: Request) -> AsyncIterator[bytes]:
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > MAX_REQUEST_BYTES:
            raise AppError(413, "IMPORT_TOO_LARGE", "The upload exceeds the request limit")
        yield chunk


async def _upload(request: Request) -> tuple[UUID, bytes]:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "multipart/form-data":
        raise AppError(415, "UNSUPPORTED_STATEMENT_FORMAT", "Upload a CSV as multipart/form-data")
    try:
        form = await MultiPartParser(
            request.headers,
            _bounded_body(request),
            max_files=1,
            max_fields=1,
            max_part_size=128,
        ).parse()
    except MultiPartException:
        raise AppError(422, "VALIDATION_ERROR", "Send exactly file and accountId") from None
    try:
        file = form.get("file")
        raw_id = form.get("accountId")
        if set(form) != {"file", "accountId"} or not isinstance(file, UploadFile):
            raise AppError(422, "VALIDATION_ERROR", "Send exactly file and accountId")
        try:
            if not isinstance(raw_id, str):
                raise ValueError
            account_id = UUID(raw_id)
        except ValueError:
            raise AppError(422, "VALIDATION_ERROR", "accountId must be a UUID") from None
        part_type = (file.content_type or "").split(";", 1)[0].strip().lower()
        if not (file.filename or "").lower().endswith(".csv") or part_type not in CSV_MEDIA_TYPES:
            raise AppError(415, "UNSUPPORTED_STATEMENT_FORMAT", "Upload a .csv file")
        payload = await file.read(MAX_FILE_BYTES + 1)
        if len(payload) > MAX_FILE_BYTES:
            raise AppError(413, "IMPORT_TOO_LARGE", "The CSV exceeds 1 MiB")
        return account_id, payload
    finally:
        await form.close()


def _call[T](operation: Callable[..., T], *args) -> T:
    try:
        return operation(*args)
    except SQLAlchemyError:
        # SQLAlchemy exception text can include bound parameter values from the statement.
        raise AppError(
            503, "DATABASE_UNAVAILABLE", "Statement import storage is unavailable"
        ) from None


@router.post(
    "/preview",
    response_model=ImportPreview,
    status_code=201,
    responses=error_responses(401, 404, 409, 413, 415, 422, 503),
    openapi_extra=UPLOAD_SCHEMA,
)
async def preview(request: Request, user: CurrentUser, db: DbSession) -> ImportPreview:
    account_id, payload = await _upload(request)
    return await run_in_threadpool(_call, service.preview, db, user.id, account_id, payload)


@router.post(
    "/{import_id}/confirm",
    response_model=ImportRecord,
    responses=error_responses(401, 404, 409, 410, 422, 503),
)
def confirm(import_id: UUID, body: ConfirmImport, user: CurrentUser, db: DbSession) -> ImportRecord:
    return _call(service.confirm, db, user.id, import_id, body)


@router.get("", response_model=ImportHistory, responses=error_responses(401, 422, 503))
def history(
    user: CurrentUser,
    db: DbSession,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> ImportHistory:
    return _call(service.history, db, user.id, page, page_size)
