"""Loads and checks the policy file. A bad file stops the app at startup."""
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

POLICY_PATH = Path(__file__).resolve().parent.parent / "config" / "policy.yaml"


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: Literal["INR"]
    new_payee_step_up_paise: int = Field(gt=0)
    rolling_window_hours: int = Field(gt=0)
    rolling_cap_per_payee_paise: int = Field(gt=0)


def load_policy(path: Path = POLICY_PATH) -> Policy:
    with open(path, encoding="utf-8") as f:
        return Policy.model_validate(yaml.safe_load(f))
