"""SigV4 signing for MCP-over-HTTP calls to an AgentCore Gateway with AWS_IAM inbound auth (ADR-0007).

Strands' MCPClient accepts any httpx.Auth (it adapts it for the MCP SDK's httpx2 client). Each request is signed
with the current AWS credentials (the Runtime execution role when hosted, your profile locally) for service
"bedrock-agentcore". Only the Runtime role is allowed bedrock-agentcore:InvokeGateway on this gateway.
"""

from __future__ import annotations

import boto3
import httpx
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest


class SigV4HTTPXAuth(httpx.Auth):
    requires_request_body = True  # the payload hash is part of the signature

    def __init__(self, region: str, service: str = "bedrock-agentcore", session: boto3.Session | None = None):
        self.region, self.service = region, service
        self._session = session or boto3.Session()

    def auth_flow(self, request: httpx.Request):
        creds = self._session.get_credentials()
        if creds is None:
            raise RuntimeError("no AWS credentials available to sign the Gateway request")
        signed = AWSRequest(
            method=request.method,
            url=str(request.url),
            data=request.content,
            headers={"host": request.url.host, "content-type": request.headers.get("content-type", "application/json")},
        )
        SigV4Auth(creds.get_frozen_credentials(), self.service, self.region).add_auth(signed)
        for k in ("Authorization", "X-Amz-Date", "X-Amz-Security-Token", "X-Amz-Content-SHA256"):
            if k in signed.headers:
                request.headers[k] = signed.headers[k]
        yield request
