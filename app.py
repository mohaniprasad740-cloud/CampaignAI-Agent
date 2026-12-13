from pathlib import Path
import subprocess
import sys
import json

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "data" / "output.csv"
REQUESTS = ROOT / "data" / "marketing_requests.csv"

st.set_page_config(
    page_title="CampaignAI",
    page_icon="📊",
    layout="wide"
)

st.title("🚀 CampaignAI")
st.subheader("AI-Powered Campaign Performance & Budget Optimization")
st.write("Analyse campaign requests and explore evidence-based budget recommendations.")

# Dashboard statistics
if OUTPUT.exists():
    df = pd.read_csv(OUTPUT)
    total = len(df)

    c1, c2, c3 = st.columns(3)
    c1.metric("Requests Processed", total)
    c2.metric("Campaign Allocations", sum(
        bool(json.loads(str(x))) for x in df["allocations_json"]
    ))
    c3.metric("Unallocated Budget", 
              f"${pd.to_numeric(df['unallocated_budget_usd'], errors='coerce').fillna(0).sum():,.2f}")
else:
    df = pd.DataFrame()
    st.warning("No output.csv found. Run the campaign agent first.")

st.divider()

st.header("🔍 Campaign Analysis")

if REQUESTS.exists():
    requests = pd.read_csv(REQUESTS)
    case_ids = requests["case_id"].astype(str).tolist()

    selected = st.selectbox("Select a campaign request", case_ids)

    request = requests[
        requests["case_id"].astype(str) == selected
    ].iloc[0]

    left, right = st.columns(2)

    left.metric("Campaign ID", str(request["campaign_id"]))
    right.metric("Budget", f"${float(request['budget_usd']):,.2f}")

    st.write("**Campaign question**")
    st.info(str(request["question"]))

    if st.button("View AI Recommendation", type="primary"):
        if not df.empty:
            result = df[
                df["case_id"].astype(str) == selected
            ]

            if result.empty:
                st.error("No result found for this request.")
            else:
                result = result.iloc[0]

                allocations = json.loads(
                    str(result["allocations_json"])
                )
                metrics = json.loads(
                    str(result["decision_metrics_json"])
                )

                st.subheader("AI Recommendation")

                if allocations:
                    st.success("Eligible campaign allocation found.")
                    st.dataframe(
                        pd.DataFrame(allocations),
                        use_container_width=True
                    )
                else:
                    st.warning("No eligible allocation. Budget remains unallocated.")

                st.metric(
                    "Unallocated Budget",
                    f"${float(result['unallocated_budget_usd']):,.2f}"
                )

                st.subheader("Decision Metrics")
                if metrics:
                    st.dataframe(
                        pd.DataFrame(metrics),
                        use_container_width=True
                    )
                else:
                    st.write("No decision metrics available.")

                st.subheader("Reasoning")
                st.write(str(result["rationale"]))

else:
    st.error("marketing_requests.csv not found.")

st.divider()

st.header("📁 Complete Agent Output")

if not df.empty:
    st.dataframe(df, use_container_width=True)

    st.download_button(
        "Download Campaign Results CSV",
        data=OUTPUT.read_bytes(),
        file_name="campaign_results.csv",
        mime="text/csv"
    )

st.caption("CampaignAI | Evidence-based marketing campaign decision support")