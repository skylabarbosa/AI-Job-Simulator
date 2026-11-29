import csv
import hashlib
import io
import logging
import re
from datetime import date, datetime, timezone
from pathlib import PurePosixPath
from typing import Any, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import settings
from app.prompts.requirement_extraction import (
    EXTRACTION_SYSTEM_INSTRUCTION,
    PROMPT_VERSION,
    build_requirement_extraction_prompt,
)
from app.schemas.requirement_extraction import (
    BusinessObjectivesExtraction,
    BusinessProblemExtraction,
    ExtractedDependency,
    ExtractedRequirement,
    Provenance,
    RequirementExtractionOutput,
    TraceableItem,
)
from app.services.llm_provider import (
    LLMConfigurationError,
    LLMProviderError,
    get_llm_provider,
    parse_json,
)
from app.services.requirement_baseline_service import sync_baseline_from_extraction


logger = logging.getLogger(__name__)
PROCESSING_ACTOR = "system:requirement-extraction-engine"
MAX_ATTACHMENT_CHARS = 24_000
MAX_TOTAL_SOURCE_CHARS = 120_000
MAX_PROCESSING_SECONDS = max(5 * 60, settings.llm_timeout_seconds + 60)
MAX_TABLE_ROWS = 100
MAX_SPREADSHEET_SHEETS = 5
_PRIORITY_TOKEN = re.compile(
    r"\b(?:priority\s*[:=]?\s*(?:critical|urgent|high|medium|low|p[0-5])|"
    r"(?:critical|urgent|high|medium|low)\s+priority|p[0-5](?:\s+priority)?)\b",
    re.IGNORECASE,
)
_BUSINESS_HEADERS = re.compile(
    r"\b(?:acceptance criteria|business need|business problem|business rule|"
    r"constraint|description|feature|functional requirement|goal|need|objective|"
    r"outcome|problem|requirement|rationale|scope|success criteria|user story|"
    r"workflow)\b",
    re.IGNORECASE,
)
_DATASET_HEADERS = re.compile(
    r"\b(?:account|address|customer|date of birth|dob|email|first name|"
    r"last name|order|phone|postal code|purchase|record id|sku|ssn|"
    r"timestamp|transaction|user id|zip code)\b",
    re.IGNORECASE,
)
_SENSITIVE_HEADERS = re.compile(
    r"\b(?:email|phone|mobile|address|date of birth|dob|ssn|social security|"
    r"password|secret|api key|token|credit card|card number)\b",
    re.IGNORECASE,
)
_BUSINESS_LANGUAGE = re.compile(
    r"\b(?:acceptance|allow|automate|business|constraint|enable|goal|improve|"
    r"must|need|objective|outcome|problem|provide|reduce|require|shall|"
    r"should|success|system|workflow)\b",
    re.IGNORECASE,
)
_EMAIL_VALUE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE_VALUE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{8,}\d)(?!\w)")
_SSN_VALUE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD_VALUE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_SECRET_VALUE = re.compile(
    r"\b((?:password|api[ _-]?key|secret|access token|refresh token)\s*[:=]\s*)"
    r"([^\s,;]+)",
    re.IGNORECASE,
)


class _RawFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=1)
    category: str = "other"
    source_type: Literal["field", "attachment"]
    source_reference: str = Field(min_length=1)
    evidence_text: str = Field(min_length=1)
    is_inferred: bool = False
    needs_analysis: bool = False
    priority: str | None = None
    stakeholder_type: str | None = None


class _RawDependency(_RawFact):
    source_entity: str = Field(min_length=1)
    target_entity: str = Field(min_length=1)
    relationship: str = Field(min_length=1)


class _RawBusinessProblem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    main_problem: _RawFact | None = None
    current_situation: _RawFact | None = None
    challenges: list[_RawFact] = Field(default_factory=list)
    intended_outcome: _RawFact | None = None


class _RawObjectives(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_objectives: list[_RawFact] = Field(default_factory=list)
    secondary_objectives: list[_RawFact] = Field(default_factory=list)
    expected_outcomes: list[_RawFact] = Field(default_factory=list)
    success_criteria: list[_RawFact] = Field(default_factory=list)


class _RawExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    business_problem: _RawBusinessProblem
    business_objectives: _RawObjectives
    functional_requirements: list[_RawFact] = Field(default_factory=list)
    non_functional_requirements: list[_RawFact] = Field(default_factory=list)
    constraints: list[_RawFact] = Field(default_factory=list)
    stakeholders: list[_RawFact] = Field(default_factory=list)
    dependencies: list[_RawDependency] = Field(default_factory=list)
    ambiguous_statements: list[_RawFact] = Field(default_factory=list)


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Submitted client version not found",
    )


