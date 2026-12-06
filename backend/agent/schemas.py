"""Shapes the agent passes around: the event form, the what-if changes, and Gemini's structured answers."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class EventForm(BaseModel):
    """What an operator confirms before anything is simulated. Times are HH:MM, 24-hour, Kuala Lumpur."""
    title: str = Field("New event", description="Event or artist name")
    date: Optional[str] = Field(None, description="Event date, YYYY-MM-DD")
    venue: str = Field("TM Stadium Nasional, Bukit Jalil", description="Venue as printed")
    tickets: int = Field(60000, description="Tickets sold or expected attendance")
    gatesOpen: str = Field("17:00", description="Gates or doors open, HH:MM")
    showStart: str = Field("20:30", description="Main act starts, HH:MM")
    showEnd: str = Field("23:00", description="Show ends, HH:MM (estimate if not printed)")
    lastTrain: str = Field("00:00", description="Last LRT from Bukit Jalil, HH:MM; 00:00 unless extended service is announced")
    weather: Literal["dry", "rain", "unknown"] = Field("unknown", description="Expected weather")
    notes: str = Field("", description="Anything else relevant to crowds and transport")


class ExtractedEvent(EventForm):
    """EventForm as read from a photo, with the fields Gemini had to guess."""
    unsure: list[str] = Field(default_factory=list, description="Names of fields that were guessed or not visible in the image")


class CaseChanges(BaseModel):
    """What-if knobs. Leave a knob out to keep the planned value. Ranges are enforced after the model answers."""
    turnout: Optional[float] = Field(None, description="Share of ticket holders who come, 0.5 to 1.0")
    lrtShare: Optional[float] = Field(None, description="Share of fans who take the LRT home, 0.2 to 0.7")
    carShare: Optional[float] = Field(None, description="Share of fans who drive, 0.05 to 0.4")
    showEndDelayMin: Optional[float] = Field(None, description="Minutes the show ends later (negative = earlier), -30 to 90")
    gatesOpenShiftMin: Optional[float] = Field(None, description="Minutes the gates open later (negative = earlier), -60 to 60")
    lastTrain: Optional[str] = Field(None, description="Last train from Bukit Jalil, HH:MM between 23:00 and 02:00")
    trainCapFactor: Optional[float] = Field(None, description="Train capacity multiplier, 0.3 to 1.3 (0.5 = half the usual space, e.g. a fault)")
    bjAccessFactor: Optional[float] = Field(None, description="Bukit Jalil faregate and escalator throughput multiplier, 0.3 to 1.5")
    spAccessFactor: Optional[float] = Field(None, description="Sri Petaling faregate and escalator throughput multiplier, 0.3 to 1.5")
    shuttleFactor: Optional[float] = Field(None, description="Event shuttle capacity multiplier, 0 to 2")
    ehailFactor: Optional[float] = Field(None, description="E-hailing pick-up capacity multiplier, 0.2 to 2")
    carExitFactor: Optional[float] = Field(None, description="Car park exit rate multiplier, 0.3 to 1.5")
    walkFactor: Optional[float] = Field(None, description="Walking-time multiplier, 1.0 to 2.0 (rain, crowding)")
    gateRateFactor: Optional[float] = Field(None, description="Entry gate throughput multiplier, 0.5 to 1.5")


class Case(BaseModel):
    title: str = Field(description="Short name, e.g. 'Heavy rain at the exit'")
    why: str = Field(description="One sentence on why this case is worth testing for this event")
    changes: CaseChanges


class CasePlan(BaseModel):
    cases: list[Case] = Field(description="Five to eight distinct what-if cases")


class Briefing(BaseModel):
    briefing: str = Field(description="Operator briefing, plain English, 4 to 7 sentences")
