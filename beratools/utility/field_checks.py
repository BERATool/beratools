"""
Checks of attribute fields that the GUI runs before a tool starts.

A tool parameter names one with "field_check" in its tools.json, e.g. "field_check": "year". They
live in the frame so that the GUI never imports a module's code.
"""

import numpy as np
import pandas as pd

MIN_YEAR = 1900


def to_years(values):
    """Values as float years: numbers, numeric text or dates; NaN where not a year in [1900, now]."""
    series = pd.Series(values)
    if pd.api.types.is_datetime64_any_dtype(series):
        years = series.dt.year.astype(float)
    else:
        years = pd.to_numeric(series, errors="coerce").astype(float)
        whole = np.isclose(years, np.round(years))
        years = years.where(whole)
    return years


def check_year_values(values, current_year):
    """
    Check a field of years.

    Returns (error, warning): error when no value is a year between 1900 and `current_year`,
    warning when some values are empty or out of that range; each is '' when there is none. They
    complete "Field 'X' <error>." and "Field 'X': <warning>." in the GUI.
    """
    years = to_years(values)
    total = len(years)
    valid = years.between(MIN_YEAR, current_year)
    count = int(valid.sum())
    if total == 0:
        return "is empty", ""
    if count == 0:
        return f"has no years between {MIN_YEAR} and {current_year}", ""
    if count < total:
        bad = total - count
        return "", f"{bad} of {total} values are empty or not years between {MIN_YEAR} and {current_year}"
    return "", ""
