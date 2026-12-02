"""
Chat and RAG Pydantic models
"""
from typing import List, Literal, Optional, Dict, Any, Tuple
import base64
import math
import binascii
from pydantic import BaseModel, Field, field_validator, model_validator
from services.model_catalog import PlannerMode, ReasoningEffort

MAX_USER_IMAGES = 4
MAX_USER_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_MEDIA_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")
MAX_PRIOR_VISUAL_RANGES = 4
# The read_visuals cap (agent.READ_MAX_SECONDS); the server never returns a longer range.
MAX_VISUAL_RANGE_SECONDS = 600.0


class UserImageAttachment(BaseModel):
    """User-uploaded image passed to the chat model as extra visual context."""
    data: str = Field(
        ...,
        min_length=1,
        max_length=7_500_000,
        description="Base64-encoded image payload or data:image/...;base64,... URL",
    )
    media_type: Literal["image/jpeg", "image/png", "image/webp", "image/gif"] = Field(
        "image/jpeg",
        description="MIME type of the image",
    )
    name: Optional[str] = Field(None, max_length=200, description="Optional filename")

    @field_validator("data")
    @classmethod
    def _validate_base64_image(cls, value: str) -> str:
        raw = value.strip()
        normalized_mime: Optional[str] = None
        if raw[:5].lower() == "data:":
            if ";base64," not in raw:
                raise ValueError("Image data URL must be base64-encoded")
            header, payload = raw.split(";base64,", 1)
            mime = header[5:].lower()
            if mime not in ALLOWED_IMAGE_MEDIA_TYPES:
                raise ValueError(f"Unsupported image media type: {mime}")
            normalized_mime = mime
        else:
            payload = raw
        try:
            decoded = base64.b64decode(payload, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("Invalid base64 image data") from exc
        if not decoded:
            raise ValueError("Image data is empty")
        if len(decoded) > MAX_USER_IMAGE_BYTES:
            raise ValueError("Image exceeds the 5 MB limit")
        if normalized_mime is not None:
            return f"data:{normalized_mime};base64,{payload}"
        return payload


class IndexVideoRequest(BaseModel):
    """Request to index a video for chat"""
    video_hash: Optional[str] = Field(None, description="Video hash to index (uses last transcription if not provided)")

    model_config = {
        "json_schema_extra": {
            "example": {
                "video_hash": "abc123"
            }
        }
    }


class IndexVideoResponse(BaseModel):
    """Response after indexing a video"""
    success: bool = Field(..., description="Operation success status")
    video_hash: str = Field(..., description="Video hash")
    segments_count: int = Field(..., description="Number of segments in transcription")
    chunks_indexed: int = Field(..., description="Number of chunks indexed")
    message: str = Field(..., description="Success message")

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "video_hash": "abc123",
                "segments_count": 50,
                "chunks_indexed": 15,
                "message": "Successfully indexed 15 chunks from 50 segments"
            }
        }
    }