def _maybe_single_data(response: Any) -> dict[str, Any] | None:
    if response is None:
        return None
    data = response.data
    if isinstance(data, list):
        return data[0] if data else None
    return data


def _owned_version(
    user_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
) -> dict[str, Any]:
    response = (
        user_client.table("client_submission_versions")
        .select(
            "id, submission_id, project_id, version, raw_submission, "
            "structured_payload, content_hash, content_hash_format"
        )
        .eq("id", str(version_id))
        .eq("submission_id", str(submission_id))
        .maybe_single()
        .execute()
    )
    version = _maybe_single_data(response)
    if not version:
        raise _not_found()
    project_response = (
        user_client.table("projects")
        .select("id, created_by")
        .eq("id", str(version["project_id"]))
        .maybe_single()
        .execute()
    )
    project = _maybe_single_data(project_response)
    if not project or str(project.get("created_by")) != actor_id:
        raise _not_found()
    return version


def _safe_source_reference(attachment_id: str) -> str:
    return f"attachment:{attachment_id}"


def _decode_text(content: bytes) -> str:
    return content.decode("utf-8-sig")


def _table_text(rows: list[list[Any]]) -> str:
    return "\n".join(
        ", ".join("" if value is None else str(value) for value in row)
        for row in rows
    )


def _spreadsheet_limits() -> tuple[int, int, int]:
    return (
        max(1, min(settings.spreadsheet_max_rows, 1_000)),
        max(1, min(settings.spreadsheet_max_columns, 100)),
        max(1, min(settings.spreadsheet_max_text_chars, MAX_ATTACHMENT_CHARS)),
    )


def _column_name(index: int) -> str:
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def _spreadsheet_value(value: Any) -> str:
    if value is None or isinstance(value, (bool, int, float)):
        return ""
    text = str(value).strip()
    if not text:
        return ""
    text = _SECRET_VALUE.sub(r"\1[redacted]", text)
    text = _EMAIL_VALUE.sub("[redacted email]", text)
    text = _SSN_VALUE.sub("[redacted identifier]", text)
    text = _CARD_VALUE.sub("[redacted number]", text)
    return _PHONE_VALUE.sub("[redacted number]", text)


