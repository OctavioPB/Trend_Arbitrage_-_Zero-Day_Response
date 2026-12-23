"""Account names of post authors must not leave the system in audiences or briefs."""

from __future__ import annotations

import json

import pytest

from etl.tasks.entity_extractor import extract_audience_proxy
from integrations.audience_mapper import map_audience
from integrations.google_ads import GoogleAdsAudienceSync
from integrations.meta_ads import MetaAudienceSync
from playbooks.actions import content_brief

NAME = "real_person_1987"


@pytest.fixture(params=["extracted", "handles"])
def proxy(request) -> dict:
    """A proxy as the pipeline builds it, and one using the older field name."""
    signal = {"source": "twitter", "author": NAME, "url": "", "topic_tags": ["ev-charging"]}
    extracted = extract_audience_proxy([signal])
    assert NAME in json.dumps(extracted)  # otherwise the tests below prove nothing
    return extracted if request.param == "extracted" else {"handles": [f"@{NAME}"]}


@pytest.mark.parametrize("platform", [MetaAudienceSync, GoogleAdsAudienceSync])
def test_ad_platform_payload_has_no_account_names(platform, proxy) -> None:
    payload = platform()._build_payload("record-1", map_audience(proxy, "ev-charging"))
    assert NAME not in json.dumps(payload)


def test_content_brief_has_no_account_names(proxy) -> None:
    record = {"topic_cluster": "ev-charging", "mpi_score": 0.8, "audience_proxy": proxy}
    result = content_brief.execute({}, record, dry_run=True)
    assert result["payload"]["topic_cluster"] == "ev-charging"
    assert NAME not in json.dumps(result)
