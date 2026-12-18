# Staff Leave Management System: Explanation

## How to run

```
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo        (optional sample data)
python manage.py createsuperuser  (for the admin page)
python manage.py runserver
```

Open http://127.0.0.1:8000/. Run `python manage.py test` to check the rules.

## 1. API usage (`leaves/holidays.py`)

- API: `https://date.nager.at/api/v3/PublicHolidays/{year}/{country}` (no key). The URL and country code are in `settings.py`.
- From each item in the response I read `date`, `name` and `global`. Only holidays with `global = true` count, because the others apply to some regions only. `HOLIDAY_REGION` in settings can add one region, for example `GB-ENG`.
- Holidays are fetched per year when a date from that year is checked, so a leave from December to January calls the API for both years.
- The API is called live for each request. Nothing is stored between requests.
- If the API times out, returns an error or returns bad data, `HolidayAPIError` is raised and the leave request is rejected, because working days cannot be calculated. The dashboard still opens and shows a message.

## 2. Working-day calculation

`count_working_days(start, end)` goes through each day from start to end, both included. A day is counted if it is not Saturday or Sunday and not a public holiday.

Example: Thu 30 Apr to Tue 5 May 2026, with a holiday on Mon 4 May. Thu, Fri and Tue count, so the answer is 3.

Rules that use it:

- A leave cannot start or end on a day that is not a working day.
- **Long weekend:** from the start date I step back through the days off just before it, and from the end date I step forward through the days off just after it. If one of them is a public holiday, the leave can be at most 3 working days. Stepping through weekends means a Friday before a Monday holiday is handled too.
- **Notice:** annual leave of more than 5 working days needs 14 days; other annual leave needs 2 days. Sick leave has no notice rule.
- **Quota:** remaining = `annual_leave_quota` minus approved annual working days of that year. A leave that crosses New Year is split, and each part is checked against its own year.

## 3. Overlap logic (inclusive dates)

Two leaves overlap when:

```
(startA <= endB) and (startB <= endA)
```

In Django this is `filter(start_date__lte=end, end_date__gte=start)`. Because `<=` is used, a leave ending on the 22nd overlaps one starting on the 22nd, but not one starting on the 23rd. Only the employee's own approved leaves are compared.

## 4. Department coverage logic

For every day of the leave:

```
present = department employees who have joined
          - employees on approved leave that day
          - the employee who is applying
```

If `present` is less than `min_staff_present` on any day, the request is rejected. The dashboard uses the same function for 7 days, starting today, and skips weekends and holidays.

## 5. Where the rules run

`LeaveRequest.clean()` calls `check_leave()`. Django runs it for the leave form, the admin page and the Approve button, so the rules are the same everywhere. Approving checks them again because other leaves may have been approved since the request was made. The notice rule is not repeated at approval, since notice is counted from the day of applying.

## 6. Frontend

The pages use plain HTML templates and one stylesheet, `leaves/static/leaves/style.css`. A small `admin.css` gives the Django admin the same colours. There is no JavaScript or outside library, and the font is included in the project.

The dashboard also has a 14-day planner, built by `build_planner()` in `services.py`. Each employee's leave is a coloured bar (dashed if it is still pending), weekends and public holidays are shaded, and the top row of each department shows how many staff are present each day. A number in red is below `min_staff_present`.
