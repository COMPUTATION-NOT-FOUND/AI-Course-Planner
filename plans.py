"""
Custom plans: anything that has weekly options to choose between.

A plan is a plain dict kept in the visitor's session:

    {'name', 'days', 'start', 'end', 'slot', 'term_start', 'term_end', 'utc', 'rows'}

`rows` holds one entry per weekly meeting: activity, option, day, start, end, place. Rows that
share an activity and an option belong together and are always scheduled together. Every
activity gets exactly one of its options. No Flask in here, so it is easy to test.
"""

import csv
import io
from datetime import date, timedelta

WEEK = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
SLOT_LENGTHS = (15, 30, 60)
CSV_FIELDS = ['activity', 'option', 'day', 'start', 'end', 'place']
MAX_ROWS = 400
MAX_TEXT = 60
MAX_CSV_BYTES = 200 * 1024

SAMPLES = {
    'personal': ('My week', [
        'Gym,Mornings,Mon,07:00,08:00,City Gym', 'Gym,Mornings,Wed,07:00,08:00,City Gym',
        'Gym,Evenings,Tue,18:00,19:00,City Gym', 'Gym,Evenings,Thu,18:00,19:00,City Gym',
        'Piano lesson,Tuesday,Tue,17:30,18:30,Music school',
        'Piano lesson,Wednesday,Wed,17:00,18:00,Music school',
        'Physio,Early,Mon,07:30,08:15,Clinic', 'Physio,Late,Fri,16:00,16:45,Clinic',
        'Language class,Tue and Thu,Tue,19:00,20:00,Online',
        'Language class,Tue and Thu,Thu,19:00,20:00,Online',
        'Language class,Saturday,Sat,10:00,12:00,Library',
        'Groceries,Friday,Fri,18:00,19:00,', 'Groceries,Saturday,Sat,11:00,12:00,',
    ]),
    'volunteers': ('Community kitchen shifts', [
        'Asha,Lunch Mon + Wed,Mon,11:00,14:00,Kitchen', 'Asha,Lunch Mon + Wed,Wed,11:00,14:00,Kitchen',
        'Asha,Dinner Thu,Thu,17:00,20:00,Kitchen',
        'Ben,Lunch Mon,Mon,11:00,14:00,Kitchen', 'Ben,Lunch Tue,Tue,11:00,14:00,Kitchen',
        'Chen,Dinner Thu,Thu,17:00,20:00,Kitchen', 'Chen,Dinner Fri,Fri,17:00,20:00,Kitchen',
        'Dina,Lunch Wed,Wed,11:00,14:00,Kitchen', 'Dina,Lunch Thu,Thu,11:00,14:00,Kitchen',
    ]),
}


class PlanError(ValueError):
    """A problem worth showing to the user as is."""


def clean(text):
    """One line of plain text: whitespace collapsed, control characters dropped."""
    text = ' '.join(str(text or '').split())
    return ''.join(ch for ch in text if ch.isprintable())


def parse_day(text):
    key = clean(text).lower()
    if len(key) >= 2:
        hits = [d for d in WEEK if d.lower().startswith(key)]
        if len(hits) == 1:
            return hits[0]
    raise PlanError('"%s" is not a day. Use Monday, Tue, and so on.' % clean(text)[:MAX_TEXT])


def parse_time(text):
    """'9:05' or '09:05' (24 hour) -> minutes."""
    hours, _, mins = clean(text).partition(':')
    if not (hours.isascii() and hours.isdigit() and mins.isascii() and mins.isdigit()
            and len(hours) <= 2 and len(mins) == 2):
        raise PlanError('"%s" is not a time. Use 24-hour HH:MM, e.g. 09:00 or 17:30.'
                        % clean(text)[:MAX_TEXT])
    value = int(hours) * 60 + int(mins)
    if int(mins) > 59 or value > 24 * 60:
        raise PlanError('"%s" is not a time between 00:00 and 24:00.' % clean(text))
    if value % 5:
        raise PlanError('Times go in 5-minute steps, so %s will not work.' % clean(text))
    return value


def hhmm(minutes):
    return '%02d:%02d' % divmod(minutes, 60)


def make_row(item):
    """Validates one activity/option/day/start/end/place record."""
    texts = {}
    for field in ('activity', 'option', 'place'):
        texts[field] = clean(item.get(field))
        if len(texts[field]) > MAX_TEXT:
            raise PlanError('Keep the %s under %d characters.' % (field, MAX_TEXT + 1))
    if not texts['activity']:
        raise PlanError('Every row needs an activity.')
    day = parse_day(item.get('day'))
    start, end = parse_time(item.get('start')), parse_time(item.get('end'))
    if end <= start:
        raise PlanError('%s: the end time must be after the start. Split anything that '
                        'runs past midnight into two rows.' % texts['activity'])
    option = texts['option'] or '%s %s' % (day[:3], hhmm(start))
    return {'activity': texts['activity'], 'option': option, 'day': day,
            'start': hhmm(start), 'end': hhmm(end), 'place': texts['place']}


