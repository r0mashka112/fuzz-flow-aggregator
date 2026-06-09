import logging
from typing import Any

import aiohttp

logger = logging.getLogger(__name__)


class BackendClient:
    def __init__(self, base_url: str, api_key: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.headers = {"Content-Type": "application/json"}

        if api_key:
            self.headers["X-API-Key"] = api_key

        self._session: aiohttp.ClientSession | None = None

    async def __aenter__(self) -> BackendClient:
        self._session = aiohttp.ClientSession(headers=self.headers)
        return self

    async def __aexit__(self, *_exc_info) -> None:
        if self._session:
            await self._session.close()
            self._session = None

    @property
    def session(self) -> aiohttp.ClientSession:
        if self._session is None:
            raise RuntimeError("BackendClient must be used as an async context manager")

        return self._session

    async def get_session(self, session_id: int) -> dict[str, Any] | None:
        try:
            async with self.session.get(
                f"{self.base_url}/api/sessions/{session_id}"
            ) as response:
                if response.status == 200:
                    return await response.json()
                if response.status != 404:
                    logger.error(
                        f"Failed to fetch session {session_id}: {response.status}"
                    )
                return None
        except Exception as e:
            logger.error(f"Error fetching session {session_id}: {e}")
            return None

    async def update_session(
        self,
        session_id: int,
        status: str = None,
        corpus_size: int = None,
        executions: int = None,
        exec_per_sec: float = None,
        crashes_count: int = None,
        started_at: str = None,
        finished_at: str = None,
    ) -> dict | None:
        data = {}
        if status is not None:
            data["status"] = status
        if corpus_size is not None:
            data["corpus_size"] = corpus_size
        if executions is not None:
            data["executions"] = executions
        if exec_per_sec is not None:
            data["exec_per_sec"] = exec_per_sec
        if crashes_count is not None:
            data["crashes_count"] = crashes_count
        if started_at is not None:
            data["started_at"] = started_at
        if finished_at is not None:
            data["finished_at"] = finished_at

        if not data:
            return None

        try:
            async with self.session.patch(
                f"{self.base_url}/api/sessions/{session_id}", json=data
            ) as response:
                if response.status == 200:
                    return await response.json()
                logger.error(
                    f"Failed to update session {session_id}: {response.status}"
                )
                return None
        except Exception as e:
            logger.error(f"Error updating session {session_id}: {e}")
            return None

    async def get_session_crashes(self, session_id: int) -> list[dict[str, Any]]:
        try:
            async with self.session.get(
                f"{self.base_url}/api/sessions/{session_id}/crashes"
            ) as response:
                if response.status == 200:
                    return await response.json()
                logger.error(f"Failed to get session crashes: {response.status}")
                return []
        except Exception as e:
            logger.error(f"Error getting session crashes: {e}")
            return []

    async def create_crash(
        self,
        session_id: int,
        crash_type: str,
        input_path: str,
        crash_hash: str = None,
        reproducer_args: str = None,
        sanitizer_output: str = None,
    ) -> dict | None:
        data = {
            "session_id": session_id,
            "crash_type": crash_type,
            "input_path": input_path,
        }
        if crash_hash:
            data["crash_hash"] = crash_hash
        if reproducer_args:
            data["reproducer_args"] = reproducer_args
        if sanitizer_output:
            data["sanitizer_output"] = sanitizer_output

        try:
            async with self.session.post(
                f"{self.base_url}/api/crashes", json=data
            ) as response:
                if response.status == 201:
                    crash_data = await response.json()
                    logger.info(
                        f"✓ Crash reported: {crash_type} (id: {crash_data['id']})"
                    )
                    return crash_data
                logger.error(f"Failed to report crash: {response.status}")
                return None
        except Exception as e:
            logger.error(f"Error reporting crash: {e}")
            return None

    async def get_session_workers(self, session_id: int) -> list[dict[str, Any]]:
        try:
            async with self.session.get(
                f"{self.base_url}/api/workers/session/{session_id}"
            ) as response:
                if response.status == 200:
                    return await response.json()
                logger.error(f"Failed to get session workers: {response.status}")
                return []
        except Exception as e:
            logger.error(f"Error getting session workers: {e}")
            return []

    async def update_worker(
        self,
        worker_id: int,
        status: str = None,
        executions: int = None,
        exec_per_sec: float = None,
        corpus_size: int = None,
    ) -> dict | None:
        data = {}
        if status is not None:
            data["status"] = status
        if executions is not None:
            data["executions"] = executions
        if exec_per_sec is not None:
            data["exec_per_sec"] = exec_per_sec
        if corpus_size is not None:
            data["corpus_size"] = corpus_size

        if not data:
            return None

        try:
            async with self.session.patch(
                f"{self.base_url}/api/workers/{worker_id}", json=data
            ) as response:
                if response.status == 200:
                    return await response.json()
                logger.error(f"Failed to update worker {worker_id}: {response.status}")
                return None
        except Exception as e:
            logger.error(f"Error updating worker {worker_id}: {e}")
            return None
