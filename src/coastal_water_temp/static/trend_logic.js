// Chart logic for the map page: what to draw for one feature at one station.
// Pure functions with no page access, so they can be tested on their own.
//
// stats: {"mean": {"2025": [365 daily values or null], ...}, "min": {...}, "max": {...}}
//        (index 0 = Jan 1; Feb 29 is left out; each value is the day's mean / lowest / highest hourly value)
// settings: {year: 2026, compareYear: null, fromYear: null, toYear: null, smoothDays: 1}
//
// Result: the selected year's daily high, mean and low lines (and the compare year's, if one is chosen),
// and a gray band from the lowest daily low to the highest daily high ever recorded on each day, over
// the chosen range of years. Hourly values (8760 per year) are drawn as one line per year over the same
// band, repeated for each hour of the day. The time span helpers work in days from January 1 (0 to 365).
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

  // Centered rolling mean over `days` days (1 = unchanged); a window with no values gives null.
  function smooth(values, days) {
    if (days <= 1) return values;
    var half = Math.floor(days / 2), out = [];
    for (var i = 0; i < values.length; i++) {
      out.push(mean(values.slice(Math.max(0, i - half), Math.min(values.length, i + half + 1))));
    }
    return out;
  }

  // For each day, the lowest / highest value over several years' arrays (nulls ignored).
  function perDay(arrays, how) {
    var out = [];
    for (var d = 0; d < DAYS; d++) {
      var best = null;
      for (var k = 0; k < arrays.length; k++) {
        var v = arrays[k][d];
        if (v === null || v === undefined) continue;
        if (best === null || (how === "min" ? v < best : v > best)) best = v;
      }
      out.push(best);
    }
    return out;
  }

  function yearsOf(stats) {
    return Object.keys(stats.mean || {}).map(Number).sort(function (a, b) { return a - b; });
  }

  // The gray band: the years inside the chosen range
  function rangeBand(stats, s) {
    var inRange = yearsOf(stats).filter(function (y) {
      return (s.fromYear === null || s.fromYear === undefined || y >= s.fromYear) &&
             (s.toYear === null || s.toYear === undefined || y <= s.toYear);
    });
    if (!inRange.length) return null;
    return {
      years: [inRange[0], inRange[inRange.length - 1]],
      label: "All years " + inRange[0] + "-" + inRange[inRange.length - 1] + ": lowest daily low to highest daily high",
      low: perDay(inRange.map(function (y) { return stats.min[y]; }), "min"),
      high: perDay(inRange.map(function (y) { return stats.max[y]; }), "max")
    };
  }

  // One year's daily high, mean and low lines; `series` is "a" (selected year) or "b" (compare year)
  function yearLines(stats, year, series, s, notes) {
    var lines = [];
    if (!(stats.mean[year] && countValid(stats.mean[year]) > 0)) {
      notes.push("No data for " + year + ".");
      return lines;
    }
    var n = countValid(stats.mean[year]), last = 0;
    stats.mean[year].forEach(function (v, i) { if (v !== null) last = i; });
    var through = n < DAYS ? " (through " + dateLabel(last) + ")" : "";
    [["max", "daily high"], ["mean", "daily mean"], ["min", "daily low"]].forEach(function (c) {
      lines.push({key: c[0], series: series, label: year + " " + c[1] + (c[0] === "mean" ? through : ""),
                  values: smooth(stats[c[0]][year], s.smoothDays)});
    });
    if (n < 0.9 * (last + 1)) {
      notes.push(year + ": data for " + n + " of the " + (last + 1) + " days so far. Gaps are outages; " +
                 "a buoy's line starts when its realtime data was first stored.");
    }
    return lines;
  }

  function chart(stats, s) {
    var notes = [];
    var range = rangeBand(stats, s);
    if (!range) notes.push("No years in the range " + (s.fromYear === null ? "" : s.fromYear) + " to " + (s.toYear === null ? "" : s.toYear) + ".");
    var lines = yearLines(stats, s.year, "a", s, notes);
    if (s.compareYear !== null && s.compareYear !== undefined) lines = lines.concat(yearLines(stats, s.compareYear, "b", s, notes));
    return {lines: lines, range: range, notes: notes};
  }

  // Hourly view: one line per year (arrays of 8760 values or null when there is no hourly file), over
  // the daily band repeated for each hour.
  // `dayIdx` gives the day (0 to 364) each hour falls in; it is local time, from localHours. Without it
  // an hour belongs to the UTC day it is stored in.
  function expandDaily(values, dayIdx) {
    var out = [];
    if (dayIdx) {
      for (var i = 0; i < dayIdx.length; i++) out.push(dayIdx[i] >= 0 ? values[dayIdx[i]] : null);
      return out;
    }
    for (var d = 0; d < values.length; d++) for (var h = 0; h < 24; h++) out.push(values[d]);
    return out;
  }

  function hourlyChart(stats, hourlyA, hourlyB, s, dayIdx) {
    var notes = [];
    var band = rangeBand(stats, s);
    if (!band) notes.push("No years in the range " + (s.fromYear === null ? "" : s.fromYear) + " to " + (s.toYear === null ? "" : s.toYear) + ".");
    var range = band ? {years: band.years, label: band.label, low: expandDaily(band.low, dayIdx), high: expandDaily(band.high, dayIdx)} : null;
    var lines = [];
    [[s.year, hourlyA, "a"], [s.compareYear, hourlyB, "b"]].forEach(function (c) {
      if (c[0] === null || c[0] === undefined) return;
      if (c[1] && countValid(c[1]) > 0) lines.push({key: "hourly", series: c[2], label: c[0] + " hourly", values: c[1]});
      else notes.push("No hourly data for " + c[0] + ".");
    });
    return {lines: lines, range: range, notes: notes};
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
  var PRESET_DAYS = {year: 365, "6m": 182, "3m": 91, "1m": 30, "2w": 14, "1w": 7, "3d": 3};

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
    chart: chart, hourlyChart: hourlyChart, yearsOf: yearsOf, dateLabel: dateLabel, smooth: smooth, DAYS: DAYS,
    PRESET_DAYS: PRESET_DAYS, dayIndex: dayIndex, viewFor: viewFor, resolution: resolution, indexRange: indexRange,
    xValues: xValues, localHours: localHours, dayFromDate: dayFromDate, dateFromDay: dateFromDay, monthDay: monthDay
  };
})(typeof window !== "undefined" ? window : this);
