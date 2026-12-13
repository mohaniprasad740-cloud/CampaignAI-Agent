from pathlib import Path
import sqlite3
import pandas as pd
import json
import math
import re

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DB = ROOT / "dataset"

REQUEST_FILE = DATA / "marketing_requests.csv"
OUTPUT_FILE = DATA / "output.csv"

OUTPUT_COLUMNS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]


def load_table(filename, table):
    path = DB / filename
    with sqlite3.connect(path) as conn:
        return pd.read_sql_query(f"SELECT * FROM {table}", conn)


def clean(value):
    if pd.isna(value):
        return None
    return value


def number(value, default=0):
    try:
        if pd.isna(value):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def json_cell(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def date_filter(df, column, as_of):
    if column not in df.columns:
        return df.copy()
    dates = pd.to_datetime(df[column], errors="coerce")
    cutoff = pd.to_datetime(as_of, errors="coerce")
    return df[(dates.isna()) | (dates <= cutoff)].copy()


def settled_filter(df, as_of):
    result = df.copy()
    result = date_filter(result, "reported_on", as_of)
    if "settles_on" in result.columns:
        dates = pd.to_datetime(result["settles_on"], errors="coerce")
        cutoff = pd.to_datetime(as_of, errors="coerce")
        result = result[dates.notna() & (dates <= cutoff)].copy()
    return result


def parse_contributions(question):
    found = {}
    pattern = (
        r"\$\s*([\d,]+(?:\.\d+)?)"
        r"\s*(?:per\b.*?)?\s*for\s+(ad_\d+)"
    )
    for match in re.finditer(pattern, str(question), re.I):
        found[match.group(2)] = float(match.group(1).replace(",", ""))
    return found


def signed_contribution(reason):
    if not isinstance(reason, str):
        return None
    if "signed account finance terms" not in reason.lower():
        return None

    match = re.search(
        r"contribution\s+is\s+\$\s*([\d,]+(?:\.\d+)?)\s+per\s+qualifying\s+order",
        reason,
        re.I,
    )
    if not match:
        return None
    return float(match.group(1).replace(",", ""))


def operator_pass(value, operator, limit):
    if value is None or limit is None:
        return False

    operator = str(operator).strip().lower()

    if operator in (">=", "=>", "at least"):
        return value >= limit
    if operator in ("<=", "=<", "at most"):
        return value <= limit
    if operator in (">", "greater than"):
        return value > limit
    if operator in ("<", "less than"):
        return value < limit
    if operator in ("=", "==", "equal to"):
        return math.isclose(value, limit)

    return False


def latest_limit_rows(limits, scope_id, ad_id, as_of):
    rows = limits[
        (limits["scope_id"] == scope_id)
        & (limits["ad_id"] == ad_id)
    ].copy()

    rows = date_filter(rows, "effective_on", as_of)
    rows = date_filter(rows, "reported_on", as_of)

    if rows.empty:
        return rows

    rows["_reported"] = pd.to_datetime(
        rows["reported_on"], errors="coerce"
    )
    rows["_effective"] = pd.to_datetime(
        rows["effective_on"], errors="coerce"
    )

    return rows.sort_values(
        ["_reported", "_effective"], na_position="first"
    )


def latest_secondary_rate(secondary, delivery_ids, metric, as_of):
    rows = secondary[
        (secondary["delivery_id"].isin(delivery_ids))
        & (secondary["metric"].astype(str) == str(metric))
    ].copy()

    rows = settled_filter(rows, as_of)

    if rows.empty:
        return None, []

    rows["numerator"] = pd.to_numeric(
        rows["numerator"], errors="coerce"
    )
    rows["denominator"] = pd.to_numeric(
        rows["denominator"], errors="coerce"
    )

    rows = rows[
        (rows["denominator"] > 0)
        & rows["numerator"].notna()
    ]

    if rows.empty:
        return None, []

    numerator = rows["numerator"].sum()
    denominator = rows["denominator"].sum()

    if denominator <= 0:
        return None, []

    return numerator / denominator * 100, rows["report_id"].astype(str).tolist()


def latest_outcomes(outcomes, delivery_ids, event, as_of):
    rows = outcomes[
        (outcomes["delivery_id"].isin(delivery_ids))
        & (outcomes["event"].astype(str) == str(event))
    ].copy()

    if "stage" in rows.columns:
        rows = rows[
            rows["stage"].astype(str).str.lower() == "outcome"
        ]

    rows = settled_filter(rows, as_of)

    if rows.empty:
        return 0, []

    rows["count"] = pd.to_numeric(rows["count"], errors="coerce")
    rows = rows[rows["count"].notna()]

    if rows.empty:
        return 0, []

    # Keep the latest settled report for each delivery and event.
    rows["_reported"] = pd.to_datetime(
        rows["reported_on"], errors="coerce"
    )
    rows = rows.sort_values("_reported")
    rows = rows.drop_duplicates(
        subset=["delivery_id", "event"], keep="last"
    )

    return int(rows["count"].sum()), rows["report_id"].astype(str).tolist()


def main():
    print("Loading campaign databases...")

    requests = pd.read_csv(REQUEST_FILE)

    scopes = load_table("case_scopes.sqlite", "case_scopes")
    limits = load_table("ad_limits.sqlite", "ad_limits")
    ads = load_table("ads.sqlite", "ads")
    delivery = load_table("delivery_report.sqlite", "delivery_report")
    outcomes = load_table("outcome_reports.sqlite", "outcome_reports")
    secondary = load_table("secondary_reports.sqlite", "secondary_reports")

    print("Database records loaded.")

    output_rows = []

    for _, request in requests.iterrows():
        case_id = request["case_id"]
        campaign_id = request["campaign_id"]
        as_of = request["as_of"]
        budget = number(request["budget_usd"])
        objective = str(request["objective"])
        success_event = str(request["success_event"])
        secondary_metric = clean(request.get("secondary_metric"))
        secondary_operator = clean(request.get("secondary_operator"))
        secondary_limit = clean(request.get("secondary_limit_pct"))
        incentive = number(request.get("incentive_cost_usd"))

        question = str(request.get("question", ""))
        question_contributions = parse_contributions(question)

        case_scopes = scopes[
            (scopes["case_id"] == case_id)
            & (scopes["eligible"] == 1)
        ].copy()

        campaign_ads = ads[
            ads["campaign_id"] == campaign_id
        ].copy()

        candidates = []
        evidence = []
        metrics = []

        for _, scope in case_scopes.iterrows():
            scope_id = scope["scope_id"]

            scope_delivery = delivery[
                delivery["scope_id"] == scope_id
            ].copy()

            scope_delivery = date_filter(
                scope_delivery, "delivery_date", as_of
            )

            for _, ad in campaign_ads.iterrows():
                ad_id = ad["ad_id"]

                ad_delivery = scope_delivery[
                    scope_delivery["ad_id"] == ad_id
                ].copy()

                if ad_delivery.empty:
                    continue

                delivery_ids = ad_delivery["delivery_id"].tolist()

                ad_outcomes, outcome_refs = latest_outcomes(
                    outcomes, delivery_ids, success_event, as_of
                )

                spend = pd.to_numeric(
                    ad_delivery["spend_usd"], errors="coerce"
                ).fillna(0).sum()

                if spend <= 0 or ad_outcomes <= 0:
                    continue

                rate = None
                secondary_refs = []

                if secondary_metric:
                    rate, secondary_refs = latest_secondary_rate(
                        secondary,
                        delivery_ids,
                        secondary_metric,
                        as_of,
                    )

                    secondary_pass = operator_pass(
                        rate,
                        secondary_operator,
                        number(secondary_limit, None),
                    )
                else:
                    secondary_pass = True

                limit_rows = latest_limit_rows(
                    limits, scope_id, ad_id, as_of
                )

                limit_row = (
                    limit_rows.iloc[-1]
                    if not limit_rows.empty
                    else None
                )

                scope_cap = number(scope.get("max_spend_usd"), budget)

                limit_cap = None
                remaining_capacity = None
                contribution = None
                signed_terms = False

                if limit_row is not None:
                    limit_cap = number(
                        limit_row.get("max_spend_usd"), None
                    )
                    remaining_capacity = number(
                        limit_row.get("remaining_capacity"), None
                    )
                    contribution = signed_contribution(
                        limit_row.get("reason")
                    )
                    signed_terms = contribution is not None

                # Special full-budget reservation calculation.
                if signed_terms:
                    reservation_price = (
                        limit_cap
                        if limit_cap is not None and limit_cap > 0
                        else budget
                    )

                    projected_orders = math.floor(
                        reservation_price * ad_outcomes / spend
                    )

                    net_value = (
                        projected_orders * (contribution - incentive)
                        - reservation_price
                    )

                    primary_value = net_value
                    primary_name = "reservation_net_value"

                    allocation_cap = reservation_price

                else:
                    allocation_cap = min(
                        budget,
                        scope_cap if scope_cap > 0 else budget,
                    )

                    if limit_cap is not None and limit_cap > 0:
                        allocation_cap = min(
                            allocation_cap, limit_cap
                        )

                    if remaining_capacity is not None:
                        allocation_cap = min(
                            allocation_cap, remaining_capacity
                        )

                    if objective == "cost_per_outcome":
                        primary_value = spend / ad_outcomes
                        primary_name = "cost_per_outcome"

                    elif objective == "max_confirmed_outcomes":
                        primary_value = ad_outcomes
                        primary_name = "confirmed_outcomes"

                    elif objective == "net_value":
                        contribution = question_contributions.get(ad_id)

                        if contribution is None:
                            contribution = number(
                                request.get("outcome_value_usd"), None
                            )

                        if contribution is None:
                            primary_value = None
                        else:
                            primary_value = (
                                ad_outcomes
                                * (contribution - incentive)
                            ) - spend

                        primary_name = "net_value"

                    else:
                        primary_value = None
                        primary_name = objective

                valid = (
                    secondary_pass
                    and primary_value is not None
                    and allocation_cap > 0
                )

                candidate = {
                    "ad_id": ad_id,
                    "scope_id": scope_id,
                    "spend": float(spend),
                    "outcomes": int(ad_outcomes),
                    "secondary_rate": rate,
                    "secondary_pass": secondary_pass,
                    "primary_value": primary_value,
                    "primary_name": primary_name,
                    "allocation_cap": float(allocation_cap),
                    "signed_terms": signed_terms,
                    "contribution": contribution,
                    "projected_orders": (
                        projected_orders if signed_terms else None
                    ),
                    "valid": valid,
                    "delivery_ids": [str(x) for x in delivery_ids],
                    "outcome_refs": outcome_refs,
                    "secondary_refs": secondary_refs,
                }

                candidates.append(candidate)

                metrics.append({
                    "ad_variant_id": ad_id,
                    "scope_id": scope_id,
                    "primary_metric": primary_name,
                    "primary_value": primary_value,
                    "historical_spend_usd": round(float(spend), 2),
                    "historical_qualifying_outcomes": int(ad_outcomes),
                    "secondary_metric": secondary_metric,
                    "secondary_rate_pct": (
                        round(rate, 4) if rate is not None else None
                    ),
                    "secondary_pass": bool(secondary_pass),
                    "signed_reservation_terms": bool(signed_terms),
                    "contribution_per_order_usd": contribution,
                    "projected_qualifying_orders": (
                        projected_orders if signed_terms else None
                    ),
                    "reservation_price_usd": (
                        allocation_cap if signed_terms else None
                    ),
                })

                evidence.append({
                    "ad_id": str(ad_id),
                    "scope_id": str(scope_id),
                    "delivery_ids": [str(x) for x in delivery_ids],
                    "outcome_report_ids": outcome_refs,
                    "secondary_report_ids": secondary_refs,
                })

        valid_candidates = [
            c for c in candidates if c["valid"]
        ]

        winner = None

        if valid_candidates:
            if objective == "cost_per_outcome":
                winner = min(
                    valid_candidates,
                    key=lambda c: c["primary_value"],
                )

            elif objective == "max_confirmed_outcomes":
                winner = max(
                    valid_candidates,
                    key=lambda c: c["primary_value"],
                )

            else:
                winner = max(
                    valid_candidates,
                    key=lambda c: c["primary_value"],
                )

            # Reservation alternatives are full-budget, single-choice
            # decisions. Do not split their booking amount.
            if winner["signed_terms"]:
                allocation = min(budget, winner["allocation_cap"])
            else:
                allocation = min(budget, winner["allocation_cap"])

            allocations = [{
                "ad_variant_id": winner["ad_id"],
                "scope": {"scope_id": winner["scope_id"]},
                "allocation_usd": round(allocation, 2),
            }]

            unallocated = round(max(0, budget - allocation), 2)

            rationale = (
                f"Selected {winner['ad_id']} in {winner['scope_id']} "
                f"based on the best eligible {winner['primary_name']} "
                f"result. Secondary constraint passed. "
                f"Allocated ${allocation:.2f}."
            )

            if winner["signed_terms"]:
                rationale += (
                    f" Used signed contribution of "
                    f"${winner['contribution']:.2f} per qualifying order; "
                    f"projected {winner['projected_orders']} qualifying "
                    f"orders. Future finance revisions were excluded."
                )

        else:
            allocations = []
            unallocated = round(budget, 2)

            if candidates:
                rationale = (
                    "No option qualified. Secondary constraints failed "
                    "or required primary evidence was unavailable. "
                    "Budget left unallocated."
                )
            else:
                rationale = (
                    "No eligible campaign evidence was available as of "
                    "the request cutoff. Budget left unallocated."
                )

        output_rows.append({
            "case_id": case_id,
            "allocations_json": json_cell(allocations),
            "unallocated_budget_usd": unallocated,
            "decision_metrics_json": json_cell(metrics),
            "creative_recommendations_json": "[]",
            "comparisons_json": "[]",
            "evidence_refs_json": json_cell(evidence),
            "rationale": rationale,
        })

    result = pd.DataFrame(output_rows, columns=OUTPUT_COLUMNS)
    result.to_csv(OUTPUT_FILE, index=False)

    print("\nCAMPAIGN AGENT FINISHED")
    print("Requests processed:", len(requests))
    print("Output rows:", len(result))
    print("Output saved:", OUTPUT_FILE)


if __name__ == "__main__":
    main()