class ChatRequest(BaseModel):
    """Request to chat with a video"""
    question: str = Field(..., description="Question to ask about the video")
    scope: Literal["video", "workspace"] = Field(
        "video",
        description="'video' chats with one video (video_hash); 'workspace' searches all of the caller's indexed "
                    "videos (text only: video_hash and include_visuals are ignored, user_images are rejected).",
    )
    video_hash: Optional[str] = Field(None, description="Video hash (uses last transcription if not provided)")
    provider: Optional[str] = Field(None, description="LLM provider (ollama, groq, openai, anthropic, grok, deepseek)")
    model: Optional[str] = Field(
        None,
        pattern=r"^[A-Za-z0-9._:/-]{1,100}$",
        description="Model ID for the chosen provider (defaults to the provider's configured model)",
    )
    reasoning_effort: Optional[ReasoningEffort] = None
    planner_mode: Optional[PlannerMode] = Field(
        "auto",
        description="Planner routing mode for the agentic tool loop: 'auto' (fast sibling model), 'same' (use answering model), or 'custom'.",
    )
    planner_provider: Optional[str] = Field(
        None,
        description="Optional override provider for the agentic planner when planner_mode='custom'.",
    )
    planner_model: Optional[str] = Field(
        None,
        pattern=r"^[A-Za-z0-9._:/-]{1,100}$",
        description="Optional override model ID for the agentic planner when planner_mode='custom'.",
    )
    n_results: Optional[int] = Field(8, description="Number of context chunks to retrieve")
    include_visuals: Optional[bool] = Field(False, description="Include visual analysis from video screenshots (requires vision-capable model)")
    n_images: Optional[int] = Field(6, description="Number of relevant images to include when include_visuals=True")
    custom_instructions: Optional[str] = Field(None, description="Custom instructions for how the AI should respond (e.g., 'respond in Spanish', 'be brief')")
    conversation_history: Optional[List[Dict[str, str]]] = Field(
        None,
        description="Previous conversation messages for multi-turn context. "
                    "List of {role: 'user'|'assistant', content: string}"
    )
    user_images: Optional[List[UserImageAttachment]] = Field(
        None,
        max_length=MAX_USER_IMAGES,
        description="Optional user-uploaded images sent to the model as extra visual context (up to 4 images)",
    )
    prior_visual_ranges: Optional[List[Tuple[float, float]]] = Field(
        None,
        max_length=MAX_PRIOR_VISUAL_RANGES,
        description="The previous answer's visual_ranges ([start, end] seconds). A follow-up that refers back to "
                    "that scene ('there', 'in the background') reuses them instead of searching the whole video.",
    )

    @field_validator("prior_visual_ranges")
    @classmethod
    def _validate_prior_visual_ranges(
        cls, value: Optional[List[Tuple[float, float]]]
    ) -> Optional[List[Tuple[float, float]]]:
        for start, end in value or []:
            if not (math.isfinite(start) and math.isfinite(end)) or start < 0 or end < start:
                raise ValueError("Each visual range needs 0 <= start <= end")
            if end - start > MAX_VISUAL_RANGE_SECONDS:
                raise ValueError(f"A visual range can span at most {MAX_VISUAL_RANGE_SECONDS:g} seconds")
        return value

    @model_validator(mode="after")
    def _workspace_is_text_only(self) -> "ChatRequest":
        if self.scope == "workspace" and self.user_images:
            raise ValueError("Image attachments are not supported in workspace chat")
        return self

    model_config = {
        "json_schema_extra": {
            "example": {
                "question": "What happens in this video?",
                "video_hash": "abc123",
                "provider": "ollama",
                "n_results": 8,
                "include_visuals": False,
                "n_images": 6,
                "custom_instructions": "Respond in Spanish and be concise"
            }
        }
    }


class ComparisonSwapRequest(BaseModel):
    """Request to re-run a Person Comparison with a specific pair of frames."""
    video_hash: str = Field(..., description="Video hash for the comparison")
    person: str = Field(..., description="Primary tagged person name (the comparison anchor)")
    secondary_person: Optional[str] = Field(
        None,
        description="Secondary tagged person if Frame A is a joint frame containing both people",
    )
    frame_a_seconds: float = Field(..., description="Start time of Frame A in seconds (the fixed anchor)")
    frame_b_seconds: float = Field(..., description="Start time of the new Frame B in seconds")
    question: str = Field(..., description="Original user question to keep prompt context consistent")
    custom_instructions: Optional[str] = Field(None, description="Optional user style/format instructions")
    provider: Optional[str] = Field(None, description="Override LLM provider (defaults to the chat default)")
    model: Optional[str] = Field(None, pattern=r"^[A-Za-z0-9._:/-]{1,100}$")
    reasoning_effort: Optional[ReasoningEffort] = None

    model_config = {
        "json_schema_extra": {
            "example": {
                "video_hash": "abc123",
                "person": "Alex",
                "secondary_person": "Sam",
                "frame_a_seconds": 1084.0,
                "frame_b_seconds": 3871.0,
                "question": "compare alex before and after the fight",
            }
        }
    }


