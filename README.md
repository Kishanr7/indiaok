# IndiaOK

Remote job boards mix in roles restricted to US or EU residents, keep old listings online and put useful filters behind paywalls. IndiaOK helps people living in India find recent, open remote data jobs for free. Every result quotes the employer's location field or the line explaining who can apply.

> Screenshot placeholder — IndiaOK job index and filters.

## Run the index

From the repository root, use Python 3.12 in a virtual environment.

```sh
python -m pip install -e ".[dev]"
python scripts/verify_companies.py
python -m indiaok.run
python -m pytest
ruff check .
```

The public snapshot goes to `site/data/`. The private local audit history is in `indiaok.sqlite3`. Keep this file between runs. Names and logos belong to their respective owners. The code is available under the [MIT license](LICENSE).