def _spreadsheet_sources_for_sheet(
    sheet_name: str,
    rows: list[tuple[int, list[Any]]],
    *,
    attachment_id: str | None,
    truncated_rows: bool,
    truncated_columns: bool,
    max_text_chars: int,
) -> tuple[list[dict[str, str]], list[str], int]:
    if not rows:
        return [], [], max_text_chars

    max_columns = max((len(values) for _, values in rows), default=0)
    header_row: tuple[int, list[Any]] | None = None
    for row_number, values in rows:
        labels = [value for value in values if isinstance(value, str) and value.strip()]
        if len(labels) >= 2 and all(len(label.strip()) <= 100 for label in labels):
            header_row = row_number, values
            break
    headers = header_row[1] if header_row else []
    business_columns = {
        index
        for index, value in enumerate(headers)
        if isinstance(value, str) and _BUSINESS_HEADERS.search(value)
    }
    dataset_markers = sum(
        1
        for value in headers
        if isinstance(value, str) and _DATASET_HEADERS.search(value)
    )
    sensitive_columns = {
        index
        for index, value in enumerate(headers)
        if isinstance(value, str) and _SENSITIVE_HEADERS.search(value)
    }
    data_rows = [
        (row_number, values)
        for row_number, values in rows
        if header_row is None or row_number != header_row[0]
    ]
    is_dataset = bool(sensitive_columns) or (
        not business_columns
        and (dataset_markers >= 2 or (len(data_rows) >= 20 and max_columns >= 3))
    )
    sheet_reference = quote(sheet_name, safe="")
    reference_prefix = (
        f"attachment:{attachment_id}" if attachment_id else "spreadsheet"
    )
    notices = []
    if truncated_rows:
        notices.append(
            f"sheet {sheet_name} was limited to {_spreadsheet_limits()[0]} rows."
        )
    if truncated_columns:
        notices.append(
            f"sheet {sheet_name} was limited to {_spreadsheet_limits()[1]} columns."
        )

    sources: list[dict[str, str]] = []
    if is_dataset:
        profile_columns = []
        column_count = len(headers) if headers else max_columns
        for index in range(column_count):
            if index in sensitive_columns:
                continue
            value = headers[index] if index < len(headers) else None
            label = _spreadsheet_value(value) or f"Column {_column_name(index + 1)}"
            kinds: dict[str, int] = {}
            non_empty = 0
            for _, row in data_rows:
                cell = row[index] if index < len(row) else None
                if cell is None or (isinstance(cell, str) and not cell.strip()):
                    continue
                non_empty += 1
                kind = (
                    "boolean"
                    if isinstance(cell, bool)
                    else "numeric"
                    if isinstance(cell, (int, float))
                    else "date"
                    if isinstance(cell, (date, datetime))
                    else "text"
                )
                kinds[kind] = kinds.get(kind, 0) + 1
            kind_summary = ", ".join(
                f"{kind} {count}" for kind, count in sorted(kinds.items())
            ) or "no sampled values"
            profile_columns.append(
                f"{label} (non-empty {non_empty}/{len(data_rows)}; {kind_summary})"
            )
        columns = "; ".join(profile_columns) or "(no non-sensitive columns found)"
        row_count = "at least " if truncated_rows else ""
        profile = (
            f"Spreadsheet dataset profile; sheet: {sheet_name}; columns: {columns}; "
            f"sampled data rows: {row_count}{len(data_rows)}. "
            "Individual cell values were excluded."
        )
        text = profile[:max_text_chars]
        if text:
            sources.append({
                "source_type": "attachment",
                "source_reference": f"{reference_prefix}#sheet={sheet_reference}!profile",
                "text": text,
            })
        return sources, notices, max_text_chars - len(text)

    for row_number, values in rows:
        if header_row and row_number == header_row[0]:
            continue
        selected: list[tuple[int, str, str]] = []
        for index, value in enumerate(values):
            if index >= len(headers) and header_row:
                continue
            if index in sensitive_columns:
                continue
            raw_text = _spreadsheet_value(value)
            if not raw_text or "[redacted" in raw_text and len(raw_text) < 20:
                continue
            label = ""
            if header_row and index < len(headers):
                header = _spreadsheet_value(headers[index])
                if header and not _SENSITIVE_HEADERS.search(header):
                    label = header
            relevant_column = index in business_columns
            relevant_text = bool(_BUSINESS_LANGUAGE.search(raw_text))
            prose = len(raw_text) >= 60 and bool(re.search(r"[.!?;]", raw_text))
            if relevant_column or relevant_text or prose:
                selected.append((index, label, raw_text))
        if not selected:
            continue

        remaining = max_text_chars
        lines = []
        first_column = selected[0][0]
        last_column = selected[-1][0]
        for index, label, text in selected:
            cell_reference = f"{_column_name(index + 1)}{row_number}"
            prefix = f"{label} ({cell_reference}): " if label else f"{cell_reference}: "
            line = f"Sheet {sheet_name}; {prefix}{text}"
            if len(line) > remaining:
                line = line[:remaining]
            if line:
                lines.append(line)
                remaining -= len(line)
            if remaining <= 0:
                break
        source_text = "\n".join(lines)
        if not source_text:
            break
        cell_range = (
            f"{_column_name(first_column + 1)}{row_number}:"
            f"{_column_name(last_column + 1)}{row_number}"
        )
        sources.append({
            "source_type": "attachment",
            "source_reference": (
                f"{reference_prefix}#sheet={sheet_reference}!{cell_range}"
            ),
            "text": source_text,
        })
        max_text_chars -= len(source_text)
        if max_text_chars <= 0:
            notices.append("spreadsheet text was limited to the configured character maximum.")
            break
    return sources, notices, max_text_chars


