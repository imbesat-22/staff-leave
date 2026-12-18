# Staff Leave Management System

A Django app for staff leave requests. It checks each request against live public holidays from the [Nager.Date API](https://date.nager.at).

## Features

- Working days are counted without weekends and public holidays
- Rules for notice, long weekends, annual quota, overlapping leave and department coverage
- Dashboard with upcoming holidays, staff on leave, remaining quota and staff shortage warnings
- 14-day leave planner
- Approve and reject requests, with the rules checked again on approval

## Run it

```
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py createsuperuser
python manage.py runserver
```

Open http://127.0.0.1:8000/. `seed_demo` adds sample data and is optional.

Run the tests with `python manage.py test`.

See [EXPLANATION.md](EXPLANATION.md) for how the rules work.

The settings are for local development only (`DEBUG = True`).
