# Job Market Intelligence

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Selenium-Data%20Collection-43B02A?logo=selenium&logoColor=white" alt="Selenium">
  <img src="https://img.shields.io/badge/pandas-Data%20Analysis-150458?logo=pandas&logoColor=white" alt="pandas">
  <img src="https://img.shields.io/badge/PostgreSQL-Storage-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Power%20BI-Dashboard-F2C811?logo=powerbi&logoColor=black" alt="Power BI">
  <img src="https://img.shields.io/badge/scikit--learn-Machine%20Learning-F7931E?logo=scikitlearn&logoColor=white" alt="scikit-learn">
  <img src="https://img.shields.io/badge/XGBoost-Salary%20Prediction-EB5B2D" alt="XGBoost">
  <a href="https://github.com/MateuszWojno/job_market_intelligence/actions/workflows/tests.yml"><img src="https://github.com/MateuszWojno/job_market_intelligence/actions/workflows/tests.yml/badge.svg?branch=main" alt="tests"></a>
</p>

End-to-end analysis of the Polish IT job market based on offers collected from
No Fluff Jobs. The project covers data collection, validation, cleaning,
storage in PostgreSQL, exploratory analysis, a Power BI report and
machine-learning-based salary prediction.

Data collection started with a **3,360-offer snapshot in August 2026** and has
continued weekly since then; the cleaned PostgreSQL table currently holds
**over 8,500 IT offers**.

Unlike projects built from a ready-made dataset, this repository includes the
complete path from changing web pages and inconsistent source values to
reproducible analytical results.

## 🚀 Project highlights

- Custom Selenium scraper covering 22 IT job categories, with browser restarts
  after lost sessions.
- Scheduled weekly collection on Windows with checkpoints, logs, run summaries
  and atomic CSV writes.
- Detection of expired, blocked and otherwise invalid offer pages.
- Pydantic validation of every scraped record before it is saved.
- Salary normalization across PLN, EUR and USD and hourly, daily, monthly and
  yearly periods.
- Data-quality flags that preserve questionable source records while excluding
  them from inappropriate comparisons.
- PostgreSQL storage with upserts, normalized contract types and a view used by
  the Power BI report.
- Exploratory analysis of experience, salaries, companies, locations,
  workplace models, contracts and technologies.
- Salary model evaluated with grouped cross-validation and on **later
  collections it has never seen**, compared with a median baseline.
- **230 automated tests** that run without network access.

## 🔄 Analytical workflow

```mermaid
flowchart LR
    A[No Fluff Jobs] --> B[URL collection]
    B --> C[Selenium scraper]
    C --> D[Raw CSV]
    D --> E[Validation and preparation]
    E --> F[(PostgreSQL)]
    F --> G[Exploratory analysis]
    F --> H[Power BI report]
    F --> I[Salary prediction]
```

The notebooks should be read in this order:

1. [`data_collection.ipynb`](notebooks/data_collection.ipynb) — collects URLs,
   scrapes offers and validates the raw dataset.
2. [`data_preparation.ipynb`](notebooks/data_preparation.ipynb) — cleans and
   standardizes the records and upserts them into PostgreSQL. The same steps
   are available as plain functions in
   [`src/nfj/transform.py`](src/nfj/transform.py).
3. [`eda_august_2026.ipynb`](notebooks/eda_august_2026.ipynb) — analysis of the
   original August 2026 snapshot; the key findings below come from it.
4. [`eda.ipynb`](notebooks/eda.ipynb) — the same questions on the cumulative
   PostgreSQL table, updated as new collections arrive.
5. [`Modeling.ipynb`](notebooks/Modeling.ipynb) — builds and evaluates monthly
   salary regression models.

Charts are saved as static images in the notebooks, so they are visible
directly on GitHub.

## 📊 Key findings (August 2026 snapshot)

- Senior and Mid positions jointly represent **90.6%** of offers, while Junior
  positions account for only **4.2%**.
- Hybrid work is the most common workplace model at **56.0%**, followed by
  Remote at **35.1%**.
- B2B is the only reported contract option in **67.1%** of offers; contract
  information is missing for **22.9%**.
