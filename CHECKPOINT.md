# IndiaOK

- Public repository [Kishanr7/indiaok](https://github.com/Kishanr7/indiaok), branch `main`. Keep hosting off. Kishan plans to choose a domain and use Cloudflare Pages later.
- Python 3.12 pipeline and Vite + TypeScript site. On this Windows workspace, use `.venv\Scripts\python.exe -m indiaok.run` to refresh and `npm run dev` for [localhost](http://127.0.0.1:5173/). The environment uses a project-local Python runtime under `.tools`.
- Preserve `indiaok.sqlite3` locally. It contains audit history and is ignored by Git. Run tests with `.venv\Scripts\python.exe -m pytest -q`, `.venv\Scripts\ruff.exe check .` and `npm test`. Build with `npm run build`.
- GitHub Actions tests pushes. Scheduled and manual runs also refresh and save the site artifact. No deployment step. AWS packaging is available but the stack has not been deployed.
- The Dec 13, 2026 local refresh checked 52 employers, 10,069 unique postings, 165 matching titles and four recent eligible jobs with zero feed failures. Counts will change.
- IndiaOK remains the working name. No domain was registered for this project.
