# Zippto night delivery analysis

**Finding:** since launch, a night order loses ₹21.52 while a day order contributes ₹97.17.

- Report: [report/Zippto_Night_Owl_report.pdf](report/Zippto_Night_Owl_report.pdf)
- Live dashboard: [Open the dashboard](https://zippto-night-owl-o2xpjxmiawi5ymnrarkajf.streamlit.app/)
- SQL (cleaning and all 12 answers): [sql/zippto_night_owl.sql](sql/zippto_night_owl.sql)
- Answer table: [zippto_night_owl_answers.xlsx](zippto_night_owl_answers.xlsx)

## Reproduce

The raw dataset is not included. Download and unzip it, then:

```
pip install -r requirements.txt scipy
python build_data.py path/to/dataset_folder
python experiment.py path/to/dataset_folder
python bonus.py
streamlit run app.py
```

`data/` holds order-level rows for the dashboard with customer IDs replaced by arbitrary numbers, plus experiment summaries.

## Ask the data

The chat tab needs an Anthropic API key to take typed questions. In Streamlit Community Cloud, add it under the app's Secrets:

```
ANTHROPIC_API_KEY = "your-key"
```

Never commit the key. Anyone who can open the app can spend it, so set a spend limit on the key. The app stops at 100 typed questions a day per running instance.
