# Radar migration staging (local only)

Deploy only to a server you control and only after you have reviewed its settings.

Once deployment is explicitly approved:
1. Take a fresh online SQLite backup with radar_quality.backup() from Windows and validate quick_check, job count, and application status count.
2. Transfer only agent.py, post_alerts.py, radar_quality.py, radar_api.py, radar_portals.py, radar_portable.py, config.json, and that fresh SQLite snapshot. Never transfer the Companion .env, saved chat, API keys, or unrelated files.
3. On Ubuntu use Python 3.10+ with a private virtualenv and install gspread 6.x only if enabling Sheets. Restore the database to data/jobs.sqlite3 and run radar_portable.py --check, then --scan-only. No root privileges are needed for the program itself.
4. Enable Sheets API and authorize a dedicated Google service account on one private spreadsheet (Editor on that sheet only). Keep its credential outside the project, mode 0600. Provide RADAR_GOOGLE_CREDENTIALS and RADAR_GOOGLE_SHEET_ID to the process. Do not send credential JSON or secrets in chat or store them in Git. Perform a manual --sync-only and verify rows and existing application status values.
5. Only after the private sheet and Linux scan both pass, configure hourly cron or a persistent systemd timer under the approved server account. Retry on failure without disabling the Windows safety net. Disable the Windows schedule only after the first verified recurring server run. Keep local Excel and DB as fallback. Do not modify unrelated server workloads.

Private-sheet credentials: https://developers.google.com/workspace/guides/create-credentials
Raw value writes: https://developers.google.com/workspace/sheets/api/guides/values