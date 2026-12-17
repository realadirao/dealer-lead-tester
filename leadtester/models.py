"""Result types shared by every stage."""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

# The only status that counts as a success is CONFIRMED.
CONFIRMED = "CONFIRMED"      # submitted, and the site itself said it was received
UNCONFIRMED = "UNCONFIRMED"  # submitted (or submit clicked), but the site never said so
BLOCKED = "BLOCKED"          # CAPTCHA, bot wall or access-denied page
REJECTED = "REJECTED"        # the site refused the inquiry (validation or server error)
FAILED = "FAILED"            # the tool could not get as far as submitting
DRY_RUN = "DRY_RUN"          # form was filled and deliberately not submitted


@dataclass(frozen=True)
class Lead:
    first: str = "Test"
    last: str = "Lead"
    phone: str = "847-654-3210"
    email: str = "test@gmail.com"
    # Only used when a form insists on a comment.
    message: str = "Test inquiry. No follow-up needed."

    @property
    def phone_digits(self) -> str:
        return "".join(c for c in self.phone if c.isdigit())


@dataclass
class Result:
    homepage: str
    status: str = FAILED
    stage: str = "homepage"
    reason: str = ""
    inventory_url: str = ""
    vehicle_url: str = ""
    vehicle: str = ""
    form: str = ""
    zip_code: str = ""
    confirmation_text: str = ""
    lead_request: str = ""
    notes: list[str] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)
    seconds: float = 0.0
    started_at: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S%z"))

    def to_dict(self) -> dict:
        return asdict(self)


class Stop(Exception):
    """Ends a run early with an honest status."""

    def __init__(self, status: str, reason: str):
        super().__init__(reason)
        self.status = status
        self.reason = reason
