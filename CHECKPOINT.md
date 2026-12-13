# IndiaOK

- Public repository [Kishanr7/indiaok](https://github.com/Kishanr7/indiaok), branch `main`. Keep hosting off. Kishan plans to choose a domain and use Cloudflare Pages later.
- Python 3.12 pipeline and Vite + TypeScript site. On this Windows workspace, use `.venv\Scripts\python.exe -m indiaok.run` to refresh and `npm run dev` for [localhost](http://127.0.0.1:5173/). The environment uses a project-local Python runtime under `.tools`.
- Preserve `indiaok.sqlite3` locally. It contains audit history and is ignored by Git. Run tests with `.venv\Scripts\python.exe -m pytest -q`, `.venv\Scripts\ruff.exe check .` and `npm test`. Build with `npm run build`.
- GitHub Actions tests pushes. Scheduled and manual runs also refresh and save the site artifact. No deployment step. AWS packaging is available but the stack has not been deployed.
- The Dec 13, 2026 refresh checked 177 employers across 13 systems with no failures. Of 17,209 unique postings, 652 matched role rules and 172 were recent. The main list shows 27 eligible jobs. 139 were excluded and 6 are in the opt-in Unclear filter.
- Local history began Dec 13. Use distinct employer posting months to find repeat India data openings. Forbes Advisor and Blend are two new examples. Manatal provides a creation-date filter but omits dates per job.
- Jobs and unclear listings have separate JSON feeds. History counts other distinct postings from earlier runs, including closed and non-data roles. In Unclear, companies with previous India openings appear first. JazzHR lacks a published date so cards use first seen.
- The UI uses locally bundled Inter, removable filters, a desktop sidebar and a mobile filter sheet. Use the original employer field or statement for eligibility evidence.
- IndiaOK remains the working name. No domain was registered for this project.
