from fastapi import Request

from app.core.errors import bad_request
from app.services.attendance_xlsx import MAX_BYTES


async def read_upload(request: Request) -> bytes:
    """The request body, as long as it isn't too large. The file isn't kept."""
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > MAX_BYTES:
            raise bad_request("FILE_TOO_LARGE", "That file is too large. The limit is 5 MB.")
    return bytes(content)
