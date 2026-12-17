# SPDX-FileCopyrightText: 2023 CERN.
# SPDX-License-Identifier: MIT
"""Test invenio-swh tasks."""

import logging
from io import BytesIO
from threading import Thread

import pytest
import sword2
from werkzeug.serving import make_server

from invenio_swh.client import SWHCLient
from invenio_swh.controller import SWHController
from invenio_swh.errors import ClientException, DepositForbidden
from invenio_swh.models import SWHDepositModel
from invenio_swh.proxies import current_swh_service as service
from invenio_swh.tasks import process_published_record


@pytest.mark.parametrize(
    "status, exception, attempts",
    [(403, DepositForbidden, 1), (503, ClientException, 4)],
)
def test_publish_remote_failure(
    app, minimal_record, zip_file, create_record_factory, status, exception, attempts
):
    """Permission failures stay failed without retries; server errors still retry."""
    record = create_record_factory(minimal_record, files=[("code.zip", zip_file)])
    deposits = SWHDepositModel.query.count()
    requests = []

    def remote(environ, start_response):
        requests.append((environ["REQUEST_METHOD"], environ["PATH_INFO"]))
        environ["wsgi.input"].read(int(environ["CONTENT_LENGTH"]))
        start_response(f"{status} Error", [("Content-Type", "application/json")])
        return [b'{"detail":"You do not have permission to perform this action."}']

    with make_server("127.0.0.1", 0, remote) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        controller = service.controller
        service.controller = SWHController(
            SWHCLient(
                sword2.Connection(), f"http://127.0.0.1:{server.server_port}/1/test/"
            )
        )
        try:
            result = process_published_record.apply(args=(record.id,), throw=False)
        finally:
            service.controller = controller
            server.shutdown()
            thread.join()

    assert result.failed()
    assert type(result.result) is exception
    assert str(result.result) == f"Failed to create deposit: {status}"
    assert requests == [("POST", "/1/test/")] * attempts
    assert SWHDepositModel.query.count() == deposits


@pytest.mark.parametrize(
    "resource_type, filenames, reason",
    [
        ("dataset", [], "Record is not of valid type: {'software'}"),
        ("software", [], "Integration only accepts one file."),
        ("software", ["a.zip", "b.zip"], "Integration only accepts one file."),
        ("software", ["code.txt"], None),
    ],
)
def test_publish_skips_invalid_record(
    app, minimal_record, create_record_factory, caplog, resource_type, filenames, reason
):
    """Ineligible records produce one short log and no deposit."""
    minimal_record["metadata"]["resource_type"]["id"] = resource_type
    minimal_record["files"]["enabled"] = bool(filenames)
    record = create_record_factory(
        minimal_record, files=[(name, BytesIO(b"content")) for name in filenames]
    )
    if reason is None:
        reason = "File is not of valid type: " + str(
            app.config["SWH_ACCEPTED_EXTENSIONS"]
        )

    caplog.clear()
    with caplog.at_level(logging.INFO, logger=app.logger.name):
        assert (
            process_published_record.apply(args=(record.id,), throw=True).get() is None
        )

    logs = [entry for entry in caplog.records if entry.name == app.logger.name]
    assert [
        (entry.levelname, entry.getMessage(), entry.exc_info) for entry in logs
    ] == [
        (
            "INFO",
            f"Skipping Software Heritage deposit for record {record.id}: {reason}",
            None,
        )
    ]
    assert SWHDepositModel.query.count() == 0


def test_polling_status(app):
    """Test polling mechanism for status."""
    assert True