- Recruitment activity is concentrated: the 10 most active companies account
  for **37.2%** of offers.
- The median standardized monthly salary midpoint is approximately
  **PLN 24,360**.
- Median salary rises from **PLN 13,225** for Junior roles to **PLN 30,240**
  for Expert roles.
- Warsaw and Kraków dominate city-based recruitment. Kraków has the highest
  median salary among sufficiently represented cities at **PLN 26,250**.
- Python, SQL and Java are the most frequently identified technologies.
- Architecture and ERP are among the highest-paying sufficiently represented
  categories, including after controlling the comparison for Senior roles.

The snapshot was collected between **24 and 26 August 2026**. Detailed
definitions, denominators and caveats are available in
[`eda_august_2026.ipynb`](notebooks/eda_august_2026.ipynb).

> **Experience level correction (December 2026).** The scraper used to read the
> level from the whole offer page, so a phrase such as "mentor junior engineers"
> could label an architect as Junior. The level is now read only from the offer
> header, and older offers whose title contradicts it are corrected during
> preparation. On the cumulative data from 19 December 2026 the Junior median
> is **PLN 10,500** (148 offers), so the August Junior figure above is likely
> overstated.

## 📈 Power BI report

The Power BI report reads the cleaned offers from PostgreSQL and covers all
collections since August 2026. Every page can be filtered by collection date,
category, experience level and work arrangement.

**Job market overview:** number of offers and companies, median salary,
salary coverage, and offers by experience level, work arrangement, category
and company.

![Job market overview](assets/powerbi/screenshots/overview.png)

**Salary analysis:** median, 25th and 75th percentile of the monthly salary
midpoint, the salary distribution, and salaries by experience level, category
and contract type.

![Salary analysis](assets/powerbi/screenshots/salaries.png)

**Skills and technologies:** the most required skills, how often each skill
appears at every experience level, and skill demand compared with the median
salary.

![Skills and technologies](assets/powerbi/screenshots/skills.png)

The report file is [`powerbi/Job Market Intelligence.pbix`](powerbi/Job%20Market%20Intelligence.pbix).
Screenshots show data collected between 24 August and 7 December 2026.

## 🤖 Machine learning

### Objective

Predict the midpoint of an advertised monthly salary range in PLN using job
attributes available in the offer. Only offers passing the salary quality
filter are used for regression.

The structured features include:

- experience level and minimum required years,
- job category,
- contract type,
- workplace model,
- job location,
- company-size segment.

The final feature set additionally contains binary indicators for 20 frequent
technologies and TF-IDF features extracted from job titles. Salary source
columns are excluded to prevent target leakage.

### Evaluation design

- **Development data:** 2,296 offers from August 2026. Models are compared with
  grouped five-fold cross-validation, so near-identical offers never appear in
  both the training and the validation fold.
- **Later evaluation:** 2,436 offers retrieved between 24 October and
  28 November 2026. Offers whose content already appeared in August (66) are
  excluded. The model is trained only on August data and then scored on these
  later offers, which imitates using it on the future market.

### Model comparison (grouped CV on August data)

| Model | CV MAE (PLN) | CV RMSE (PLN) | CV R² |
|---|---:|---:|---:|
| XGBoost | 3,965 | 5,310 | 0.47 |
| Random Forest | 4,183 | 5,633 | 0.41 |
| Linear Regression | 4,337 | 5,830 | 0.37 |
| KNN Regression | 4,512 | 6,080 | 0.31 |
| Decision Tree | 4,629 | 6,189 | 0.28 |
| Median baseline | 5,590 | 7,333 | 0.00 |

Adding technology indicators lowered the XGBoost CV MAE to **PLN 3,890**
(R² 0.49), and adding job-title terms to **PLN 3,859** (R² 0.50).
Randomized hyperparameter search selected the final configuration.

### Result on later collections

| Model | MAE (PLN) | RMSE (PLN) | R² | MAE / median salary |
|---|---:|---:|---:|---:|
| Tuned XGBoost + skills + title | 3,787 | 5,103 | 0.44 | 16.0% |
| Median baseline (fixed in August) | 5,150 | 6,837 | 0.00 | 21.7% |