def option_id(row):
    return '%s / %s' % (row['activity'], row['option'])


def add_rows(existing, new):
    """existing + new, without exact repeats. Refuses an option that overlaps itself."""
    rows = list(existing)
    for row in new:
        if row in rows:
            continue
        for other in rows:
            # Compared by id, which is what the solver sees.
            if option_id(other) == option_id(row) and other['activity'] != row['activity']:
                raise PlanError('"%s" is ambiguous; rename the activity or the option.' % option_id(row))
            if (option_id(other) == option_id(row) and other['day'] == row['day']
                    and other['start'] < row['end'] and row['start'] < other['end']):
                raise PlanError('%s already meets on %s %s-%s. Give the second one a different '
                                'option name.' % (option_id(row), row['day'], other['start'], other['end']))
        rows.append(row)
    if len(rows) > MAX_ROWS:
        raise PlanError('A plan holds up to %d rows.' % MAX_ROWS)
    return rows


def parse_csv(text):
    """Rows from CSV text with a header line. Reports the line number of the first problem."""
    if len(text.encode('utf-8', 'replace')) > MAX_CSV_BYTES:
        raise PlanError('That CSV is over %d KB.' % (MAX_CSV_BYTES // 1024))
    rows = []
    try:
        reader = csv.reader(io.StringIO(text.lstrip('﻿')))
        header = [clean(h).lower() for h in next(reader, [])]
        missing = [f for f in ('activity', 'day', 'start', 'end') if f not in header]
        if missing:
            raise PlanError('The first line must name the columns: %s. Missing: %s.'
                            % (', '.join(CSV_FIELDS), ', '.join(missing)))
        for record in reader:
            if not any(cell.strip() for cell in record):
                continue
            if len(rows) >= MAX_ROWS:
                raise PlanError('A plan holds up to %d rows.' % MAX_ROWS)
            try:
                rows.append(make_row(dict(zip(header, record))))
            except PlanError as exc:
                raise PlanError('Line %d: %s' % (reader.line_num, exc))
    except csv.Error as exc:
        raise PlanError('That is not readable CSV (%s).' % exc)
    if not rows:
        raise PlanError('There are no rows under the header.')
    return rows


def to_csv(rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_FIELDS)
    for row in rows:
        writer.writerow([row[f] for f in CSV_FIELDS])
    return out.getvalue()


def new_plan(name='My plan', rows=()):
    today = date.today()
    return {'name': name, 'days': WEEK[:5], 'start': 8, 'end': 20, 'slot': 60,
            'term_start': today.isoformat(), 'term_end': (today + timedelta(weeks=12)).isoformat(),
            'utc': 0.0, 'rows': add_rows([], rows)}


def sample_plan(key):
    name, lines = SAMPLES[key]
    return new_plan(name, parse_csv('\n'.join([','.join(CSV_FIELDS)] + lines)))


def update_settings(plan, form, days):
    """A copy of the plan with validated settings applied."""
    name = clean(form.get('name'))
    if not name or len(name) > MAX_TEXT:
        raise PlanError('Give the plan a name of up to %d characters.' % MAX_TEXT)
    chosen = [d for d in WEEK if d in days]
    if not chosen:
        raise PlanError('Choose at least one day.')
    try:
        start, end, slot = int(form['start']), int(form['end']), int(form['slot'])
        utc = float(form['utc'])
        first, last = date.fromisoformat(form['term_start']), date.fromisoformat(form['term_end'])
    except (KeyError, ValueError):
        raise PlanError('Fill in the hours, dates and UTC offset.')
    if not 0 <= start < end <= 24:
        raise PlanError('The day must end after it starts.')
    if slot not in SLOT_LENGTHS:
        raise PlanError('Choose one of the listed grid steps.')
    if not -12 <= utc <= 14:
        raise PlanError('The UTC offset must be between -12 and +14.')
    if first.year < 1970 or last < first or (last - first).days > 3 * 366:
        raise PlanError('The dates must run forwards and span three years at most.')
    return dict(plan, name=name, days=chosen, start=start, end=end, slot=slot, utc=utc,
                term_start=first.isoformat(), term_end=last.isoformat())


def grid(plan):
    """(days, slots), widened so that every option is visible."""
    rows = plan['rows']
    used = {r['day'] for r in rows} | set(plan['days'])
    start = min([plan['start'] * 60] + [parse_time(r['start']) // 60 * 60 for r in rows])
    end = max([plan['end'] * 60] + [-(-parse_time(r['end']) // 60) * 60 for r in rows])
    step = plan['slot']
    return ([d for d in WEEK if d in used],
            ['%s-%s' % (hhmm(t), hhmm(t + step)) for t in range(start, end, step)])


def remap_blocked(blocked, days, slots):
    """Blocked (day, slot) cells carried over to a new grid. Never unblocks a visible minute."""
    out = []
    for day in days:
        for slot in slots:
            a, b = slot.split('-')
            if any(d == day and t.split('-')[0] < b and a < t.split('-')[1] for d, t in blocked):
                out.append((day, slot))
    return out
