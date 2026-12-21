# DK dashboard data (sample)

These JSON files are the answers of Genus_dk's (Installer Pulse) own API, saved once so the DK dashboard
modules in this app have data before they are connected to the live database. Everything in them is
**synthetic demo data** from Genus_dk's seed: 3 projects, 8 states, 25 circles, about 500 technicians and
62 days of daily rows. The names are fictional.

| Files | Page in this app | Genus_dk API |
|---|---|---|
| `centre.json` | Performance › Command centre | `/api/cc/centre` |
| `view/<period>/india.json`, `view/<period>/<state>.json`, `view/<period>/<state>/<circle>.json` | Performance › Overview | `/api/cc/view?period=&state=&circle=` |
| `briefing.json` | Performance › Briefing | `/api/cc/briefing` |
| `scoreboard/<period>.json` | Performance › Scoreboard | `/api/cc/scoreboard?period=` |
| `scorecards/<role>.json` | Performance › Scorecards | `/api/cc/scorecards?role=` |
| `league/<role>.json` | Performance › League | `/api/cc/league?role=` |
| `kpi-tree/<period>.json` | Performance › KPI tree | `/api/cc/kpi-tree?period=` |
| `year*.json`, `year-annual/<project>.json` | Plan › Year | `/api/cc/year`, `/api/cc/year/annual?project=` |
| `plan/<project>-<month>.json` | Plan › Month plan | `/api/cc/plan?project=&month=` |
| `forward.json` | Plan › Next week | `/api/cc/forward` |
| `hindrances*.json` | Action tracker › Hindrances | `/api/cc/hindrances` |
| `work.json`, `actions.json` | Action tracker › Work queue | `/api/cc/work`, `/api/cc/actions` |
| `team.json`, `people.json` | My team | `/api/cc/team`, `/api/cc/people` |
| `quests.json`, `wall.json`, `recognition.json`, `points.json`, `practices.json` | Engagement | same names |
| `figures*.json`, `money*.json`, `scoring.json`, `close-status.json` | Month end | same names |

The other files are kept for the next pages.

**Refresh** from a running Genus_dk: `Frontend\scripts\dk-export\refresh.ps1 -DkDir <path to Genus_dk\installer-pulse>`.

**Move to live data**: serve the same shapes from the backend and set `VITE_DK_DATA_URL` in `Frontend/.env`
(see `src/dk/data/dkData.js`). The pages do not change.