The model reduces the baseline error by about a quarter on offers collected
months after training. It still regresses toward the middle of the
distribution: unusually low salaries tend to be overestimated and unusually
high salaries tend to be underestimated. This limitation is investigated in
the notebook rather than hidden.

### Model versions and monitoring

1. Start PostgreSQL and complete the preparation notebook.
2. For a new model version, set `RUN_TRAINING = True` in `Modeling.ipynb` and
   choose a new `MODEL_VERSION`; existing versions are never overwritten.
3. For later monitoring, set `RUN_TRAINING = False`, select a saved version and
   set the evaluation date bounds. No model is fitted in this mode.

Models, metadata and evaluation manifests are stored locally in
`artifacts/modeling/` (ignored by Git). They contain the technology mapping,
training IDs and content fingerprints, a training-data hash, library versions
and the fitted preprocessing. Load only trusted joblib artifacts and keep the
same library versions for evaluation.

Retrieval dates are not publication dates, and edited repostings may remain in
the later evaluation set. Repeated monitoring windows are not independent
tests: after tuning based on their results, reserve newer collections for a
fresh assessment.

## 🗂️ Repository structure

```text
job_market_intelligence/
├── notebooks/
│   ├── data_collection.ipynb
│   ├── data_preparation.ipynb
│   ├── eda_august_2026.ipynb
│   ├── eda.ipynb
│   └── Modeling.ipynb
├── src/nfj/
│   ├── models.py            # Pydantic schema of a scraped offer
│   ├── transform.py         # cleaning steps used by data_preparation
│   ├── db.py                # PostgreSQL connection settings from .env
│   ├── load.py              # saves offers and rebuilds skill/contract tables
│   ├── pipeline.py          # scraping loop and browser session
│   ├── job_scraper.py
│   ├── refresh.py
│   ├── storage.py
│   ├── urls.py
│   ├── driver.py
│   ├── config.py
│   ├── utils.py
│   └── *_parser.py          # salary, experience, company, location, ...
├── tools/
│   ├── collect_weekly.py            # scheduled collection entry point
│   ├── register_weekly_collection.ps1
│   └── run_preparation.py           # runs the preparation notebook
├── sql/
│   └── create_jobs_table.sql        # PostgreSQL tables and view
├── config/                  # categories, aliases, exchange rates, skills
├── powerbi/                 # Power BI report
├── assets/powerbi/          # report icons and screenshots
├── tests/
├── data/                    # generated locally, excluded from Git
├── compose.yaml             # PostgreSQL in Docker
├── pyproject.toml           # package, ruff and pytest settings
├── requirements.txt
├── .env.example             # template for the local .env file
└── LICENSE
```

`parsers.py` and `scraper.py` are small compatibility facades preserving the
original public imports after the implementation was divided into focused
modules.

## ⚙️ Installation

Python 3.10 or newer is recommended.

```bash
git clone https://github.com/MateuszWojno/job_market_intelligence.git
cd job_market_intelligence

python -m venv .venv
```

Activate the environment:

