import boto3
from botocore.client import Config

import config

_s3 = boto3.client(
    "s3",
    endpoint_url=config.S3_ENDPOINT,
    aws_access_key_id=config.S3_ACCESS_KEY,
    aws_secret_access_key=config.S3_SECRET_KEY,
    region_name=config.S3_REGION,
    config=Config(s3={"addressing_style": "path"}),
)


def download_voice(question_id: int) -> bytes:
    key = f"voices/{question_id}.ogg"
    resp = _s3.get_object(Bucket=config.S3_BUCKET, Key=key)
    return resp["Body"].read()


def upload_voice(question_id: int, data: bytes) -> str:
    key = f"voices/{question_id}.ogg"
    _s3.put_object(
        Bucket=config.S3_BUCKET,
        Key=key,
        Body=data,
        ContentType="audio/ogg",
        ACL="public-read",
    )
    if config.S3_PUBLIC_URL:
        return f"{config.S3_PUBLIC_URL.rstrip('/')}/{key}"
    return f"{config.S3_ENDPOINT.rstrip('/')}/{config.S3_BUCKET}/{key}"