def _spreadsheet_attachment_sources(
    file_name: str,
    content: bytes,
    attachment_id: str | None,
) -> tuple[list[dict[str, str]], list[str]]:
    suffix = PurePosixPath(file_name).suffix.casefold()
    max_rows, max_columns, max_text_chars = _spreadsheet_limits()
    remaining = max_text_chars
    sources: list[dict[str, str]] = []
    notices: list[str] = []

    def add_sheet(
        name: str,
        rows: list[tuple[int, list[Any]]],
        *,
        truncated_rows: bool,
        truncated_columns: bool,
    ) -> None:
        nonlocal remaining
        sheet_sources, sheet_notices, remaining = _spreadsheet_sources_for_sheet(
            name,
            rows,
            attachment_id=attachment_id,
            truncated_rows=truncated_rows,
            truncated_columns=truncated_columns,
            max_text_chars=remaining,
        )
        sources.extend(sheet_sources)
        notices.extend(sheet_notices)

    if suffix == ".csv":
        reader = csv.reader(io.StringIO(_decode_text(content)))
        rows = []
        truncated_rows = False
        truncated_columns = False
        for row_number, row in enumerate(reader, start=1):
            if row_number > max_rows:
                truncated_rows = True
                break
            truncated_columns = truncated_columns or len(row) > max_columns
            rows.append((row_number, row[:max_columns]))
        add_sheet(
            PurePosixPath(file_name).stem,
            rows,
            truncated_rows=truncated_rows,
            truncated_columns=truncated_columns,
        )
    elif suffix == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            for worksheet in workbook.worksheets[:MAX_SPREADSHEET_SHEETS]:
                rows = [
                    (row_number, list(values))
                    for row_number, values in enumerate(
                        worksheet.iter_rows(
                            max_row=max_rows,
                            max_col=max_columns,
                            values_only=True,
                        ),
                        start=1,
                    )
                ]
                add_sheet(
                    worksheet.title,
                    rows,
                    truncated_rows=(worksheet.max_row or 0) > max_rows,
                    truncated_columns=(worksheet.max_column or 0) > max_columns,
                )
            if len(workbook.worksheets) > MAX_SPREADSHEET_SHEETS:
                notices.append(
                    f"only the first {MAX_SPREADSHEET_SHEETS} sheets were processed."
                )
        finally:
            workbook.close()
    elif suffix == ".xls":
        import xlrd

        workbook = xlrd.open_workbook(file_contents=content, on_demand=True)
        try:
            for worksheet in workbook.sheets()[:MAX_SPREADSHEET_SHEETS]:
                rows = [
                    (
                        row_index + 1,
                        worksheet.row_values(
                            row_index,
                            start_colx=0,
                            end_colx=max_columns,
                        ),
                    )
                    for row_index in range(min(worksheet.nrows, max_rows))
                ]
                add_sheet(
                    worksheet.name,
                    rows,
                    truncated_rows=worksheet.nrows > max_rows,
                    truncated_columns=worksheet.ncols > max_columns,
                )
            if workbook.nsheets > MAX_SPREADSHEET_SHEETS:
                notices.append(
                    f"only the first {MAX_SPREADSHEET_SHEETS} sheets were processed."
                )
        finally:
            workbook.release_resources()
    return sources, notices


def _read_attachment(file_name: str, content: bytes) -> str:
    suffix = PurePosixPath(file_name).suffix.casefold()
    if suffix in {".csv", ".xls", ".xlsx"}:
        sources, _notices = _spreadsheet_attachment_sources(file_name, content, None)
        return "\n\n".join(source["text"] for source in sources)
    if suffix == ".txt":
        return _decode_text(content)
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content), strict=False)
        if reader.is_encrypted:
            raise ValueError("The PDF is encrypted")
        text = "\n".join(
            page.extract_text() or ""
            for page in reader.pages[:20]
        )
        if len(reader.pages) > 20:
            text += "\n[Attachment extraction notice: pages after the first 20 were omitted.]"
        return text
    if suffix == ".docx":
        from docx import Document

        document = Document(io.BytesIO(content))
        paragraphs = [paragraph.text for paragraph in document.paragraphs]
        tables = [
            _table_text([[cell.text for cell in row.cells] for row in table.rows[:MAX_TABLE_ROWS]])
            for table in document.tables
        ]
        text = "\n".join([*paragraphs, *tables])
        if any(len(table.rows) > MAX_TABLE_ROWS for table in document.tables):
            text += "\n[Attachment extraction notice: document tables were limited to 100 rows each.]"
        return text
    if suffix == ".doc":
        raise ValueError("Legacy .doc files are not supported for text extraction")
    raise ValueError("This attachment format is not supported for text extraction")


