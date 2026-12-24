"""Request bodies. Responses are built by the ``*_out`` functions in each router."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
Password = Annotated[str, StringConstraints(min_length=10, max_length=128)]
DatasetCategory = Literal["admin", "roads", "settlements", "water", "landcover", "elevation", "soil", "protected",
                          "population", "flood", "groundwater", "accessibility", "airport", "other"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Register(Body):
    email: EmailStr
    password: Password
    full_name: Name
    organisation: Notes = ""


class Login(Body):
    email: EmailStr
    password: str


class ForgotPassword(Body):
    email: EmailStr


class ResetPassword(Body):
    token: str
    password: Password


class ProfileUpdate(Body):
    full_name: Name | None = None
    organisation: Notes | None = None


class PasswordChange(Body):
    current_password: str
    new_password: Password


class UserUpdate(Body):
    role: Literal["admin", "analyst", "viewer"] | None = None
    is_active: bool | None = None


class WorkspaceIn(Body):
    name: Name
    description: Notes = ""
    country: Name = "Ghana"
    region: Notes = ""
    municipality: Notes = ""


class WorkspaceUpdate(Body):
    name: Name | None = None
    description: Notes | None = None
    country: Name | None = None
    region: Notes | None = None
    municipality: Notes | None = None
    is_published: bool | None = None


class StudyArea(Body):
    """Either an administrative area or a drawn GeoJSON geometry."""
    admin_area_id: str | None = None
    geometry: dict[str, Any] | None = None

    @model_validator(mode="after")
    def one_source(self):
        if (self.admin_area_id is None) == (self.geometry is None):
            raise ValueError("Give either admin_area_id or geometry.")
        return self


class MemberIn(Body):
    email: EmailStr
    can_edit: bool = False


class DatasetUpdate(Body):
    name: Name | None = None
    category: DatasetCategory | None = None
    data_source: Notes | None = None
    licence: Notes | None = None
    acquisition_date: date | None = None
    is_synthetic: bool | None = None


class ValidateDataset(Body):
    assigned_crs: str | None = None
    repair: bool = False
    required_attribute: str | None = None


class CriterionBase(Body):
    name: Name
    description: Notes = ""
    category: Literal["environmental", "geographical", "socioeconomic"]
    dataset_category: DatasetCategory
    unit: Notes = ""
    derivation: Literal["distance", "slope", "raster", "categorical", "attribute", "presence"]
    attribute: str | None = None
    criterion_type: Literal["benefit", "cost", "constraint"]
    direction: Literal["higher_better", "lower_better", "custom"]
    standardisation: dict[str, Any] | None = None
    exclusion: dict[str, Any] | None = None
    justification: Notes = ""
    justification_status: Literal["illustrative", "regulation", "literature", "expert"] = "illustrative"
    is_active: bool = True

    @model_validator(mode="after")
    def rules(self):
        """Run the engine's own checks so invalid rules are refused when saved."""
        import numpy as np

        from .engine.mcda import exclusion_mask, standardise
        if self.criterion_type == "benefit" and self.direction == "lower_better":
            raise ValueError("A benefit criterion cannot be lower-is-better.")
        if self.criterion_type == "cost" and self.direction == "higher_better":
            raise ValueError("A cost criterion cannot be higher-is-better.")
        if self.criterion_type == "constraint" and not self.exclusion:
            raise ValueError("A constraint needs an exclusion rule.")
        if self.criterion_type != "constraint" and not self.standardisation:
            raise ValueError("A weighted criterion needs a standardisation rule.")
        if self.derivation == "presence" and self.criterion_type != "constraint":
            raise ValueError("Presence layers can only be used as constraints.")
        if self.justification_status != "illustrative" and len(self.justification) < 10:
            raise ValueError("State the regulation, publication or expert source that justifies the thresholds.")
        try:
            # Text categories cannot be checked against labels until a dataset is read.
            labels = list(map(str, (self.standardisation or {}).get("scores", {}))) or None
            if self.standardisation:
                standardise(np.array([1.0]), self.standardisation, self.direction, labels)
            if self.exclusion:
                exclusion_mask(np.array([1.0]), self.exclusion, labels)
        except (KeyError, TypeError) as exc:
            raise ValueError(f"The scoring or exclusion rule is incomplete: {exc}") from exc
        return self


class CriterionIn(CriterionBase):
    code: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,40}$")]


class WorkspaceCriterionIn(CriterionBase):
    dataset_id: uuid.UUID | None = None


class Matrix(Body):
    matrix: list[list[float]] = Field(max_length=15)
    method: Literal["eigenvector", "geometric_mean"] = "eigenvector"


class AHPConfigIn(Matrix):
    workspace_id: uuid.UUID
    name: Name
    criteria_codes: list[str] = Field(min_length=1, max_length=15)
    expert_source: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
    notes: Notes = ""


class Processing(Body):
    resolution_m: float = Field(30, ge=5, le=5000)
    buffer_m: float = Field(3000, ge=0, le=50_000)
    breaks: tuple[float, float, float] = (2.0, 3.0, 4.0)
    candidate_min_area_ha: float = Field(10, gt=0, le=100_000)
    candidate_min_class: Literal[2, 3, 4] = 4

    @model_validator(mode="after")
    def ascending(self):
        a, b, c = self.breaks
        if not 1 < a < b < c < 5:
            raise ValueError("Class breaks must rise and lie between 1 and 5.")
        return self


class AnalysisIn(Body):
    workspace_id: uuid.UUID
    name: Name
    objective: Notes = ""
    ahp_configuration_id: uuid.UUID
    constraint_codes: list[str] = []
    processing: Processing = Processing()
    accept_inconsistent: bool = False


class ScenarioIn(Body):
    name: Name
    weights: dict[str, Annotated[float, Field(ge=0, le=1000)]]


class OneAtATimeIn(Body):
    change: float = Field(0.2, gt=0, le=0.9)


class ReportIn(Body):
    analysis_id: uuid.UUID
    title: Name
