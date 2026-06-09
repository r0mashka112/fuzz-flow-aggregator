import json
import logging

from minio import Minio
from minio.error import S3Error

logger = logging.getLogger(__name__)


class MinioClient:
    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket_name: str,
        secure: bool = False,
    ):
        self.client = Minio(
            endpoint=endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        )
        self.bucket_name = bucket_name

    def get_result_files(self) -> list[str]:
        try:
            objects = self.client.list_objects(self.bucket_name, recursive=True)
            files = []

            for obj in objects:
                files.append(obj.object_name)
                logger.debug(f"Found file: {obj.object_name}")

            logger.info(f"Found {len(files)} files in bucket '{self.bucket_name}'")
            return files
        except S3Error as error:
            logger.error(f"Error listing files: {error}")
            return []

    def read_bin_file(self, file_path: str) -> bytes | None:
        try:
            response = self.client.get_object(self.bucket_name, file_path)
            content = response.read()
            response.close()
            logger.debug(f"Read file: {file_path} ({len(content)} bytes)")
            return content
        except Exception as error:
            logger.error(f"Error reading file {file_path}: {error}")
            return None

    def read_json_file(self, file_path: str) -> dict | None:
        try:
            response = self.client.get_object(self.bucket_name, file_path)
            content = response.read()
            data = json.loads(content.decode("utf-8"))
            response.close()
            logger.debug(f"Read file: {file_path}")
            return data
        except Exception as error:
            logger.error(f"Error reading file {file_path}: {error}")
            return None

    def read_log_file(self, file_path: str) -> str | None:
        try:
            response = self.client.get_object(self.bucket_name, file_path)
            content = response.read()
            text = content.decode("utf-8")
            response.close()
            logger.debug(f"Read file: {file_path} ({len(text)} chars)")
            return text
        except Exception as error:
            logger.error(f"Error reading file {file_path}: {error}")
            return None
