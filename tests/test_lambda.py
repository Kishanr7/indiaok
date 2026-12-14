"""Exercise two cold starts against in-memory S3 and a fixture feed."""

import gzip
import io
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from indiaok.models import Company, Job
from scripts.lambda_function import STATE, handler


def test_history_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUCKET", "test")
    bucket: dict[str, bytes] = {}
    s3 = MagicMock()
    s3.exceptions.NoSuchKey = KeyError
    s3.get_object.side_effect = lambda Bucket, Key: {"Body": io.BytesIO(bucket[Key])}

    def upload(file: str, name: str, key: str, **options: object) -> None:
        assert name == "test"
        bucket[key] = Path(file).read_bytes()

    s3.upload_file.side_effect = upload
    aws = MagicMock()
    aws.client.return_value = s3
    board = Company("Example", "lever", "example")
    role = Job(
        "42",
        board.name,
        "Data Engineer",
        "Remote, India",
        "SQL",
        "https://example.org/job",
        None,
        board.ats,
    )
    with (
        patch.dict(sys.modules, {"boto3": aws}),
        patch("indiaok.run.companies", return_value=[board]),
        patch("indiaok.sources.fetch", return_value=[role]),
    ):
        handler({}, None)
        first = json.loads(bucket["data/jobs.json"])[0]
        assert json.loads(bucket["data/unclear.json"]) == []
        assert first["history"]["india_ok"] == 0
        assert gzip.decompress(bucket[STATE]).startswith(b"SQLite format 3")
        handler({}, None)
        assert json.loads(bucket["data/jobs.json"])[0]["first_seen_at"] == first["first_seen_at"]
        assert json.loads(bucket["data/meta.json"])["jobs_shown"] == 1
