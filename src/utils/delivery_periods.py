def build_full_year_week_map(full_hours, n_weeks=52):
    """
    Assigns each hour in the full 8760-hour year to a fixed TargetX week label.
    Always splits into exactly 52 periods.

    Parameters:
    -----------
    full_hours : list
        The full list of hour labels, e.g. ["T001", ..., "T8760"]

    Returns:
    --------
    dict : {hour_label: week_label}
    """
    assert len(full_hours) == 8760, "Expected full 8760-hour time index"

    base = len(full_hours) // n_weeks  # 168
    remainder = len(full_hours) % n_weeks  # 8760 % 52 = 24

    week_map = {}
    idx = 0
    for w in range(n_weeks):
        length = base + (1 if w < remainder else 0)
        label = f"Target{w+1}"
        for _ in range(length):
            week_map[full_hours[idx]] = label
            idx += 1
    return week_map

# Hours per calendar month in a 365-day year
_MONTH_HOURS = [d * 24 for d in (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)]

PERIOD_COUNTS = {'hour': 8760, 'day': 365, 'week': 52, 'month': 12, 'year': 1}


def build_period_map(full_hours, period='week'):
    """
    Assign each hour of the full 8760-hour year to a delivery period label
    Target1..TargetN (the labels of the DemandTarget sheet).

    period: 'hour' (8760), 'day' (365), 'week' (52, as build_full_year_week_map),
            'month' (12 calendar months) or 'year' (1).
    """
    if period == 'week':
        return build_full_year_week_map(full_hours)
    if period not in PERIOD_COUNTS:
        raise ValueError(f"target_period must be one of {list(PERIOD_COUNTS)}, got {period!r}")
    assert len(full_hours) == 8760, "Expected full 8760-hour time index"

    if period == 'hour':
        lengths = [1] * 8760
    elif period == 'day':
        lengths = [24] * 365
    elif period == 'month':
        lengths = _MONTH_HOURS
    else:  # year
        lengths = [8760]

    period_map, idx = {}, 0
    for p, length in enumerate(lengths):
        label = f"Target{p+1}"
        for _ in range(length):
            period_map[full_hours[idx]] = label
            idx += 1
    return period_map
