// Shared map helpers (offline: every layer is a bundled GeoJSON file served by this app).
window.Geo = (function () {
  const css = (name, fallback) =>
    getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

  function pinIcon() {
    return L.divIcon({ className: "geo-pin", html: "<span></span>", iconSize: [24, 32], iconAnchor: [12, 32], popupAnchor: [0, -30] });
  }

  const getJson = (url) => fetch(url).then((r) => r.json());

  // Creates a Leaflet map. `el.dataset.countries` is the URL of countries.json; the other
  // layers (states, lakes, rivers) sit beside it. Detail appears as you zoom in:
  //   lakes/rivers: tier 0 always, tier 4 from zoom 4, tier 6 from zoom 6;  state lines: from zoom 3.
  function createMap(el, options) {
    const opts = options || {};
    const map = L.map(el, {
      preferCanvas: true, minZoom: 1, maxZoom: 9, zoomSnap: 0.5, worldCopyJump: false,
      maxBounds: [[-85, -180], [85, 180]], maxBoundsViscosity: 1.0,
    });
    map.attributionControl.setPrefix(false);
    map.attributionControl.addAttribution("Map: Natural Earth · Places: GeoNames");
    el.style.background = css("--ocean", "#cfe3ee");
    map.setView([25, 10], 2);

    const base = el.dataset.countries.replace(/countries\.json$/, "");
    const ocean = css("--ocean", "#cfe3ee");
    const river = css("--river", "#82afcd");
    const stateLine = css("--state-line", "#b8c0c8");
    const interactive = !!opts.hoverNames;
    const gated = [];                       // [{ minZoom, layer }]

    function addGroups(data, makeLayer) {
      [0, 4, 6].forEach((tier) => {
        const features = data.features.filter((f) => (f.properties.z || 0) === tier);
        if (features.length) gated.push({ minZoom: tier, layer: makeLayer({ type: "FeatureCollection", features }) });
      });
    }

    function sync() {
      const zoom = map.getZoom();
      gated.forEach((g) => {
        const wanted = zoom >= g.minZoom;
        if (wanted && !map.hasLayer(g.layer)) g.layer.addTo(map);
        else if (!wanted && map.hasLayer(g.layer)) map.removeLayer(g.layer);
      });
      if (zoom >= 3) loadStates();
    }

    let statesRequested = false;
    function loadStates() {                 // 3 MB, so fetched only once someone zooms in
      if (statesRequested) return;
      statesRequested = true;
      getJson(base + "states.json").then((data) => {
        gated.push({ minZoom: 3, layer: L.geoJSON(data, { interactive: false, style: { color: stateLine, weight: 0.8, dashArray: "3 3", opacity: 0.9 } }) });
        sync();
      }).catch(() => {});
    }

    Promise.all([
      getJson(el.dataset.countries),
      getJson(base + "lakes.json").catch(() => null),
      getJson(base + "rivers.json").catch(() => null),
    ]).then(([countries, lakes, rivers]) => {
      const land = L.geoJSON(countries, {
        interactive,
        style: { color: css("--border-map", "#9aa7b3"), weight: 0.7, fillColor: css("--land", "#f1ede2"), fillOpacity: 1 },
        onEachFeature: (feature, l) => { if (interactive) l.bindTooltip(String(feature.properties.n), { sticky: true }); },
      }).addTo(map);
      land.bringToBack();
      if (lakes) addGroups(lakes, (fc) => L.geoJSON(fc, {
        interactive,
        style: { stroke: false, fillColor: ocean, fillOpacity: 1 },
        onEachFeature: (feature, l) => { if (interactive && feature.properties.n) l.bindTooltip(String(feature.properties.n), { sticky: true }); },
      }));
      if (rivers) addGroups(rivers, (fc) => L.geoJSON(fc, { interactive: false, style: { color: river, weight: 1.2, opacity: 0.9 } }));
      map.on("zoomend", sync);
      sync();
    }).catch(() => { el.dataset.outlinesFailed = "1"; });

    return map;
  }

  return { createMap, pinIcon };
})();
