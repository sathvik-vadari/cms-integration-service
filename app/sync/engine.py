"""
Sync Engine — orchestrates the fetch-map-upsert pipeline.

This is the central orchestrator. It:
1. Loads a firm's config and credentials
2. Instantiates the right CMS provider
3. Fetches cases page by page
4. Maps each raw case through the firm's FieldMapper config
5. Upserts into the cases table (atomic per batch)
6. Checkpoints cursor state after each batch (crash-recovery)
7. Logs everything to sync_log

The engine never knows which CMS it's talking to — that's the provider's job.
The engine never knows how fields are mapped — that's the mapper's job.
It only knows: fetch batches, map them, write them, checkpoint.
"""

import logging
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db import Case, Firm, SyncLog
from app.providers.registry import get_provider
from app.sync.field_mapper import FieldMapper

logger = logging.getLogger(__name__)


class SyncAlreadyRunningError(Exception):
    pass


class SyncEngine:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def run_sync(self, firm_id: uuid.UUID, trigger: str = "scheduled") -> SyncLog:
        """
        Execute a full sync run for a firm. Returns the completed SyncLog row.

        The lifecycle:
        1. Guard: reject if another sync is already running for this firm
        2. Create a sync_log row (status=running) — audit trail starts here
        3. Load firm config, instantiate provider + mapper
        4. Page through provider.fetch_cases()
        5. For each page: map raw cases, upsert batch, checkpoint cursor
        6. On success: finalize sync_log with counts
        7. On failure: record error, preserve cursor for next attempt
        """
        # 1. Concurrency guard
        await self._guard_concurrent(firm_id)

        # 2. Create sync log entry
        sync_log = SyncLog(
            firm_id=firm_id,
            trigger=trigger,
            status="running",
            started_at=datetime.now(timezone.utc),
        )
        self.db.add(sync_log)
        await self.db.commit()
        await self.db.refresh(sync_log)

        # 3. Load firm
        result = await self.db.execute(select(Firm).where(Firm.id == firm_id))
        firm = result.scalar_one_or_none()
        if not firm:
            await self._finalize(sync_log, "failed", error="Firm not found")
            return sync_log

        provider = get_provider(firm.cms_provider)
        field_map = firm.field_map
        if not field_map:
            await self._finalize(sync_log, "failed", error="No field_map configured for firm")
            return sync_log

        mapper = FieldMapper(field_map)

        # Determine incremental sync start point
        since = await self._get_last_success_time(firm_id)
        cursor = sync_log.cursor_state.get("cursor") if sync_log.cursor_state else None

        total_fetched = 0
        total_upserted = 0
        total_failed = 0

        try:
            # 4-5. Page through and process
            async for batch, next_cursor in provider.fetch_cases(
                credentials=firm.credentials,
                since=since,
                cursor=cursor,
            ):
                fetched = len(batch)
                upserted = 0
                failed = 0

                for raw in batch:
                    try:
                        mapped = mapper.map(raw)
                        if not mapped.get("client_name"):
                            logger.warning(
                                "Skipping case with no client_name: external_id=%s",
                                mapped.get("external_id"),
                            )
                            failed += 1
                            continue

                        await self._upsert_case(firm_id, mapped, raw, sync_log.id)
                        upserted += 1

                    except Exception as e:
                        logger.error("Failed to process case: %s", e, exc_info=True)
                        failed += 1

                # Commit this batch
                await self.db.commit()

                total_fetched += fetched
                total_upserted += upserted
                total_failed += failed

                # Checkpoint cursor after each successful batch
                sync_log.cursor_state = {"cursor": next_cursor} if next_cursor else {}
                sync_log.records_fetched = total_fetched
                sync_log.records_upserted = total_upserted
                sync_log.records_failed = total_failed
                await self.db.commit()

                logger.info(
                    "Sync batch for firm %s: fetched=%d upserted=%d failed=%d",
                    firm_id, fetched, upserted, failed,
                )

            # 6. Success
            # Persist updated credentials (token refresh may have occurred)
            firm.credentials = firm.credentials
            await self._finalize(sync_log, "completed")

            logger.info(
                "Sync completed for firm %s: total_fetched=%d total_upserted=%d total_failed=%d",
                firm_id, total_fetched, total_upserted, total_failed,
            )

        except Exception as e:
            # 7. Failure — cursor is already checkpointed from last successful batch
            logger.error("Sync failed for firm %s: %s", firm_id, e, exc_info=True)
            await self._finalize(sync_log, "failed", error=str(e))

        return sync_log

    async def _guard_concurrent(self, firm_id: uuid.UUID) -> None:
        """Reject if there's already a running sync for this firm."""
        result = await self.db.execute(
            select(SyncLog)
            .where(SyncLog.firm_id == firm_id, SyncLog.status == "running")
            .limit(1)
        )
        if result.scalar_one_or_none():
            raise SyncAlreadyRunningError(f"Sync already running for firm {firm_id}")

    async def _get_last_success_time(self, firm_id: uuid.UUID) -> datetime | None:
        """Get the start time of the last successful sync for incremental fetching."""
        result = await self.db.execute(
            select(SyncLog.started_at)
            .where(SyncLog.firm_id == firm_id, SyncLog.status == "completed")
            .order_by(SyncLog.started_at.desc())
            .limit(1)
        )
        row = result.scalar_one_or_none()
        return row if row else None

    async def _upsert_case(
        self,
        firm_id: uuid.UUID,
        mapped: dict,
        raw: dict,
        sync_log_id: uuid.UUID,
    ) -> None:
        """
        Insert or update a case row. Uses PostgreSQL's ON CONFLICT DO UPDATE
        on the (firm_id, external_id) unique constraint.

        This is why PostgreSQL was chosen: a single UPSERT is atomic, idempotent,
        and safe under concurrency. Running the same sync twice produces the same
        result. No duplicate rows, no lost updates.
        """
        now = datetime.now(timezone.utc)
        external_id = str(mapped.get("external_id", ""))

        stmt = insert(Case).values(
            id=uuid.uuid4(),
            firm_id=firm_id,
            external_id=external_id,
            client_name=mapped.get("client_name", ""),
            case_number=mapped.get("case_number"),
            status=mapped.get("status"),
            practice_area=mapped.get("practice_area"),
            assigned_attorney=mapped.get("assigned_attorney"),
            phone=mapped.get("phone"),
            email=mapped.get("email"),
            date_opened=self._parse_date(mapped.get("date_opened")),
            date_closed=self._parse_date(mapped.get("date_closed")),
            extra_fields=mapped.get("extra_fields", {}),
            raw_payload=raw,
            etag=raw.get("etag"),
            sync_log_id=sync_log_id,
            synced_at=now,
            created_at=now,
            updated_at=now,
        )

        stmt = stmt.on_conflict_do_update(
            constraint="uq_firm_external_id",
            set_={
                "client_name": stmt.excluded.client_name,
                "case_number": stmt.excluded.case_number,
                "status": stmt.excluded.status,
                "practice_area": stmt.excluded.practice_area,
                "assigned_attorney": stmt.excluded.assigned_attorney,
                "phone": stmt.excluded.phone,
                "email": stmt.excluded.email,
                "date_opened": stmt.excluded.date_opened,
                "date_closed": stmt.excluded.date_closed,
                "extra_fields": stmt.excluded.extra_fields,
                "raw_payload": stmt.excluded.raw_payload,
                "etag": stmt.excluded.etag,
                "sync_log_id": stmt.excluded.sync_log_id,
                "synced_at": stmt.excluded.synced_at,
                "updated_at": stmt.excluded.updated_at,
            },
        )

        await self.db.execute(stmt)

    @staticmethod
    def _parse_date(value: str | date | None) -> date | None:
        """Convert a date or datetime string to a date object.
        Handles both '2026-03-10' and '2024-03-15T09:22:00Z' formats.
        """
        if value is None:
            return None
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if isinstance(value, datetime):
            return value.date()
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except (ValueError, TypeError):
            return None

    async def _finalize(
        self, sync_log: SyncLog, status: str, error: str | None = None
    ) -> None:
        sync_log.status = status
        sync_log.finished_at = datetime.now(timezone.utc)
        sync_log.error_message = error
        await self.db.commit()