def _source_catalog(
    version: dict[str, Any],
    storage_client: Any,
    additional_sources: list[dict[str, str]] | None = None,
) -> tuple[list[dict[str, str]], list[str]]:
    payload = version.get("structured_payload")
    payload = payload if isinstance(payload, dict) else {}
    sources: list[dict[str, str]] = []
    warnings: list[str] = []
    fields = (
        "project_title",
        "business_problem",
        "industry",
        "current_situation",
        "expected_outcome",
        "requirements",
        "constraints",
    )
    for field in fields:
        value = payload.get(field)
        if isinstance(value, str) and value.strip():
            sources.append(
                {
                    "source_type": "field",
                    "source_reference": f"field:{field}",
                    "text": value,
                }
            )
    if not any(item["source_reference"] == "field:business_problem" for item in sources):
        raw_submission = version.get("raw_submission")
        if isinstance(raw_submission, str) and raw_submission.strip():
            sources.append(
                {
                    "source_type": "field",
                    "source_reference": "field:business_problem",
                    "text": raw_submission,
                }
            )

    attachments = payload.get("attachments", [])
    if not isinstance(attachments, list):
        warnings.append("Attachment metadata was unreadable; no attachments were processed.")
        attachments = []

    for attachment in attachments:
        if not isinstance(attachment, dict):
            warnings.append("An attachment reference was malformed and was skipped.")
            continue
        file_name = str(attachment.get("file_name") or "unnamed attachment")
        attachment_id = str(attachment.get("id") or "")
        storage_path = str(attachment.get("storage_path") or "")
        try:
            if str(UUID(attachment_id)) != attachment_id:
                raise ValueError("Attachment id is not canonical")
        except ValueError:
            warnings.append(f"{file_name}: attachment reference is invalid and was skipped.")
            continue
        expected_prefix = (
            f"{version['project_id']}/client-submissions/"
            f"{version['submission_id']}/{attachment_id}/"
        )
        relative_path = storage_path[len(expected_prefix):] if storage_path.startswith(expected_prefix) else ""
        if not relative_path or "/" in relative_path or relative_path in {".", ".."}:
            warnings.append(f"{file_name}: attachment reference is invalid and was skipped.")
            continue
        try:
            downloaded = storage_client.storage.from_("project-datasets").download(storage_path)
            content = downloaded if isinstance(downloaded, bytes) else bytes(downloaded)
            if PurePosixPath(file_name).suffix.casefold() in {".csv", ".xls", ".xlsx"}:
                attachment_sources, notices = _spreadsheet_attachment_sources(
                    file_name,
                    content,
                    attachment_id,
                )
                warnings.extend(f"{file_name}: {notice}" for notice in notices)
                if not attachment_sources:
                    warnings.append(f"{file_name}: no readable text was found.")
                sources.extend(attachment_sources)
            else:
                text = _read_attachment(file_name, content).strip()
                if len(text) > MAX_ATTACHMENT_CHARS:
                    text = text[:MAX_ATTACHMENT_CHARS]
                    warnings.append(f"{file_name}: extracted text was shortened for analysis.")
                if text:
                    sources.append(
                        {
                            "source_type": "attachment",
                            "source_reference": _safe_source_reference(attachment_id),
                            "text": text,
                        }
                    )
                else:
                    warnings.append(f"{file_name}: no readable text was found.")
        except Exception as error:
            logger.warning(
                "Unable to extract text from client submission attachment %s (%s)",
                file_name,
                type(error).__name__,
            )
            warnings.append(f"{file_name}: attachment could not be processed ({type(error).__name__}).")

    supplemental_sources: list[dict[str, str]] = []
    seen_references = {item["source_reference"] for item in sources}
    for source in additional_sources or []:
        source_type = source.get("source_type")
        source_reference = source.get("source_reference")
        text = source.get("text")
        if (
            source_type != "field"
            or not isinstance(source_reference, str)
            or not source_reference.startswith("client_chat_message:")
            or source_reference in seen_references
            or not isinstance(text, str)
            or not text.strip()
        ):
            raise ValueError("A supplemental client chat source was invalid")
        seen_references.add(source_reference)
        supplemental_sources.append({
            "source_type": source_type,
            "source_reference": source_reference,
            "text": text,
        })

    supplemental_chars = sum(len(item["text"]) for item in supplemental_sources)
    if supplemental_chars > MAX_TOTAL_SOURCE_CHARS:
        raise ValueError("Client chat source text exceeds the extraction context limit")
    total_chars = sum(len(item["text"]) for item in sources)
    base_source_limit = MAX_TOTAL_SOURCE_CHARS - supplemental_chars
    if total_chars > base_source_limit:
        remaining = base_source_limit
        for source in sources:
            source["text"] = source["text"][:remaining]
            remaining -= len(source["text"])
            if remaining <= 0:
                warnings.append("Source text was shortened to fit the extraction context limit.")
                break
    sources.extend(supplemental_sources)
    return sources, warnings


def _item_id(version_id: UUID, group: str, index: int, *, requirement: bool = False) -> str:
    digest = hashlib.sha256(f"{version_id}:{group}:{index}".encode()).hexdigest()[:10]
    return f"REQ-{digest}" if requirement else f"ITEM-{digest}"


