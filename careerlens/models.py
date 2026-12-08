"""Structured extraction and user-confirmed profile contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExtractedTerm(StrictModel):
    name: str
    evidence: str


class ExtractedEducation(StrictModel):
    institution: str | None
    degree: str | None
    field_of_study: str | None
    graduation: str | None
    evidence: str


class ExtractedProject(StrictModel):
    title: str
    description: str
    skills: list[str]
    evidence: str


class ExtractedExperience(StrictModel):
    organization: str | None
    title: str | None
    description: str
    evidence: str


class Extraction(StrictModel):
    """All fields are required, including nulls/empty lists, for strict Azure JSON output."""

    education: list[ExtractedEducation]
    skills: list[ExtractedTerm]
    projects: list[ExtractedProject]
    experience: list[ExtractedExperience]
    interests: list[ExtractedTerm]
    target_roles: list[ExtractedTerm]
    locations: list[ExtractedTerm]
    availability: ExtractedTerm | None
    constraints: list[ExtractedTerm]


OpportunityType = Literal["internship", "graduate_development_program", "early_talent_program", "research_internship"]
WorkMode = Literal["onsite", "hybrid", "remote"]


class Preferences(StrictModel):
    target_roles: list[str] = Field(default_factory=list, max_length=25)
    locations: list[str] = Field(default_factory=list, max_length=25)
    opportunity_types: list[OpportunityType] = Field(default_factory=list)
    work_modes: list[WorkMode] = Field(default_factory=list)
    availability: str | None = Field(default=None, max_length=1500)
    constraints: list[str] = Field(default_factory=list, max_length=25)

    @field_validator("target_roles", "locations", "constraints")
    @classmethod
    def trim_lists(cls, values: list[str]) -> list[str]:
        return clean_list(values)


class Education(StrictModel):
    institution: str | None = Field(default=None, max_length=300)
    degree: str | None = Field(default=None, max_length=200)
    field_of_study: str | None = Field(default=None, max_length=200)
    graduation: str | None = Field(default=None, max_length=200)


class Project(StrictModel):
    title: str = Field(max_length=300)
    description: str = Field(max_length=3000)
    skills: list[str] = Field(default_factory=list, max_length=40)


class Experience(StrictModel):
    organization: str | None = Field(default=None, max_length=300)
    title: str | None = Field(default=None, max_length=300)
    description: str = Field(max_length=3000)


class Evidence(StrictModel):
    field: str
    value: str
    quote: str = Field(max_length=1600)


class Provenance(StrictModel):
    method: Literal["llm", "manual", "example"]
    input_kind: Literal["resume", "introduction", "manual", "example"]
    deployment: str | None = None
    created_at: str
    confirmed_at: str | None = None
    edited_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class UserProfile(StrictModel):
    schema_version: str = "1.0"
    status: Literal["draft", "confirmed"] = "draft"
    display_name: str | None = Field(default=None, max_length=100)
    education: list[Education] = Field(default_factory=list, max_length=20)
    skills: list[str] = Field(default_factory=list, max_length=100)
    projects: list[Project] = Field(default_factory=list, max_length=30)
    experience: list[Experience] = Field(default_factory=list, max_length=30)
    interests: list[str] = Field(default_factory=list, max_length=60)
    preferences: Preferences = Field(default_factory=Preferences)
    evidence: list[Evidence] = Field(default_factory=list, max_length=250)
    missing_fields: list[str] = Field(default_factory=list)
    search_terms: list[str] = Field(default_factory=list)
    provenance: Provenance

    @field_validator("skills", "interests")
    @classmethod
    def normalize_lists(cls, values: list[str]) -> list[str]:
        return clean_list(values)


def clean_list(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        term = " ".join(value.split())
        if len(term) > 300:
            raise ValueError("Each entry must be 300 characters or fewer.")
        if term and term.casefold() not in seen:
            result.append(term)
            seen.add(term.casefold())
    return result


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
