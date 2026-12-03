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

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest
from cwl_loader import load_cwl_from_yaml
from cwl_utils.parser.cwl_v1_2 import Workflow
from pydantic import ValidationError
from transpiler_mate.api import SoftwareApplication

from transpiler_mate.runtime import software_application_extractor as extractor

if TYPE_CHECKING:
    from typing import Any

    from cwl_utils.parser import Process


def test_preserved_metadata_is_compacted_and_validated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    metadata: dict[str, Any] = {
        "$namespaces": {"s": "https://schema.org/"},
        "s:name": "Example",
        "nested": {"items": []},
    }
    expected = SoftwareApplication.model_construct()
    observed: dict[str, Any] = {}

    def preserved_metadata(process: object) -> dict[str, Any]:
        del process
        return metadata

    def compact(
        input_: dict[str, Any],
        ctx: dict[str, Any],
        options: dict[str, Any],
    ) -> dict[str, Any]:
        observed["input"] = input_
        observed["ctx"] = ctx
        observed["options"] = options
        input_["nested"]["items"].append("mutated")
        return {"https://schema.org/name": "Example"}

    def validate(
        value: dict[str, Any],
        *,
        by_alias: bool,
    ) -> SoftwareApplication:
        observed["validated"] = value
        observed["by_alias"] = by_alias
        return expected

    monkeypatch.setattr(
        extractor,
        "_preserved_document_metadata",
        preserved_metadata,
    )
    monkeypatch.setattr(
        "transpiler_mate.runtime.software_application_extractor.jsonld.compact",
        compact,
    )
    monkeypatch.setattr(
        SoftwareApplication,
        "model_validate",
        validate,
    )

    result = extractor.software_application_from_process(cast("Process", object()))

    assert result is expected
    assert observed["ctx"] == {}
    assert observed["options"] == {"expandContext": {"s": "https://schema.org/"}}
    assert observed["validated"] == {"https://schema.org/name": "Example"}
    assert observed["by_alias"] is True
    assert metadata["nested"]["items"] == []
    assert observed["input"] is not metadata


def _application_metadata(name: str) -> dict[str, object]:
    return {
        "s:name": name,
        "s:description": f"Description of {name}",
        "s:dateCreated": "2026-01-01",
        "s:license": "https://opensource.org/licenses/MIT",
        "s:softwareVersion": "1.0.0",
        "s:softwareHelp": {"s:name": "Help"},
        "s:publisher": {"s:name": "Publisher"},
        "s:author": [],
    }


@pytest.mark.parametrize("process_id", [None, "", "selected", "unknown"])
@pytest.mark.parametrize("document_has_metadata", [False, True])
@pytest.mark.parametrize("workflow_has_metadata", [False, True])
def test_metadata_source_precedence(
    process_id: str | None,
    document_has_metadata: bool,
    workflow_has_metadata: bool,
) -> None:
    workflow: dict[str, object] = {
        "class": "Workflow",
        "id": "selected",
        "inputs": [],
        "outputs": [],
        "steps": [],
        "other:note": "An unrelated extension is not application metadata",
    }
    if workflow_has_metadata:
        workflow.update(_application_metadata("Workflow"))
    document: dict[str, object] = {
        "cwlVersion": "v1.2",
        "$namespaces": {"s": "https://schema.org/", "other": "https://example.org/"},
        "$graph": [
            {
                "class": "Workflow",
                "id": "unselected",
                "inputs": [],
                "outputs": [],
                "steps": [],
                **_application_metadata("Unselected"),
            },
            workflow,
        ],
    }
    if document_has_metadata:
        document.update(_application_metadata("Document"))
    processes = load_cwl_from_yaml(document)

    result = extractor.software_application_from_process(processes, process_id)

    if process_id == "selected" and workflow_has_metadata:
        assert result.name == "Workflow"
        assert result.description == "Description of Workflow"
    elif document_has_metadata:
        assert result.name == "Document"
        assert result.description == "Description of Document"
    else:
        assert result.model_fields_set == set()
        assert result.model_dump() == SoftwareApplication.model_construct().model_dump()


@pytest.mark.parametrize("process_id", [None, "selected"])
@pytest.mark.parametrize("has_metadata", [False, True])
def test_single_process_metadata(process_id: str | None, has_metadata: bool) -> None:
    document: dict[str, object] = {
        "cwlVersion": "v1.2",
        "class": "Workflow",
        "id": "selected",
        "inputs": [],
        "outputs": [],
        "steps": [],
    }
    if has_metadata:
        document["$namespaces"] = {"s": "https://schema.org/"}
        document.update(_application_metadata("Single workflow"))
    process = load_cwl_from_yaml(document)

    result = extractor.software_application_from_process(process, process_id)

    if has_metadata:
        assert result.name == "Single workflow"
    else:
        assert result.model_fields_set == set()


def test_missing_preserved_metadata_returns_empty_instance() -> None:
    process = Workflow(inputs=[], outputs=[], steps=[])

    result = extractor.software_application_from_process(process)

    assert isinstance(result, SoftwareApplication)
    assert result.model_fields_set == set()


def test_invalid_selected_metadata_is_not_silently_replaced() -> None:
    process = load_cwl_from_yaml(
        {
            "cwlVersion": "v1.2",
            "$namespaces": {"s": "https://schema.org/"},
            **_application_metadata("Document"),
            "$graph": [
                {
                    "class": "Workflow",
                    "id": "selected",
                    "inputs": [],
                    "outputs": [],
                    "steps": [],
                    "s:name": "Incomplete metadata",
                },
            ],
        }
    )

    with pytest.raises(ValidationError):
        extractor.software_application_from_process(process, "selected")