class ChatResponse(BaseModel):
    """Response from chat with video"""
    answer: str = Field(..., description="LLM's answer to the question")
    sources: Optional[List[Dict[str, Any]]] = Field(None, description="Source segments used for context")
    video_hash: Optional[str] = Field(None, description="Video hash (null for workspace chat)")
    provider_used: Optional[str] = Field(None, description="LLM provider used")
    scope: Literal["video", "workspace"] = Field("video", description="Scope the answer was retrieved from")
    coverage: Optional[Dict[str, int]] = Field(
        None,
        description="Workspace chat: completed_videos and indexed_videos (videos never indexed are not searched)",
    )
    visual_ranges: Optional[List[Tuple[float, float]]] = Field(
        None,
        description="Time ranges ([start, end] seconds) whose frames this answer inspected; "
                    "send them back as prior_visual_ranges on the next turn",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "answer": "The video discusses artificial intelligence and its applications in modern technology.",
                "sources": [
                    {"text": "AI is transforming technology", "timestamp": "00:01:30"}
                ],
                "video_hash": "abc123",
                "provider_used": "ollama"
            }
        }
    }


class LLMProviderInfo(BaseModel):
    """Information about an LLM provider"""
    name: str = Field(..., description="Provider name")
    available: bool = Field(..., description="Whether provider is available")
    model: Optional[str] = Field(None, description="Model name being used")
    error: Optional[str] = Field(None, description="Error message if unavailable")

    model_config = {
        "json_schema_extra": {
            "example": {
                "name": "ollama",
                "available": True,
                "model": "llama2",
                "error": None
            }
        }
    }


class ListLLMProvidersResponse(BaseModel):
    """Response listing all LLM providers"""
    providers: List[LLMProviderInfo] = Field(..., description="List of LLM providers")

    model_config = {
        "json_schema_extra": {
            "example": {
                "providers": [
                    {"name": "ollama", "available": True, "model": "llama2", "error": None},
                    {"name": "groq", "available": False, "model": None, "error": "API key not configured"}
                ]
            }
        }
    }


class TestLLMRequest(BaseModel):
    """Request to test an LLM provider"""
    provider: str = Field(..., description="Provider name to test")
    prompt: Optional[str] = Field("Hello, how are you?", description="Test prompt")

    model_config = {
        "json_schema_extra": {
            "example": {
                "provider": "ollama",
                "prompt": "Hello, how are you?"
            }
        }
    }


class ProviderModelsResponse(BaseModel):
    """Models a provider currently offers, with the configured default"""
    models: List[str]
    reasoning_efforts: Dict[str, List[ReasoningEffort]] = Field(default_factory=dict)
    default: Optional[str] = None
    source: Literal["api", "fallback"] = Field(
        description="'api' when listed by the provider, 'fallback' when only the configured default is known"
    )
    error: Optional[str] = Field(None, description="Why listing failed, when the provider offers a listing")


class TestLLMResponse(BaseModel):
    """Response from LLM provider test"""
    success: bool = Field(..., description="Whether test was successful")
    provider: str = Field(..., description="Provider name")
    response: Optional[str] = Field(None, description="LLM's response to test prompt")
    error: Optional[str] = Field(None, description="Error message if test failed")

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "provider": "ollama",
                "response": "I'm doing well, thank you for asking!",
                "error": None
            }
        }
    }


class IndexImagesResponse(BaseModel):
    """Response after indexing video images"""
    success: bool = Field(..., description="Operation success status")
    video_hash: str = Field(..., description="Video hash")
    images_indexed: int = Field(..., description="Number of images indexed")
    message: str = Field(..., description="Success message")

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "video_hash": "abc123",
                "images_indexed": 42,
                "message": "Successfully indexed 42 images"
            }
        }
    }


class VideoSummaryRequest(BaseModel):
    """Run the next bounded step of a video's chat summary (called when the chat panel opens)."""
    video_hash: str = Field(..., description="Video hash the caller owns")
    provider: Optional[str] = Field(None, description="Chat provider whose saved key pays for the summary")


class VideoSummaryStatus(BaseModel):
    """Where the summary stands; the panel polls with backoff while it is 'generating'."""
    status: Literal["generating", "ready", "failed", "skipped"]
    scenes_done: int = 0
    scenes_total: int = 0
