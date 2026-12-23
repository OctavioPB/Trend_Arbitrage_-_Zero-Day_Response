"""The ad platform requests must have the shape the current API versions accept."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
import requests

from integrations.audience_mapper import AudienceSpec
from integrations.audience_sync import sync_dry_run
from integrations.google_ads import GoogleAdsAudienceSync
from integrations.meta_ads import MetaAudienceSync
from integrations.performance_collector import PerformanceCollector


@pytest.mark.parametrize(
    ("value", "expected"), [(None, True), ("", True), ("no", True), ("False", False)]
)
def test_only_an_explicit_false_goes_live(
    value: str | None, expected: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("AUDIENCE_SYNC_DRY_RUN", raising=False)
    if value is not None:
        monkeypatch.setenv("AUDIENCE_SYNC_DRY_RUN", value)
    assert sync_dry_run() is expected


def test_google_rules_match_page_addresses() -> None:
    spec = AudienceSpec("ai-chips", keywords=["AI chips", "ai-chips", "GPT-4 (new)", "!"])
    user_list = GoogleAdsAudienceSync()._build_payload("r1", spec)["operations"][0]["create"]
    operands = user_list["ruleBasedUserList"]["flexibleRuleUserList"]["inclusiveOperands"]
    items = [o["rule"]["ruleItemGroups"][0]["ruleItems"][0] for o in operands]
    assert items == [
        {"name": "url__", "stringRuleItem": {"operator": "CONTAINS", "value": "ai-chips"}},
        {"name": "url__", "stringRuleItem": {"operator": "CONTAINS", "value": "gpt-4-new"}},
    ]
    assert all(o["lookbackWindowDays"] == "30" for o in operands)


def test_google_refuses_a_list_without_rules() -> None:
    with pytest.raises(ValueError, match="keyword"):
        GoogleAdsAudienceSync()._build_payload("r1", AudienceSpec("x", keywords=["!"]))


def test_meta_token_stays_out_of_addresses_and_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("META_AD_ACCOUNT_ID", "1")
    monkeypatch.setenv("META_ACCESS_TOKEN", "SECRET")
    monkeypatch.setenv("META_ADS_ENABLED", "true")
    ok = MagicMock(status_code=200)
    ok.json.return_value = {"id": "5", "data": []}
    with patch.object(requests, "post", return_value=ok) as post:
        MetaAudienceSync().sync("r1", AudienceSpec("x"))
    with patch.object(requests, "get", return_value=ok) as get:
        PerformanceCollector()._collect_meta("r1", datetime.now(timezone.utc), 24)
    for call in (post.call_args, get.call_args):
        assert call.kwargs["headers"] == {"Authorization": "Bearer SECRET"}
        assert "SECRET" not in f"{call.args} {call.kwargs.get('params')} {call.kwargs.get('data')}"
