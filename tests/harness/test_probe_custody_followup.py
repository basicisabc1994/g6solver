# SPDX-License-Identifier: Apache-2.0
"""W1a follow-up: unreadable host exceptions close; host interrupts propagate."""

import pytest


class HostManifest(dict):
    def __init__(self, key, error):
        super().__init__(review_sha256="a" * 64, artifact_sha256="b" * 64)
        self.key = key
        self.error = error

    def get(self, key, default=None):
        if key == self.key:
            raise self.error
        return super().get(key, default)


class TextlessValueError(ValueError):
    def __str__(self):
        return 1


class ClassRaisingError(Exception):
    @property
    def __class__(self):
        raise RuntimeError("host exception hides its class")


@pytest.mark.parametrize("error_type", [TextlessValueError, ClassRaisingError], ids=["str", "class"])
def test_save_closes_an_unreadable_host_exception(monkeypatch, error_type):
    from g6.core.cloud_consent import sha256
    from g6.harness.probe_custody import save

    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    escaped = None
    try:
        saved = save(None, b"check", HostManifest("sources", error_type("host failure")))
    except Exception as exc:
        escaped = type(exc).__name__

    assert escaped is None, f"save raised {escaped}"
    assert (saved.status, saved.reason, saved.artifact_sha256) == ("error", "io", "b" * 64)
    assert (saved.check_sha256, saved.manifest_sha256) == (sha256(b"check"), sha256(b""))
    assert (saved.source_bytes, saved.artifacts, saved.output_bytes, saved.incomplete) == (0, 0, 0, False)


@pytest.mark.parametrize("key", ["artifact_sha256", "sources"], ids=["guard", "main"])
@pytest.mark.parametrize("error_type", [KeyboardInterrupt, SystemExit])
def test_save_propagates_a_host_interrupt(monkeypatch, key, error_type):
    from g6.harness.probe_custody import save

    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    error = error_type("host interrupt")
    with pytest.raises(error_type) as raised:
        save(None, b"check", HostManifest(key, error))

    assert raised.value is error
