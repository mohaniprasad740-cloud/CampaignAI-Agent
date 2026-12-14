from pathlib import Path
import json

import pandas as pd
import streamlit as st


# ==================================================
# 1. FILE PATHS
# ==================================================

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

OUTPUT = DATA / "output.csv"
REQUESTS = DATA / "marketing_requests.csv"


# ==================================================
# 2. PAGE CONFIGURATION
# ==================================================

st.set_page_config(
    page_title="CampaignAI Analytics",
    page_icon="📊",
    layout="wide"
)


# ==================================================
# 3. HELPER FUNCTIONS
# ==================================================

def safe_json(value):
    if isinstance(value, (dict, list)):
        return value

    if value is None:
        return []

    try:
        if pd.isna(value):
            return []
    except (TypeError, ValueError):
        pass

    try:
        return json.loads(str(value))
    except (json.JSONDecodeError, TypeError, ValueError):
        return []


def safe_number(value):
    try:
        result = float(value)

        if pd.notna(result):
            return result

    except (TypeError, ValueError):
        pass

    return 0.0


def records_from_json(value):
    data = safe_json(value)

    if isinstance(data, list):
        return [
            item for item in data
            if isinstance(item, dict)
        ]

    if isinstance(data, dict):
        return [data]

    return []


def money(value):
    return f"${safe_number(value):,.2f}"


def format_json(value):
    return json.dumps(
        safe_json(value),
        indent=2,
        ensure_ascii=False,
        default=str
    )


# ==================================================
# 4. LOAD DATA
# ==================================================

st.title("🚀 CampaignAI")
st.subheader(
    "AI-Powered Campaign Performance & Budget Optimization"
)

st.write(
    "Analyze campaign requests, budget allocation, "
    "decision metrics and supporting evidence."
)

if not OUTPUT.exists():
    st.error("output.csv not found. Run main.py first.")
    st.stop()

if not REQUESTS.exists():
    st.error("marketing_requests.csv not found.")
    st.stop()

try:
    df = pd.read_csv(OUTPUT)
    requests = pd.read_csv(REQUESTS)

except Exception as error:
    st.error(f"Unable to load project data: {error}")
    st.stop()


if df.empty:
    st.warning("No campaign results are available.")
    st.stop()


required_output = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale"
]

missing_output = [
    col for col in required_output
    if col not in df.columns
]

if missing_output:
    st.error(
        "Missing output columns: "
        + ", ".join(missing_output)
    )
    st.stop()


required_requests = [
    "case_id",
    "campaign_id",
    "budget_usd",
    "objective",
    "success_event",
    "as_of",
    "question"
]

missing_requests = [
    col for col in required_requests
    if col not in requests.columns
]

if missing_requests:
    st.error(
        "Missing request columns: "
        + ", ".join(missing_requests)
    )
    st.stop()


# ==================================================
# 5. PREPARE DATA
# ==================================================

df["case_id"] = df["case_id"].astype(str)
requests["case_id"] = requests["case_id"].astype(str)

requests["budget_usd"] = pd.to_numeric(
    requests["budget_usd"],
    errors="coerce"
).fillna(0).clip(lower=0)

df["unallocated_budget_usd"] = pd.to_numeric(
    df["unallocated_budget_usd"],
    errors="coerce"
).fillna(0).clip(lower=0)

requests = requests.drop_duplicates(
    subset=["case_id"]
)

request_columns = [
    "case_id",
    "campaign_id",
    "budget_usd",
    "objective",
    "success_event",
    "as_of",
    "question"
]
# Match request information without creating duplicate columns

request_lookup = requests.drop_duplicates(
    subset=["case_id"]
).set_index("case_id")

for column in [
    "campaign_id",
    "budget_usd",
    "objective",
    "success_event",
    "as_of",
    "question"
]:
    df[column] = df["case_id"].map(
        request_lookup[column]
    )

df["budget_usd"] = pd.to_numeric(
    df["budget_usd"],
    errors="coerce"
).fillna(0)

)

df["budget_usd"] = df["budget_usd"].fillna(0)

df["allocation_records"] = df[
    "allocations_json"
].apply(records_from_json)

df["decision_records"] = df[
    "decision_metrics_json"
].apply(records_from_json)