def _normalize_priority(priority: str | None, evidence: str, warnings: list[str]) -> str | None:
    if priority is None:
        return None
    match = _PRIORITY_TOKEN.search(evidence)
    if match is None:
        warnings.append("An unstated priority was omitted because its evidence did not include one.")
        return None
    explicit = re.search(
        r"critical|urgent|high|medium|low|p[0-5]",
        match.group(),
        re.IGNORECASE,
    )
    stated_value = explicit.group().casefold() if explicit else ""
    requested_value = priority.strip().casefold()
    if requested_value not in {stated_value, f"{stated_value} priority"}:
        warnings.append("A priority that did not match explicit evidence was omitted.")
        return None
    return stated_value


def _trace_item(
    fact: _RawFact,
    *,
    version_id: UUID,
    group: str,
    index: int,
    source_index: dict[str, dict[str, str]],
    warnings: list[str],
    requirement: bool = False,
    category: str | None = None,
) -> TraceableItem | ExtractedRequirement | None:
    if not fact.description.strip() or not fact.evidence_text.strip():
        warnings.append(f"An empty item in {group} was omitted.")
        return None
    source = source_index.get(fact.source_reference)
    if (
        source is None
        or source["source_type"] != fact.source_type
        or fact.evidence_text.strip() not in source["text"]
    ):
        warnings.append(
            f"An item in {group} was omitted because its source evidence could not be verified."
        )
        return None
    provenance: Provenance = (
        "ai_inferred"
        if fact.is_inferred
        else "client_stated"
        if fact.source_type == "field"
        else "document_extracted"
    )
    extraction_status = (
        "needs_analysis"
        if fact.needs_analysis or provenance == "ai_inferred" or group == "ambiguous_statement"
        else "extracted"
    )
    common = {
        "item_id": _item_id(version_id, group, index),
        "description": fact.description.strip(),
        "category": category or fact.category.strip() or "other",
        "source_type": fact.source_type,
        "source_reference": fact.source_reference,
        "evidence_text": fact.evidence_text.strip(),
        "provenance": provenance,
        "priority": _normalize_priority(fact.priority, fact.evidence_text, warnings),
        "extraction_status": extraction_status,
    }
    if requirement:
        common["requirement_id"] = _item_id(
            version_id,
            group,
            index,
            requirement=True,
        )
        return ExtractedRequirement.model_validate(common)
    return TraceableItem.model_validate(common)


