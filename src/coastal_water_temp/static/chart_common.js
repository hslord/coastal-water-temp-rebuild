// Pieces shared by the map page script (trend_map.js) and the station page script (station.js): the look of every Plotly
// chart (settings.toml, chart section) and the wording of the at-a-glance numbers. Call ChartCommon(page) with the page's data.
(function (root) {
  "use strict";
  root.ChartCommon = function (PAGE) {
    var CHART = PAGE.chart;  // settings.toml, chart section
    // The look shared by every Plotly chart on the page: fonts, a clear background so the card behind shows, light grid lines
    // and hover labels
    var CLEAR = "rgba(0,0,0,0)";
    var LOOK = {
      font: {family: CHART.font_family, color: CHART.ink_color, size: 12}, paper_bgcolor: CLEAR, plot_bgcolor: CLEAR,
      hoverlabel: {bgcolor: CHART.surface_color, bordercolor: CHART.grid_color, font: {family: CHART.font_family, color: CHART.ink_color, size: 12}}
    };
    function axisTitle(text) { return {text: text, standoff: 8, font: {size: 12, color: CHART.muted_color}}; }
    function axis(extra) {
      return Object.assign({tickfont: {color: CHART.muted_color}, showline: true, linecolor: CHART.grid_color, ticks: "outside", ticklen: 4, tickcolor: CHART.grid_color, automargin: true}, extra);
    }
    function tint(hex, alpha) {
      var n = parseInt(hex.slice(1), 16);
      return "rgba(" + (n >> 16) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + alpha + ")";
    }
    // The at-a-glance items: what each feature's number is called and which words follow it
    var GLANCE_ITEMS = PAGE.features.map(function (f) { return {key: f.key, title: f.glanceTitle, unit: f.glanceUnit, up: f.upWord, down: f.downWord}; });
    function signed(x) { return (x > 0 ? "+" : x < 0 ? "\u2212" : "") + Math.abs(x).toFixed(PAGE.glanceDecimals); }
    function el(id) { return document.getElementById(id); }
    return {CHART: CHART, CLEAR: CLEAR, LOOK: LOOK, axisTitle: axisTitle, axis: axis, tint: tint, GLANCE_ITEMS: GLANCE_ITEMS, signed: signed, el: el};
  };
})(window);
