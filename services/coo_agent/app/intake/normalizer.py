"""Deterministic and bounded inbound-event normalization for the COO Agent.

The normalizer is the first typed trust boundary of the COO pipeline. It
converts heterogeneous JSON-compatible payloads from internal agents and
enterprise systems into the shared ``CrisisEvent`` contract.

Architectural responsibilities:
- validate schema version and JSON compatibility;
- enforce bounded payload, metadata, text, and collection sizes;
- normalize timestamps, source identity, actors, tags, category, and severity;
- preserve the original payload for audit and replay;
- generate a deterministic event fingerprint as a deduplication hint;
- expose time provenance, clock skew, and title truncation metadata.

The normalizer deliberately does not:
- execute instructions embedded in text;
- call MCP tools or RAG;
- perform LLM classification;
- select playbooks;
- make business-risk decisions;
- suppress duplicate events by itself.

Actual deduplication, ordering, persistence, and delivery semantics belong to
the Intake Coordinator / Event Store and the runtime harness.
"""
from __future__ import annotations
import hashlib
import json
from collections.abc import Mapping, Sequence
from copy import deepcopy
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import Field, JsonValue, TypeAdapter, ValidationError
from packages.schemas import (
    ActorRef,
    CrisisCategory,
    CrisisEvent,
    EventSourceType,
    SchemaModel,
    Severity,
    utcnow,
)

# ---------------------------------------------------------------------------
# Intake hardening policy
# ---------------------------------------------------------------------------
_MAX_TITLE_LENGTH = 256
_GENERATED_TITLE_LENGTH = 120
_MAX_DESCRIPTION_LENGTH = 16_000
_MAX_TAG_COUNT = 50
_MAX_RAW_PAYLOAD_BYTES = 256_000
_MAX_METADATA_BYTES = 64_000
_MAX_JSON_DEPTH = 8
_MAX_JSON_NODES = 10_000
_MAX_COLLECTION_SIZE = 1_000
_MAX_NESTED_STRING_LENGTH = 32_000
_MAX_FUTURE_SKEW_SECONDS = 300
_RESERVED_METADATA_NAMESPACE = "_intake"
_SUPPORTED_SCHEMA_VERSIONS = frozenset({"1", "1.0"})
_JSON_OBJECT_ADAPTER = TypeAdapter(dict[str, JsonValue])

# ---------------------------------------------------------------------------
# Typed normalization metadata
# ---------------------------------------------------------------------------
class EventTimeSource(str, Enum):
    """Provenance of the normalized event timestamp."""
    PROVIDED = "PROVIDED"
    INGESTION_FALLBACK = "INGESTION_FALLBACK"

class EventFingerprintStrength(str, Enum):
    """How reliable the generated fingerprint is for deduplication."""
    STRONG = "STRONG"
    HEURISTIC = "HEURISTIC"

class NormalizationErrorCode(str, Enum):
    """Stable machine-readable normalization failure categories."""
    INVALID_PAYLOAD = "INVALID_PAYLOAD"
    UNSUPPORTED_SCHEMA_VERSION = "UNSUPPORTED_SCHEMA_VERSION"
    MISSING_DESCRIPTION = "MISSING_DESCRIPTION"
    DESCRIPTION_TOO_LARGE = "DESCRIPTION_TOO_LARGE"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    METADATA_TOO_LARGE = "METADATA_TOO_LARGE"
    JSON_DEPTH_EXCEEDED = "JSON_DEPTH_EXCEEDED"
    JSON_NODE_LIMIT_EXCEEDED = "JSON_NODE_LIMIT_EXCEEDED"
    JSON_COLLECTION_LIMIT_EXCEEDED = "JSON_COLLECTION_LIMIT_EXCEEDED"
    JSON_STRING_TOO_LARGE = "JSON_STRING_TOO_LARGE"
    RESERVED_METADATA_NAMESPACE = "RESERVED_METADATA_NAMESPACE"
    INVALID_TIMESTAMP = "INVALID_TIMESTAMP"
    INVALID_ACTOR = "INVALID_ACTOR"
    INVALID_TAGS = "INVALID_TAGS"

