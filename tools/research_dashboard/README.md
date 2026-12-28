# Local model comparison
Install the optional requirements in a separate virtual environment. From this
directory run `python -m unittest test_metrics` and
`streamlit run app.py --server.address 127.0.0.1`.

Upload a local UTF-8 CSV with date (YYYY-MM-DD), race_id, model, won and in_frame.
Each model must have at most one selection per race per date. Outcomes are 0, 1
or blank for unknown. Frame definition must be consistent across the export.
No database connection, scoring changes or production writes are made.

The chart is descriptive. For fair comparisons use the same races and date
cutoffs for each model. Validate exports against canonical predictions and results.
Do not upload private data to a shared instance.