df["evidence_records"] = df[
    "evidence_refs_json"
].apply(records_from_json)

df["allocated"] = df["allocation_records"].apply(
    lambda items: len(items) > 0
)

df["allocated_budget_usd"] = (
    df["budget_usd"] - df["unallocated_budget_usd"]
).clip(lower=0)

df["utilization_pct"] = (
    df["allocated_budget_usd"]
    / df["budget_usd"].replace(0, pd.NA)
    * 100
).fillna(0)

total_requests = len(df)

allocated_cases = int(df["allocated"].sum())

unallocated_cases = (
    total_requests - allocated_cases
)

total_budget = df["budget_usd"].sum()

allocated_budget = df["allocated_budget_usd"].sum()

unallocated_budget = df["unallocated_budget_usd"].sum()

budget_utilization = (
    allocated_budget / total_budget * 100
    if total_budget > 0 else 0
)


# ==================================================
# 6. PREPARE AD ALLOCATION DATA
# ==================================================

allocation_rows = []

for _, row in df.iterrows():

    for item in row["allocation_records"]:

        scope = item.get("scope", {})

        if not isinstance(scope, dict):
            scope = {}

        allocation_rows.append({
            "case_id": row["case_id"],
            "campaign_id": row["campaign_id"],
            "ad_variant_id": item.get(
                "ad_variant_id", "Unknown"
            ),
            "scope_id": scope.get(
                "scope_id", "Unknown"
            ),
            "allocation_usd": safe_number(
                item.get("allocation_usd", 0)
            )
        })

allocation_df = pd.DataFrame(allocation_rows)


# ==================================================
# 7. PREPARE DECISION METRICS
# ==================================================

metric_rows = []

for _, row in df.iterrows():

    for item in row["decision_records"]:

        metric_rows.append({
            "case_id": row["case_id"],
            "campaign_id": row["campaign_id"],
            **item
        })

metrics_df = pd.DataFrame(metric_rows)


# ==================================================
# 8. SIDEBAR FILTERS
# ==================================================

st.sidebar.title("🎛️ Dashboard Filters")

campaign_options = sorted(
    df["campaign_id"].dropna().astype(str).unique()
)

selected_campaigns = st.sidebar.multiselect(
    "Select Campaign",
    campaign_options,
    default=campaign_options
)

filtered_df = df[
    df["campaign_id"].astype(str).isin(
        selected_campaigns
    )
].copy()

if filtered_df.empty:
    st.warning("No data found for the selected filters.")
    st.stop()

filtered_allocations = allocation_df[
    allocation_df["campaign_id"].astype(str).isin(
        selected_campaigns
    )
].copy()

filtered_metrics = metrics_df[
    metrics_df["campaign_id"].astype(str).isin(
        selected_campaigns
    )
].copy()


# ==================================================
# 9. DASHBOARD TABS
# ==================================================

overview, budget_tab, allocation_tab, explorer, evidence_tab = st.tabs([
    "📊 Overview",
    "💰 Budget Analytics",
    "🎯 Allocations",
    "🔍 Campaign Explorer",
    "📁 Decision Evidence"
])


# ==================================================
# 10. OVERVIEW
# ==================================================

with overview:

    st.header("Campaign Performance Overview")

    total = len(filtered_df)

    allocated = int(filtered_df["allocated"].sum())

    unallocated = total - allocated

    budget = filtered_df["budget_usd"].sum()

    used = filtered_df["allocated_budget_usd"].sum()

    remaining = filtered_df["unallocated_budget_usd"].sum()

    utilization = (
        used / budget * 100 if budget > 0 else 0
    )

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Requests Processed", total)

    c2.metric("Campaign Allocations", allocated)

    c3.metric("Unallocated Cases", unallocated)

    c4.metric("Budget Utilization", f"{utilization:.1f}%")

    st.divider()

    st.subheader("Financial Summary")

    b1, b2, b3 = st.columns(3)

    b1.metric("Total Budget", money(budget))

    b2.metric("Allocated Budget", money(used))

    b3.metric("Unallocated Budget", money(remaining))

    st.divider()

    left, right = st.columns(2)

    with left:

        st.subheader("Request Allocation Status")

        status_data = pd.DataFrame({
            "Status": ["Allocated", "Unallocated"],
            "Requests": [allocated, unallocated]
        })

        st.bar_chart(
            status_data.set_index("Status")
        )

    with right:

        st.subheader("Budget Distribution")

        budget_data = pd.DataFrame({
            "Category": ["Allocated", "Unallocated"],
            "Amount USD": [used, remaining]
        })

        st.bar_chart(
            budget_data.set_index("Category")
        )

    st.divider()

    st.subheader("Recent Campaign Requests")

    overview_columns = [
        "case_id",
        "campaign_id",
        "budget_usd",
        "allocated_budget_usd",
        "unallocated_budget_usd",
        "allocated"
    ]

    st.dataframe(
        filtered_df[overview_columns],
        use_container_width=True,
        hide_index=True
    )


