"""Ticket sites. Each module has pure parse_* functions (tested offline) and
browser functions that take a Playwright page."""

from ticketwatch.sites import bookmyshow, district

SITES = {"bms": bookmyshow, "district": district}
