# Accounts you must create (I cannot)

I cannot sign up as you. These need your email, card, and browser.

## Required for a valid submission

| Account | Why | You do | Cost if we stay in plan |
|---|---|---|---|
| **CockroachDB Cloud** | Memory layer + Managed MCP + `ccloud` | https://cockroachlabs.cloud → Sign up → create **Basic** cluster in an **AWS** region | $0 if you add a card, stay on Basic, stay inside free RU/storage |
| **AWS** | Rules: deployed on AWS; we use Lambda + S3 | https://aws.amazon.com/free/ → existing account is fine | $0–few dollars on Free Tier. **Do not enable Bedrock.** |
| **GitHub** | Public MIT repo | Already signed in as `moscraciunxxx` | $0 |
| **Devpost** | Submit | Already registered for challenge 29613 | $0 |
| **YouTube** | Public demo video &lt; 3 min | Any Google account | $0 |

## Optional

| Account | Why | Need it? |
|---|---|---|
| Cockroach Labs Slack | Support | No |
| Ollama / extra LLM | Official Bedrock workaround | No. We embed with MiniLM (or a deterministic vector) inside Lambda. |

## What to send me after signup (paste here, do not commit)

From **CockroachDB Cloud**

1. SQL connection string (`postgresql://...@....cockroachlabs.cloud:26257/defaultdb?sslmode=verify-full`)
2. Cluster id (from the Cloud Console URL `/cluster/{id}/overview`)
3. Service-account API key for MCP (`CCDB1_...`) with **Cluster Operator** (or tighter) on **that one cluster**
4. Confirmation you added a **card** and remained on **Basic**

From **AWS**

1. Account id / default region (prefer `us-east-1`)
2. Ability to create: S3 bucket, Lambda, EventBridge, SSM Parameter Store
3. If no AWS CLI on this Mac: install later, or I will use the console with your session

## What I can do before you sign up

Build and test the full kernel + UI + video script **locally** on an in-memory store that implements the same invariants (UNIQUE claim → 23505, epoch fencing, AS OF reconstruction). Live MCP / `ccloud` / Lambda deploy wait on the two accounts.
