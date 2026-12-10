"""Completion certificate format constants; the checker is in ``checker``."""

SCHEMA = "g6.completion_certificate/1"
VERSION = 1
LEAN_VERSION = "4.32.0"

__g6_refusals__ = {
    "G6_E_CERTIFICATE_BINDING": "none",
    "G6_E_CERTIFICATE_BOM": "none",
    "G6_E_CERTIFICATE_CRLF": "none",
    "G6_E_CERTIFICATE_DIGEST": "none",
    "G6_E_CERTIFICATE_DISAGREEMENT": "none",
    "G6_E_CERTIFICATE_LAYOUT": "none",
    "G6_E_CERTIFICATE_MALFORMED": "none",
    "G6_E_CERTIFICATE_STRENGTH": "none",
    "G6_E_DIAGNOSTIC_PATH_WITHHELD": "none",
    "G6_E_LEAN_ELABORATION_FAILED": "person",
    "G6_E_LEAN_OUTPUT_UNRECOGNISED": "person",
}
