# College football data for ScottyPBets

Standings, schedules and results for every FBS and FCS team, collected from ESPN's
public data feeds every 3 hours and published with GitHub Pages. The pages on
scottypbets.com read these files.

| Path | What it is |
|---|---|
| `scraper/espn.py` | The collector. Plain Python, no extra packages. |
| `.github/workflows/update.yml` | The schedule: runs the collector every 3 hours. |
| `docs/data/standings.json` | Every conference table, FBS and FCS. |
| `docs/data/teams.json` | A short list of all teams. |
| `docs/data/teams/<id>.json` | One team: record and full schedule with results. Team ids are ESPN's. |

Run it by hand: **Actions → Update standings → Run workflow**.

Data source: ESPN. Check ESPN's terms of use before using the data commercially.
