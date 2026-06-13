import asyncio
import logging
import signal
from dataclasses import dataclass, field
from typing import Any

from app import processor
from app.clients.backend_client import BackendClient
from app.clients.minio_client import MinioClient
from app.config import settings

logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)

TERMINAL_STATUSES = {"completed", "failed"}


@dataclass
class SessionState:
    session_id: int
    project_id: int
    prefix: str
    last_status: str | None = None
    known_crash_hashes: set[str] = field(default_factory=set)
    worker_name_to_id: dict[str, int] = field(default_factory=dict)


class Aggregator:
    def __init__(self, backend: BackendClient):
        self.minio_client = MinioClient(
            endpoint=settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            bucket_name=settings.minio_bucket,
            secure=settings.minio_secure,
        )
        self.backend = backend
        self.running = True
        self.active_sessions: dict[int, SessionState] = {}
        self.finished_sessions: set[int] = set()


    @staticmethod
    def group_files_by_session(files: list[str]) -> dict[int, dict[str, Any]]:
        groups: dict[int, dict[str, Any]] = {}
        for path in files:
            parsed = processor.parse_session_prefix(path)

            if not parsed:
                continue

            project_id, session_id, prefix = parsed
            group = groups.setdefault(
                session_id, {"project_id": project_id, "prefix": prefix, "files": []}
            )
            group["files"].append(path)

        return groups


    async def discover_sessions(self, groups: dict[int, dict[str, Any]]):
        for session_id, group in groups.items():
            if (
                session_id in self.active_sessions
                or session_id in self.finished_sessions
            ):
                continue

            backend_session = await self.backend.get_session(session_id)

            if backend_session is None:
                logger.warning(
                    f"session_{session_id} found in MinIO but is not registered in Backend — ignoring"
                )
                self.finished_sessions.add(session_id)
                continue

            if backend_session["status"] in TERMINAL_STATUSES:
                logger.debug(
                    f"session_{session_id} is already {backend_session['status']} in Backend — not tracking"
                )
                self.finished_sessions.add(session_id)
                continue

            logger.info(f"Discovered active session_{session_id} at {group['prefix']}")
            self.active_sessions[session_id] = await self._build_session_state(
                project_id=group["project_id"],
                session_id=session_id,
                prefix=group["prefix"],
                backend_session=backend_session,
            )


    async def _build_session_state(
        self,
        project_id: int,
        session_id: int,
        prefix: str,
        backend_session: dict[str, Any],
    ) -> SessionState:
        crashes = await self.backend.get_session_crashes(session_id)
        known_hashes = {c["crash_hash"] for c in crashes if c.get("crash_hash")}

        workers = await self.backend.get_session_workers(session_id)
        worker_name_to_id = {w["name"]: w["id"] for w in workers}

        return SessionState(
            session_id=session_id,
            project_id=project_id,
            prefix=prefix,
            last_status=backend_session["status"],
            known_crash_hashes=known_hashes,
            worker_name_to_id=worker_name_to_id
        )


    async def process_session(self, state: SessionState, files: list[str]):
        session_json = None
        metrics_json = None
        worker_files: dict[str, dict[str, str]] = {}
        crash_files: dict[str, dict[str, str]] = {}

        for path in files:
            rel = path[len(state.prefix) :]

            if rel == "session.json":
                session_json = self.minio_client.read_json_file(path)
            elif rel == "metrics.json":
                metrics_json = self.minio_client.read_json_file(path)
            elif "/crashes/" in rel:
                self._collect_crash_file(crash_files, path, rel)
            elif rel.startswith("workers/"):
                worker_name = processor.parse_worker_name(path)

                if worker_name is None:
                    continue

                if "/crashes/" in rel:
                    self._collect_crash_file(crash_files, path, rel)
                elif rel.endswith("stats.json"):
                    worker_files.setdefault(worker_name, {})["stats"] = path
                elif rel.endswith("status.json"):
                    worker_files.setdefault(worker_name, {})["status"] = path

        if session_json is None:
            logger.debug(
                f"session_{state.session_id}: session.json not available yet, skipping this cycle"
            )
            return

        await self._sync_session(state, session_json, metrics_json)
        await self._sync_workers(state, worker_files)
        await self._sync_crashes(state, crash_files)

        if session_json.get("status") in TERMINAL_STATUSES:
            self._stop_tracking(state)

    @staticmethod
    def _collect_crash_file(
        crash_files: dict[str, dict[str, str]], path: str, rel: str
    ):
        crash_id = processor.parse_crash_id(path)

        if crash_id is None:
            return
        
        entry = crash_files.setdefault(crash_id, {})
        if rel.endswith("metadata.json"):
            entry["metadata"] = path
        elif rel.endswith("sanitizer.log"):
            entry["sanitizer"] = path
        elif rel.endswith("input.bin"):
            entry["input"] = path


    async def _sync_session(
        self,
        state: SessionState,
        session_json: dict[str, Any],
        metrics_json: dict[str, Any] | None,
    ):
        if state.last_status in TERMINAL_STATUSES:
            return

        payload = processor.normalize_session_metrics(session_json, metrics_json)

        if not payload:
            return

        updated = await self.backend.update_session(state.session_id, **payload)

        if updated:
            state.last_status = updated["status"]
            logger.info(
                f"session_{state.session_id} updated: status={updated['status']} "
                f"executions={updated['executions']} crashes={updated['crashes_count']}"
            )


    async def _sync_workers(
        self, state: SessionState, worker_files: dict[str, dict[str, str]]
    ):
        for worker_name, files in worker_files.items():
            db_id = state.worker_name_to_id.get(worker_name)

            if db_id is None:
                logger.warning(
                    f"session_{state.session_id}: {worker_name} found in MinIO "
                    f"but is not registered in Backend — skipping update"
                )
                continue

            stats_json = (
                self.minio_client.read_json_file(files["stats"])
                if "stats" in files
                else None
            )

            status_json = (
                self.minio_client.read_json_file(files["status"])
                if "status" in files
                else None
            )

            payload = processor.normalize_worker_metrics(stats_json, status_json)

            if not payload:
                continue

            await self.backend.update_worker(db_id, **payload)


    async def _sync_crashes(
        self, state: SessionState, crash_files: dict[str, dict[str, str]]
    ):
        for _, files in crash_files.items():
            if "metadata" not in files:
                continue

            metadata = self.minio_client.read_json_file(files["metadata"])

            if not metadata:
                continue

            crash_type = metadata.get("crash_type", "unknown")
            target_binary = metadata.get("target_binary")
            reproducer_args = f"{target_binary} < {files['input']}" if target_binary and "input" in files else None

            sanitizer_output = (
                self.minio_client.read_log_file(files["sanitizer"])
                if "sanitizer" in files
                else None
            )

            input_bytes = (
                self.minio_client.read_bin_file(files["input"])
                if "input" in files
                else None
            )

            crash_hash = processor.compute_crash_hash(
                crash_type, sanitizer_output, input_bytes
            )

            if crash_hash in state.known_crash_hashes:
                continue

            created = await self.backend.create_crash(
                session_id=state.session_id,
                crash_type=crash_type,
                input_path=files.get("input", ""),
                crash_hash=crash_hash,
                sanitizer_output=sanitizer_output,
                reproducer_args=reproducer_args
            )

            if created:
                state.known_crash_hashes.add(crash_hash)


    def _stop_tracking(self, state: SessionState):
        logger.info(
            f"session_{state.session_id} reached status={state.last_status} — stopping tracking"
        )

        self.active_sessions.pop(state.session_id, None)
        self.finished_sessions.add(state.session_id)


    async def scan_and_process(self):
        files = self.minio_client.get_result_files()

        if not files:
            return

        groups = self.group_files_by_session(files)
        await self.discover_sessions(groups)

        for session_id, state in list(self.active_sessions.items()):
            group = groups.get(session_id)

            if group:
                await self.process_session(state, group["files"])


    async def poll_and_process(self):
        logger.info("=" * 70)
        logger.info("Starting Fuzz Aggregator Service")
        logger.info(
            f"MinIO bucket: {settings.minio_bucket} @ {settings.minio_endpoint}"
        )
        logger.info(f"Poll interval: {settings.poll_interval}s")
        logger.info("=" * 70)

        while self.running:
            try:
                await self.scan_and_process()
            except Exception as e:
                logger.error(f"Error in poll loop: {e}", exc_info=True)

            await asyncio.sleep(settings.poll_interval)


    def shutdown(self):
        logger.info("Shutting down aggregator...")
        logger.info(f"Active sessions: {len(self.active_sessions)}")
        logger.info(f"Finished sessions seen: {len(self.finished_sessions)}")
        self.running = False


async def main():
    async with BackendClient(
        base_url=settings.backend_url, api_key=settings.backend_api_key
    ) as backend:
        aggregator = Aggregator(backend)

        loop = asyncio.get_running_loop()

        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, aggregator.shutdown)

        await aggregator.poll_and_process()


if __name__ == "__main__":
    asyncio.run(main())
