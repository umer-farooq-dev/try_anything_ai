from .api.exceptions import default_message
from .exceptions import ERROR_CODES

# User-facing error messages (ADR-029): `errors.<code lowercase>`.
KEYS = {f"errors.{code.lower()}": default_message(code) for code in ERROR_CODES}
