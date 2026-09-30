from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

COMMITTED = Path(settings.REPO_DIR) / "docs" / "openapi.yaml"


@pytest.mark.django_db  # URL enumeration reads the DB default language (localized_patterns)
def test_P1_T07_code_schema_matches_committed_contract(tmp_path):
    """Any API change must regenerate docs/openapi.yaml (`make schema`) so the diff is reviewed."""
    generated = tmp_path / "openapi.yaml"
    call_command("spectacular", "--file", str(generated), "--validate", "--fail-on-warn")
    assert generated.read_text(encoding="utf-8") == COMMITTED.read_text(encoding="utf-8"), (
        "API contract drifted from docs/openapi.yaml; run `make schema` and review the diff."
    )