```bash
# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

Install dependencies and the project itself in editable mode, so `import nfj`
works in notebooks, scripts and tests:

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

Start PostgreSQL (requires Docker). First copy
[`.env.example`](.env.example) to `.env` and set your own `POSTGRES_PASSWORD`;
`.env` is excluded from Git:

```bash
cp .env.example .env
docker compose up -d
```

## ▶️ Usage

Start JupyterLab from the repository root:

```bash
jupyter lab
```

The data files are intentionally excluded from version control. To reproduce
the project from source:

1. Open `notebooks/data_collection.ipynb`.
2. Set the relevant execution flag to `True`:
   - `RUN_URL_COLLECTION`,
   - `RUN_SCRAPING`,
   - `RUN_SALARY_PERIOD_REFRESH`,
   - `RUN_SELECTED_REFRESH`.
3. Run only the collection operations that are required. Network operations
   are disabled by default.
4. Run `data_preparation.ipynb` to clean the data and load it into PostgreSQL.
5. Run the EDA notebooks and `Modeling.ipynb`, or open the Power BI report.

The scraper requires Chrome or another Selenium-compatible local browser.
Collection should be performed responsibly and with an appropriate delay.

## 📅 Weekly collection on Windows

`tools/collect_weekly.py` runs URL collection and incremental scraping without
Jupyter, with at least a three-second delay between requests. It keeps old
offers and adds previously unseen URLs to `data/raw/nofluff_it_jobs.csv`.
After a complete collection it runs the preparation notebook and the
PostgreSQL upsert; after a partial one it skips this step. Use
`--collection-only` to update only the raw CSV and `--headed` to show Chrome.
It does not retrain models or refresh Power BI.

Register the task once in PowerShell, using the Python environment that has
this project's requirements installed (adjust the interpreter path):

```powershell
.\tools\register_weekly_collection.ps1 -PythonPath 'G:\pandas\.venv\Scripts\python.exe' -Day Saturday -Time '08:00'
```

The task runs under your logged-in Windows account, without administrator
rights or a stored password. The PC must be on and awake, with Chrome, internet
access and the project available. `StartWhenAvailable` lets Windows start a
missed trigger later; it does not wake a powered-off computer. A running
instance is not duplicated, and the execution limit is 12 hours. Do not run
notebook scraping while the scheduled collector is running.

Each run writes `summary.json`, logs, discovered URLs and category statistics
under `artifacts/collection/runs/`. The previous raw CSV is backed up as
`artifacts/collection/jobs_before_latest_run.csv`. Valid new records are
published atomically; failed validation leaves the working CSV unchanged.

Exit codes: 0 = complete, 1 = failure, 2 = partial collection (some discovered
URLs have no record), 3 = another collector holds the lock. A partial run keeps
the valid new offers. Inspect the task with:

```powershell
Get-ScheduledTaskInfo -TaskName 'JobMarketIntelligence-WeeklyCollection'
```

## ✅ Tests and code quality

All 230 tests run without network access or a database:

```bash
pytest -q
```

GitHub Actions runs ruff and the full test suite on every push and pull
request ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)); the
badge at the top shows the latest result on `main`.

The suite covers the parsers, the Pydantic offer schema, the cleaning steps,
storage, refresh operations, browser restarts, weekly collection and pipeline
error handling.

The code uses type hints and Pydantic validation and is formatted and linted
with [ruff](https://docs.astral.sh/ruff/) (settings in `pyproject.toml`):

```bash
ruff format src tests tools
ruff check src tests tools
```

## 🧹 Data-quality approach

- Every scraped record is validated against a Pydantic schema before saving.
- Raw source values are retained unless a deterministic correction is
  available.
- Salary normalization and salary analysis use separate eligibility flags.
- Implausible normalized salaries remain in the cleaned dataset but are
  excluded from salary comparisons and modeling.
- Expired offers and invalid pages are detected during collection and
  validation.
- Duplicate job URLs and identifiers are checked before analysis.
- Currency conversion uses documented fixed NBP rates (in
  `config/preparation.json`) to preserve reproducibility.

## ⚠️ Limitations

- The data comes from one portal.
- Retrieval dates are not publication dates, so time trends are approximate.
- Salary disclosure is not random, so salary modeling may be affected by
  selection bias.
- B2B and employment-contract amounts are not economically equivalent because
  taxation, benefits and paid leave differ.
- Employer-provided categories and experience labels can be incomplete or
  inconsistent with job titles. Levels contradicted by the title are corrected
  during preparation, but offers without a clear level remain unlabeled.
- The salary model identifies associations, not causal relationships, and is
  not an estimate of an individual candidate's market value.

## 🛣️ Possible extensions

- Question answering over job offers with retrieval-augmented generation
  (pgvector in the existing PostgreSQL database).
- Salary-transparency classification using all collected offers.
- One cumulative EDA notebook instead of separate August and cumulative ones.

## 📄 License

The code is released under the [MIT License](LICENSE). Collected job offer data
is not part of the repository.

## 👤 Author

**Mateusz Wojno**

[GitHub](https://github.com/MateuszWojno)
