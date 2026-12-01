"""
Pydantic models for the API
"""
from models.common import ErrorResponse, SuccessResponse
from models.audio_events import (
    AudioEvent,
    AudioAnalysis
)
from models.transcription import (
    TranscriptionSegment,
    TranscriptionData,
    TranslationStats,
    TranscriptionResponse,
    TranscriptionListItem,
    TranscriptionListResponse,
    UpdateSpeakerRequest,
    TranslationRequest,
    TranslationResponse,
)
from models.speaker import (
    SpeakerInfo,
    EnrollSpeakerResponse,
    ListSpeakersResponse,
    IdentifySpeakerResponse,
    AutoIdentifySpeakersResponse
)
from models.chat import (
    IndexVideoRequest,
    IndexVideoResponse,
    ChatRequest,
    ChatResponse,
    ComparisonSwapRequest,
    UserImageAttachment,
    LLMProviderInfo,
    ListLLMProvidersResponse,
    TestLLMRequest,
    ProviderModelsResponse,
    TestLLMResponse,
    IndexImagesResponse,
    VideoSummaryRequest,
    VideoSummaryStatus,
)
from models.video import (
    CleanupScreenshotsResponse,
    UpdateFilePathResponse,
    DeleteTranscriptionResponse
)

__all__ = [
    # Common
    "ErrorResponse",
    "SuccessResponse",
    # Audio Events
    "AudioEvent",
    "AudioAnalysis",
    # Transcription
    "TranscriptionSegment",
    "TranscriptionData",
    "TranslationStats",
    "TranscriptionResponse",
    "TranscriptionListItem",
    "TranscriptionListResponse",
    "UpdateSpeakerRequest",
    "TranslationRequest",
    "TranslationResponse",
    # Speaker
    "SpeakerInfo",
    "EnrollSpeakerResponse",
    "ListSpeakersResponse",
    "IdentifySpeakerResponse",
    "AutoIdentifySpeakersResponse",
    # Chat
    "IndexVideoRequest",
    "VideoSummaryRequest",
    "VideoSummaryStatus",
    "IndexVideoResponse",
    "ChatRequest",
    "ChatResponse",
    "ComparisonSwapRequest",
    "UserImageAttachment",
    "LLMProviderInfo",
    "ListLLMProvidersResponse",
    "TestLLMRequest",
    "ProviderModelsResponse",
    "TestLLMResponse",
    "IndexImagesResponse",
    # Video
    "CleanupScreenshotsResponse",
    "UpdateFilePathResponse",
    "DeleteTranscriptionResponse",
]
