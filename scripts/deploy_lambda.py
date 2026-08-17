#!/usr/bin/env python3
"""Package Phoenix for AWS Lambda (linux x86_64) and create a public Function URL."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import zipfile
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build" / "lambda"
ZIP = ROOT / "build" / "phoenix-lambda.zip"
REGION = os.environ.get("AWS_DEFAULT_REGION", "us-east-2")
FN = "phoenix-core"
ROLE = "phoenix-lambda-role"
ACCOUNT = "426501511210"


def load_env() -> dict[str, str]:
    out: dict[str, str] = {}
    path = ROOT / ".env"
    if path.exists():
        for raw in path.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def lambda_dsn(local_dsn: str) -> str:
    """Point sslrootcert at the cert bundled in the zip."""
    parsed = urlparse(local_dsn)
    q = dict(parse_qsl(parsed.query, keep_blank_values=True))
    q["sslmode"] = "verify-full"
    q["sslrootcert"] = "/var/task/certs/root.crt"
    return urlunparse(parsed._replace(query=urlencode(q)))


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd[:8]), "..." if len(cmd) > 8 else "")
    return subprocess.run(cmd, check=True, **kw)


def aws(args: list[str]) -> dict:
    proc = subprocess.run(
        ["aws", "--region", REGION, "--output", "json", *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(proc.stdout) if proc.stdout.strip() else {}


def package() -> None:
    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True)
    run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(ROOT / ".venv" / "bin" / "python"),
            "--target",
            str(BUILD),
            "--python-platform",
            "x86_64-manylinux2014",
            "--python-version",
            "3.12",
            "--only-binary=:all:",
            "fastapi",
            "mangum",
            "psycopg[binary]",
            "httpx",
            "pydantic",
            "starlette",
        ]
    )
    dest_pkg = BUILD / "phoenix"
    if dest_pkg.exists():
        shutil.rmtree(dest_pkg)
    shutil.copytree(ROOT / "src" / "phoenix", dest_pkg)
    shutil.copytree(ROOT / "web", BUILD / "web")
    cert_src = Path.home() / ".postgresql" / "root.crt"
    cert_dst = BUILD / "certs"
    cert_dst.mkdir(exist_ok=True)
    shutil.copy2(cert_src, cert_dst / "root.crt")
    if ZIP.exists():
        ZIP.unlink()
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in BUILD.rglob("*"):
            if path.is_file():
                zf.write(path, path.relative_to(BUILD).as_posix())
    print("zip", ZIP, "bytes", ZIP.stat().st_size)


def ensure_role() -> str:
    arn = f"arn:aws:iam::{ACCOUNT}:role/{ROLE}"
    trust = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "lambda.amazonaws.com"},
                "Action": "sts:AssumeRole",
            }
        ],
    }
    try:
        aws(["iam", "get-role", "--role-name", ROLE])
        print("role exists")
    except subprocess.CalledProcessError:
        run(
            [
                "aws",
                "iam",
                "create-role",
                "--role-name",
                ROLE,
                "--assume-role-policy-document",
                json.dumps(trust),
            ]
        )
    run(
        [
            "aws",
            "iam",
            "attach-role-policy",
            "--role-name",
            ROLE,
            "--policy-arn",
            "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole",
        ]
    )
    return arn


def deploy(arn: str, env: dict[str, str]) -> None:
    dsn = lambda_dsn(env["PHOENIX_DATABASE_URL"])
    variables = {
        "PHOENIX_DATABASE_URL": dsn,
        "PHOENIX_CLUSTER_ID": env.get("PHOENIX_CLUSTER_ID", "e2f381a9-e068-487b-a94d-36230e753cff"),
        "PHOENIX_CLUSTER_NAME": "senior-furseal",
        "PHOENIX_SEED": "42",
    }
    env_file = ROOT / ".local" / "lambda-env.json"
    env_file.parent.mkdir(parents=True, exist_ok=True)
    env_file.write_text(json.dumps({"Variables": variables}))
    env_arg = f"file://{env_file}"
    exists = True
    try:
        aws(["lambda", "get-function", "--function-name", FN])
    except subprocess.CalledProcessError:
        exists = False
    if not exists:
        # role needs a few seconds to propagate
        for i in range(8):
            try:
                run(
                    [
                        "aws",
                        "--region",
                        REGION,
                        "lambda",
                        "create-function",
                        "--function-name",
                        FN,
                        "--runtime",
                        "python3.12",
                        "--architectures",
                        "x86_64",
                        "--role",
                        arn,
                        "--handler",
                        "phoenix.lambda_handler.handler",
                        "--zip-file",
                        f"fileb://{ZIP}",
                        "--timeout",
                        "30",
                        "--memory-size",
                        "512",
                        "--environment",
                        env_arg,
                    ]
                )
                break
            except subprocess.CalledProcessError:
                print("waiting for IAM role", i)
                time.sleep(8)
        else:
            raise SystemExit("create-function failed")
    else:
        run(
            [
                "aws",
                "--region",
                REGION,
                "lambda",
                "update-function-code",
                "--function-name",
                FN,
                "--zip-file",
                f"fileb://{ZIP}",
            ]
        )
        time.sleep(3)
        run(
            [
                "aws",
                "--region",
                REGION,
                "lambda",
                "update-function-configuration",
                "--function-name",
                FN,
                "--timeout",
                "30",
                "--memory-size",
                "512",
                "--environment",
                env_arg,
            ]
        )
    try:
        url_cfg = aws(
            [
                "lambda",
                "get-function-url-config",
                "--function-name",
                FN,
            ]
        )
    except subprocess.CalledProcessError:
        url_cfg = aws(
            [
                "lambda",
                "create-function-url-config",
                "--function-name",
                FN,
                "--auth-type",
                "NONE",
                "--cors",
                "AllowOrigins=*,AllowMethods=*,AllowHeaders=*",
            ]
        )
    try:
        run(
            [
                "aws",
                "--region",
                REGION,
                "lambda",
                "add-permission",
                "--function-name",
                FN,
                "--statement-id",
                "FunctionURLAllowPublicAccess",
                "--action",
                "lambda:InvokeFunctionUrl",
                "--principal",
                "*",
                "--function-url-auth-type",
                "NONE",
            ]
        )
    except subprocess.CalledProcessError:
        print("url permission already present")
    print("FUNCTION_URL", url_cfg.get("FunctionUrl"))


def main() -> None:
    env = load_env()
    if not env.get("PHOENIX_DATABASE_URL"):
        raise SystemExit("PHOENIX_DATABASE_URL missing in .env")
    package()
    arn = ensure_role()
    time.sleep(5)
    deploy(arn, env)


if __name__ == "__main__":
    main()
