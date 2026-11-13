import io
import json
import tarfile

from app.services import auto_test_executor


def _result_tar(payload):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        data = json.dumps(payload).encode()
        info = tarfile.TarInfo("./report.json")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    return stream.getvalue()


def test_json_report_parser_is_bounded_and_handles_missing_report():
    assert auto_test_executor._read_json_artifact(_result_tar({"summary": {"passed": 2}}), "report.json")["summary"]["passed"] == 2
    assert auto_test_executor._read_json_artifact(b"not-a-tar", "report.json") == {}
