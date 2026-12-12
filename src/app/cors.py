from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from .config import allowed_origins

ALLOWED_METHODS = "GET,POST,PUT,PATCH,DELETE,OPTIONS"


class CorsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        origin = request.headers.get("origin")
        origins = allowed_origins()
        allow_all = "*" in origins
        allowed_origin = "*" if allow_all else (origin if origin in origins else None)
        request_headers = (
            request.headers.get("access-control-request-headers")
            or "Content-Type, Authorization"
        )

        if request.method == "OPTIONS":
            if not allowed_origin:
                return Response(status_code=403)
            return Response(
                status_code=204,
                headers=self._headers(
                    allowed_origin, request_headers, allow_credentials=not allow_all
                ),
            )

        response = await call_next(request)

        if allowed_origin:
            for key, value in self._headers(
                allowed_origin, request_headers, allow_credentials=not allow_all
            ).items():
                response.headers[key] = value

        return response

    @staticmethod
    def _headers(
        origin: str, request_headers: str, allow_credentials: bool
    ) -> dict[str, str]:
        headers = {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": ALLOWED_METHODS,
            "Access-Control-Allow-Headers": request_headers,
            "Access-Control-Max-Age": "86400",
            "Vary": "Origin",
        }
        if allow_credentials:
            headers["Access-Control-Allow-Credentials"] = "true"
        return headers
