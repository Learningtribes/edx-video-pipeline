"""
boto3 helpers for VEDA S3 access.

Replaces boto2 connect_s3 / Key / bucket.list patterns. Metadata from
head_object is a lowercase dict with no x-amz-meta- prefix.
"""
from boto3.s3.transfer import TransferConfig
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
import boto3

# Catch-all for call sites that previously handled S3ResponseError / NoAuthHandlerFound.
S3Error = (ClientError, BotoCoreError, NoCredentialsError)


def s3_client(aws_access_key_id=None, aws_secret_access_key=None):
    kwargs = {}
    if aws_access_key_id and aws_secret_access_key:
        kwargs['aws_access_key_id'] = aws_access_key_id
        kwargs['aws_secret_access_key'] = aws_secret_access_key
    return boto3.client('s3', **kwargs)


def list_keys(client, bucket, prefix, delimiter='/'):
    """Yield object key names under prefix (non-recursive when delimiter is set)."""
    paginator = client.get_paginator('list_objects_v2')
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix, Delimiter=delimiter):
        for obj in page.get('Contents') or []:
            key = obj['Key']
            if key.endswith('/'):
                continue
            yield key


def head_metadata(client, bucket, key):
    """Return S3 user metadata dict (lowercase keys) for an object."""
    response = client.head_object(Bucket=bucket, Key=key)
    return response.get('Metadata') or {}


def download_file(client, bucket, key, filename):
    client.download_file(Bucket=bucket, Key=key, Filename=filename)


def copy_key(client, bucket, source_key, dest_key):
    client.copy_object(
        Bucket=bucket,
        CopySource={'Bucket': bucket, 'Key': source_key},
        Key=dest_key,
    )


def delete_key(client, bucket, key):
    client.delete_object(Bucket=bucket, Key=key)


def upload_file(
    client,
    filename,
    bucket,
    key,
    acl=None,
    content_disposition=None,
    multipart_threshold=None,
    multipart_chunksize=10 * 1024 * 1024,
):
    extra_args = {}
    if acl:
        extra_args['ACL'] = acl
    if content_disposition:
        extra_args['ContentDisposition'] = content_disposition
    config = None
    if multipart_threshold is not None:
        # boto3 rejects threshold <= 0; treat 0 as "always multipart" (threshold=1).
        threshold = max(int(multipart_threshold), 1)
        config = TransferConfig(
            multipart_threshold=threshold,
            multipart_chunksize=int(multipart_chunksize),
        )
    client.upload_file(
        Filename=filename,
        Bucket=bucket,
        Key=key,
        ExtraArgs=extra_args or None,
        Config=config,
    )
