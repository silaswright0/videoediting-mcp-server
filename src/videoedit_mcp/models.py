from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class EditSegment(BaseModel):
    """One keep-range in an edit decision list, measured on the source timeline."""

    model_config = ConfigDict(extra="ignore")

    start: Annotated[float, Field(description="Source in-point in seconds.", ge=0)]
    end: Annotated[float, Field(description="Source out-point in seconds.", gt=0)]
    speed: Annotated[
        float,
        Field(
            description="Playback rate from 0.25 to 4. Pitch is preserved.",
            ge=0.25,
            le=4,
        ),
    ] = 1.0


class CaptionCue(BaseModel):
    """One burned-in caption."""

    model_config = ConfigDict(extra="ignore")

    start: Annotated[float, Field(description="Cue in-point in seconds.", ge=0)]
    end: Annotated[float, Field(description="Cue out-point in seconds.", gt=0)]
    text: Annotated[str, Field(description="Caption text shown on one line.", min_length=1)]
