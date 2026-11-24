// Map page: station markers on a Leaflet map; a click opens a large pop-up with the four charts (Plotly)
// and the settings. Each chart shows a year's daily high, mean and low (or its hourly values when zoomed
// in) over a gray band of the lowest and highest value ever recorded on each day, optionally with a
// second year. What to draw: trend_logic.js. Page data: window.MAP_PAGE.
(function () {
  "use strict";
  var PAGE = window.MAP_PAGE;  // {regionId, timezone, autoWeeks, stations: [{id, name, source, lat, lon, url, features, hourly}]}
  var FEATURES = [
    {key: "water_temp", title: "Water temperature"},
    {key: "air_temp", title: "Air temperature"},
    {key: "wind", title: "Wind speed"},
    {key: "water_level", title: "Water level (observed)"}
  ];
  // The selected year is blue and the compare year orange. A year's daily high, mean and low share
  // one colour: the mean is thick, the high dashed and the low dotted.
  var COLORS = {a: "#2a78d6", b: "#eb6834"};
  var STYLES = {
    max: {dash: "dash", width: 1.5},
    mean: {dash: "solid", width: 3},
    min: {dash: "dot", width: 1.5},
    hourly: {dash: "solid", width: 1.8}
  };
  var RANGE_FILL = "#dcdbd6";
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
  var current = null;  // the station shown in the pop-up
  var currentYear = new Date().getFullYear();
  var stationById = {};
  PAGE.stations.forEach(function (s) { stationById[s.id] = s; });

  function el(id) { return document.getElementById(id); }

  // ---- map
  var map = L.map("map");
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 12, attribution: "&copy; <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a> contributors"
  }).addTo(map);
  var bounds = [];
  PAGE.stations.forEach(function (s) {
    var buoy = s.source === "ndbc";
    var marker = L.circleMarker([s.lat, s.lon], {
      radius: 8, weight: 2, color: "#0b0b0b", fillColor: buoy ? "#ffffff" : "#0b0b0b", fillOpacity: 1
    }).addTo(map);
    marker.bindTooltip(s.name + " (" + s.id + ")");
    marker.on("click", function () { openStation(s.id); });
    bounds.push([s.lat, s.lon]);
  });
  map.fitBounds(bounds, {padding: [30, 30]});

  // ---- station list (keyboard and screen reader access to the same stations)
  PAGE.stations.forEach(function (s) {
    var li = document.createElement("li");
    var b = document.createElement("button");
    b.type = "button";
    b.textContent = s.name + " (" + s.id + ", " + (s.source === "ndbc" ? "buoy" : "tide station") + ")";
    b.addEventListener("click", function () { openStation(s.id); });
    li.appendChild(b);
    el("station-list").appendChild(li);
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
      smoothDays: parseInt(el("smooth").value, 10) || 1,
      mode: el("resolution").value,
      autoWeeks: parseInt(el("auto-weeks").value, 10) || PAGE.autoWeeks
    };
  }

  // The time span controls (a span and a start date) set the visible span; a zoom on a chart sets it too
  function applySpanControls() {
    var span = el("span").value;
    if (span === "custom") return;
    var d = parseInt(el("start-day").value, 10) || 1;
    view = TrendLogic.viewFor(TrendLogic.PRESET_DAYS[span], parseInt(el("start-month").value, 10), Math.max(1, Math.min(31, d)));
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
  ["year", "compare-year", "from-year", "to-year", "smooth", "resolution", "auto-weeks"].forEach(function (id) {
    el(id).addEventListener("input", draw);
    el(id).addEventListener("change", draw);
  });
  el("reset").addEventListener("click", function () {
    el("year").value = currentYear; el("compare-year").value = ""; el("from-year").value = ""; el("to-year").value = "";
    el("smooth").value = 1; el("resolution").value = "auto"; el("auto-weeks").value = PAGE.autoWeeks;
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
  function loadHourly(station, feature, year) {  // the year's 8760 hourly values, or null when there is no hourly file
    if (year === null || (current.hourly[feature] || []).indexOf(year) < 0) return Promise.resolve(null);
    return getJson("data/" + PAGE.regionId + "/hourly/" + station + "_" + feature + "_" + year + ".json")
      .then(function (d) { return d.values; }).catch(function () { return null; });
  }

  // ---- charts
  function seriesTraces(lines, xs, from, to, perDay) {
    return lines.map(function (l) {
      var st = STYLES[l.key];
      return {x: xs, y: l.values.slice(from, to), mode: "lines", name: l.label, connectgaps: false,
              line: {color: COLORS[l.series], dash: st.dash, width: st.width}};
    });
  }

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
    var r = hourly ? TrendLogic.hourlyChart(data.stats, hourlyData.a, hourlyData.b, s, localA.day) : TrendLogic.chart(data.stats, s);
    var perDay = hourly ? 24 : 1;
    var length = r.lines.length ? r.lines[0].values.length : (r.range ? r.range.low.length : 0);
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
    if (r.range) {  // the gray band first, so the lines sit on top of it
      var low = xy(r.range.low, localA), high = xy(r.range.high, localA);
      traces.push({x: low.x, y: low.y, mode: "lines", line: {width: 0}, hoverinfo: "skip", showlegend: false});
      traces.push({x: high.x, y: high.y, mode: "lines", line: {width: 0}, fill: "tonexty", fillcolor: RANGE_FILL,
                   name: r.range.label, hoverinfo: "skip"});
    }
    r.lines.forEach(function (l) {
      var st = STYLES[l.key], p = xy(l.values, l.series === "b" ? localB : localA);
      traces.push({x: p.x, y: p.y, mode: "lines", name: l.label, connectgaps: false, hovertemplate: "%{y:.1f} " + data.unit,
                   line: {color: COLORS[l.series], dash: st.dash, width: st.width}});
    });
    var fullYear = view.end - view.start >= TrendLogic.DAYS;
    var layout = {
      title: {text: feature.title + " at " + current.name + " (" + current.id + ")", font: {size: 14}, x: 0.01, xanchor: "left"},
      margin: {l: 70, r: 15, t: 34, b: 60},
      xaxis: {type: "date", range: [TrendLogic.dateFromDay(view.start), TrendLogic.dateFromDay(Math.min(view.end, TrendLogic.DAYS - 0.04))],  // the full year ends on Dec 31, not Jan 1
              title: {text: hourly ? "Date and hour (" + TZ_LABEL + ")" : (fullYear ? "Calendar year (January to December)" : "Date"), standoff: 8},
              tickformatstops: [{dtickrange: [null, 172800000], value: "%b %d\n%H:%M"}, {dtickrange: [172800000, 5184000000], value: "%b %d"},
                                {dtickrange: [5184000000, null], value: "%b"}],
              hoverformat: hourly ? "%b %d %H:00" : "%b %d", showgrid: false},
      yaxis: {title: {text: data.unit + (!hourly && s.smoothDays > 1 ? ", " + s.smoothDays + "-day average" : "")}, gridcolor: "#e6e5e1", zeroline: false},
      showlegend: false, hovermode: "x unified", dragmode: "zoom", paper_bgcolor: "#ffffff", plot_bgcolor: "#ffffff"
    };
    Plotly.react(node, traces, layout, {responsive: true, displaylogo: false, displayModeBar: false, doubleClick: "reset"});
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

  // One legend for all four charts: colour = year, line style = daily high / mean / low, gray = the band
  function line(color, dash, width) {
    return "<svg width=\"34\" height=\"10\" aria-hidden=\"true\"><line x1=\"0\" y1=\"5\" x2=\"34\" y2=\"5\" stroke=\"" + color +
           "\" stroke-width=\"" + width + "\"" + (dash ? " stroke-dasharray=\"" + dash + "\"" : "") + "/></svg>";
  }
  function legendHtml(s, modes) {
    var ink = "#52514e", out = [];
    out.push("<span class=\"item\">" + line(COLORS.a, "", 3) + s.year + "</span>");
    if (s.compareYear !== null) out.push("<span class=\"item\">" + line(COLORS.b, "", 3) + s.compareYear + "</span>");
    if (modes.daily) {
      out.push("<span class=\"item\">" + line(ink, "", 3) + "daily mean</span>");
      out.push("<span class=\"item\">" + line(ink, "8 4", 1.5) + "daily high</span>");
      out.push("<span class=\"item\">" + line(ink, "2 3", 1.5) + "daily low</span>");
    }
    if (modes.hourly) out.push("<span class=\"item\">" + line(ink, "", 1.8) + "hourly values</span>");
    out.push("<span class=\"item\"><svg width=\"22\" height=\"12\" aria-hidden=\"true\"><rect width=\"22\" height=\"12\" fill=\"" + RANGE_FILL +
             "\"/></svg>lowest daily low to highest daily high in the chosen years</span>");
    el("legend").innerHTML = out.join("");
  }

  // A drag-zoom on any chart sets the visible span for all four; a double-click shows the full year again
  function onZoom(ev) {
    if (ev["xaxis.range[0]"] !== undefined) {
      var a = TrendLogic.dayFromDate(String(ev["xaxis.range[0]"])), b = TrendLogic.dayFromDate(String(ev["xaxis.range[1]"]));
      view = {start: Math.max(0, Math.min(a, b)), end: Math.min(TrendLogic.DAYS, Math.max(a, b))};
      showViewInControls();
    } else if (ev["xaxis.autorange"]) {
      el("span").value = "year"; el("start-month").value = 1; el("start-day").value = 1;
      view = TrendLogic.viewFor(365, 1, 1);
    } else {
      return;
    }
    draw();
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
      var hourlyWanted = TrendLogic.resolution(s.mode, view.end - view.start, s.autoWeeks) === "hourly";
      return Promise.all(FEATURES.map(function (f) {
        if (!hourlyWanted || !datas[FEATURES.indexOf(f)]) return Promise.resolve({a: null, b: null});
        return Promise.all([loadHourly(station, f.key, s.year), loadHourly(station, f.key, s.compareYear)])
          .then(function (h) { return {a: h[0], b: h[1]}; });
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

  // ---- pop-up
  var dialog = el("dialog"), lastFocus = null;
  function openStation(id) {
    current = stationById[id];
    el("station-select").value = id;
    el("station-link").href = current.url;
    el("station-link").textContent = current.source === "ndbc" ? "NDBC station page" : "CO-OPS station page";
    if (!dialog.open) { lastFocus = document.activeElement; dialog.showModal(); }
    history.replaceState(null, "", "#" + id + location.hash.replace(/^#[^&]*/, ""));  // a link with #<station id> opens the same station
    draw();
  }
  el("auto-weeks").value = PAGE.autoWeeks;
  el("station-select").addEventListener("change", function () { openStation(el("station-select").value); });
  el("close").addEventListener("click", function () { dialog.close(); });
  dialog.addEventListener("click", function (e) { if (e.target === dialog) dialog.close(); });  // click on the backdrop
  dialog.addEventListener("close", function () {
    history.replaceState(null, "", location.pathname + location.search);
    if (lastFocus) lastFocus.focus();
  });
  // A link can open a station with settings: page.html#8447930&year=2025&compare=2024&span=1w&month=7&day=1&values=hourly
  var parts = location.hash.slice(1).split("&");
  if (stationById[parts[0]]) {
    var params = {};
    parts.slice(1).forEach(function (p) { var kv = p.split("="); params[kv[0]] = kv[1]; });
    if (params.span) el("span").value = params.span;
    if (params.month) el("start-month").value = params.month;
    if (params.day) el("start-day").value = params.day;
    if (params.values) el("resolution").value = params.values;
    if (params.year) pendingYears.a = params.year;
    if (params.compare) pendingYears.b = params.compare;
    applySpanControls();
    openStation(parts[0]);
  }
  function resizeCharts() {
    FEATURES.forEach(function (f) {
      try { Plotly.Plots.resize(el("chart-" + f.key)); } catch (e) { /* nothing drawn there (not measured) */ }
    });
  }
  if (window.ResizeObserver) new ResizeObserver(function () { if (dialog.open) resizeCharts(); }).observe(el("charts"));  // refit when the grid changes size
  window.addEventListener("resize", function () { if (dialog.open) resizeCharts(); });
})();