def _assemble_output(
    raw: _RawExtraction,
    *,
    version_id: UUID,
    sources: list[dict[str, str]],
    warnings: list[str],
) -> RequirementExtractionOutput:
    source_index = {item["source_reference"]: item for item in sources}

    def item(fact: _RawFact | None, group: str, index: int, category: str | None = None):
        if fact is None:
            return None
        return _trace_item(
            fact,
            version_id=version_id,
            group=group,
            index=index,
            source_index=source_index,
            warnings=warnings,
            category=category,
        )

    def items(facts: list[_RawFact], group: str, category: str | None = None):
        extracted = [
            item(fact, group, index, category)
            for index, fact in enumerate(facts, start=1)
        ]
        return [value for value in extracted if value is not None]

    problem = raw.business_problem
    objectives = raw.business_objectives
    business_problem = BusinessProblemExtraction(
        main_problem=item(problem.main_problem, "main_problem", 1, "main_problem"),
        current_situation=item(
            problem.current_situation, "current_situation", 1, "current_situation"
        ),
        challenges=items(problem.challenges, "challenge", "challenge"),
        intended_outcome=item(
            problem.intended_outcome, "intended_outcome", 1, "intended_outcome"
        ),
    )
    business_objectives = BusinessObjectivesExtraction(
        primary_objectives=items(
            objectives.primary_objectives, "primary_objective", "primary_objective"
        ),
        secondary_objectives=items(
            objectives.secondary_objectives, "secondary_objective", "secondary_objective"
        ),
        expected_outcomes=items(
            objectives.expected_outcomes, "expected_outcome", "expected_outcome"
        ),
        success_criteria=items(
            objectives.success_criteria, "success_criterion", "success_criterion"
        ),
    )

    def requirements(facts: list[_RawFact], group: str, fixed_category: str | None):
        accepted: list[ExtractedRequirement] = []
        seen: set[tuple[str, str, str]] = set()
        for index, fact in enumerate(facts, start=1):
            category = fixed_category or fact.category.strip().casefold()
            if category not in {
                "performance",
                "security",
                "reliability",
                "usability",
                "scalability",
                "maintainability",
                "other",
            } and fixed_category is None:
                warnings.append("A non-functional category was normalized to other.")
                category = "other"
            key = (
                category,
                " ".join(fact.description.casefold().split()),
                " ".join(fact.evidence_text.casefold().split()),
            )
            if key in seen:
                warnings.append("A duplicate requirement was omitted.")
                continue
            result = _trace_item(
                fact,
                version_id=version_id,
                group=group,
                index=index,
                source_index=source_index,
                warnings=warnings,
                requirement=True,
                category=category,
            )
            if isinstance(result, ExtractedRequirement):
                seen.add(key)
                accepted.append(result)
        return accepted

    functional = requirements(raw.functional_requirements, "functional_requirement", "functional")
    non_functional = requirements(
        raw.non_functional_requirements, "non_functional_requirement", None
    )
    constraints = []
    for index, fact in enumerate(raw.constraints, start=1):
        category = fact.category.strip().casefold()
        if category not in {"budget", "time", "technology", "business_rule", "resource", "other"}:
            warnings.append("A constraint category was normalized to other.")
            category = "other"
        value = item(fact, f"constraint_{category}", index, category)
        if value is not None:
            constraints.append(value)
    stakeholders = []
    for index, fact in enumerate(raw.stakeholders, start=1):
        stakeholder_type = (fact.stakeholder_type or fact.category).strip().casefold()
        if stakeholder_type not in {
            "intended_user",
            "business_stakeholder",
            "external_system",
            "role",
            "other",
        }:
            stakeholder_type = "other"
            warnings.append("A stakeholder category was normalized to other.")
        value = item(fact, "stakeholder", index, stakeholder_type)
        if value is not None:
            stakeholders.append(value)

    dependencies: list[ExtractedDependency] = []
    for index, fact in enumerate(raw.dependencies, start=1):
        evidence = fact.evidence_text.casefold()
        if (
            fact.source_entity.casefold() not in evidence
            or fact.target_entity.casefold() not in evidence
        ):
            warnings.append(
                "A dependency was omitted because its related entities were not both present in evidence."
            )
            continue
        traced = _trace_item(
            fact,
            version_id=version_id,
            group="dependency",
            index=index,
            source_index=source_index,
            warnings=warnings,
            category=fact.relationship.strip(),
        )
        if traced is None:
            continue
        dependencies.append(
            ExtractedDependency(
                **traced.model_dump(),
                source_entity=fact.source_entity.strip(),
                target_entity=fact.target_entity.strip(),
                relationship=fact.relationship.strip(),
            )
        )
    return RequirementExtractionOutput(
        business_problem=business_problem,
        business_objectives=business_objectives,
        functional_requirements=functional,
        non_functional_requirements=non_functional,
        constraints=constraints,
        stakeholders=stakeholders,
        dependencies=dependencies,
        ambiguous_statements=items(
            raw.ambiguous_statements, "ambiguous_statement", "ambiguous_statement"
        ),
    )


def _table_rows(client: Any, table_name: str, version_id: UUID) -> list[dict[str, Any]]:
    response = (
        client.table(table_name)
        .select("*")
        .eq("submission_version_id", str(version_id))
        .order("created_at", desc=True)
        .execute()
    )
    return response.data or []


