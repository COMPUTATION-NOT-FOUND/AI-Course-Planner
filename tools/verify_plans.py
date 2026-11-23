#!/usr/bin/env python3
"""End-to-end checks for custom plans, through the Flask test client."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import plans  # noqa: E402
from app import app, limiter  # noqa: E402

limiter.enabled = False
failures = []


def check(label, ok, detail=''):
    print('%-4s %s%s' % ('ok' if ok else 'FAIL', label, (' - %s' % detail) if detail else ''))
    if not ok:
        failures.append(label)


def rejected(fn, *args):
    try:
        fn(*args)
    except plans.PlanError:
        return True
    return False


HEAD = 'activity,option,day,start,end,place\n'
for label, line in [('end before start', 'A,x,Mon,10:00,09:00,'), ('bad day', 'A,x,T,09:00,10:00,'),
                    ('bad time', 'A,x,Mon,9am,10:00,'), ('off 5-minute step', 'A,x,Mon,09:02,10:00,'),
                    ('past 24:00', 'A,x,Mon,09:00,24:05,'), ('no activity', ',x,Mon,09:00,10:00,'),
                    ('long text', 'A' * 61 + ',x,Mon,09:00,10:00,'), ('short row', 'A,x')]:
    check('rejects ' + label, rejected(plans.parse_csv, HEAD + line))
check('rejects missing columns', rejected(plans.parse_csv, 'a,b\n1,2'))
check('rejects empty file', rejected(plans.parse_csv, ''))
check('rejects too many rows', rejected(plans.parse_csv, HEAD + 'A,,Mon,09:00,10:00,\n' * 401))
twice = plans.parse_csv(HEAD + 'A,x,Mon,09:00,10:00,\nA,x,Mon,09:30,11:00,')
check('rejects an option overlapping itself', rejected(plans.add_rows, [], twice))
amb = plans.parse_csv(HEAD + 'A / b,c,Mon,09:00,10:00,\nA,b / c,Tue,09:00,10:00,')
check('rejects ambiguous ids', rejected(plans.add_rows, [], amb))
rows = plans.sample_plan('personal')['rows']
check('csv round trip', plans.parse_csv(plans.to_csv(rows)) == rows)
check('reads BOM and quotes', plans.parse_csv('\ufeff' + HEAD + '"A, b",,tue,9:00,24:00,')[0]['activity'] == 'A, b')

c = app.test_client()
check('no plan redirects home', c.get('/plan').status_code == 302)


def state():
    with c.session_transaction() as s:
        return dict(s)


def add(**row):
    return c.post('/plan', data=dict(action='add', **row), follow_redirects=True)


for key in plans.SAMPLES:
    c.post('/plan/new', data={'sample': key})
    c.post('/ac3_schedule')
    s = state()
    check('sample %s solves completely' % key,
          bool(s['ac3_solutions']) and not s.get('auto_partial_fallback'), len(s['ac3_solutions']))
    for sol in s['ac3_solutions']:
        meet = [(r['day'], r['start'], r['end']) for r in s['plan']['rows'] if plans.option_id(r) in sol.values()]
        if any(a[0] == b[0] and a[1] < b[2] and b[1] < a[2] for i, a in enumerate(meet) for b in meet[i + 1:]):
            check('sample %s has no overlap' % key, False)
    for url in ('/', '/plan', '/schedule', '/schedule?step=2', '/schedule?step=9', '/generated_schedules',
                '/generated_schedules?sort_by=gaps&preferred_instructor_1=Mornings'):
        page = c.get(url)
        text = page.get_data(as_text=True).lower()
        check('%s %s' % (key, url), page.status_code == 200)
        check('%s %s renders every label' % (key, url), 'built-in method' not in text)
        if url not in ('/', '/plan'):
            check('%s %s has no university wording' % (key, url),
                  not any(w in text for w in ('campus', 'semester', 'instructors', 'elective', 'iba ')))

c.post('/plan/new')
check('empty plan sends you to the builder', c.get('/schedule').headers['Location'] == '/plan')
add(activity='<b>Run</b>', option='One', day='Sunday', start='06:00', end='07:00', place='')
page = add(activity='Read', option='Late', day='Monday', start='22:30', end='23:30', place='Café')
check('escapes HTML', b'<b>Run' not in page.data and b'&lt;b&gt;Run' in page.data)
add(activity='Read', option='Early', day='Sunday', start='06:30', end='07:30', place='')
check('typed values survive an error',
      b'value="Keep me"' in add(activity='Keep me', day='Monday', start='10:00', end='09:00').data)
sched = c.get('/schedule?step=2').get_data(as_text=True)
check('grid widens to Sunday and 23:00', '>Sun<' in sched and '23:00' in sched)
c.post('/ac3_schedule')
check('one clash-free timetable', state()['ac3_solutions'] == [{'<b>Run</b>': '<b>Run</b> / One', 'Read': 'Read / Late'}])
ics = c.get('/export_ics?schedule=1').get_data(as_text=True)
check('ics', ics.count('BEGIN:VEVENT') == 2 and 'LOCATION:Café' in ics and 'section' not in ics)
check('csv', c.get('/export_schedules').get_data(as_text=True).startswith('Rank,Schedule,Day,Time,Activity,Option,Place'))

settings = dict(action='settings', name='Plan', days=['Monday'], start='8', end='20', slot='60',
                utc='5.5', term_start='2026-01-01', term_end='2026-03-01')
c.post('/schedule', data={'no_class_day': 'Monday', 'no_class_time': '22:00-23:00'})
c.post('/plan', data=dict(settings, slot='30'))
check('blocked hours follow the grid step',
      state()['no_class'] == [['Monday', '22:00-22:30'], ['Monday', '22:30-23:00']])
check('stale results dropped', 'ac3_solutions' not in state())
c.post('/ac3_schedule')
check('blocking falls back to partial', state()['auto_partial_fallback'] and all(len(x) == 1 for x in state()['ac3_solutions']))
for bad in (dict(slot='7'), dict(days=[]), dict(end='8'), dict(utc='nan'), dict(term_end='2020-01-01'), dict(name=' ')):
    check('rejects settings %s' % bad, b'role="alert"' in c.post('/plan', data=dict(settings, **bad)).data)
c.post('/schedule?step=2', data={'course_id': 'Read / Late'})
c.post('/plan', data={'action': 'remove', 'activity': 'Read', 'option': 'Late'})
check('removed option is unpicked', state()['constraints'] == [])
c.post('/select_program', data={'program': 'BSCS - 7'})
check('university mode still works', 'plan' not in state() and b'on campus' in c.get('/schedule').data)

print('\n%s' % ('FAILED: %s' % ', '.join(failures) if failures else 'All checks passed.'))
sys.exit(1 if failures else 0)
