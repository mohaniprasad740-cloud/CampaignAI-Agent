CampaignAI – Are the Campaigns Working?

Project Overview

CampaignAI is a data-driven campaign analysis and budget optimization agent developed for the HackerRank Orchestrate December 2026 challenge.

The project analyses marketing campaign requests and historical campaign performance data to generate evidence-based budget allocation recommendations.

Its goal is to help identify eligible advertising opportunities, evaluate campaign performance, and make informed budget decisions while respecting business constraints.

Key Features

- Processes marketing campaign requests.
- Retrieves historical campaign information from SQLite databases.
- Evaluates campaign outcomes and performance.
- Checks eligibility, spending limits and business constraints.
- Generates structured campaign allocation recommendations.
- Exports results in CSV format.
- Provides a Streamlit dashboard to explore campaign results.

Technologies Used

- Python – Core programming language.
- Pandas – Data processing and analysis.
- SQLite – Historical campaign data storage.
- JSON – Structured decision outputs.
- Streamlit – Interactive dashboard.

Project Workflow

1. Read marketing requests from the input CSV file.
2. Load historical campaign information from SQLite databases.
3. Analyse campaign outcomes and relevant constraints.
4. Evaluate eligible advertising opportunities.
5. Generate budget allocation recommendations.
6. Save the processed results in "output.csv".
7. Display campaign results through the Streamlit dashboard.

Project Structure

CampaignAI-Agent/
│
├── app.py
├── main.py
├── requirements.txt
│
└── data/
    ├── marketing_requests.csv
    ├── output.csv
    └── .gitkeep

The historical SQLite databases are expected in the "dataset/" directory when running the agent locally.

Installation and Execution

1. Clone the repository

git clone YOUR_GITHUB_REPOSITORY_URL
cd CampaignAI-Agent

2. Install dependencies

pip install -r requirements.txt

3. Run the campaign agent

python main.py

4. Launch the dashboard

streamlit run app.py

Output

The agent generates campaign analysis results in:

"data/output.csv"

The output contains campaign allocation information, decision metrics, evidence references, and reasoning.

Future Improvements

- Integrate machine learning for predictive campaign analysis.
- Add natural-language explanations using an LLM.
- Improve interactive visualizations.
- Add more advanced campaign performance analytics.

Project Purpose

This project demonstrates practical data analysis, database integration, automated decision-making, and budget optimization using Python.

Developed for: HackerRank Orchestrate – December 2026 Edition

Project: Are the Campaigns Working?
