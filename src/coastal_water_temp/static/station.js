// Station page: four charts (Plotly) for one station, picked from the station menu, and the settings for them in a column on the left.
// Each chart shows a year as one line (its daily mean, or its hourly values when zoomed in) with a ribbon from its daily low to its
// daily high, over the normal (average) for each day, a darker band for the typical range and a lighter band for the extremes;
// optionally a second year, or everything as the difference from normal. The View menu switches to a by-year chart: one point per
// year, the average over the visible days, with the normal, typical range and a trend line. One chart shows large; clicking a
// smaller one makes it the large one. What to draw: trend_logic.js. A link can carry the station and settings after the #:
// station.html#8447930&year=2025&compare=2024&span=1w&month=7&day=1&values=hourly&show=anomaly
// Page data: window.STATION_PAGE.
(function () {
  "use strict";
  var PAGE = window.STATION_PAGE;  // {regionId, timezone, autoWeeks, byYearMinCoverage, glanceDecimals, glanceSameWord, features: [{key, title, glanceTitle, glanceUnit, upWord, downWord}], chart, stations: [{id, name, source, url, features, hourly, hourlyStats, since}]}
  var C = ChartCommon(PAGE), CHART = C.CHART, LOOK = C.LOOK, axis = C.axis, axisTitle = C.axisTitle, tint = C.tint, GLANCE_ITEMS = C.GLANCE_ITEMS, signed = C.signed, el = C.el;
  var FEATURES = PAGE.features.map(function (f) { return {key: f.key, title: f.title}; });
  TrendLogic.configure({minYearsTypical: CHART.min_years_typical, minYearsTrend: CHART.min_years_trend});
  // The selected year is blue and the compare year orange: a solid line for the daily mean (or the hourly
  // values) and a tint of the same colour for its daily low to high. Bands and the normal line are gray.
  var COLORS = {a: CHART.year_a, b: CHART.year_b};
  var LINE_WIDTH = {mean: CHART.line_width_mean, hourly: CHART.line_width_hourly};
  var TYPICAL_FILL = CHART.typical_fill;   // the middle half of years
  var EXTREMES_FILL = CHART.extremes_fill;  // the lowest low to the highest high ever recorded
  var NORMAL_COLOR = CHART.normal_color;
  // The region's time zone as a short label such as "ET", for the hourly axis
  var TZ_LABEL = (function () {
    try {
      var p = new Intl.DateTimeFormat("en-US", {timeZone: PAGE.timezone, timeZoneName: "shortGeneric"}).formatToParts(new Date());
      return p.filter(function (x) { return x.type === "timeZoneName"; })[0].value;
    } catch (e) { return PAGE.timezone; }
  })();
  var pendingYears = {a: null, b: null};  // years from a link, set once the lists are filled
  var cache = {};  // station/feature (and year, for hourly) -> promise of the parsed JSON
  var view = TrendLogic.viewFor(365, 1, 1);  // the visible time span, in days from Jan 1
  var current = null;  // the station shown
  var currentYear = new Date().getFullYear();
  var stationById = {};
  PAGE.stations.forEach(function (s) {
    stationById[s.id] = s;
    var opt = document.createElement("option");
    opt.value = s.id;
    opt.textContent = s.name + " (" + s.id + ")";
    el("station-select").appendChild(opt);
  });

  // ---- settings
  function intOrNull(id) { var v = el(id).value.trim(); return v === "" ? null : parseInt(v, 10); }
  function settings() {
    return {
      year: parseInt(el("year").value, 10) || currentYear,
      compareYear: intOrNull("compare-year"),
      fromYear: intOrNull("from-year"), toYear: intOrNull("to-year"),
      anomaly: el("show").value === "anomaly",
      byYear: el("view").value === "byyear",
      mode: el("resolution").value,
      autoWeeks: PAGE.autoWeeks
    };
  }

  // The time span controls (a span and a start date) set the visible span; a zoom on a chart sets it too
  function applySpanControls() {
    var span = el("span").value;
    if (span === "custom") return;
    var d = parseInt(el("start-day").value, 10) || 1;
    view = TrendLogic.viewFor(CHART.span_days[span], parseInt(el("start-month").value, 10), Math.max(1, Math.min(31, d)));
  }
  function showViewInControls() {  // after a zoom: the span becomes "Custom" and the start date follows the zoom
    var md = TrendLogic.monthDay(view.start);
    el("span").value = "custom";
    el("start-month").value = md.month;
    el("start-day").value = md.day;
  }
  ["span", "start-month", "start-day"].forEach(function (id) {
    el(id).addEventListener("change", function () {
      if (id !== "span" && el("span").value === "custom") el("span").value = "1m";
      applySpanControls();
      draw();
    });
  });
  ["year", "compare-year", "from-year", "to-year", "view", "show", "resolution"].forEach(function (id) {
    el(id).addEventListener("input", draw);
    el(id).addEventListener("change", draw);
  });
  el("reset").addEventListener("click", function () {
    el("year").value = currentYear; el("compare-year").value = ""; el("from-year").value = ""; el("to-year").value = "";
    el("view").value = "through"; el("show").value = "values"; el("resolution").value = "auto";
    el("span").value = "year"; el("start-month").value = 1; el("start-day").value = 1;
    applySpanControls();
    draw();
  });

  // The Year lists: every year with data at this station (any feature), plus the current year
  function fillYears(datas) {
    var years = {};
    years[currentYear] = true;
    datas.forEach(function (d) { if (d) TrendLogic.yearsOf(d.stats).forEach(function (y) { years[y] = true; }); });
    var list = Object.keys(years).map(Number).sort(function (a, b) { return b - a; });
    function fill(id, none) {
      var chosen = el(id).value;
      el(id).innerHTML = "";
      if (none) { var n = document.createElement("option"); n.value = ""; n.textContent = "None"; el(id).appendChild(n); }
      list.forEach(function (y) {
        var o = document.createElement("option");
        o.value = y; o.textContent = y;
        el(id).appendChild(o);
      });
      el(id).value = chosen !== "" && list.indexOf(Number(chosen)) >= 0 ? chosen : (none ? "" : String(currentYear));
    }
    fill("year", false);
    fill("compare-year", true);
    if (pendingYears.a) { el("year").value = pendingYears.a; pendingYears.a = null; }
    if (pendingYears.b) { el("compare-year").value = pendingYears.b; pendingYears.b = null; }
  }

  // ---- data
  function getJson(path) {
    if (!cache[path]) {
      cache[path] = fetch(path).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      });
    }
    return cache[path];
  }
  function load(station, feature) { return getJson("data/" + PAGE.regionId + "/" + station + "_" + feature + ".json"); }
  function loadHourlyStats(station, feature) {  // the hourly normal, typical range and extremes, or null when there is none
    if ((current.hourlyStats || []).indexOf(feature) < 0) return Promise.resolve(null);
    return getJson("data/" + PAGE.regionId + "/hourly_stats/" + station + "_" + feature + ".json").catch(function () { return null; });
  }
  function loadHourly(station, feature, year) {  // the year's 8760 hourly values, or null when there is no hourly file
    if (year === null || (current.hourly[feature] || []).indexOf(year) < 0) return Promise.resolve(null);
    return getJson("data/" + PAGE.regionId + "/hourly/" + station + "_" + feature + "_" + year + ".json")
      .then(function (d) { return d.values; }).catch(function () { return null; });
  }

  // ---- charts
  function drawFeature(feature, data, hourlyData, s, hourlyWanted) {
    var node = el("chart-" + feature.key), notes = el("notes-" + feature.key);
    if (!data) {
      Plotly.purge(node);
      node.innerHTML = "<p class=\"none\">" + feature.title + ": not measured at " + current.name + " (no data).</p>";
      notes.textContent = "";
      return null;
    }
    // hourly values need a file for at least one of the chosen years; otherwise the chart shows daily values
    var hourly = hourlyWanted && (hourlyData.a || hourlyData.b);
    // In hourly view the stored UTC hours are shown at local clock times (each year on its own daylight saving dates)
    var localA = hourly ? TrendLogic.localHours(s.year, PAGE.timezone) : null;
    var localB = hourly && s.compareYear !== null ? TrendLogic.localHours(s.compareYear, PAGE.timezone) : null;
    var r = hourly ? TrendLogic.hourlyChart(data.stats, hourlyData.a, hourlyData.b, s, localA.day, hourlyData.stats) : TrendLogic.chart(data.stats, s);
    var perDay = hourly ? 24 : 1;
    var length = r.lines.length ? r.lines[0].values.length : (r.extremes ? r.extremes.low.length : (r.ribbons.length ? r.ribbons[0].low.length : 0));
    var ix = TrendLogic.indexRange(view, perDay, length);
    var xs = hourly ? null : TrendLogic.xValues(ix[0], ix[1], perDay);
    // x and y of the hours (or days) in view; an hour with no local time on this axis is left out
    function xy(values, local) {
      if (!hourly) return {x: xs, y: values.slice(ix[0], ix[1])};
      var out = {x: [], y: []};
      for (var i = ix[0]; i < ix[1]; i++) {
        if (local.x[i] === null) continue;
        out.x.push(local.x[i]);
        out.y.push(values[i]);
      }
      return out;
    }
    var traces = [];
    // A shaded area between two arrays, drawn as one filled shape per run of days (or hours) that have
    // both values, so a gap in the data stays empty. Needs no hover of its own.
    function area(low, high, name, fill, local) {
      var l = xy(low, local), h = xy(high, local), x = [], y = [], run = [];
      function close() {
        if (run.length) {
          run.forEach(function (i) { x.push(l.x[i]); y.push(h.y[i]); });
          run.slice().reverse().forEach(function (i) { x.push(l.x[i]); y.push(l.y[i]); });
          x.push(null); y.push(null);
        }
        run = [];
      }
      for (var i = 0; i < l.x.length; i++) {
        if (l.y[i] === null || h.y[i] === null) close(); else run.push(i);
      }
      close();
      traces.push({x: x, y: y, mode: "lines", line: {width: 0}, fill: "toself", fillcolor: fill, name: name, hoverinfo: "skip"});
    }
    function band(low, high, name, fill) { area(low, high, name, fill, localA); }
    if (r.extremes) band(r.extremes.low, r.extremes.high, r.extremes.label, EXTREMES_FILL);  // lightest band first
    if (r.typical) band(r.typical.low, r.typical.high, r.typical.label, TYPICAL_FILL);
    if (r.average) {
      var av = xy(r.average.values, localA);
      traces.push({x: av.x, y: av.y, mode: "lines", name: r.average.label, connectgaps: false, hovertemplate: "%{y:.1f} " + data.unit,
                   line: {color: NORMAL_COLOR, width: 1.5}});
    }
    ["a", "b"].forEach(function (series) {
      r.ribbons.filter(function (x) { return x.series === series; }).forEach(function (rb) {  // a year's daily low to high
        area(rb.low, rb.high, rb.label, tint(COLORS[series], 0.22), null);
        // invisible lines so the hover shows the day's low and high
        [[rb.low, "low"], [rb.high, "high"]].forEach(function (c) {
          var p = xy(c[0], null);
          traces.push({x: p.x, y: p.y, mode: "lines", line: {width: 0}, showlegend: false, name: rb.label.replace("low to high", c[1]),
                       hovertemplate: "%{y:.1f} " + data.unit});
        });
      });
      r.lines.filter(function (x) { return x.series === series; }).forEach(function (l) {
        var p = xy(l.values, series === "b" ? localB : localA);
        traces.push({x: p.x, y: p.y, mode: "lines", name: l.label, connectgaps: false, hovertemplate: "%{y:.1f} " + data.unit,
                     line: {color: COLORS[series], width: LINE_WIDTH[l.key]}});
      });
    });
    var fullYear = view.end - view.start >= TrendLogic.DAYS;
    var layout = Object.assign({}, LOOK, {
      margin: {l: 48, r: 16, t: 12, b: 40},
      xaxis: axis({fixedrange: onTouch(), type: "date", range: [TrendLogic.dateFromDay(view.start), TrendLogic.dateFromDay(Math.min(view.end, TrendLogic.DAYS - 0.04))],  // the full year ends on Dec 31, not Jan 1
              title: axisTitle(hourly ? "Date and hour (" + TZ_LABEL + ")" : (fullYear ? "Calendar year (January to December)" : "Date")),
              tickformatstops: [{dtickrange: [null, 172800000], value: "%b %d\n%H:%M"}, {dtickrange: [172800000, 5184000000], value: "%b %d"},
                                {dtickrange: [5184000000, null], value: "%b"}],
              hoverformat: hourly ? "%b %d %H:00" : "%b %d", showgrid: false}),
      yaxis: axis({title: axisTitle(r.anomaly ? "Difference from normal (" + data.unit.split(" ")[0] + ")" : data.unit),
              gridcolor: CHART.grid_color, zeroline: false, fixedrange: onTouch()}),
      showlegend: false, hovermode: "x unified", dragmode: onTouch() ? false : "zoom"
    });
    Plotly.react(node, traces, layout, {responsive: true, displaylogo: false, displayModeBar: false, doubleClick: false});
    node.removeAllListeners("plotly_relayout");
    node.on("plotly_relayout", onZoom);
    window.requestAnimationFrame(function () { Plotly.Plots.resize(node); });  // fit the chart to its cell once the pop-up has its final size
    var extra = [];
    if (hourlyWanted && !hourly) extra.push("No hourly values for the chosen year(s); showing daily values.");
    if (hourly) extra.push("Hourly values are in " + TZ_LABEL + " (local time).");
    if (feature.key === "water_level") extra.push("The newest days are preliminary NOAA values and can still be revised.");
    notes.textContent = r.notes.concat(extra).join(" ");
    return hourly ? "hourly" : "daily";
  }

  // One legend for all four charts: colour = year (line = daily mean or hourly values, tint = daily low to
  // high), and gray for the normal line, the typical range and the extremes
  function swatch(color, ribbon, width) {
    return "<svg width=\"34\" height=\"14\" aria-hidden=\"true\">" +
           (ribbon ? "<rect x=\"0\" y=\"1\" width=\"34\" height=\"12\" fill=\"" + tint(color, 0.22) + "\"/>" : "") +
           "<line x1=\"0\" y1=\"7\" x2=\"34\" y2=\"7\" stroke=\"" + color + "\" stroke-width=\"" + width + "\"/></svg>";
  }
  function box(fill) { return "<svg width=\"22\" height=\"12\" aria-hidden=\"true\"><rect width=\"22\" height=\"12\" fill=\"" + fill + "\"/></svg>"; }
  function legendHtml(s, modes) {
    var out = [];
    function item(svg, text) { out.push("<span class=\"item\">" + svg + text + "</span>"); }
    var what = modes.daily ? " (line: daily mean; tint: daily low to high)" : "";
    item(swatch(COLORS.a, modes.daily, 2.6), s.year + (modes.hourly && !modes.daily ? " (hourly values)" : what));
    if (s.compareYear !== null) item(swatch(COLORS.b, modes.daily, 2.6), s.compareYear);
    if (modes.daily && modes.hourly) item("", "(hourly charts show hourly values, without the tint)");
    item(swatch(NORMAL_COLOR, false, 1.5), "normal (average of the years chosen)");
    item(box(TYPICAL_FILL), "typical range (middle half of years)");
    item(box(EXTREMES_FILL), "lowest low to highest high");
    if (s.anomaly) item("", "<b>showing the difference from normal</b>");
    el("legend").innerHTML = out.join("");
  }

  // By-year chart: one point per year, the average of the daily mean over the visible days
  function drawByYear(feature, data, s) {
    var node = el("chart-" + feature.key), notes = el("notes-" + feature.key);
    if (!data) {
      Plotly.purge(node);
      node.innerHTML = "<p class=\"none\">" + feature.title + ": not measured at " + current.name + " (no data).</p>";
      notes.textContent = "";
      return;
    }
    var r = TrendLogic.byYear(data.stats, s, view, PAGE.byYearMinCoverage);
    var pts = r.points, traces = [];
    if (!pts.length) { Plotly.purge(node); node.innerHTML = "<p class=\"none\">No data.</p>"; notes.textContent = ""; return; }
    var x0 = pts[0].year - 0.5, x1 = pts[pts.length - 1].year + 0.5, unit = data.unit, short = unit.split(" ")[0];
    var hover = "%{x}: %{y:.1f} " + unit + "<br>%{customdata} of " + r.windowDays + " days";
    if (r.typical) traces.push({x: [x0, x1, x1, x0, x0], y: [r.typical.low, r.typical.low, r.typical.high, r.typical.high, r.typical.low],
                                mode: "lines", line: {width: 0}, fill: "toself", fillcolor: TYPICAL_FILL, hoverinfo: "skip", name: "typical range"});
    if (r.average !== null) traces.push({x: [x0, x1], y: [r.average, r.average], mode: "lines", line: {color: NORMAL_COLOR, width: 1.5},
                                         hovertemplate: "normal %{y:.1f} " + unit, name: "normal"});
    if (r.trend) traces.push({x: [r.trend.firstYear, r.trend.lastYear], y: [r.trend.y0, r.trend.y1], mode: "lines",
                              line: {color: CHART.ink_color, width: 1.5, dash: "dash"}, hoverinfo: "skip", name: "trend"});
    var series = {a: s.year, b: s.compareYear};
    traces.push({x: pts.map(function (p) { return p.year; }), y: pts.map(function (p) { return p.value; }), mode: "lines", connectgaps: false,
                 line: {color: CHART.typical_fill, width: 1}, hoverinfo: "skip", showlegend: false});  // joins the years, behind the points
    function dots(list, name, color, size, open) {
      if (!list.length) return;
      traces.push({x: list.map(function (p) { return p.year; }), y: list.map(function (p) { return p.value; }), customdata: list.map(function (p) { return p.n; }),
                   mode: "markers", name: name, hovertemplate: hover, marker: {color: open ? "rgba(0,0,0,0)" : color, size: size, line: {color: color, width: open ? 2 : 0}}});
    }
    var others = pts.filter(function (p) { return p.value !== null && p.year !== series.a && p.year !== series.b; });
    dots(others.filter(function (p) { return p.full; }), "other years", NORMAL_COLOR, 7, false);
    dots(others.filter(function (p) { return !p.full; }), "other years (few days)", NORMAL_COLOR, 7, true);
    ["a", "b"].forEach(function (k) {
      var p = pts.filter(function (q) { return q.year === series[k] && q.value !== null; });
      dots(p, String(series[k]), COLORS[k], 11, p.length && !p[0].full);
    });
    var span = r.windowDays >= TrendLogic.DAYS ? "the whole year" : r.first + " to " + r.last;
    var layout = Object.assign({}, LOOK, {
      margin: {l: 48, r: 16, t: 12, b: 40},
      xaxis: axis({title: axisTitle("Year (each point is the average over " + span + ")"), dtick: 5, showgrid: false, fixedrange: true}),
      yaxis: axis({title: axisTitle(r.anomaly ? "Difference from normal (" + short + ")" : unit), gridcolor: CHART.grid_color, zeroline: false, fixedrange: true}),
      showlegend: false, hovermode: "closest", dragmode: false
    });
    Plotly.react(node, traces, layout, {responsive: true, displaylogo: false, displayModeBar: false});
    node.removeAllListeners("plotly_relayout");  // no zoom here: the time span is set with the controls
    window.requestAnimationFrame(function () { Plotly.Plots.resize(node); });
    var extra = [];
    if (r.trend) extra.push("Trend: " + (r.trend.perDecade >= 0 ? "+" : "") + r.trend.perDecade.toFixed(2) + " " + short + " per decade, " +
                            r.trend.firstYear + "-" + r.trend.lastYear + " (" + r.trend.count + " years).");
    else extra.push("Not enough years with data for a trend.");
    if (pts.some(function (p) { return !p.full && p.value !== null; })) extra.push("Open circles are years with data on fewer than " + Math.round(PAGE.byYearMinCoverage * 100) + "% of these days, or that stop short of the span (a year in progress); they are not in the normal or trend.");
    if (feature.key === "water_level") extra.push("The newest days are preliminary NOAA values and can still be revised.");
    notes.textContent = r.notes.concat(extra).join(" ");
  }

  function legendByYear(s) {
    var out = [];
    function item(svg, text) { out.push("<span class=\"item\">" + svg + text + "</span>"); }
    function dot(color, open) {
      return "<svg width=\"16\" height=\"14\" aria-hidden=\"true\"><circle cx=\"8\" cy=\"7\" r=\"5\" fill=\"" + (open ? "none" : color) + "\" stroke=\"" + color + "\" stroke-width=\"2\"/></svg>";
    }
    item(dot(COLORS.a, false), s.year);
    if (s.compareYear !== null) item(dot(COLORS.b, false), s.compareYear);
    item(dot(NORMAL_COLOR, false), "other years");
    item(dot(NORMAL_COLOR, true), "other years with too few days, or still in progress");
    item(swatch(NORMAL_COLOR, false, 1.5), "normal (average of the years that count)");
    item(box(TYPICAL_FILL), "typical range (middle half of years)");
    item("<svg width=\"34\" height=\"14\" aria-hidden=\"true\"><line x1=\"0\" y1=\"7\" x2=\"34\" y2=\"7\" stroke=\"" + CHART.ink_color + "\" stroke-width=\"1.5\" stroke-dasharray=\"6 4\"/></svg>", "trend");
    if (s.anomaly) item("", "<b>showing the difference from normal</b>");
    el("legend").innerHTML = out.join("");
  }

  // A drag-zoom on any chart sets the visible span for all four; a double-click shows the full year again
  function onZoom(ev) {
    if (ev["xaxis.range[0]"] !== undefined) {
      var a = TrendLogic.dayFromDate(String(ev["xaxis.range[0]"])), b = TrendLogic.dayFromDate(String(ev["xaxis.range[1]"]));
      view = {start: Math.max(0, Math.min(a, b)), end: Math.min(TrendLogic.DAYS, Math.max(a, b))};
      showViewInControls();
    } else if (ev["xaxis.autorange"]) {
      showFullYear();
      return;
    } else {
      return;
    }
    draw();
  }
  // Back to the full year. A double-click on a chart does this itself: Plotly's own reset goes back to the axis range
  // saved when the chart was first drawn, which no longer matches the data once a time span has been chosen.
  function showFullYear() {
    el("span").value = "year"; el("start-month").value = 1; el("start-day").value = 1;
    view = TrendLogic.viewFor(365, 1, 1);
    draw();
  }
  FEATURES.forEach(function (f) {
    el("chart-" + f.key).addEventListener("dblclick", function () { if (el("view").value !== "byyear") showFullYear(); });
  });

  // The title and the at-a-glance number above each chart; the number follows the Year setting
  function fillHeads(datas, s) {
    FEATURES.forEach(function (f, i) {
      var item = GLANCE_ITEMS[i], g = datas[i] && datas[i].glance && datas[i].glance[s.year];
      var html = "<div><h3 class=\"chart-title\">" + f.title + "</h3>";
      if (g) {
        var dir = g.diff > 0 ? "up" : g.diff < 0 ? "down" : "flat";
        var word = g.diff > 0 ? item.up : g.diff < 0 ? item.down : PAGE.glanceSameWord;
        var arrow = g.diff > 0 ? "\u2191 " : g.diff < 0 ? "\u2193 " : "";
        var unit = item.unit.trim(), digits = PAGE.glanceDecimals;
        html += "<p class=\"chart-sub\">" + g.recent.toFixed(digits) + " " + unit + " over the 12 months to " + g.end + ", against " +
          g.baseline.toFixed(digits) + " " + unit + " for the 10 years before</p></div>" +
          "<div class=\"chart-num\"><span class=\"diff " + dir + "\">" + arrow + signed(g.diff) + "</span><span class=\"unit\">" + unit + "</span>" +
          "<span class=\"word word-full " + dir + "\">" + word + "</span><span class=\"word word-short " + dir + "\">" + word.replace(/ than .*/, "") + "</span>" +
          (g.coverage < PAGE.byYearMinCoverage ? "<span class=\"chart-tag\">Partial data: " + Math.round(g.coverage * 100) + "% of days</span>" : "") + "</div>";
      } else {
        html += "</div>";
      }
      el("head-" + f.key).innerHTML = html;
    });
  }

  var drawToken = 0;
  function draw() {
    if (!current) return;
    var token = ++drawToken, station = current.id;
    Promise.all(FEATURES.map(function (f) {
      if (current.features.indexOf(f.key) < 0) return Promise.resolve(null);
      return load(station, f.key).catch(function () { return null; });
    })).then(function (datas) {
      if (token !== drawToken) return;
      fillYears(datas);
      var s = settings();
      fillHeads(datas, s);
      el("resolution").disabled = s.byYear;  // daily or hourly does not apply to the by-year view
      if (s.byYear) {
        FEATURES.forEach(function (f, i) { drawByYear(f, datas[i], s); });
        legendByYear(s);
        return;
      }
      var hourlyWanted = TrendLogic.resolution(s.mode, view.end - view.start, s.autoWeeks) === "hourly";
      return Promise.all(FEATURES.map(function (f) {
        if (!hourlyWanted || !datas[FEATURES.indexOf(f)]) return Promise.resolve({a: null, b: null, stats: null});
        return Promise.all([loadHourly(station, f.key, s.year), loadHourly(station, f.key, s.compareYear), loadHourlyStats(station, f.key)])
          .then(function (h) { return {a: h[0], b: h[1], stats: h[2]}; });
      })).then(function (hourlies) {
        if (token !== drawToken) return;
        var modes = {daily: false, hourly: false};
        FEATURES.forEach(function (f, i) {
          var m = drawFeature(f, datas[i], hourlies[i], s, hourlyWanted);
          if (m) modes[m] = true;
        });
        legendHtml(s, modes);
      });
    });
  }

  // ---- station
  var baseTitle = document.title;
  function sinceText(since) {  // " since December 1986" from "1986-12", or nothing when the station has no data
    if (!since) return "";
    var p = since.split("-");
    return " since " + new Date(Date.UTC(+p[0], +p[1] - 1, 1)).toLocaleString("en-US", {month: "long", year: "numeric", timeZone: "UTC"});
  }
  function showStation(id) {
    current = stationById[id];
    el("station-select").value = id;
    el("station-link").href = current.url;
    el("station-link").textContent = (current.source === "ndbc" ? "NDBC station page" : "CO-OPS station page") + " \u2197";
    el("dlg-kind").textContent = (current.source === "ndbc" ? "Buoy or coastal station, NOAA NDBC" : "Tide station, NOAA CO-OPS") + sinceText(current.since);
    document.title = current.name + " - " + baseTitle;
    history.replaceState(null, "", "#" + id + location.hash.replace(/^#[^&]*/, ""));  // a link with #<station id> opens the same station
    applySelection();
    draw();
  }
  // Phone layout (the CSS decides when it applies): the chart tabs pick which of the four charts shows, and
  // Advanced opens the rest of the controls
  FEATURES.forEach(function (f, i) {
    var b = document.createElement("button");
    b.type = "button"; b.id = "tab-" + f.key; b.setAttribute("role", "tab"); b.textContent = f.title;
    b.addEventListener("click", function () { selectChart(f.key); });
    el("chart-tabs").appendChild(b);
  });
  // The chart shown large (on a phone, the only one shown). A visitor picks it by clicking a smaller chart or a tab; a station
  // that does not measure it shows the first one it does measure. The pick lasts until the page is left.
  var picked = FEATURES[0].key;
  function selectChart(key) { picked = key; applySelection(); }
  function applySelection() {
    var measured = current ? current.features : FEATURES.map(function (f) { return f.key; });
    var key = measured.indexOf(picked) >= 0 ? picked : (measured[0] || FEATURES[0].key), next = 1;
    FEATURES.forEach(function (f) {
      var panel = el("chart-" + f.key).parentNode, isLarge = f.key === key, empty = measured.indexOf(f.key) < 0;
      panel.classList.toggle("featured", isLarge);
      panel.classList.toggle("active", isLarge);
      panel.classList.toggle("empty", empty);
      panel.style.order = isLarge ? 0 : (empty ? 9 : next++);
      el("tab-" + f.key).setAttribute("aria-selected", isLarge ? "true" : "false");
    });
    window.requestAnimationFrame(resizeCharts);
  }
  FEATURES.forEach(function (f) {
    var b = el("enlarge-" + f.key);
    b.setAttribute("aria-label", "Show " + f.title.toLowerCase() + " larger");
    b.addEventListener("click", function () { selectChart(f.key); });
  });
  applySelection();
  function onPhone() { return window.getComputedStyle(el("chart-tabs")).display !== "none"; }
  // A touch screen (a phone or a tablet): charts do not zoom or pan, so a pinch or a drag scrolls the page. The time
  // span controls still zoom. Hover labels and taps keep working.
  function onTouch() { return onPhone() || window.matchMedia("(pointer: coarse)").matches; }
  el("advanced-toggle").addEventListener("click", function () {
    var open = el("advanced").classList.toggle("open");
    el("advanced-toggle").setAttribute("aria-expanded", open ? "true" : "false");
  });
  el("auto-option").textContent = "Auto (hourly under " + PAGE.autoWeeks + " weeks)";  // the number of weeks is a setting (hourly.auto_weeks)
  el("station-select").addEventListener("change", function () { showStation(el("station-select").value); });
  // The station and the settings can come from the link: #8447930&year=2025&compare=2024&span=1w&month=7&day=1&values=hourly&show=anomaly
  var parts = location.hash.slice(1).split("&");
  var params = {};
  parts.slice(1).forEach(function (p) { var kv = p.split("="); params[kv[0]] = kv[1]; });
  if (params.span) el("span").value = params.span;
  if (params.month) el("start-month").value = params.month;
  if (params.day) el("start-day").value = params.day;
  if (params.values) el("resolution").value = params.values;
  if (params.show) el("show").value = params.show;
  if (params.view) el("view").value = params.view;
  if (params.year) pendingYears.a = params.year;
  if (params.compare) pendingYears.b = params.compare;
  applySpanControls();
  showStation(stationById[parts[0]] ? parts[0] : PAGE.stations[0].id);
  function resizeCharts() {
    FEATURES.forEach(function (f) {
      try { Plotly.Plots.resize(el("chart-" + f.key)); } catch (e) { /* nothing drawn there (not measured) */ }
    });
  }
  if (window.ResizeObserver) new ResizeObserver(function () { resizeCharts(); }).observe(el("charts"));  // refit when the grid changes size
  window.addEventListener("resize", function () { resizeCharts(); });
})();
