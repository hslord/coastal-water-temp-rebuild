// Map page: station markers on a Leaflet map, the region's at-a-glance cards and the ranking plots (Plotly). A station's
// marker, its entry in the list and its bar in a ranking plot all open that station's page (station.js).
// Page data: window.MAP_PAGE.
(function () {
  "use strict";
  var PAGE = window.MAP_PAGE;  // {regionId, stationPage, byYearMinCoverage, glanceMinCoverage, glanceDecimals, features: [{key, title, glanceTitle, glanceUnit, upWord, downWord}], chart, trends: {start, end, decimals, confidence, labelChars, labelPad, minYearShare, plots: [{key, title, unit, rows: [{id, name, slope, half, years}]}]}, glanceSameWord, glance: {asOf, stations, region}, stations: [{id, name, source, lat, lon}]}
  var C = ChartCommon(PAGE), CHART = C.CHART, CLEAR = C.CLEAR, LOOK = C.LOOK, axis = C.axis, GLANCE_ITEMS = C.GLANCE_ITEMS, signed = C.signed, el = C.el;
  function openStation(id) { window.location.href = PAGE.stationPage + "#" + id; }
  function stationHref(id) { return PAGE.stationPage + "#" + id; }

  // ---- at a glance: the last 12 months against the 10 years before (glance.py)
  function glanceCards(byFeature, regionWide) {  // byFeature: {feature: {recent, baseline, diff, n, of}}
    return GLANCE_ITEMS.map(function (it) {
      var g = byFeature[it.key];
      if (!g) return "<div class=\"card\"><div class=\"card-title\">" + it.title + "</div><div class=\"card-word\">Not enough data</div></div>";
      var dir = g.diff > 0 ? "up" : g.diff < 0 ? "down" : "flat";
      var word = g.diff > 0 ? it.up : g.diff < 0 ? it.down : PAGE.glanceSameWord;
      var arrow = g.diff > 0 ? "\u2191 " : g.diff < 0 ? "\u2193 " : "";
      var unit = it.unit.trim(), digits = PAGE.glanceDecimals;
      var foot = regionWide ? g.n + " of " + g.of + " stations" + (g.partial ? " (" + g.partial + " with partial data)" : "")
        : g.coverage < PAGE.byYearMinCoverage ? "Partial data: " + Math.round(g.coverage * 100) + "% of days" : "";
      return "<div class=\"card\"><div class=\"card-title\">" + it.title + "</div>" +
        "<div class=\"card-main " + dir + "\"><span class=\"diff\">" + arrow + signed(g.diff) + "</span><span class=\"unit\">" + unit + "</span></div>" +
        "<div class=\"card-word " + dir + "\">" + word + "</div>" +
        "<div class=\"card-detail\">" + g.recent.toFixed(digits) + " " + unit + (g.end ? " 12 months to " + g.end : " last 12 months") +
        "<br>" + g.baseline.toFixed(digits) + " " + unit + " 10-year average</div>" +
        (foot ? "<div class=\"card-foot\">" + foot + "</div>" : "") + "</div>";
    }).join("");
  }
  el("glance-region").innerHTML = glanceCards(PAGE.glance.region, true);
  (function () {
    var days = Object.keys(PAGE.glance.asOf).map(function (k) { return PAGE.glance.asOf[k]; }).sort();
    el("glance-note").textContent = "Each number is the average of the daily values over the last 365 days (through " +
      (days.length ? days[days.length - 1] : "the latest data") + ") minus the average over the 3,650 days before that. " +
      "Daily high tide is the highest hourly observed water level of each day, so it includes storm surge. " +
      "A station counts only with data on at least " + Math.round(PAGE.glanceMinCoverage * 100) + "% of the days in both periods, and is marked partial under " + Math.round(PAGE.byYearMinCoverage * 100) + "%. " +
      "Region numbers average the stations that count; tide levels exist only at tide stations.";
  })();

  // ---- ranking plots: each station's change per decade (trends.py), largest first; click a bar to open the station's charts
  (function () {
    var T = PAGE.trends;
    var d = T.decimals;
    function signedNum(x) { return (x > 0 ? "+" : x < 0 ? "\u2212" : "") + Math.abs(x).toFixed(d); }
    el("trend-key").innerHTML = "<span class=\"key-box\" style=\"background:" + CHART.trend_clear + "\"></span>Clear trend (the " +
      Math.round(T.confidence * 100) + "% range is entirely above or below zero)<span class=\"key-box\" style=\"background:" +
      CHART.trend_unclear + "\"></span>No clear change (the range includes zero)";
    T.plots.forEach(function (p) {
      var box = document.createElement("div");
      box.className = "panel";
      box.innerHTML = "<h3>" + p.title + "</h3><p class=\"plot-unit\">" + p.unit + "</p><div id=\"trend-" + p.key + "\"></div>";
      el("trend-plots").appendChild(box);
    });
    T.plots.forEach(function (p) {  // drawn after every panel is in place, so each plot is sized to its final column
      var node = el("trend-" + p.key);
      if (!p.rows.length) { node.innerHTML = "<p class=\"none\">Not enough data.</p>"; return; }
      var clear = function (r) { return r.slope - r.half > 0 || r.slope + r.half < 0; };
      var label = function (name) { return name.length > T.labelChars ? name.slice(0, T.labelChars - 1).trim() + "\u2026" : name; };
      var ink = CHART.ink_color;
      var slopes = p.rows.map(function (r) { return r.slope; });
      var low = Math.min(0, Math.min.apply(null, slopes)), high = Math.max(0, Math.max.apply(null, slopes));
      var pad = (high - low) * T.labelPad;  // room past the longest bar on each side for its value label
      var xRange = [low < 0 ? low - pad : 0, high + pad];
      Plotly.newPlot(node, [{
        type: "bar", orientation: "h", y: p.rows.map(function (r) { return r.name; }), x: p.rows.map(function (r) { return r.slope; }),
        marker: {color: p.rows.map(function (r) { return clear(r) ? CHART.trend_clear : CHART.trend_unclear; })},
        text: p.rows.map(function (r) { return signedNum(r.slope); }), textposition: "outside", cliponaxis: false, textfont: {color: ink},
        customdata: p.rows.map(function (r) { return [signedNum(r.slope), r.half.toFixed(d), r.years, r.id]; }),
        hovertemplate: "<b>%{y}</b><br>%{customdata[0]} \u00b1 %{customdata[1]} " + p.unit + "<br>%{customdata[2]} years of data<extra></extra>"
      }], {
        height: 56 + 28 * p.rows.length, margin: {l: 8, r: 56, t: 8, b: 40}, showlegend: false, bargap: 0.3, dragmode: false,
        font: LOOK.font, paper_bgcolor: CLEAR, plot_bgcolor: CLEAR, hoverlabel: LOOK.hoverlabel,
        xaxis: axis({fixedrange: true, range: xRange, zeroline: true, zerolinecolor: ink, zerolinewidth: 1.5, gridcolor: CHART.grid_color, tickformat: "." + d + "f"}),
        yaxis: {fixedrange: true, autorange: "reversed", automargin: true, ticks: "outside", ticklen: 10, tickcolor: CLEAR, tickvals: p.rows.map(function (r) { return r.name; }), ticktext: p.rows.map(function (r) { return label(r.name); })}
      }, {displayModeBar: false, responsive: true});
      node.on("plotly_click", function (ev) { openStation(p.rows[ev.points[0].pointIndex].id); });
    });
    el("trend-note").textContent = "Each bar is how much a station's yearly average changed per decade, from a straight line through " +
      "its yearly averages for " + T.start + " to " + T.end + ". A gray bar means the " + Math.round(T.confidence * 100) + "% range for that " +
      "trend includes zero, so there is no clear change; the range is in the tooltip, and stations with close bars are effectively tied. " +
      "A year counts with data on at least " + Math.round(PAGE.byYearMinCoverage * 100) + "% of its days, and a station is ranked with " +
      Math.round(T.minYearShare * 100) + "% of the years. Tide is the average of each day's highest observed water level, at tide stations only. " +
      "Tidal range varies over an 18.6-year cycle, so tide trends need a record longer than that. The range treats years as independent, " +
      "so the true uncertainty is somewhat wider. Click a bar to open the station.";
  })();

  // ---- map
  var map = L.map("map");
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 12, attribution: "&copy; <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a> contributors"
  }).addTo(map);
  var bounds = [];
  PAGE.stations.forEach(function (s) {
    var ndbc = s.source === "ndbc";  // buoys and coastal stations: hollow markers
    var marker = L.circleMarker([s.lat, s.lon], {
      radius: 8, weight: 2, color: CHART.ink_color, fillColor: ndbc ? CHART.surface_color : CHART.ink_color, fillOpacity: 1
    }).addTo(map);
    marker.bindTooltip(s.name + " (" + s.id + ")");
    marker.on("click", function () { openStation(s.id); });
    bounds.push([s.lat, s.lon]);
  });
  map.fitBounds(bounds, {padding: [30, 30]});

  // ---- station list (keyboard and screen reader access to the same stations): each one links to its charts
  PAGE.stations.forEach(function (s) {
    var li = document.createElement("li");
    var a = document.createElement("a");
    a.href = stationHref(s.id);
    a.textContent = s.name + " (" + s.id + ", " + (s.source === "ndbc" ? "NDBC buoy or station" : "tide station") + ")";
    li.appendChild(a);
    el("station-list").appendChild(li);
  });
})();
