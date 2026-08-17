"""AWS Lambda entry — same FastAPI app as local :8787."""

from mangum import Mangum

from phoenix.api import app

handler = Mangum(app, lifespan="off")
