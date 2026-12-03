# Egypt Data Job Radar

A local job tracker for Egypt and remote jobs open to candidates in Egypt. It prioritizes junior data engineering, analytics engineering, data analysis and BI. No automatic applications or authenticated job-site scraping.

- Collects public job-board and employer API results, filters them and saves deduplicated listings and application statuses to SQLite.
- Imports supported job alert emails from local EML files without visiting portal links. Mail and Telegram integrations are optional.
- Supports Jooble Egypt with a separate API key. The Windows setup helper keeps the key out of the terminal display and Git.
- Offers a Windows Excel snapshot, source health and rotating local backups. Optional Google Sheets export is configured separately.

## Start without credentials

Requires Python 3.10 or newer. On Windows, replace python3 with py -3 in these commands.

    python3 agent.py scan --dry-run
    python3 agent.py scan
    python3 agent.py list
    python3 agent.py export jobs.csv
    python3 -m unittest discover -s tests -v

For the expanded provider scan and optional Sheets writing on Linux, see [VPS setup](VPS-READY.md). Start with python3 radar_portable.py --check, then python3 radar_portable.py --scan-only. These commands don't deploy or provision anything.

On Windows, radar_hourly.py runs one pass for use with Task Scheduler. XLSX output needs Node and the @oai/artifact-tool package already available in a Node project; set RADAR_NODE_DEPS to that project directory and optionally RADAR_NODE to the node executable. CSV export doesn't need Node. With Excel configured, 06-update-application.cmd changes saved application status and refreshes the workbook.

## Jooble Egypt

Request a regional key at [Jooble Egypt REST API](https://eg.jooble.org/api/about). On Windows use 07-set-jooble-key.cmd for the hourly radar; alternatively supply RADAR_JOOBLE_API_KEY to the hourly or portable process. The core agent.py command also accepts JOOBLE_API_KEY from its environment. Do not commit keys, saved email, account credentials, workbooks, or your local data directory. All integrations are off unless explicitly configured. This project is independent and not affiliated with Jooble or the other data providers.