class EventNormalizationError(ValueError):
    """Raised when an inbound event cannot be normalized safely."""
    def __init__(
        self,
        *,
        code: NormalizationErrorCode,
        message: str,
        field: str | None = None,
    ) -> None:
        self.code = code
        self.field = field
        detail = f"{code.value}: {message}"
        if field:
            detail = f"{detail} [field={field}]"
        super().__init__(detail)

class _InboundGuardSchema(SchemaModel):
    """Internal validated target for bounded Intake data."""
    model_config = SchemaModel.model_config | {"frozen": True}

    description: str = Field(min_length=1, max_length=_MAX_DESCRIPTION_LENGTH)
    tags: tuple[str, ...] = Field(default_factory=tuple, max_length=_MAX_TAG_COUNT)
    metadata: dict[str, JsonValue] = Field(default_factory=dict)
    raw_payload: dict[str, JsonValue] = Field(default_factory=dict)

# ---------------------------------------------------------------------------
# Domain aliases
# ---------------------------------------------------------------------------
_SOURCE_ALIASES: dict[str, EventSourceType] = {
    "employee": EventSourceType.EMPLOYEE_AGENT,
    "employee_agent": EventSourceType.EMPLOYEE_AGENT,
    "ceo": EventSourceType.CEO_AGENT,
    "ceo_agent": EventSourceType.CEO_AGENT,
    "audit": EventSourceType.AUDIT,
    "audit_agent": EventSourceType.AUDIT,
    "qa": EventSourceType.QA,
    "qa_lab": EventSourceType.QA,
    "quality": EventSourceType.QA,
    "production": EventSourceType.PRODUCTION,
    "mes": EventSourceType.PRODUCTION,
    "inventory": EventSourceType.INVENTORY,
    "erp": EventSourceType.INVENTORY,
    "supply_chain": EventSourceType.SUPPLY_CHAIN,
    "staff_portal": EventSourceType.STAFF_PORTAL,
    "internal_chat": EventSourceType.INTERNAL_CHAT,
    "chat": EventSourceType.INTERNAL_CHAT,
    "media": EventSourceType.MEDIA,
    "iot": EventSourceType.IOT,
    "sensor": EventSourceType.IOT,
    "system": EventSourceType.SYSTEM,
}

_CATEGORY_ALIASES: dict[str, CrisisCategory] = {
    "food_safety": CrisisCategory.FOOD_SAFETY,
    "contamination": CrisisCategory.FOOD_SAFETY,
    "salmonella": CrisisCategory.FOOD_SAFETY,
    "product_quality": CrisisCategory.PRODUCT_QUALITY,
    "quality": CrisisCategory.PRODUCT_QUALITY,
    "supply_chain": CrisisCategory.SUPPLY_CHAIN,
    "logistics": CrisisCategory.SUPPLY_CHAIN,
    "operational": CrisisCategory.OPERATIONAL,
    "operations": CrisisCategory.OPERATIONAL,
    "production": CrisisCategory.OPERATIONAL,
    "reputation": CrisisCategory.REPUTATION,
    "media": CrisisCategory.REPUTATION,
    "regulatory": CrisisCategory.REGULATORY,
    "compliance": CrisisCategory.REGULATORY,
}

_SEVERITY_ALIASES: dict[str, Severity] = {
    "low": Severity.LOW,
    "minor": Severity.LOW,
    "moderate": Severity.MODERATE,
    "medium": Severity.MODERATE,
    "high": Severity.HIGH,
    "major": Severity.HIGH,
    "critical": Severity.CRITICAL,
    "emergency": Severity.CRITICAL,
}

