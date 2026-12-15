import asyncio
from io import BytesIO

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from app.core.config import settings

SOURCE_BUCKET = "source-materials"
ARTIFACT_BUCKET = "artifacts"
PUBLICATION_BUCKET = "publications"


class StorageService:
    def __init__(self) -> None:
        options = dict(
            aws_access_key_id=settings.minio_access_key,
            aws_secret_access_key=settings.minio_secret_key,
            config=Config(signature_version="s3v4"),
            region_name="us-east-1",
        )
        self.client = boto3.client("s3", endpoint_url=f"http://{settings.minio_endpoint}", **options)
        self.public_client = boto3.client("s3", endpoint_url=settings.minio_public_endpoint, **options)

    def _ensure_bucket(self, bucket: str) -> None:
        try:
            self.client.head_bucket(Bucket=bucket)
        except ClientError as error:
            if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 404:
                raise
            self.client.create_bucket(Bucket=bucket)

    async def ensure_buckets(self) -> None:
        await asyncio.to_thread(self._ensure_bucket, SOURCE_BUCKET)
        await asyncio.to_thread(self._ensure_bucket, ARTIFACT_BUCKET)
        await asyncio.to_thread(self._ensure_bucket, PUBLICATION_BUCKET)

    async def upload(self, key: str, data: bytes, content_type: str, bucket: str = SOURCE_BUCKET) -> None:
        def operation() -> None:
            self.client.upload_fileobj(BytesIO(data), bucket, key, ExtraArgs={"ContentType": content_type})

        await asyncio.to_thread(operation)

    async def delete(self, key: str, bucket: str = SOURCE_BUCKET) -> None:
        await asyncio.to_thread(self.client.delete_object, Bucket=bucket, Key=key)

    async def exists(self, key: str, bucket: str = SOURCE_BUCKET) -> bool:
        try:
            await asyncio.to_thread(self.client.head_object, Bucket=bucket, Key=key)
        except ClientError as error:
            if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 404:
                return False
            raise
        return True

    def download_url(self, key: str, bucket: str = SOURCE_BUCKET, expires_seconds: int = 900) -> str:
        return self.public_client.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=expires_seconds)


storage = StorageService()