def _update_run(service_client: Any, run_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    response = (
        service_client.table("client_submission_extractions")
        .update(changes)
        .eq("id", run_id)
        .execute()
    )
    if not response.data:
        raise RuntimeError("The extraction run status could not be saved")
    return response.data[0]


def _expire_stale_runs(
    service_client: Any,
    runs: list[dict[str, Any]],
) -> None:
    now = datetime.now(timezone.utc)
    for run in runs:
        if run.get("extraction_status") != "processing":
            continue
        started = run.get("started_at")
        if not isinstance(started, str):
            continue
        try:
            started_at = datetime.fromisoformat(started.replace("Z", "+00:00"))
            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if (now - started_at).total_seconds() <= MAX_PROCESSING_SECONDS:
            continue
        _update_run(
            service_client,
            str(run["id"]),
            {
                "extraction_status": "failed",
                "error_message": "The previous extraction did not complete and was marked failed.",
                "completed_at": now.isoformat(),
            },
        )


def start_extraction(
    user_client: Any,
    service_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
    force_new: bool = False,
    additional_sources: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    version = _owned_version(
        user_client,
        actor_id=actor_id,
        submission_id=submission_id,
        version_id=version_id,
    )
    runs = _table_rows(user_client, "client_submission_extractions", version_id)
    _expire_stale_runs(service_client, runs)
    runs = _table_rows(user_client, "client_submission_extractions", version_id)
    for run in runs:
        if run.get("extraction_status") == "processing":
            return _present_run(run)
    if not force_new:
        completed = next(
            (run for run in runs if run.get("extraction_status") == "completed"),
            None,
        )
        if completed:
            return _present_run(completed)

    insert = {
        "submission_id": str(submission_id),
        "submission_version_id": str(version_id),
        "project_id": str(version["project_id"]),
        "requested_by": actor_id,
        "processing_actor": PROCESSING_ACTOR,
        "extraction_status": "processing",
        "warnings": [],
        "prompt_version": PROMPT_VERSION,
    }
    try:
        created_response = (
            service_client.table("client_submission_extractions")
            .insert(insert)
            .execute()
        )
        if not created_response.data:
            raise RuntimeError("The extraction run was not returned after insert")
        run = created_response.data[0]
    except Exception as error:
        # A concurrent request may win the partial unique index for active runs.
        concurrent = _table_rows(user_client, "client_submission_extractions", version_id)
        active = next(
            (item for item in concurrent if item.get("extraction_status") == "processing"),
            None,
        )
        if active:
            return _present_run(active)
        logger.exception("Unable to create a requirement extraction run")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to start requirement extraction",
        ) from error

    warnings: list[str] = []
    try:
        sources, warnings = _source_catalog(
            version,
            service_client,
            additional_sources=additional_sources,
        )
        if not sources:
            raise ValueError("The submitted version contains no readable source text")
        total_chars = sum(len(item["text"]) for item in sources)
        if total_chars > MAX_TOTAL_SOURCE_CHARS:
            raise ValueError("Source text exceeds the extraction context limit")
        provider = get_llm_provider()
        _update_run(
            service_client,
            str(run["id"]),
            {"provider": provider.provider_name, "model": provider.model_name},
        )
        response = provider.generate(
            build_requirement_extraction_prompt(sources),
            temperature=0.0,
            system_instruction=EXTRACTION_SYSTEM_INSTRUCTION,
        )
        parsed = parse_json(response.content)
        raw = _RawExtraction.model_validate(parsed)
        output = _assemble_output(raw, version_id=version_id, sources=sources, warnings=warnings)
        _update_run(
            service_client,
            str(run["id"]),
            {
                "extraction_status": "completed",
                "output_json": output.model_dump(mode="json"),
                "warnings": warnings,
                "provider": response.provider,
                "model": response.model,
                "completed_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        try:
            sync_baseline_from_extraction(
                service_client,
                actor_id=str(actor_id),
                submission_id=submission_id,
                version_id=version_id,
                extraction_run_id=UUID(str(run["id"])),
            )
        except Exception:
            logger.exception(
                "Requirement extraction completed but baseline proposal sync failed",
                extra={"extraction_run_id": str(run["id"])},
            )
    except (LLMConfigurationError, LLMProviderError, ValidationError, ValueError) as error:
        logger.warning("Requirement extraction failed: %s", type(error).__name__)
        if isinstance(error, ValidationError):
            error_message = "The AI provider returned incomplete or invalid structured output."
        else:
            error_message = str(error)
        _update_run(
            service_client,
            str(run["id"]),
            {
                "extraction_status": "failed",
                "warnings": warnings,
                "error_message": error_message,
                "completed_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    except Exception as error:
        logger.exception("Unexpected requirement extraction failure")
        _update_run(
            service_client,
            str(run["id"]),
            {
                "extraction_status": "failed",
                "warnings": warnings,
                "error_message": "Requirement extraction failed unexpectedly.",
                "completed_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    return get_extraction(user_client, submission_id, version_id, str(run["id"]), actor_id)


def get_extractions(
    user_client: Any,
    service_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
) -> list[dict[str, Any]]:
    _owned_version(
        user_client,
        actor_id=actor_id,
        submission_id=submission_id,
        version_id=version_id,
    )
    runs = _table_rows(user_client, "client_submission_extractions", version_id)
    _expire_stale_runs(service_client, runs)
    return [
        _present_run(run)
        for run in _table_rows(user_client, "client_submission_extractions", version_id)
    ]


def get_extraction(
    user_client: Any,
    submission_id: UUID,
    version_id: UUID,
    run_id: str,
    actor_id: str,
) -> dict[str, Any]:
    _owned_version(
        user_client,
        actor_id=actor_id,
        submission_id=submission_id,
        version_id=version_id,
    )
    response = (
        user_client.table("client_submission_extractions")
        .select("*")
        .eq("id", run_id)
        .eq("submission_version_id", str(version_id))
        .maybe_single()
        .execute()
    )
    run = _maybe_single_data(response)
    if not run:
        raise _not_found()
    return _present_run(run)


def _present_run(run: dict[str, Any]) -> dict[str, Any]:
    result = dict(run)
    result["output"] = result.pop("output_json", None)
    return result
