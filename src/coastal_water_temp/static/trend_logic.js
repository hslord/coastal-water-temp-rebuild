// Chart logic for the map page: what to draw for one feature at one station.
// Pure functions with no page access, so they can be tested on their own.
//
// stats: {"mean": {"2025": [365 daily values or null], ...}, "min": {...}, "max": {...}}
//        (index 0 = Jan 1; Feb 29 is left out; each value is the mean / lowest / highest hourly value of a day)
// settings: {year: 2026, compareYear: null, fromYear: null, toYear: null, anomaly: false}
//
// A chart is made of:
//   - normal: the average of the daily mean over the chosen range of years (default all), for each day
//   - typical: the middle half of those years (25th to 75th percentile of the daily mean), a darker band
//   - extremes: the lowest daily low to the highest daily high ever recorded, a lighter band
//   - the selected year (and the compare year): one line, its daily mean, with a ribbon from its daily low to its daily high
// With anomaly on, everything is shown as the difference from normal. Hourly values (8760 per year) are
// drawn as one line per year over the same bands repeated for each hour. The time span helpers work in
// days from January 1 (0 to 365).
(function (root) {
  "use strict";
  var DAYS = 365;
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];

  // "Nov 24" for a day index 0 to 364
  function dateLabel(i) {
    var m = 0;
    while (i >= MONTH_DAYS[m]) { i -= MONTH_DAYS[m]; m += 1; }
    return MONTHS[m] + " " + (i + 1);
  }

  function mean(values) {  // mean of the non-null values, or null if there are none
    var sum = 0, n = 0;
    for (var i = 0; i < values.length; i++) {
      if (values[i] !== null && values[i] !== undefined) { sum += values[i]; n += 1; }
    }
    return n ? sum / n : null;
  }

  function countValid(values) {
    var n = 0;
    for (var i = 0; i < values.length; i++) { if (values[i] !== null && values[i] !== undefined) n += 1; }
    return n;
  }

  function yearsOf(stats) {
    return Object.keys(stats.mean || {}).map(Number).sort(function (a, b) { return a - b; });
  }

  // linear-interpolation percentile (p from 0 to 1) of an ascending array
  function percentile(sorted, p) {
    var idx = (sorted.length - 1) * p, lo = Math.floor(idx), hi = Math.ceil(idx);
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
  }

  // Set once by the page (configure) from settings.toml, chart section: minYearsTypical is how many years a day
  // needs for its typical range, and minYearsTrend how many years the by-year trend line needs.
  var RULES = null;
  function configure(rules) { RULES = rules; }

  // The years inside the chosen range
  function yearsInRange(stats, s) {
    return yearsOf(stats).filter(function (y) {
      return (s.fromYear === null || s.fromYear === undefined || y >= s.fromYear) &&
             (s.toYear === null || s.toYear === undefined || y <= s.toYear);
    });
  }

  // For each day over those years: the average and 25th/75th percentile of the daily mean, and the
  // lowest daily low and highest daily high
  function baseline(stats, years) {
    var out = {avg: [], p25: [], p75: [], low: [], high: []};
    for (var d = 0; d < DAYS; d++) {
      var means = [], lo = null, hi = null;
      years.forEach(function (y) {
        var m = stats.mean[y][d], a = stats.min[y][d], b = stats.max[y][d];
        if (m !== null && m !== undefined) means.push(m);
        if (a !== null && a !== undefined && (lo === null || a < lo)) lo = a;
        if (b !== null && b !== undefined && (hi === null || b > hi)) hi = b;
      });
      means.sort(function (a, b) { return a - b; });
      out.avg.push(means.length ? mean(means) : null);
      out.p25.push(means.length >= RULES.minYearsTypical ? percentile(means, 0.25) : null);
      out.p75.push(means.length >= RULES.minYearsTypical ? percentile(means, 0.75) : null);
      out.low.push(lo);
      out.high.push(hi);
    }
    return out;
  }

  function noRangeNote(s) {
    return "No years in the range " + (s.fromYear === null ? "" : s.fromYear) + " to " + (s.toYear === null ? "" : s.toYear) + ".";
  }

  // The bands and the normal line, as arrays over `n` days or hours. `expand` repeats a daily array
  // for each hour; `rel` turns values into differences from normal when that view is on.
  function bands(base, years, s, expand) {
    var avg = expand(base.avg);
    var rel = function (arr) {
      if (!s.anomaly) return arr;
      return arr.map(function (v, i) { return v === null || avg[i] === null ? null : v - avg[i]; });
    };
    var span = years[0] + "-" + years[years.length - 1];
    return {
      avg: avg, rel: rel,
      extremes: {years: [years[0], years[years.length - 1]], label: "Lowest daily low to highest daily high, " + span,
                 low: rel(expand(base.low)), high: rel(expand(base.high))},
      typical: {label: "Typical range (middle half of years), " + span, low: rel(expand(base.p25)), high: rel(expand(base.p75))},
      average: {label: "Normal (average, " + span + ")", values: rel(avg)}
    };
  }

  function chart(stats, s) {
    var notes = [], years = yearsInRange(stats, s);
    var base = years.length ? baseline(stats, years) : null;
    if (!base) notes.push(noRangeNote(s));
    var anomaly = !!s.anomaly;
    if (anomaly && !base) { anomaly = false; notes.push("There is no normal to compare with, so values are shown."); }
    var st = {year: s.year, anomaly: anomaly};
    var b = base ? bands(base, years, st, function (v) { return v; }) : null;
    var rel = b ? b.rel : function (v) { return v; };
    var lines = [], ribbons = [];
    [[s.year, "a"], [s.compareYear, "b"]].forEach(function (c) {
      var year = c[0], series = c[1];
      if (year === null || year === undefined) return;
      if (!(stats.mean[year] && countValid(stats.mean[year]) > 0)) { notes.push("No data for " + year + "."); return; }
      var n = countValid(stats.mean[year]), last = 0;
      stats.mean[year].forEach(function (v, i) { if (v !== null) last = i; });
      var through = n < DAYS ? " (through " + dateLabel(last) + ")" : "";
      lines.push({key: "mean", series: series, label: year + " daily mean" + through, values: rel(stats.mean[year])});
      ribbons.push({series: series, label: year + " daily low to high",
                    low: rel(stats.min[year]), high: rel(stats.max[year])});
      if (n < 0.9 * (last + 1)) {
        notes.push(year + ": data for " + n + " of the " + (last + 1) + " days so far. Gaps are outages; " +
                   "an NDBC station's line starts when its realtime data was first stored.");
      }
    });
    return {lines: lines, ribbons: ribbons, typical: b ? b.typical : null, extremes: b ? b.extremes : null,
            average: b ? b.average : null, anomaly: anomaly, notes: notes};
  }

  // Hourly view: one line per year (arrays of 8760 values or null when there is no hourly file) over the
  // bands and the normal line repeated for each hour. `dayIdx` gives the day (0 to 364) each hour falls
  // in, in local time (localHours); without it an hour belongs to the UTC day it is stored in.
  function expandDaily(values, dayIdx) {
    var out = [];
    if (dayIdx) {
      for (var i = 0; i < dayIdx.length; i++) out.push(dayIdx[i] >= 0 ? values[dayIdx[i]] : null);
      return out;
    }
    for (var d = 0; d < values.length; d++) for (var h = 0; h < 24; h++) out.push(values[d]);
    return out;
  }

  // The bands and normal from the hourly statistics (hstats: {years, avg, p25, p75, min, max}, one value
  // for each stored hour, from all completed years); the range of years setting does not apply to them.
  function hourlyBands(hstats, anomaly) {
    var avg = hstats.avg, span = hstats.years[0] + "-" + hstats.years[1];
    var rel = function (arr) {
      if (!anomaly) return arr;
      return arr.map(function (v, i) { return v === null || avg[i] === null ? null : v - avg[i]; });
    };
    return {
      avg: avg, rel: rel,
      extremes: {years: hstats.years, label: "Lowest to highest value for each hour, " + span, low: rel(hstats.min), high: rel(hstats.max)},
      typical: {label: "Typical range (middle half of years) for each hour, " + span, low: rel(hstats.p25), high: rel(hstats.p75)},
      average: {label: "Normal (average for each hour, " + span + ")", values: rel(avg)}
    };
  }

  // hstats is optional: without it the bands are the daily ones repeated for each hour
  function hourlyChart(stats, hourlyA, hourlyB, s, dayIdx, hstats) {
    var notes = [], years = yearsInRange(stats, s);
    var base = years.length ? baseline(stats, years) : null;
    if (!hstats && !base) notes.push(noRangeNote(s));
    var anomaly = !!s.anomaly;
    if (anomaly && !hstats && !base) { anomaly = false; notes.push("There is no normal to compare with, so values are shown."); }
    var expand = function (v) { return expandDaily(v, dayIdx); };
    var b = hstats ? hourlyBands(hstats, anomaly) : (base ? bands(base, years, {anomaly: anomaly}, expand) : null);
    if (hstats && (s.fromYear != null || s.toYear != null)) notes.push("The hourly normal and bands use all years, whatever the from and to years are.");
    var lines = [];
    [[s.year, hourlyA, "a"], [s.compareYear, hourlyB, "b"]].forEach(function (c) {
      if (c[0] === null || c[0] === undefined) return;
      if (!(c[1] && countValid(c[1]) > 0)) { notes.push("No hourly data for " + c[0] + "."); return; }
      var values = c[1];
      if (anomaly) values = values.map(function (v, i) { return v === null || b.avg[i] === null ? null : v - b.avg[i]; });
      lines.push({key: "hourly", series: c[2], label: c[0] + " hourly", values: values});
    });
    return {lines: lines, ribbons: [], typical: b ? b.typical : null, extremes: b ? b.extremes : null,
            average: b ? b.average : null, anomaly: anomaly, notes: notes};
  }

  // ---- by-year view
  // One point per year: the average of the daily mean over the visible days (view: {start, end} in days
  // from Jan 1; "Full year" is the whole year). A year counts toward the normal, the typical range and the
  // trend only when it has data on at least minCoverage of those days, reaching (nearly) both ends of the
  // span, and is inside the chosen range of years; other years are still drawn, marked as partial.

  function byYear(stats, s, view, minCoverage) {
    var start = Math.max(0, Math.floor(view.start)), end = Math.min(DAYS, Math.ceil(view.end));
    var days = end - start, notes = [], points = [];
    var edge = Math.max(1, Math.ceil(0.05 * days));  // a year has to reach (nearly) both ends of the span
    yearsOf(stats).forEach(function (y) {
      var arr = stats.mean[y].slice(start, end), n = countValid(arr), first = -1, last = -1;
      arr.forEach(function (v, i) { if (v !== null) { if (first < 0) first = i; last = i; } });
      // enough days, and not cut short at either end: a year in progress would otherwise be compared on
      // a different part of the season
      points.push({year: y, value: n ? mean(arr) : null, n: n,
                   full: n >= minCoverage * days && first <= edge && last >= days - 1 - edge});
    });
    var base = points.filter(function (p) {
      return p.full && p.value !== null &&
             (s.fromYear == null || p.year >= s.fromYear) && (s.toYear == null || p.year <= s.toYear);
    });
    var values = base.map(function (p) { return p.value; }).sort(function (a, b) { return a - b; });
    var avg = values.length ? mean(values) : null;
    var anomaly = !!s.anomaly;
    if (anomaly && avg === null) { anomaly = false; notes.push("There is no normal to compare with, so values are shown."); }
    var rel = function (v) { return anomaly && v !== null ? v - avg : v; };
    var typical = values.length >= RULES.minYearsTypical ? {low: rel(percentile(values, 0.25)), high: rel(percentile(values, 0.75))} : null;
    var trend = null;
    if (base.length >= RULES.minYearsTrend) {  // an ordinary least squares line through the years that count
      var mx = mean(base.map(function (p) { return p.year; })), my = avg, sxy = 0, sxx = 0;
      base.forEach(function (p) { sxy += (p.year - mx) * (p.value - my); sxx += (p.year - mx) * (p.year - mx); });
      var slope = sxy / sxx, first = base[0].year, last = base[base.length - 1].year;
      trend = {perDecade: slope * 10, firstYear: first, lastYear: last, count: base.length,
               y0: rel(my + slope * (first - mx)), y1: rel(my + slope * (last - mx))};
    }
    return {points: points.map(function (p) { return {year: p.year, value: rel(p.value), n: p.n, full: p.full}; }),
            windowDays: days, first: dateLabel(start), last: dateLabel(end - 1), baseCount: base.length,
            baseYears: base.length ? [base[0].year, base[base.length - 1].year] : null,
            average: avg === null ? null : rel(avg), typical: typical, trend: trend, anomaly: anomaly, notes: notes};
  }

  // ---- local time for the hourly view
  // The 8760 stored hours of a year are UTC. For the chart each is shown at its wall-clock time in the
  // region's time zone (tz, an IANA name such as "America/New_York") on one non-leap axis (2001), so
  // years line up by clock time and each year follows its own daylight saving dates. Returns
  // {x: date strings, day: local day index 0 to 364}; an hour is null (and day -1) when it falls in a
  // different local year or on February 29 local time, and is left out of the chart.
  var localCache = {};
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function localHours(year, tz) {
    var key = year + "|" + tz;
    if (localCache[key]) return localCache[key];
    var fmt = new Intl.DateTimeFormat("en-US", {timeZone: tz, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric", hour: "numeric"});
    var x = [], day = [];
    for (var i = 0; i < DAYS * 24; i++) {
      var md = monthDay(Math.floor(i / 24));  // the stored hour's UTC month and day (no Feb 29)
      var parts = {};
      fmt.formatToParts(new Date(Date.UTC(year, md.month - 1, md.day, i % 24))).forEach(function (p) { parts[p.type] = parseInt(p.value, 10); });
      if (parts.year !== year || (parts.month === 2 && parts.day === 29)) { x.push(null); day.push(-1); continue; }
      x.push("2001-" + pad(parts.month) + "-" + pad(parts.day) + "T" + pad(parts.hour % 24) + ":00:00");
      day.push(dayIndex(parts.month, parts.day));
    }
    localCache[key] = {x: x, day: day};
    return localCache[key];
  }

  // ---- time span

  // Day number (0 to 364) of a month (1 to 12) and day, in a non-leap year
  function dayIndex(month, day) {
    var d = 0;
    for (var m = 0; m < month - 1; m++) d += MONTH_DAYS[m];
    return Math.min(DAYS - 1, d + day - 1);
  }

  // The visible span {start, end} in days from Jan 1 for a span of `spanDays` days starting on month/day;
  // a span that would run past Dec 31 is moved back so it ends there.
  function viewFor(spanDays, month, day) {
    if (spanDays >= DAYS) return {start: 0, end: DAYS};
    var start = dayIndex(month, day);
    if (start + spanDays > DAYS) start = DAYS - spanDays;
    return {start: start, end: start + spanDays};
  }

  // "Auto" shows hourly values for a span shorter than autoWeeks weeks, daily values otherwise
  function resolution(mode, spanDays, autoWeeks) {
    if (mode === "hourly" || mode === "daily") return mode;
    return spanDays < autoWeeks * 7 ? "hourly" : "daily";
  }

  // The index range [from, to) of an array with `perDay` values per day that covers the span, with a
  // little margin so lines reach the edges; clamped to the array.
  function indexRange(view, perDay, length) {
    var from = Math.max(0, Math.floor((view.start - 1) * perDay));
    var to = Math.min(length, Math.ceil((view.end + 1) * perDay));
    return [from, to];
  }

  // Date strings (a non-leap year, UTC) for indexes from..to-1 of an array with `perDay` values per day
  function xValues(from, to, perDay) {
    var out = [];
    for (var i = from; i < to; i++) {
      var ms = Date.UTC(2001, 0, 1) + (i / perDay) * 86400000;
      out.push(new Date(ms).toISOString().slice(0, 19));
    }
    return out;
  }

  // Days from Jan 1 for a date string from the chart axis (a zoom), and the string for a day number
  function dayFromDate(str) {
    return (Date.parse(str.replace(" ", "T") + (/[zZ]|[+-]\d\d:?\d\d$/.test(str) ? "" : "Z")) - Date.UTC(2001, 0, 1)) / 86400000;
  }
  function dateFromDay(day) { return new Date(Date.UTC(2001, 0, 1) + day * 86400000).toISOString().slice(0, 19); }

  // The month (1 to 12) and day of the month of a day number, for the start-date controls
  function monthDay(day) {
    var i = Math.max(0, Math.min(DAYS - 1, Math.floor(day))), m = 0;
    while (i >= MONTH_DAYS[m]) { i -= MONTH_DAYS[m]; m += 1; }
    return {month: m + 1, day: i + 1};
  }

  root.TrendLogic = {
    chart: chart, hourlyChart: hourlyChart, byYear: byYear, yearsOf: yearsOf, dateLabel: dateLabel, DAYS: DAYS,
    configure: configure, dayIndex: dayIndex, viewFor: viewFor, resolution: resolution, indexRange: indexRange,
    xValues: xValues, localHours: localHours, dayFromDate: dayFromDate, dateFromDay: dateFromDay, monthDay: monthDay
  };
})(typeof window !== "undefined" ? window : this);
