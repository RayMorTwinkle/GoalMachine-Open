"""Map planning input and SQLite constraint errors consistently across both APIs."""
import sqlite3

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import ValidationError


def install_handlers(app: FastAPI):
    # 统一异常映射：参数/约束类错误一律 4xx，不再裸 500
    @app.exception_handler(ValueError)
    async def _value_error_handler(_request, exc: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(exc)[:300]})

    @app.exception_handler(ValidationError)
    async def _validation_error_handler(_request, exc: ValidationError):
        return JSONResponse(status_code=422, content={"detail": exc.errors(include_context=False, include_input=False)[:10]})

    @app.exception_handler(sqlite3.IntegrityError)
    async def _integrity_error_handler(_request, exc: sqlite3.IntegrityError):
        return JSONResponse(status_code=400, content={"detail": f"数据约束冲突: {exc}"[:300]})
