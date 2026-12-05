# SPDX-FileCopyrightText: 2023 CERN.
# SPDX-License-Identifier: MIT
"""Test invenio-swh tasks."""

import logging
from io import BytesIO

import pytest

from invenio_swh.models import SWHDepositModel
from invenio_swh.tasks import process_published_record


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
