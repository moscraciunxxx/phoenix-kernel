# AWS us-east-2 (console already open)

Phoenix compute is Lambda + S3. CockroachDB Cloud cluster senior-furseal stays on GCP us-west2.

## Resources

| Resource | Purpose |
|---|---|
| S3 `phoenix-kernel-ui` | static `web/` |
| Lambda `phoenix-api` | FastAPI via Mangum or a thin handler |
| Function URL | public demo (password later) |
| EventBridge rate(10 seconds) | reaper tick |
| SSM `/phoenix/database_url` | secret |

## Blocked until

1. `PHOENIX_DATABASE_URL` works and schema is applied
2. AWS CLI: `brew install awscli` then `aws configure` (access key from IAM), region `us-east-2`

Do not enable Bedrock.
