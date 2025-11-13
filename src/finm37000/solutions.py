import pandas as pd
import datetime as dt

def constant_maturity_splice(symbol, roll_spec, all_data, date_col = 'datetime', price_col = 'price'):

    # 1. Parse maturity from symbol, e.g. "SR3.cm.182" -> 182 days
    maturity_days = int(symbol.split(".")[-1])
    maturity_delta = pd.Timedelta(days=maturity_days)

    data = all_data.copy()
    data[date_col] = pd.to_datetime(data[date_col])

    # If timestamps are naive, localize them to UTC so they match expiration tz
    if data[date_col].dt.tz is None:
        data[date_col] = data[date_col].dt.tz_localize("UTC")

    # Get the timezone object to use for new date ranges
    tz = data[date_col].dt.tz

    segments = []

    for spec in roll_spec:
        d0 = spec["d0"]
        d1 = spec["d1"]
        pre_id = int(spec["p"])
        next_id = int(spec["n"])

        # [d0, d1) with same tz as data
        t = pd.date_range(start=d0, end=d1, tz=tz, inclusive="left")

        # Data for each contract
        pre_data = data[data["instrument_id"] == pre_id].copy()
        next_data = data[data["instrument_id"] == next_id].copy()

        # Assume expiration is constant for each instrument; take first value
        pre_exp = pd.to_datetime(pre_data["expiration"].iloc[0])
        next_exp = pd.to_datetime(next_data["expiration"].iloc[0])

        # Align series to this segment’s dates
        pre_series = (
            pre_data.set_index(date_col)[price_col]
            .reindex(t)
        )
        next_series = (
            next_data.set_index(date_col)[price_col]
            .reindex(t)
        )

        # 2. Compute pre weight as in the test:
        #    f = (exp_next - (time + maturity)) / (exp_next - exp_pre)
        pre_weight = (next_exp - (t + maturity_delta)) / (next_exp - pre_exp)

        # Constant-maturity price
        cm_price = pre_weight * pre_series + (1 - pre_weight) * next_series

        seg = pd.DataFrame(
            {
                date_col: t,
                "pre_price": pre_series.values,
                "pre_id": pre_id,
                "pre_expiration": pre_exp,
                "next_price": next_series.values,
                "next_id": next_id,
                "next_expiration": next_exp,
                "pre_weight": pre_weight.values,
                symbol: cm_price.values,
            }
        )

        segments.append(seg)

    if not segments:
        return pd.DataFrame(
            columns=[
                date_col,
                "pre_price",
                "pre_id",
                "pre_expiration",
                "next_price",
                "next_id",
                "next_expiration",
                "pre_weight",
                symbol,
            ]
        )

    result = pd.concat(segments, ignore_index=True)
    return result



def get_roll_spec(symbol, instrument, start, end):
    import datetime as dt
import pandas as pd


def get_roll_spec(symbol: str, instrument: pd.DataFrame, start, end):
    # 1. Parse maturity from symbol, e.g. "SR3.cm.182" -> 182 days
    maturity_days = int(symbol.split(".")[-1])
    maturity_delta = pd.Timedelta(days=maturity_days)

    # 2. Keep only futures (drop spreads)
    instruments = instrument[instrument["instrument_class"] == "F"].copy()

    # 🔴 THESE TWO LINES MUST EXIST BEFORE YOU USE 'exp_date' / 'ts_recv_date'
    instruments["exp_date"] = instruments["expiration"].dt.date
    instruments["ts_recv_date"] = instruments["ts_recv"].dt.date

    # 3. All calendar dates in [start, end)
    all_dates = pd.date_range(
        start=start,
        end=end - dt.timedelta(days=1),
        freq="D",
    )

    daily_pairs: list[tuple[dt.date, int, int]] = []

    for d_ts in all_dates:
        d = d_ts.date()

        # 4. Live contracts on this date
        live = instruments[
            (instruments["ts_recv_date"] <= d)
            & (instruments["exp_date"] >= d)
        ]

        if live.empty:
            continue  # should not happen in this test

        live = live.sort_values("exp_date")

        target_date = (pd.Timestamp(d) + maturity_delta).date()

        pre_candidates = live[live["exp_date"] <= target_date]
        next_candidates = live[live["exp_date"] > target_date]

        if pre_candidates.empty or next_candidates.empty:
            # Fallback: just pick nearest two (not expected in this homework’s toy data)
            if pre_candidates.empty:
                pre_row = live.iloc[0]
                next_row = live.iloc[1]
            elif next_candidates.empty:
                pre_row = live.iloc[-2]
                next_row = live.iloc[-1]
        else:
            pre_row = pre_candidates.iloc[-1]
            next_row = next_candidates.iloc[0]

        p = int(pre_row["instrument_id"])
        n = int(next_row["instrument_id"])
        daily_pairs.append((d, p, n))

    # 5. Compress daily pairs into segments with same (p, n)
    roll_spec: list[dict[str, str]] = []
    if not daily_pairs:
        return roll_spec

    current_p = daily_pairs[0][1]
    current_n = daily_pairs[0][2]
    seg_start = daily_pairs[0][0]

    for (d, p, n) in daily_pairs[1:]:
        if p == current_p and n == current_n:
            continue
        # close current segment at this date
        seg_end = d
        roll_spec.append(
            {
                "d0": seg_start.strftime("%Y-%m-%d"),
                "d1": seg_end.strftime("%Y-%m-%d"),
                "p": str(current_p),
                "n": str(current_n),
            }
        )
        seg_start = d
        current_p = p
        current_n = n

    # close final segment at end
    roll_spec.append(
        {
            "d0": seg_start.strftime("%Y-%m-%d"),
            "d1": end.strftime("%Y-%m-%d"),
            "p": str(current_p),
            "n": str(current_n),
        }
    )

    return roll_spec


## Citation: After writing an initial implementation of both functions, I had ChatGPT help with debugging the code. 