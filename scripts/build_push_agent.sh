#!/usr/bin/env bash
# Build the linux/arm64 agent image (no QEMU needed, see application/Dockerfile / ADR-0015) and push it to ECR
# with an immutable tag. Prints the tag to put in terraform.tfvars as agent_image_tag.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO_URL=$(terraform -chdir=infrastructure/environments/dev output -raw ecr_repository_url)
REGISTRY=${REPO_URL%%/*}
REPO_NAME=${REPO_URL#*/}
REGION=${AWS_REGION:-us-east-1}

# Tag = git SHA when committed and clean, else a content hash of the build inputs (immutable + reproducible).
if git rev-parse --verify -q HEAD >/dev/null && [[ -z "$(git status --porcelain application data/metadata/vehicles.yaml)" ]]; then
  TAG=$(git rev-parse --short=12 HEAD)
else
  TAG=src-$(find application data/metadata/vehicles.yaml -type f -not -path '*/__pycache__/*' -print0 \
    | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-12)
fi
echo "image: $REPO_URL:$TAG"

if aws ecr describe-images --repository-name "$REPO_NAME" --image-ids imageTag="$TAG" --region "$REGION" >/dev/null 2>&1; then
  echo "tag already in ECR (immutable): skipping build/push"
else
  aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null
  docker buildx build --platform linux/arm64 -f application/Dockerfile -t "$REPO_URL:$TAG" --provenance=false --push .
fi

aws ecr describe-images --repository-name "$REPO_NAME" --image-ids imageTag="$TAG" --region "$REGION" \
  --query 'imageDetails[0].{pushedAt:imagePushedAt,sizeBytes:imageSizeInBytes,digest:imageDigest}' --output json
echo "AGENT_IMAGE_TAG=$TAG"