# ---------------------------------------------------------------------------
# Normalizer
# ---------------------------------------------------------------------------
class CrisisEventNormalizer:
    """Normalize heterogeneous payloads into canonical ``CrisisEvent`` models."""

    def normalize(
        self,
        payload: Mapping[str, Any],
        *,
        received_at: datetime | None = None,
    ) -> CrisisEvent:
        if not isinstance(payload, Mapping):
            raise EventNormalizationError(
                code=NormalizationErrorCode.INVALID_PAYLOAD,
                message="payload must be a mapping",
            )

        trusted_received_at = self._normalize_datetime(
            received_at or utcnow(), field="received_at"
        )
        schema_version = self._normalize_schema_version(payload.get("schema_version", "1"))

        raw_payload = self._validate_json_object(
            payload, field="raw_payload", max_serialized_bytes=_MAX_RAW_PAYLOAD_BYTES
        )
        metadata = self._validate_metadata(payload.get("metadata"))

        if _RESERVED_METADATA_NAMESPACE in metadata:
            raise EventNormalizationError(
                code=NormalizationErrorCode.RESERVED_METADATA_NAMESPACE,
                message=f"metadata namespace {_RESERVED_METADATA_NAMESPACE!r} is reserved for trusted Intake metadata",
                field="metadata",
            )

        description = self._extract_description(payload)
        normalized_tags = tuple(self._normalize_tags(payload.get("tags")))

        try:
            guard = _InboundGuardSchema(
                description=description,
                tags=normalized_tags,
                metadata=metadata,
                raw_payload=raw_payload,
            )
        except ValidationError as exc:
            if len(description) > _MAX_DESCRIPTION_LENGTH:
                raise EventNormalizationError(
                    code=NormalizationErrorCode.DESCRIPTION_TOO_LARGE,
                    message=f"description exceeds the maximum allowed length of {_MAX_DESCRIPTION_LENGTH} characters",
                    field="description",
                ) from exc
            if len(normalized_tags) > _MAX_TAG_COUNT:
                raise EventNormalizationError(
                    code=NormalizationErrorCode.INVALID_TAGS,
                    message=f"tags exceed the maximum count of {_MAX_TAG_COUNT}",
                    field="tags",
                ) from exc
            raise EventNormalizationError(
                code=NormalizationErrorCode.INVALID_PAYLOAD,
                message=f"payload failed Intake guard validation: {exc}",
                field="intake_guard",
            ) from exc

        source_system = self._required_text(
            self._first_present(payload, "source_system", "system", "service", "origin"),
            field="source_system", fallback="unknown"
        )
        source_type = self._normalize_source_type(
            self._first_present(payload, "source_type", "source", "producer"),
            source_system=source_system
        )

        supplied_event_time = self._first_present(payload, "event_time", "detected_at", "timestamp", "occurred_at")
        event_time_source = EventTimeSource.PROVIDED if supplied_event_time is not None else EventTimeSource.INGESTION_FALLBACK
        event_time = self._normalize_datetime(supplied_event_time or trusted_received_at, field="event_time")

        future_skew_seconds = max(0.0, (event_time - trusted_received_at).total_seconds())
        clock_skew_detected = future_skew_seconds > _MAX_FUTURE_SKEW_SECONDS

        title, title_truncated = self._extract_governed_title(payload, description=guard.description)
        reported_by = self._normalize_actor(self._first_present(payload, "reported_by", "actor", "sender"))
        correlation_id = self._optional_text(self._first_present(payload, "correlation_id", "correlationId"))
        related_crisis_id = self._optional_text(self._first_present(payload, "related_crisis_id", "crisis_id"))
        supplied_event_id = self._optional_text(self._first_present(payload, "id", "event_id"))

        event_fingerprint, fingerprint_strength = self._build_event_fingerprint(
            source_system=source_system,
            schema_version=schema_version,
            supplied_event_id=supplied_event_id,
            supplied_event_time=event_time if supplied_event_time is not None else None,
            correlation_id=correlation_id,
            description=guard.description,
        )

        intake_metadata: dict[str, JsonValue] = {
            "schema_version": schema_version,
            "title_truncated": title_truncated,
            "event_time_source": event_time_source.value,
            "clock_skew_detected": clock_skew_detected,
            "future_clock_skew_seconds": round(future_skew_seconds, 3),
            "event_fingerprint": event_fingerprint,
            "fingerprint_strength": fingerprint_strength.value,
        }

        enriched_metadata = deepcopy(guard.metadata)
        enriched_metadata[_RESERVED_METADATA_NAMESPACE] = intake_metadata

        event_kwargs: dict[str, Any] = {
            "source_type": source_type,
            "source_system": source_system,
            "reported_by": reported_by,
            "title": title,
            "description": guard.description,
            "category_hint": self._normalize_category(self._first_present(payload, "category_hint", "category", "event_category")),
            "severity_hint": self._normalize_severity(self._first_present(payload, "severity_hint", "severity", "priority")),
            "event_time": event_time,
            "received_at": trusted_received_at,
            "correlation_id": correlation_id,
            "related_crisis_id": related_crisis_id,
            "raw_payload": deepcopy(guard.raw_payload),
            "metadata": enriched_metadata,
            "tags": list(guard.tags),
        }

        if supplied_event_id:
            event_kwargs["id"] = supplied_event_id

        return CrisisEvent(**event_kwargs)

    # ------------------------------------------------------------------
    # Text extraction and governance
    # ------------------------------------------------------------------
    def _extract_description(self, payload: Mapping[str, Any]) -> str:
        value = self._first_present(payload, "description", "message", "alert", "details", "text")
        description = self._optional_text(value)
        if not description:
            raise EventNormalizationError(
                code=NormalizationErrorCode.MISSING_DESCRIPTION,
                message="one of description, message, alert, details, or text must contain non-empty text",
                field="description",
            )
        if len(description) > _MAX_DESCRIPTION_LENGTH:
            raise EventNormalizationError(
                code=NormalizationErrorCode.DESCRIPTION_TOO_LARGE,
                message=f"description exceeds the maximum allowed length of {_MAX_DESCRIPTION_LENGTH} characters",
                field="description",
            )
        return description

    def _extract_governed_title(self, payload: Mapping[str, Any], *, description: str) -> tuple[str, bool]:
        supplied_title = self._optional_text(self._first_present(payload, "title", "event_type", "alert_type", "subject"))
        if supplied_title:
            return self._truncate_with_signal(supplied_title, max_length=_MAX_TITLE_LENGTH)
        first_line = description.splitlines()[0].strip() if description else "Operational event"
        return self._truncate_with_signal(first_line, max_length=_GENERATED_TITLE_LENGTH)

    @staticmethod
    def _truncate_with_signal(value: str, *, max_length: int) -> tuple[str, bool]:
        if max_length < 4:
            raise ValueError("max_length must be at least 4")
        if len(value) <= max_length:
            return value, False
        return f"{value[:max_length - 3]}...", True

    # ------------------------------------------------------------------
    # Fingerprint
    # ------------------------------------------------------------------
    @staticmethod
    def _build_event_fingerprint(
        *,
        source_system: str,
        schema_version: str,
        supplied_event_id: str | None,
        supplied_event_time: datetime | None,
        correlation_id: str | None,
        description: str,
    ) -> tuple[str, EventFingerprintStrength]:
        strength = EventFingerprintStrength.STRONG if supplied_event_id or supplied_event_time else EventFingerprintStrength.HEURISTIC
        canonical = {
            "source_system": source_system.strip().lower(),
            "schema_version": schema_version,
            "source_event_id": supplied_event_id,
            "event_time": supplied_event_time.astimezone(timezone.utc).isoformat() if supplied_event_time is not None else None,
            "correlation_id": correlation_id,
            "description": description,
        }
        serialized = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        return f"evt_fp_{digest}", strength

    # ------------------------------------------------------------------
    # JSON boundary validation
    # ------------------------------------------------------------------
    def _validate_metadata(self, value: Any) -> dict[str, JsonValue]:
        if value is None:
            return {}
        if not isinstance(value, Mapping):
            raise EventNormalizationError(
                code=NormalizationErrorCode.INVALID_PAYLOAD,
                message="metadata must be a mapping",
                field="metadata",
            )
        return self._validate_json_object(value, field="metadata", max_serialized_bytes=_MAX_METADATA_BYTES)

    def _validate_json_object(self, value: Mapping[str, Any], *, field: str, max_serialized_bytes: int) -> dict[str, JsonValue]:
        try:
            validated = _JSON_OBJECT_ADAPTER.validate_python(dict(value))
        except ValidationError as exc:
            raise EventNormalizationError(
                code=NormalizationErrorCode.INVALID_PAYLOAD,
                message=f"{field} must contain JSON-compatible values only",
                field=field,
            ) from exc

        self._validate_json_bounds(validated, field=field)
        serialized = json.dumps(validated, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")

        if len(serialized) > max_serialized_bytes:
            error_code = NormalizationErrorCode.METADATA_TOO_LARGE if field == "metadata" else NormalizationErrorCode.PAYLOAD_TOO_LARGE
            raise EventNormalizationError(
                code=error_code,
                message=f"{field} exceeds the maximum serialized size of {max_serialized_bytes} bytes",
                field=field,
            )
        return validated

    @staticmethod
    def _validate_json_bounds(value: JsonValue, *, field: str) -> None:
        stack: list[tuple[JsonValue, int]] = [(value, 0)]
        visited_nodes = 0

        while stack:
            current, depth = stack.pop()
            visited_nodes += 1

            if visited_nodes > _MAX_JSON_NODES:
                raise EventNormalizationError(
                    code=NormalizationErrorCode.JSON_NODE_LIMIT_EXCEEDED,
                    message=f"{field} exceeds the maximum JSON node count of {_MAX_JSON_NODES}",
                    field=field,
                )
            if depth > _MAX_JSON_DEPTH:
                raise EventNormalizationError(
                    code=NormalizationErrorCode.JSON_DEPTH_EXCEEDED,
                    message=f"{field} exceeds the maximum nesting depth of {_MAX_JSON_DEPTH}",
                    field=field,
                )
            if isinstance(current, str):
                if len(current) > _MAX_NESTED_STRING_LENGTH:
                    raise EventNormalizationError(
                        code=NormalizationErrorCode.JSON_STRING_TOO_LARGE,
                        message=f"{field} contains a string longer than {_MAX_NESTED_STRING_LENGTH} characters",
                        field=field,
                    )
                continue
            if isinstance(current, dict):
                if len(current) > _MAX_COLLECTION_SIZE:
                    raise EventNormalizationError(
                        code=NormalizationErrorCode.JSON_COLLECTION_LIMIT_EXCEEDED,
                        message=f"{field} contains an object with more than {_MAX_COLLECTION_SIZE} keys",
                        field=field,
                    )
                stack.extend((item, depth + 1) for item in current.values())
                continue
            if isinstance(current, list):
                if len(current) > _MAX_COLLECTION_SIZE:
                    raise EventNormalizationError(
                        code=NormalizationErrorCode.JSON_COLLECTION_LIMIT_EXCEEDED,
                        message=f"{field} contains an array with more than {_MAX_COLLECTION_SIZE} items",
                        field=field,
                    )
                stack.extend((item, depth + 1) for item in current)

    # ------------------------------------------------------------------
    # Domain normalization helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _first_present(payload: Mapping[str, Any], *field_names: str) -> Any:
        for field_name in field_names:
            if field_name in payload and payload[field_name] is not None:
                return payload[field_name]
        return None

    @staticmethod
    def _normalize_token(value: str) -> str:
        return value.strip().lower().replace("-", "_").replace(" ", "_")

    def _normalize_source_type(self, value: Any, *, source_system: str) -> EventSourceType:
        if isinstance(value, EventSourceType):
            return value
        candidate = self._optional_text(value)
        if candidate:
            normalized = self._normalize_token(candidate)
            try:
                return EventSourceType(normalized.upper())
            except ValueError:
                mapped = _SOURCE_ALIASES.get(normalized)
                if mapped:
                    return mapped
        normalized_system = self._normalize_token(source_system)
        for alias, source_type in _SOURCE_ALIASES.items():
            if alias in normalized_system:
                return source_type
        return EventSourceType.OTHER

    @staticmethod
    def _normalize_category(value: Any) -> CrisisCategory:
        if isinstance(value, CrisisCategory):
            return value
        if value is None:
            return CrisisCategory.OTHER
        normalized = CrisisEventNormalizer._normalize_token(str(value))
        if not normalized:
            return CrisisCategory.OTHER
        try:
            return CrisisCategory(normalized.upper())
        except ValueError:
            return _CATEGORY_ALIASES.get(normalized, CrisisCategory.OTHER)

    @staticmethod
    def _normalize_severity(value: Any) -> Severity:
        if isinstance(value, Severity):
            return value
        if value is None:
            return Severity.MODERATE
        normalized = CrisisEventNormalizer._normalize_token(str(value))
        if not normalized:
            return Severity.MODERATE
        try:
            return Severity(normalized.upper())
        except ValueError:
            return _SEVERITY_ALIASES.get(normalized, Severity.MODERATE)

    def _normalize_actor(self, value: Any) -> ActorRef | None:
        if value is None:
            return None
        if isinstance(value, ActorRef):
            return value
        if isinstance(value, str):
            actor_id = value.strip()
            return ActorRef(actor_id=actor_id, role="UNKNOWN") if actor_id else None

        if not isinstance(value, Mapping):
            raise EventNormalizationError(
                code=NormalizationErrorCode.INVALID_ACTOR,
                message="actor must be an ActorRef, string, or mapping",
                field="reported_by",
            )
        actor_id = self._optional_text(self._first_present(value, "actor_id", "id", "user_id"))
        role = self._optional_text(self._first_present(value, "role", "actor_role"))
        if not actor_id or not role:
            raise EventNormalizationError(
                code=NormalizationErrorCode.INVALID_ACTOR,
                message="actor mapping requires non-empty actor_id and role",
                field="reported_by",
            )
        return ActorRef(actor_id=actor_id, role=role, display_name=self._optional_text(value.get("display_name")))

    def _normalize_datetime(self, value: Any, *, field: str) -> datetime:
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, str):
            normalized = value.strip()
            if normalized.endswith("Z"):
                normalized = f"{normalized[:-1]}+00:00"
            try:
                parsed = datetime.fromisoformat(normalized)
            except ValueError as exc:
                raise EventNormalizationError(
                    code=NormalizationErrorCode.INVALID_TIMESTAMP,
                    message="timestamp must use ISO-8601 format",
                    field=field,
                ) from exc
        else:
            raise EventNormalizationError(
                code=NormalizationErrorCode.INVALID_TIMESTAMP,
                message="timestamp must be a datetime or ISO-8601 string",
                field=field,
            )
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise EventNormalizationError(
                code=NormalizationErrorCode.INVALID_TIMESTAMP,
                message="timestamp must be timezone-aware",
                field=field,
            )
        return parsed.astimezone(timezone.utc)

    def _normalize_schema_version(self, value: Any) -> str:
        version = str(value).strip()
        if version not in _SUPPORTED_SCHEMA_VERSIONS:
            raise EventNormalizationError(
                code=NormalizationErrorCode.UNSUPPORTED_SCHEMA_VERSION,
                message=f"unsupported event schema version: {version!r}",
                field="schema_version",
            )
        return version

    def _normalize_tags(self, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            raw_tags: Sequence[Any] = value.split(",")
        elif isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
            raw_tags = value
        else:
            raise EventNormalizationError(
                code=NormalizationErrorCode.INVALID_TAGS,
                message="tags must be a string or sequence of strings",
                field="tags",
            )
        normalized = {
            tag.strip().lower()
            for tag in raw_tags
            if isinstance(tag, str) and tag.strip()
        }

        if len(normalized) > _MAX_TAG_COUNT:
            raise EventNormalizationError(
                code=NormalizationErrorCode.INVALID_TAGS,
                message=f"tags exceed the maximum count of {_MAX_TAG_COUNT}",
                field="tags",
            )
        return sorted(normalized)

    @staticmethod
    def _optional_text(value: Any) -> str | None:
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None

    def _required_text(self, value: Any, *, field: str, fallback: str | None = None) -> str:
        normalized = self._optional_text(value)
        if normalized:
            return normalized
        if fallback is not None:
            return fallback
        raise EventNormalizationError(
            code=NormalizationErrorCode.INVALID_PAYLOAD,
            message="field must contain non-empty text",
            field=field,
        )
