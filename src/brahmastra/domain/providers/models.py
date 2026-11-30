"""
Domain models for normalized provider requests, responses, models, and health checks.
"""

from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Union
from pydantic import BaseModel, Field, ConfigDict


class ModelCapability(str, Enum):
    CHAT = "chat"
    STREAMING = "streaming"
    FUNCTION_CALLING = "function_calling"
    VISION = "vision"
    AUDIO = "audio"
    VIDEO = "video"
    PDF = "pdf"
    JSON_OUTPUT = "json_output"
    EMBEDDING = "embedding"


class EmbeddingRequest(BaseModel):
    """Provider-neutral request for one or more text embeddings."""

    model: str
    inputs: List[str] = Field(..., min_length=1)
    dimensions: Optional[int] = Field(None, gt=0)


class EmbeddingResponse(BaseModel):
    """Vectors returned by a provider, in the same order as requested inputs."""

    model: str
    embeddings: List[List[float]]
    prompt_tokens: int = 0


class TextContentPart(BaseModel):
    type: Literal["text"] = "text"
    text: str


class ImageContentPart(BaseModel):
    """Image bytes encoded as base64 with their verified media type."""

    type: Literal["image"] = "image"
    media_type: str
    data: str
    source_path: Optional[str] = None
    byte_size: Optional[int] = None


class AudioContentPart(BaseModel):
    """Audio bytes encoded as base64 plus their container format."""

    type: Literal["audio"] = "audio"
    format: str
    data: str
    source_path: Optional[str] = None
    byte_size: Optional[int] = None


class PDFContentPart(BaseModel):
    """A local PDF payload for provider-side native parsing or OCR."""

    type: Literal["pdf"] = "pdf"
    filename: str
    data: str
    source_path: Optional[str] = None
    byte_size: Optional[int] = None


class VideoContentPart(BaseModel):
    """A local video payload for provider-side timeline/frame understanding."""

    type: Literal["video"] = "video"
    media_type: str
    data: str
    source_path: Optional[str] = None
    byte_size: Optional[int] = None


MessageContentPart = Union[
    TextContentPart,
    ImageContentPart,
    AudioContentPart,
    PDFContentPart,
    VideoContentPart,
]


class AttachmentReference(BaseModel):
    """Local source and transport metadata; adapters keep it out of provider payloads."""

    path: str
    media_type: str
    modality: str
    size_bytes: int = Field(ge=0)
    sent_as: str


class ToolDefinition(BaseModel):
    """Provider-neutral function tool offered to a model during generation."""

    name: str
    description: str
    parameters: Dict[str, Any]


class ToolCall(BaseModel):
    """A model-requested tool invocation; arguments are validated by the tool."""

    id: str
    name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)


class ChatMessage(BaseModel):
    """Normalized chat message."""
    role: str = Field(..., description="Role: 'system', 'user', or 'assistant'")
    content: Union[str, List[MessageContentPart]] = Field(..., description="Text or typed multimodal content")
    name: Optional[str] = None
    tool_call_id: Optional[str] = None
    tool_calls: List[ToolCall] = Field(default_factory=list)
    attachments: List[AttachmentReference] = Field(default_factory=list)


class GenerationRequest(BaseModel):
    """Normalized generation request independent of provider wire protocols."""
    model: str = Field(..., description="Provider model identifier (e.g. 'anthropic/claude-3.5-sonnet', 'llama3')")
    messages: List[ChatMessage] = Field(..., min_length=1)
    temperature: float = Field(0.7, ge=0.0, le=2.0)
    max_tokens: Optional[int] = Field(None, gt=0)
    stream: bool = False
    tools: List[ToolDefinition] = Field(default_factory=list)


class GenerationUsage(BaseModel):
    """Normalized token accounting."""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_micro_usd: Optional[int] = Field(
        default=None,
        ge=0,
        description="Provider-reported cost in micro-USD, or None when unavailable.",
    )


class GenerationResponse(BaseModel):
    """Normalized generation output."""
    content: str
    model: str
    usage: GenerationUsage = Field(default_factory=GenerationUsage)
    finish_reason: Optional[str] = None
    tool_calls: List[ToolCall] = Field(default_factory=list)


class ModelInfo(BaseModel):
    """Normalized model catalog metadata."""
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    provider: str
    context_window: int = 4096
    capabilities: List[ModelCapability] = []
    is_local: bool = False
    description: Optional[str] = None


class HealthStatus(BaseModel):
    """Diagnostic health check result for a provider."""
    status: str = Field(..., description="'HEALTHY', 'DEGRADED', or 'UNREACHABLE'")
    latency_ms: Optional[float] = None
    details: Optional[str] = None
