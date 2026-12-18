"""Talks to the Nager.Date API and answers questions about working days."""
from datetime import date, timedelta

import requests
from django.conf import settings

ONE_DAY = timedelta(days=1)


class HolidayAPIError(Exception):
    """The holiday API could not be reached or gave an unusable answer."""


def fetch_holidays(year):
    """Call the API for one year and return {date: holiday name}."""
    url = settings.HOLIDAY_API_URL.format(year=year, country=settings.HOLIDAY_COUNTRY)
    try:
        response = requests.get(url, timeout=8)
        response.raise_for_status()
        holidays = {}
        for item in response.json():
            in_region = settings.HOLIDAY_REGION in (item.get("counties") or [])
            if item["global"] or in_region:
                holidays[date.fromisoformat(item["date"])] = item["name"]
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise HolidayAPIError(f"Could not get public holidays for {year}.") from exc
    if not holidays:
        raise HolidayAPIError(f"The holiday API returned no holidays for {year}.")
    return holidays


class HolidayCalendar:
    """Holidays for as many years as needed. Each year is fetched only once
    per calendar object, and a new object is made for every request."""

    def __init__(self):
        self._years = {}

    def for_year(self, year):
        if year not in self._years:
            self._years[year] = fetch_holidays(year)
        return self._years[year]

    def holiday_name(self, day):
        return self.for_year(day.year).get(day)

    def is_working_day(self, day):
        # weekday(): Monday = 0 ... Saturday = 5, Sunday = 6
        return day.weekday() < 5 and self.holiday_name(day) is None

    def count_working_days(self, start, end):
        """Working days from start to end, both included."""
        total = 0
        day = start
        while day <= end:
            if self.is_working_day(day):
                total += 1
            day += ONE_DAY
        return total

    def touches_holiday(self, day, step):
        """Walk away from a working day through the days off next to it.
        step = -1 looks before the day, step = +1 looks after it.
        True if one of those days off is a public holiday."""
        day += step * ONE_DAY
        while not self.is_working_day(day):
            if self.holiday_name(day):
                return True
            day += step * ONE_DAY
        return False

    def upcoming(self, today, count=3):
        """The next `count` holidays after today, with days remaining."""
        found = [d for d in self.for_year(today.year) if d > today]
        if len(found) < count:
            found += list(self.for_year(today.year + 1))
        return [
            {"date": d, "name": self.holiday_name(d), "days_left": (d - today).days}
            for d in sorted(found)[:count]
        ]
