# Smart Retail Analytics & AI Shopping Assistant – Project 01

EY internship capstone. Data pipeline: Olist e-commerce data → Databricks (Bronze → Silver → Gold) → Snowflake / Power BI → ML, RAG chatbot, AI agent, app.

## Folders
| Folder | What it is | Owner |
|---|---|---|
| `ingestion/` | Plant deliberate errors, generate stock data, load new data with load time / source / batch ID and a checkpoint | Person 1 |
| `stock_api/` | Small REST API that serves stock levels | Person 1 |
| `databricks/` | Notebooks: 00_config, 00_setup, 01_bronze, 02_silver, 03_gold, 04_quality | Person 2 (quality: Person 1) |
| `tests/` | Automated tests, run by GitHub Actions on every change | All |
| `docs/` | Data contract (Gold table columns), planted errors list, evidence | All |
| `Person1_Data_Ingestion_Colab.ipynb` | Colab notebook that runs all of Person 1's steps | Person 1 |

## How to run (summary)
1. Colab notebook: install, create files, download Olist (Kaggle), plant errors, generate stock data, start stock API, load batch 1 (to end of 2017) and batch 2 (2018).
2. Upload each batch to the Databricks Volume `workspace.bronze.raw/landing/`.
3. Databricks: run 01_bronze → 02_silver → 03_gold → 04_quality (or the scheduled job `retail_pipeline`).
4. Final tables: `workspace.gold.*` (columns in `docs/data_contract.md`).

## Team rule
Never push straight to `main`. Create a branch, open a pull request, get one approval.

Big data files (`data/`, `landing/`, `logs/`) are not stored in Git.
