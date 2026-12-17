"""The one error type every tool raises. The HTTP layer turns it into the error envelope."""

FORBIDDEN = "forbidden"
NOT_FOUND = "not_found"
INVALID_REQUEST = "invalid_request"
NEEDS_CLARIFICATION = "needs_clarification"


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def envelope(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": self.message}}
