# Timetable Planner

Builds every clash-free weekly timetable from a list of options. Use it for lessons, shifts,
appointments, a conference, or any university's courses. You list the options, block the hours you
can't make and lock in what you've decided. The planner enumerates every combination with Google
OR-Tools CP-SAT and ranks the results by number of days, gaps, or preferred options.

The Fall 2026 timetable of IBA Karachi is built in as a ready-made university example.

**Live demo:** <https://ai-scheduler-yp02.onrender.com> (free hosting: the first load can take ~30 s while it wakes up)

> **AI disclosure.** AI assistants (Claude, by Anthropic) wrote or heavily refactored large parts
> of this project, then the author reviewed it. That covers the CP-SAT model, the Flask routes,
> the HTMX/Tailwind interface, the data extraction script, the tests and this README. The
> project's idea, curriculum data choices and testing were directed by the author, and every
> AI-written change was read and run before it was committed. Treat it as a portfolio project,
> not as official university software.

> **Data disclaimer.** The IBA section data comes from the published Fall 2026 timetable workbook
> (`data/Fall Schedule 2026.xlsx`). Sections can move or close, so always confirm on the official
> portal before you register. The calendar export assumes the term runs from 24 Aug to 12 Dec 2026
> (UTC+5). Change `term` in `config.json` if the academic calendar says otherwise.

## Your own plan

1. **Start your own plan**, or load one of the examples.
2. **Add activities and options** in the form, or import a CSV (below). The planner picks exactly
   one option per activity. An option with several weekly meetings is several rows with the same
   activity and option name.
3. **Set the days, hours, dates and UTC offset.** The grid widens to fit anything outside it.
4. **Block busy hours, lock options, find timetables and export**, as in the university example.

```csv
activity,option,day,start,end,place
Gym,Mornings,Mon,07:00,08:00,City Gym
Gym,Mornings,Wed,07:00,08:00,City Gym
Gym,Evenings,Tue,18:00,19:00,City Gym
Piano lesson,Wednesday,Wed,17:00,18:00,Music school
```

`option` and `place` may be empty. Times are 24-hour, in 5-minute steps. A plan holds up to 400
rows. It lives in the visitor's server-side session only, so download the CSV to keep it.

All activities share one calendar, so no two can overlap. It does not model several people or
rooms working at the same time, and nothing can run past midnight. The calendar export uses one
fixed UTC offset, so it doesn't follow daylight-saving changes.

## University example

1. **Choose a program and semester**, for example `BSCS - 7`. This sets the core courses and how
   many electives you need.
2. **Block busy hours.** Click cells in the weekly grid. Any section meeting in a blocked hour is
   ruled out.
3. **Pick core sections, electives and NS electives**, or pick none. Picked sections are locked
   in. Courses you leave open get whichever section fits. The large NS-elective pool is searchable.
4. **Find timetables.** Results can be filtered by days on campus and ranked by fewest days, fewest
   gaps, or a ranked list of preferred instructors. If no complete timetable exists, the planner
   shows the ones that drop the fewest courses and lists what's missing.
5. **Export** one timetable as an `.ics` calendar file, or export one or all of them as CSV.

## How the solver works

Each required course becomes a CP-SAT variable whose domain is that course's open sections. The
constraints are:

- no two chosen sections overlap in time;
- the same subject is never taken twice;
- interchangeable elective slots are symmetry-broken, so a timetable never appears twice in a
  different order.

The solver enumerates all solutions, capped at 500. If none exist and partial timetables are
allowed, it maximises the number of placed courses and enumerates every solution of that size.
`tools/verify_solver.py` holds headless regression checks for the solver and the ranking.

## Stack

- Python 3.11, Flask 3, Flask-Session, Flask-Limiter
- Google OR-Tools CP-SAT
- Jinja templates, Tailwind (Play CDN) and HTMX 1.9 for partial page swaps. No build step.
- Gunicorn on Render's free tier

## Run locally

```bash
pip install -r requirements.txt
python app.py            # http://localhost:5000
python tools/verify_solver.py
python tools/verify_plans.py
```

## Deploy (Render)

`render.yaml` defines a single free web service (one Gunicorn worker, four threads). Create a
Blueprint from the repo and set:

| Variable      | Purpose                                                                |
|---------------|------------------------------------------------------------------------|
| `SECRET_KEY`  | Session signing. Render generates it.                                  |
| `ADMIN_TOKEN` | Enables `/admin?token=…`. Without it, the admin page returns 404.      |

Free instances sleep when idle, so the first request after a while takes ~30 s. The disk is
ephemeral: edits made on `/admin` are lost on redeploy. Change the JSON files in the repo instead.

## Data files

| File                       | Contents                                                   |
|----------------------------|------------------------------------------------------------|
| `program_core.json`        | Core-course sections, tagged by program and semester       |
| `electives.json`           | General-elective sections                                  |
| `ns_electives.json`        | NS-elective sections                                       |
| `program_requirements.json`| Core and elective counts per program                       |
| `config.json`              | Days, time slots and term dates                            |
| `data/`                    | Source timetable workbook                                  |
| `archive/`                 | Older data files that the app no longer reads              |

`tools/extract_fall2026.py` regenerates the course JSON from the workbook.

## Project layout

- `plans.py`: custom plans: validation, CSV, grid and examples
- `app.py`: Flask routes, the wizard, result ranking and exports
- `cpsat_solver.py`: the CP-SAT model and solution enumeration
- `templates/`: `base.html` layout, home, custom plan, program choice, planner, results and admin pages
- `tools/`: data extraction, solver checks and custom-plan checks

## License

MIT
