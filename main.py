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


# --------------------------------------------------
# DATA LOADING AND VALIDATION
# --------------------------------------------------

def load_table(filename, table):
    path = DB / filename

    if not path.exists():
        raise FileNotFoundError(f"Database not found: {path}")

    with sqlite3.connect(path) as conn:
        return pd.read_sql_query(
            f"SELECT * FROM {table}", conn
        )


def clean(value):
    if pd.isna(value):
        return None
    return value


def number(value, default=0):
    try:
        if pd.isna(value):
            return default

        result = float(value)

        if not math.isfinite(result):
            return default

        return result

    except (TypeError, ValueError):
        return default


def json_cell(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        default=str
    )


# --------------------------------------------------
# DATE FILTERING
# --------------------------------------------------

def date_filter(df, column, as_of):
    if column not in df.columns:
        return df.copy()

    dates = pd.to_datetime(
        df[column], errors="coerce"
    )

    cutoff = pd.to_datetime(
        as_of, errors="coerce"
    )

    return df[
        dates.isna() | (dates <= cutoff)
    ].copy()


def settled_filter(df, as_of):
    result = df.copy()

    result = date_filter(
        result, "reported_on", as_of
    )

    if "settles_on" in result.columns:
        dates = pd.to_datetime(
            result["settles_on"], errors="coerce"
        )

        cutoff = pd.to_datetime(
            as_of, errors="coerce"
        )

        result = result[
            dates.notna() & (dates <= cutoff)
        ].copy()

    return result


# --------------------------------------------------
# CONTRIBUTION PARSING
# --------------------------------------------------

def parse_contributions(question):
    found = {}

    pattern = (
        r"\$\s*([\d,]+(?:\.\d+)?)"
        r"\s*(?:per\b.*?)?\s*for\s+(ad_\d+)"
    )

    for match in re.finditer(
        pattern, str(question), re.I
    ):
        found[match.group(2)] = float(
            match.group(1).replace(",", "")
        )

    return found


def signed_contribution(reason):
    if not isinstance(reason, str):
        return None

    if "signed account finance terms" not in reason.lower():
        return None

    match = re.search(
        r"contribution\s+is\s+\$\s*([\d,]+(?:\.\d+)?)"
        r"\s+per\s+qualifying\s+order",
        reason,
        re.I,
    )

    if not match:
        return None

    return float(
        match.group(1).replace(",", "")
    )


# --------------------------------------------------
# DECISION HELPERS
# --------------------------------------------------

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

    rows = date_filter(
        rows, "effective_on", as_of
    )

    rows = date_filter(
        rows, "reported_on", as_of
    )

    if rows.empty:
        return rows

    rows["_reported"] = pd.to_datetime(
        rows["reported_on"], errors="coerce"
    )

    rows["_effective"] = pd.to_datetime(
        rows["effective_on"], errors="coerce"
    )

    return rows.sort_values(
        ["_reported", "_effective"],
        na_position="first"
    )


def latest_secondary_rate(
    secondary, delivery_ids, metric, as_of
):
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

    report_ids = (
        rows["report_id"].astype(str).tolist()
    )

    return numerator / denominator * 100, report_ids


def latest_outcomes(
    outcomes, delivery_ids, event, as_of
):
    rows = outcomes[
        (outcomes["delivery_id"].isin(delivery_ids))
        & (outcomes["event"].astype(str) == str(event))
    ].copy()

    if "stage" in rows.columns:
        rows = rows[
            rows["stage"].astype(str).str.lower()
            == "outcome"
        ]

    rows = settled_filter(rows, as_of)

    if rows.empty:
        return 0, []

    rows["count"] = pd.to_numeric(
        rows["count"], errors="coerce"
    )

    rows = rows[rows["count"].notna()]

    if rows.empty:
        return 0, []

    rows["_reported"] = pd.to_datetime(
        rows["reported_on"], errors="coerce"
    )

    rows = rows.sort_values("_reported")

    rows = rows.drop_duplicates(
        subset=["delivery_id", "event"],
        keep="last"
    )

    report_ids = (
        rows["report_id"].astype(str).tolist()
    )

    return int(rows["count"].sum()), report_ids


# --------------------------------------------------
# MAIN CAMPAIGN AGENT
# --------------------------------------------------

