# Copyright 2026 Terradue
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Extract workflow or document metadata as a ``SoftwareApplication``.

CWL processes must be loaded through ``cwl-loader`` to preserve document
metadata. JSON-LD expansion uses the document namespaces and produces canonical
IRIs for validation against the existing API model.
"""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from cwl_loader import _preserved_document_metadata
from pyld import jsonld
from transpiler_mate.api import SoftwareApplication

if TYPE_CHECKING:
    from cwl_utils.parser import Process

_NAMESPACES_KEY = "$namespaces"


class SoftwareApplicationMetadataError(ValueError):
    """Base error raised before ``SoftwareApplication`` validation can start."""


class MissingSoftwareApplicationMetadataError(SoftwareApplicationMetadataError):
    """Raised when cwl-loader did not preserve document-level metadata."""


def software_application_from_process(
    process: Process | list[Process],
    process_id: str | None = None,
) -> SoftwareApplication:
    """Extract selected process metadata, falling back to document metadata.

    Args:
        process: A process or graph previously loaded by ``cwl-loader``.
        process_id: Identifier of the process whose metadata takes precedence.
            An absent or unmatched identifier uses document metadata.

    Returns:
        Validated metadata from the first source containing schema.org fields.
        Sources are not merged. If neither source contains metadata, returns an
        empty instance with model defaults and no explicitly set fields.

    Raises:
        pyld.jsonld.JsonLdError: If metadata cannot be processed as JSON-LD.
        pydantic.ValidationError: If present metadata violates the API model.

    Notes:
        Metadata is deep-copied to protect the parsed CWL document from mutation.
        The empty fallback uses ``model_construct`` because the API model has
        required fields; it represents absent metadata, not a validated record.
    """
    document_metadata = _preserved_document_metadata(process) or {}
    namespaces = document_metadata.get(_NAMESPACES_KEY)
    candidates = [document_metadata]
    if process_id:
        processes = process if isinstance(process, list) else [process]
        selected = next((item for item in processes if item.id == process_id), None)
        if selected is not None:
            candidates.insert(0, selected.extension_fields)

    for candidate in candidates:
        compacted = jsonld.compact(
            input_=deepcopy(dict(candidate)),
            ctx={},
            options={"expandContext": namespaces} if namespaces is not None else {},
        )
        if any(key.startswith("https://schema.org/") for key in compacted):
            return SoftwareApplication.model_validate(compacted, by_alias=True)

    return SoftwareApplication.model_construct()


__all__ = [
    "MissingSoftwareApplicationMetadataError",
    "SoftwareApplicationMetadataError",
    "software_application_from_process",
]
