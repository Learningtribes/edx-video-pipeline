#!/bin/bash
# LocalStack ready.d hook — create C5 S3 buckets once the S3 service is up.
# Mounted at /etc/localstack/init/ready.d/01-buckets.sh
set -euo pipefail

for bucket in \
  veda-upload \
  veda-hotstore \
  veda-deliverable \
  platform-videos \
  veda-images \
  veda-transcripts
do
  awslocal s3 mb "s3://${bucket}" 2>/dev/null || true
done

echo "localstack s3 buckets ready"
awslocal s3 ls
