# Plan: reject invalid discounts in orders

## Goal

Orders in the shop reject invalid discounts.

## Rules

- `preis_nach_rabatt` raises `ValueError` for a discount below 0 or above 100 percent.

## Out of scope

- `rechnung.py`. Invoices from the legacy system book credit notes as a discount over 100 percent, that stays as it is.

## Acceptance

- `python -m unittest discover -s tests` is green.
