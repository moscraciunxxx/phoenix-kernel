# Next step — public AWS URL

Judges need a **functional demo URL** that stays up through **15 Sep**.
Local `127.0.0.1:8787` does not count.

## What you do (AWS console, ~5 minutes)

You are already logged in as **MosCraciunXXX**. Use region **us-east-2**
(Ohio) — or stay in us-west-1; tell me which.

1. Open IAM: https://us-east-2.console.aws.amazon.com/iam/home#/users
2. **Create user** `phoenix-deploy`
3. Attach policy **AdministratorAccess** (hackathon speed; we can tighten later)
4. Open the user → **Security credentials** → **Create access key** → **Command Line Interface (CLI)**
5. Copy **Access key ID** and **Secret access key**
6. Paste them here, or put them in `~/.aws/credentials` yourself:

```
[default]
aws_access_key_id=AKIA...
aws_secret_access_key=...
```

```
[default]
region = us-east-2
```

Do **not** enable Bedrock.

## What I do after that

- Install AWS CLI in the project venv
- Create one **Lambda Function URL** that serves Phoenix (UI + API)
- Set `PHOENIX_DATABASE_URL` and `PHOENIX_CLUSTER_ID` on the function (secrets stay out of git)
- Give you `https://….lambda-url.us-east-2.on.aws/` for Devpost
  (public field can be a gate; hot URL in Additional Info)

## Already done on my side

- FastAPI app + CRDB kernel
- `src/phoenix/lambda_handler.py` (Mangum)
- Live cluster senior-furseal reachable from the internet (`0.0.0.0/0`)
