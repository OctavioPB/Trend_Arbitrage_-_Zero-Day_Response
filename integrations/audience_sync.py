"""Send Golden Record audiences to the ad platforms, with the same limits as spending.

Nothing is sent unless AUDIENCE_SYNC_DRY_RUN=false and the record is a verified
opportunity. Every decision is written to audience_sync_log.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from integrations._sync_log import already_synced, write_sync_log
from integrations.audience_mapper import AudienceSpec, load_mapping, map_audience
from integrations.google_ads import GoogleAdsAudienceSync
from integrations.meta_ads import MetaAudienceSync
from playbooks.guards import spend_block_reason

logger = logging.getLogger(__name__)


def sync_dry_run() -> bool:
    """Return True unless AUDIENCE_SYNC_DRY_RUN is exactly "false"."""
    return os.environ.get("AUDIENCE_SYNC_DRY_RUN", "true").strip().lower() != "false"


def sync_records(conn: Any, records: list[dict], *, dry_run: bool) -> None:
    """Sync each record to Google Ads and Meta. A failing platform never blocks the other."""
    mapping = load_mapping()
    platforms = {"google_ads": GoogleAdsAudienceSync(), "meta": MetaAudienceSync()}

    for record in records:
        record_id = record.get("id")
        if not record_id:
            logger.warning("Audience sync: skipping a record without an id")
            continue
        blocked = spend_block_reason(record, {})
        spec = map_audience(
            record.get("audience_proxy") or {}, record.get("topic_cluster", ""), mapping
        )
        for platform, syncer in platforms.items():
            if already_synced(conn, record_id, platform):
                continue
            if blocked:
                write_sync_log(
                    conn, record_id, platform, "skipped", error_message=f"Blocked: {blocked}"
                )
            elif dry_run:
                write_sync_log(
                    conn,
                    record_id,
                    platform,
                    "skipped",
                    error_message="Dry run: nothing was sent (AUDIENCE_SYNC_DRY_RUN)",
                )
            else:
                _sync_platform(conn, record_id, platform, syncer, spec)
            conn.commit()


def _sync_platform(
    conn: Any,
    record_id: str,
    platform: str,
    syncer: GoogleAdsAudienceSync | MetaAudienceSync,
    spec: AudienceSpec,
) -> None:
    try:
        audience_id = syncer.sync(record_id, spec)
    except Exception as exc:  # noqa: BLE001
        logger.error("Audience sync to %s failed for %s: %s", platform, record_id, exc)
        write_sync_log(conn, record_id, platform, "error", error_message=str(exc))
        return
    if audience_id is None:
        write_sync_log(
            conn, record_id, platform, "skipped", error_message="Platform is switched off"
        )
    else:
        write_sync_log(conn, record_id, platform, "success", audience_id=audience_id)
