"""Typed views of the dealership tool responses.

Tool responses are parsed with ``extra="ignore"``: the mock server is authoritative and may return
fields we do not use; we only rely on the ones declared here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict


class OpenJob(BaseModel):
    model_config = ConfigDict(extra="ignore")
    job_id: str
    status: str
    estimate_inr: Optional[int] = None


class CustomerVehicle(BaseModel):
    model_config = ConfigDict(extra="ignore")
    reg_number: str
    model: str
    year: Optional[int] = None
    last_service_date: Optional[str] = None
    odometer_km: Optional[int] = None
    insurance_expiry: Optional[str] = None
    open_job: Optional[OpenJob] = None


class Customer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    customer_id: str
    name: str
    phones: list[str]
    vehicles: list[CustomerVehicle]
    pending_payment_inr: Optional[int] = None


SlotState = Literal["available", "full", "closed_sunday", "out_of_range"]


@dataclass(frozen=True)
class SlotCheck:
    state: SlotState
    date: str
    window: str
    slot_id: Optional[str] = None
    remaining: Optional[int] = None


@dataclass(frozen=True)
class CreatedTicket:
    ticket_id: str
    slot_id: Optional[str]
    status: str
    idempotent_replay: bool
