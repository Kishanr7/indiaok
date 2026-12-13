# IndiaOK

Remote job boards mix in roles restricted to US or EU residents, keep old listings online for months and put useful filters behind paywalls. IndiaOK lists remote data engineering, analyst, data science and BI roles open to people living in India. It’s free to use. Every result quotes the employer’s location field or the sentence explaining who can apply.

> Screenshot placeholder — IndiaOK job index with eligibility evidence and filters.

## Quickstart

Use Python 3.12 and Node.js 22 with npm. In the repository root, create and activate a virtual environment.

```sh
python -m venv .venv
source .venv/bin/activate
```

In PowerShell use `.\.venv\Scripts\Activate.ps1` for activation. With Make, run `make setup`, `make test`, `make run` and `make build`. The equivalent commands are below.

```sh
python -m pip install -e ".[dev]"
npm ci
python -m ruff check .
python -m pytest -q
npm test
python -m indiaok.run
npm run build
npm run dev
```

Open [the local index](http://127.0.0.1:5173/). For a quick preview of the checked-in snapshot, just run `npm ci` and `npm run dev`. Vite builds the static site in `dist/`. Use `npm run preview` to serve that build.

## Add a company

Find the employer’s actual public board identifier. Add one entry to [companies.yaml](companies.yaml), then run `python scripts/verify_companies.py`. This example is already included.

```yaml
- {name: GitLab, ats: greenhouse, slug: gitlab}
```

The verifier reports the posting count per board, flags empty boards for review and exits nonzero on a failure. Check that the returned listings belong to the employer before submitting a change. Add fixtures under `tests/fixtures/` for new adapters.

| Source | Employer identifier |
| --- | --- |
| [Greenhouse](https://developers.greenhouse.io/job-board.html) | Public board token |
| [Lever](https://github.com/lever/postings-api) | Site name on jobs.lever.co (`lever`) or jobs.eu.lever.co (`lever_eu`) |
| [Ashby](https://developers.ashbyhq.com/docs/public-job-posting-api) | Job board name |
| [Workable](https://help.workable.com/hc/en-us/articles/115012771647-Using-the-Workable-API-to-create-a-careers-page) | Public account subdomain |
| [SmartRecruiters](https://developers.smartrecruiters.com/reference/v1listpostings) | Company identifier, preserving case |
| [Pinpoint](https://help.pinpoint.support/en/articles/5878344-how-to-list-pinpoint-jobs-on-any-website) | Subdomain before .pinpointhq.com |
| [Recruitee](https://support.recruitee.com/en/articles/8213076-faq-api) | Subdomain before .recruitee.com |
| [Personio](https://developer.personio.de/v1.0/reference/get_xml) | Subdomain before .jobs.personio.de |
| [JazzHR XML export](https://app.jazz.co/feeds/export/jobs/fusemachines) | Company identifier in the public export URL |
| [Teamtailor RSS](https://support.teamtailor.com/en/articles/11171756-rss-feed-how-to-guide) | Subdomain before .teamtailor.com |
| [Breezy HR](https://solvative.breezy.hr/json?verbose=true) | Subdomain before .breezy.hr |
| [Rippling](https://api.rippling.com/platform/api/ats/v1/board/forbes-advisor/jobs) | Board name before /jobs on ats.rippling.com |
| [Manatal](https://developers.manatal.com/reference/career-page_jobs_list) | Employer slug immediately after careers-page.com/ |

All thirteen systems offer public employer feeds. No account or API key is required for these endpoints. SmartRecruiters requests only public remote postings in India, then loads their details. An authorized [SmartRecruiters API key](https://developers.smartrecruiters.com/docs/authentication-api-key) can optionally be supplied through `SMARTRECRUITERS_API_KEY` in the Python process. Never put it in the site or Git. Workable repeats a posting per country, so its adapter groups matching shortcodes before classification. Pinpoint publishes workplace details in JSON and dates via RSS. We join them by job ID and flag incomplete feeds rather than assuming an old opening is new. Recruitee and Personio use employer XML feeds.

Breezy’s remote flag also covers hybrid listings. We check the work arrangement for each location separately. Rippling can list one job under several cities. We fetch a single detail record per ID for India, regional and unspecified remote locations. Manatal’s public feed omits publication dates. We request only jobs created in the past 30 days and show the first observation date.

The [StoreSignal ATS job boards directory](https://github.com/storesignalhq/ats-job-boards) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) helped identify some employer slugs. We selected a subset and checked the feeds directly. Job content comes from the employer boards.

## Eligibility and limits

[Title rules](titles.yaml) are case-insensitive. The four role filters can overlap. A listing tagged for both analysts and engineers appears once in the combined results. The rules require a matching role in the description for ambiguous titles such as “Data Specialist”. Product and insights analysts need SQL plus an analytics method or BI tool in the description. Software Engineer, Data and specialist titles such as Snowflake Engineer require data engineering evidence in the description, such as ETL or pipeline work. Exclusions win. The [classifier](indiaok/eligibility.py) looks for a remote-work signal in the posting or a structured field, checks explicit restrictions, and records a literal excerpt of up to 200 characters from the visible text.

| Result | Meaning |
| --- | --- |
| `india_ok` | India or a recognized Indian city is named. |
| `region_ok` | Worldwide, APAC, anywhere or similar wording may include India. Confirm payroll and time zone limits. |
| `unclear` | Shown only when you choose Unclear. Remote work from India is unconfirmed. |
| `excluded` | An incompatible location, work authorization or office requirement was found. Hidden. |

“India” alone can be the employer’s location value paired with a separate remote flag. Company offices and customer locations are poor evidence of hiring eligibility. Rules can miss exceptions, and fresh listings can close between checks. The employer makes the final decision.

## Freshness and audit

`python -m indiaok.run` updates `indiaok.sqlite3` by source, company slug and posting ID. Preserve this file between runs. All postings, including non-data and rejected ones, retain first and last sighting times. A successful feed closes missing roles. A failed board is hidden for that run without changing its history. Network calls use timeouts, pauses and bounded retries with backoff.

Public jobs must be open, first seen within 30 days, unexpired and posted within 30 days when the publication date is known. Lever, Personio and Rippling supply a creation timestamp. For other boards we use the publication date when present. A missing date falls back to first seen. JazzHR exports lack posting dates. If the job ID contains an older creation stamp, we conservatively hide that job. The feed build time and ID are never displayed as the posting date. Edits never reset the clock. “New today” uses Indian Standard Time.

- `site/data/jobs.json` contains only eligible cards, with skills, history and short employer excerpts.
- `site/data/unclear.json` contains the separate opt-in list. These jobs never contribute to the eligible count or “new today”.
- `site/data/meta.json` records UTC run time, board counts, failures, unique postings, title matches, eligibility totals and displayed jobs. For a breakdown after the date checks, `recent_data_jobs` equals `recent_excluded` + `recent_unclear` + `jobs_shown`.

## Hiring history

Each card’s `history` counts distinct postings from earlier runs on that employer board. It covers all titles, including closed roles, and omits the card itself. The latest stored eligibility label counts once per job ID. `latest_india_ok` is the last sighting of a role in that group. A company’s first successful run shows “No history yet”. Preserve the database to keep this signal.

In the Unclear filter, employers with past `india_ok` roles appear first, then the selected sort applies within each group. This is a lead to check with the employer. It never changes eligibility. Exclusions include many countries and office requirements, so they cannot establish a US-only hiring policy.

## Searching and tailoring

Choose one or more roles and seniority levels, plus the posting age and eligibility. Each role count reflects the other filter groups. Remove a filter above the results or use Clear all. Search company names, roles and skills, or select a skill on a card. Share the URL or copy a single job link. Saved and applied flags use this browser’s local storage. Closed jobs drop out of both views.

**Tailor résumé** compares pasted text against editable terms from the job. It surfaces matching lines and puts relevant bullets first within each contiguous list. It preserves the rest of the history. Check the editable draft, then download text or print to PDF. This is a keyword comparison. Confirm your qualifications before applying. Résumé text stays in the tab until the dialog closes. There is no upload, account or external AI service.

## Scheduling

Choose one scheduler for each index. Neither option publishes the site automatically.

### GitHub Actions

Enable Actions on the default branch of a public repository. [IndiaOK](.github/workflows/refresh.yml) runs tests and builds on pushes and pull requests. At minutes 13 and 43 of each hour UTC, or on **Run workflow**, it also restores SQLite, fetches listings, caches updated history and saves a static `indiaok-site` artifact for two days. Download it from the run page. The job has read-only repository permissions and leaves the checked-in sample unchanged.

The Actions cache can be evicted, which resets first-seen history. Scheduled jobs may be delayed, and [GitHub disables public schedules after 60 days of inactivity](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). Use the S3 option when durable state is required.

### AWS Lambda and EventBridge Scheduler

With AWS CLI credentials and the SAM CLI configured, run these commands only when you want to create AWS resources. AWS charges may apply.

```sh
python scripts/package_lambda.py
sam validate --template-file template.yaml
sam deploy --template-file template.yaml --guided --capabilities CAPABILITY_IAM
```

The [packager](scripts/package_lambda.py) builds a Linux x86-64 ZIP for Python 3.12. The runtime provides boto3. The [SAM template](template.yaml) creates a private S3 bucket, scoped role, Lambda and [30-minute EventBridge schedule](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-property-function-schedulev2.html). Use the stack’s FunctionName and Bucket outputs in the following commands.

```sh
aws lambda invoke --function-name FUNCTION_NAME --cli-read-timeout 920 result.json
aws s3 cp s3://BUCKET_NAME/data/ site/data/ --recursive
npm run build
```

Lambda restores and saves compressed history under `state/`. Only copy `data/` into the site. The bucket is retained if the stack is deleted. Avoid invoking another refresh while one is running.

## Cloudflare Pages

When ready to publish, use [Direct Upload](https://developers.cloudflare.com/pages/get-started/direct-upload/) with a fresh build. Extract the latest Actions artifact or run `python -m indiaok.run` and `npm run build` locally. Upload the folder containing `index.html`, `about/`, `assets/` and `data/`.

```sh
npx wrangler login
npx wrangler pages project create indiaok
npx wrangler pages deploy dist --project-name indiaok
```

Create the project once. Choose an available project name and use it consistently. For an extracted artifact, replace `dist` with the extracted directory. Each new snapshot needs an upload. With Git integration, use the repository root, `npm run build` and `dist`. Git builds use the committed JSON unless your build explicitly refreshes it.

## License

[MIT](LICENSE) © 2026 Kishanr7. The license covers the project code. Employers retain rights to their listings and trademarks.
