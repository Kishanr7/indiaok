"""AWS Lambda entry point. The Python runtime supplies boto3."""

import gzip
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from indiaok.run import run

STATE = "state/indiaok.sqlite3.gz"


def handler(event: object, context: object) -> dict[str, Any]:
    import boto3

    bucket = os.environ["BUCKET"]
    s3 = boto3.client("s3")
    with TemporaryDirectory() as directory:
        root = Path(directory)
        db, output = root / "indiaok.sqlite3", root / "data"
        try:
            response = s3.get_object(Bucket=bucket, Key=STATE)
        except s3.exceptions.NoSuchKey:
            print("Starting a new index")
        else:
            with (
                response["Body"] as stream,
                gzip.GzipFile(fileobj=stream, mode="rb") as src,
                db.open("wb") as dst,
            ):
                shutil.copyfileobj(src, dst)
        stats = run(db, output)
        if not stats["companies_verified"]:
            raise RuntimeError("No feeds available, retaining the previous snapshot")
        compressed = db.with_suffix(".gz")
        with db.open("rb") as src, gzip.open(compressed, "wb", compresslevel=3) as dst:
            shutil.copyfileobj(src, dst)
        s3.upload_file(str(compressed), bucket, STATE)
        for name in ("jobs.json", "unclear.json", "older.json", "meta.json"):
            s3.upload_file(
                str(output / name),
                bucket,
                "data/" + name,
                ExtraArgs={"ContentType": "application/json"},
            )
        return stats