def main():

    print("Loading campaign databases...")

    if not REQUEST_FILE.exists():
        raise FileNotFoundError(
            f"Marketing request file not found: {REQUEST_FILE}"
        )

    requests = pd.read_csv(REQUEST_FILE)

    scopes = load_table(
        "case_scopes.sqlite", "case_scopes"
    )

    limits = load_table(
        "ad_limits.sqlite", "ad_limits"
    )

    ads = load_table(
        "ads.sqlite", "ads"
    )

    delivery = load_table(
        "delivery_report.sqlite", "delivery_report"
    )

    outcomes = load_table(
        "outcome_reports.sqlite", "outcome_reports"
    )

    secondary = load_table(
        "secondary_reports.sqlite", "secondary_reports"
    )

    print("Database records loaded.")

    output_rows = []

    for _, request in requests.iterrows():

        case_id = request["case_id"]
        campaign_id = request["campaign_id"]
        as_of = request["as_of"]

        budget = number(
            request["budget_usd"], None
        )

        objective = str(request["objective"])
        success_event = str(request["success_event"])

        secondary_metric = clean(
            request.get("secondary_metric")
        )

        secondary_operator = clean(
            request.get("secondary_operator")
        )

        secondary_limit = clean(
            request.get("secondary_limit_pct")
        )

        incentive = number(
            request.get("incentive_cost_usd")
        )

        question = str(
            request.get("question", "")
        )

        question_contributions = parse_contributions(
            question
        )

        candidates = []
        evidence = []
        metrics = []

        scope_review_reasons = []
        contribution_review_reasons = []

        if budget is None or budget <= 0:
            output_rows.append({
                "case_id": case_id,
                "allocations_json": "[]",
                "unallocated_budget_usd": 0,
                "decision_metrics_json": "[]",
                "creative_recommendations_json": "[]",
                "comparisons_json": "[]",
                "evidence_refs_json": "[]",
                "rationale": (
                    "Invalid or missing campaign budget. "
                    "Manual review required."
                ),
            })
            continue

        case_scopes = scopes[
            (scopes["case_id"] == case_id)
            & (scopes["eligible"] == 1)
        ].copy()

        campaign_ads = ads[
            ads["campaign_id"] == campaign_id
        ].copy()

        # ------------------------------------------
        # EVALUATE EACH ELIGIBLE SCOPE
        # ------------------------------------------

        for _, scope in case_scopes.iterrows():

            scope_id = scope["scope_id"]

            # Missing scope limits must not become
            # unlimited spending permissions.

            scope_cap = number(
                scope.get("max_spend_usd"), None
            )

            if (
                scope_cap is None
                or scope_cap <= 0
            ):
                scope_review_reasons.append(
                    f"Scope {scope_id} has a missing "
                    "or invalid maximum spending limit."
                )
                continue

            scope_delivery = delivery[
                delivery["scope_id"] == scope_id
            ].copy()

            scope_delivery = date_filter(
                scope_delivery,
                "delivery_date",
                as_of
            )

            # --------------------------------------
            # EVALUATE EACH AD
            # --------------------------------------

            for _, ad in campaign_ads.iterrows():

                ad_id = ad["ad_id"]

                ad_delivery = scope_delivery[
                    scope_delivery["ad_id"] == ad_id
                ].copy()

                if ad_delivery.empty:
                    continue

                delivery_ids = (
                    ad_delivery["delivery_id"].tolist()
                )

                ad_outcomes, outcome_refs = latest_outcomes(
                    outcomes,
                    delivery_ids,
                    success_event,
                    as_of
                )

                spend = pd.to_numeric(
                    ad_delivery["spend_usd"],
                    errors="coerce"
                ).fillna(0).sum()

                if spend <= 0 or ad_outcomes <= 0:
                    continue

                # ----------------------------------
                # SECONDARY METRIC
                # ----------------------------------

                rate = None
                secondary_refs = []

                if secondary_metric:

                    rate, secondary_refs = (
                        latest_secondary_rate(
                            secondary,
                            delivery_ids,
                            secondary_metric,
                            as_of
                        )
                    )

                    secondary_pass = operator_pass(
                        rate,
                        secondary_operator,
                        number(secondary_limit, None)
                    )

                else:
                    secondary_pass = True

                # ----------------------------------
                # SPENDING LIMITS
                # ----------------------------------

                limit_rows = latest_limit_rows(
                    limits,
                    scope_id,
                    ad_id,
                    as_of
                )

                limit_row = (
                    limit_rows.iloc[-1]
                    if not limit_rows.empty
                    else None
                )

                limit_cap = None
                remaining_capacity = None
                contribution = None
                signed_terms = False
                projected_orders = None

                if limit_row is not None:

                    limit_cap = number(
                        limit_row.get("max_spend_usd"),
                        None
                    )

                    remaining_capacity = number(
                        limit_row.get("remaining_capacity"),
                        None
                    )

                    reason = limit_row.get("reason")

                    signed_terms = (
                        isinstance(reason, str)
                        and "signed account finance terms"
                        in reason.lower()
                    )

                    contribution = signed_contribution(
                        reason
                    )

                # If signed terms exist but their
                # contribution cannot be parsed,
                # do not make an automatic decision.

                if signed_terms and contribution is None:

                    contribution_review_reasons.append(
                        f"Ad {ad_id} in scope {scope_id} "
                        "has signed finance terms with an "
                        "unreadable contribution amount."
                    )

                    continue

                # ----------------------------------
                # CALCULATE SAFE ALLOCATION CAP
                # ----------------------------------

                caps = [budget, scope_cap]

                if limit_cap is not None:
                    if limit_cap <= 0:
                        continue
                    caps.append(limit_cap)

                if remaining_capacity is not None:
                    if remaining_capacity <= 0:
                        continue
                    caps.append(remaining_capacity)

                allocation_cap = min(caps)

                if allocation_cap <= 0:
                    continue

                # ----------------------------------
                # PRIMARY OBJECTIVE
                # ----------------------------------

                if signed_terms:

                    reservation_price = allocation_cap

                    projected_orders = math.floor(
                        reservation_price
                        * ad_outcomes / spend
                    )

                    net_value = (
                        projected_orders
                        * (contribution - incentive)
                    ) - reservation_price

                    primary_value = net_value
                    primary_name = "reservation_net_value"

                elif objective == "cost_per_outcome":

                    primary_value = spend / ad_outcomes
                    primary_name = "cost_per_outcome"

                elif objective == "max_confirmed_outcomes":

                    primary_value = ad_outcomes
                    primary_name = "confirmed_outcomes"

                elif objective == "net_value":

                    contribution = (
                        question_contributions.get(ad_id)
                    )

                    if contribution is None:
                        contribution = number(
                            request.get("outcome_value_usd"),
                            None
                        )

                    if (
                        contribution is None
                        or contribution < 0
                    ):

                        primary_value = None

                        contribution_review_reasons.append(
                            f"Ad {ad_id} in scope {scope_id} "
                            "has a missing or invalid contribution amount."
                        )

                    else:

                        primary_value = (
                            ad_outcomes
                            * (contribution - incentive)
                        ) - spend

                    primary_name = "net_value"

                else:

                    primary_value = None
                    primary_name = objective

                # ----------------------------------
                # CANDIDATE VALIDATION
                # ----------------------------------

                valid = (
                    secondary_pass
                    and primary_value is not None
                    and math.isfinite(primary_value)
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
                    "projected_orders": projected_orders,
                    "valid": valid,
                    "delivery_ids": [
                        str(x) for x in delivery_ids
                    ],
                    "outcome_refs": outcome_refs,
                    "secondary_refs": secondary_refs,
                }

                candidates.append(candidate)

                metrics.append({
                    "ad_variant_id": ad_id,
                    "scope_id": scope_id,
                    "primary_metric": primary_name,
                    "primary_value": primary_value,
                    "historical_spend_usd": round(
                        float(spend), 2
                    ),
                    "historical_qualifying_outcomes": int(
                        ad_outcomes
                    ),
                    "secondary_metric": secondary_metric,
                    "secondary_rate_pct": (
                        round(rate, 4)
                        if rate is not None else None
                    ),
                    "secondary_pass": bool(
                        secondary_pass
                    ),
                    "signed_reservation_terms": bool(
                        signed_terms
                    ),
                    "contribution_per_order_usd": contribution,
                    "projected_qualifying_orders": projected_orders,
                    "reservation_price_usd": (
                        allocation_cap
                        if signed_terms else None
                    ),
                })

                evidence.append({
                    "ad_id": str(ad_id),
                    "scope_id": str(scope_id),
                    "delivery_ids": [
                        str(x) for x in delivery_ids
                    ],
                    "outcome_report_ids": outcome_refs,
                    "secondary_report_ids": secondary_refs,
                })

        # ------------------------------------------
        # SELECT WINNER WITH DETERMINISTIC TIE-BREAK
        # ------------------------------------------

        valid_candidates = [
            c for c in candidates if c["valid"]
        ]

        winner = None

        if valid_candidates:

            if objective == "cost_per_outcome":

                winner = min
                valid_candidates,
                key=lambda c: (
                        c["primary_value"],
                        -c["outcomes"],
                        str(c["ad_id"]),
                        str(c["scope_id"]),
                    )
                if __name__ == "__main__":
                        main()
                