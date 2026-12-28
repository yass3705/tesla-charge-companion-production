"""Countries whose stations TCC reads; elsewhere the page shows Tesla only.

ADDING A COUNTRY: add it here, then in POSTAL_COUNTRIES of v9-production-shell/bridge.js (tests/v9-postal-code.test.mjs compares both).
Its data must be published before the page that knows it.
"""
COVERED = ("FR", "NL", "IT", "ES", "CH", "DE", "GB", "MA", "BE", "LU", "PT")
