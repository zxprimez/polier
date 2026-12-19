# Plan: commercial rounding of prices

## Goal

Gross prices from `preis.py` are correct to the cent.

## Rules

- `brutto` rounds away from zero from half a cent, including for credit notes.

## Out of scope

- `hilfen.py` and `statistik.py`. The statistics deliberately round to the even digit and stay that way.

## Acceptance

- `python -m unittest discover -s tests` is green.