# ==================================================
# 11. BUDGET ANALYTICS
# ==================================================

with budget_tab:

    st.header("💰 Budget Analytics")

    st.write(
        "Explore how much campaign budget was allocated "
        "and how much remained unused."
    )

    c1, c2 = st.columns(2)

    c1.metric("Total Budget", money(budget))

    c2.metric("Budget Utilization", f"{utilization:.2f}%")

    st.subheader("Budget by Campaign")

    campaign_budget = (
        filtered_df.groupby("campaign_id")[
            ["budget_usd", "allocated_budget_usd",
             "unallocated_budget_usd"]
        ]
        .sum()
    )

    st.bar_chart(campaign_budget)

    st.subheader("Budget by Request")

    st.dataframe(
        filtered_df[
            [
                "case_id",
                "campaign_id",
                "budget_usd",
                "allocated_budget_usd",
                "unallocated_budget_usd",
                "utilization_pct"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )


# ==================================================
# 12. ALLOCATION ANALYSIS
# ==================================================

with allocation_tab:

    st.header("🎯 Advertisement Allocation Analysis")

    if filtered_allocations.empty:

        st.info("No advertisement allocations found.")

    else:

        c1, c2 = st.columns(2)

        c1.metric(
            "Allocation Records",
            len(filtered_allocations)
        )

        c2.metric(
            "Total Allocated",
            money(filtered_allocations["allocation_usd"].sum())
        )

        st.subheader("Budget Allocated by Advertisement")

        ad_budget = (
            filtered_allocations.groupby("ad_variant_id")[
                "allocation_usd"
            ]
            .sum()
            .sort_values(ascending=False)
        )

        st.bar_chart(ad_budget)

        st.subheader("Allocation Details")

        st.dataframe(
            filtered_allocations,
            use_container_width=True,
            hide_index=True
        )

        st.subheader("Scope-wise Allocation")

        scope_budget = (
            filtered_allocations.groupby("scope_id")[
                "allocation_usd"
            ]
            .sum()
        )

        st.bar_chart(scope_budget)


# ==================================================
# 13. CAMPAIGN EXPLORER
# ==================================================

with explorer:

    st.header("🔍 Campaign Request Explorer")

    case_options = filtered_df[
        "case_id"
    ].astype(str).tolist()

    selected_case = st.selectbox(
        "Select a campaign request",
        case_options
    )

    selected_row = filtered_df[
        filtered_df["case_id"] == selected_case
    ].iloc[0]

    left, right, third = st.columns(3)

    left.metric(
        "Campaign ID",
        str(selected_row["campaign_id"])
    )

    right.metric(
        "Requested Budget",
        money(selected_row["budget_usd"])
    )

    third.metric(
        "Unallocated Budget",
        money(selected_row["unallocated_budget_usd"])
    )

    st.subheader("Campaign Information")

    st.write("**Campaign question**")

    st.info(str(selected_row["question"]))

    st.write("**Objective:**", selected_row["objective"])

    st.write("**Success event:**", selected_row["success_event"])

    st.write("**As-of date:**", selected_row["as_of"])

    st.divider()

    st.subheader("AI Recommendation")

    if selected_row["allocation_records"]:

        st.success("An advertisement allocation was generated.")

        st.dataframe(
            pd.DataFrame(selected_row["allocation_records"]),
            use_container_width=True,
            hide_index=True
        )

    else:

        st.warning(
            "No allocation was generated. "
            "The requested budget remains unallocated."
        )

    st.subheader("Decision Metrics")

    case_metrics = [
        item for item in selected_row["decision_records"]
        if isinstance(item, dict)
    ]

    if case_metrics:

        st.dataframe(
            pd.DataFrame(case_metrics),
            use_container_width=True,
            hide_index=True
        )

    else:

        st.info("No decision metrics are available for this request.")

    st.subheader("Decision Rationale")

    st.write(str(selected_row["rationale"]))

    st.subheader("Creative Recommendations")

    creative = safe_json(
        selected_row["creative_recommendations_json"]
    )

    if creative:
        st.json(creative)
    else:
        st.info(
            "Creative recommendations are not generated "
            "by the current main.py."
        )

    st.subheader("Campaign Comparisons")

    comparisons = safe_json(
        selected_row["comparisons_json"]
    )

    if comparisons:
        st.json(comparisons)
    else:
        st.info(
            "Campaign comparison data is not generated "
            "by the current main.py."
        )


# ==================================================
# 14. DECISION EVIDENCE
# ==================================================

with evidence_tab:

    st.header("📁 Decision Evidence & Reliability")

    st.write(
        "Explore the historical delivery and report references "
        "used by the campaign decision engine."
    )

    evidence_rows = []

    for _, row in filtered_df.iterrows():

        for item in row["evidence_records"]:

            evidence_rows.append({
                "case_id": row["case_id"],
                **item
            })

    if evidence_rows:

        evidence_df = pd.DataFrame(evidence_rows)

        st.subheader("Evidence References")

        st.dataframe(
            evidence_df,
            use_container_width=True,
            hide_index=True
        )

    else:

        st.info("No evidence references are available.")

    st.divider()

    st.subheader("Decision Metric Distribution")

    if not filtered_metrics.empty:

        available_metrics = (
            filtered_metrics["primary_metric"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )

        selected_metric = st.selectbox(
            "Choose a decision metric",
            available_metrics
        )

        selected_metrics = filtered_metrics[
            filtered_metrics["primary_metric"].astype(str)
            == selected_metric
        ].copy()

        selected_metrics["primary_value"] = pd.to_numeric(
            selected_metrics["primary_value"],
            errors="coerce"
        )

        selected_metrics = selected_metrics.dropna(
            subset=["primary_value"]
        )

        if not selected_metrics.empty:

            st.bar_chart(
                selected_metrics.set_index("case_id")[
                    ["primary_value"]
                ]
            )

            st.dataframe(
                selected_metrics,
                use_container_width=True,
                hide_index=True
            )

        else:

            st.info("No numeric metric values are available.")

    else:

        st.info("No decision metrics are available.")


# ==================================================
# 15. UNALLOCATED REQUESTS
# ==================================================

st.divider()

st.header("⚠️ Unallocated Campaign Requests")

unallocated_df = filtered_df[
    ~filtered_df["allocated"]
].copy()

if unallocated_df.empty:

    st.success("All filtered requests received an allocation.")

else:

    st.write(
        "These requests did not receive an allocation. "
        "This does not automatically mean they require manual review."
    )

    st.dataframe(
        unallocated_df[
            [
                "case_id",
                "campaign_id",
                "budget_usd",
                "unallocated_budget_usd",
                "rationale"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )


# ==================================================
# 16. DOWNLOADS
# ==================================================

st.divider()

st.header("⬇️ Download Campaign Reports")

c1, c2 = st.columns(2)

with c1:

    st.download_button(
        "Download Campaign Results CSV",
        data=filtered_df.to_csv(index=False).encode("utf-8"),
        file_name="campaign_results.csv",
        mime="text/csv"
    )

with c2:

    st.download_button(
        "Download Allocation Report CSV",
        data=filtered_allocations.to_csv(
            index=False
        ).encode("utf-8"),
        file_name="campaign_allocations.csv",
        mime="text/csv",
        disabled=filtered_allocations.empty
    )


# ==================================================
# 17. FOOTER
# ==================================================

st.caption(
    "CampaignAI | Evidence-Based Marketing Campaign "
    "Decision Support | Built with Python, Pandas and Streamlit"
)
