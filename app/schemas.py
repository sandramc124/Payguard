"""What an agent is allowed to send. Anything else is rejected."""
from pydantic import BaseModel, ConfigDict, Field


class PaymentRequest(BaseModel):
    # forbid: an agent cannot slip in extra fields such as "approved": true
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    payee_id: str = Field(min_length=1, max_length=40)
    account_number: str = Field(pattern=r"^[0-9]{9,18}$")
    ifsc: str = Field(pattern=r"^[A-Z]{4}0[A-Z0-9]{6}$")
    invoice_id: str = Field(min_length=1, max_length=40)
    # strict: "500", 500.5 and True are all refused
    amount_paise: int = Field(strict=True, gt=0, le=1_000_000_000)
