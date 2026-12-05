const QuasiHexMap = (() => {
  const minAddressZoom = 18;
  const wrapLongitude = (lon) => ((lon + 180) % 360 + 360) % 360 - 180;

  function viewportValues(map) {
    const bounds = map.getBounds();
    const span = bounds.getEast() - bounds.getWest();
    const west = wrapLongitude(bounds.getWest());
    return {
      south: bounds.getSouth(),
      west: span >= 360 ? -180 : west,
      north: bounds.getNorth(),
      east: span >= 360 ? 180 : wrapLongitude(west + span),
    };
  }

  function rectangle(map, bounds, options) {
    const [south, west, north, east] = bounds;
    const shift = Math.round((map.getCenter().lng - (west + east) / 2) / 360) * 360;
    return L.rectangle([[south, west + shift], [north, east + shift]], options);
  }

  function gridOverlay(map, status) {
    const renderer = L.canvas();
    const overlay = L.layerGroup().addTo(map);
    let enabled = false;
    let pending;
    let timer;

    function preview() {
      const bounds = map.getBounds();
      const zoom = map.getZoom();
      if (zoom < 6) {
        status.textContent = 'Zoom in to see the grid.';
        return;
      }
      const side = zoom < 15 ? 500 : 100;
      const latRadius = side / 111320;
      const rowStep = 1.5 * latRadius;
      const firstRow = Math.floor((bounds.getSouth() + 90) / rowStep);
      const lastRow = Math.ceil((bounds.getNorth() + 90) / rowStep);
      let count = 0;
      for (let row = firstRow; row <= lastRow && count < 3000; row++) {
        const lat = row * rowStep - 90;
        const lonRadius = latRadius / Math.max(0.001, Math.cos(lat * Math.PI / 180));
        const colStep = Math.sqrt(3) * lonRadius;
        const shift = row % 2 * colStep / 2;
        const firstCol = Math.floor((bounds.getWest() + 180 - shift) / colStep);
        const lastCol = Math.ceil((bounds.getEast() + 180 - shift) / colStep);
        for (let col = firstCol; col <= lastCol && count < 3000; col++) {
          const lon = col * colStep + shift - 180;
          const vertices = Array.from({ length: 6 }, (_, index) => {
            const angle = index * Math.PI / 3 - Math.PI / 6;
            return [lat + latRadius * Math.sin(angle), lon + lonRadius * Math.cos(angle)];
          });
          overlay.addLayer(L.polygon(vertices, {
            renderer, color: '#38bdf8', weight: 1, fill: false, interactive: false,
          }));
          count++;
        }
      }
      status.textContent = 'Hexagonal preview. Zoom to 18 for address boundaries.';
    }

    async function render() {
      if (!enabled) return;
      if (map.getZoom() < minAddressZoom) {
        preview();
        return;
      }
      const request = new AbortController();
      pending = request;
      status.textContent = 'Loading address boundaries…';
      try {
        const response = await QuasiHexPrivacy.api('/api/grid', viewportValues(map),
          { signal: request.signal });
        if (!response.ok) throw new Error('Grid request failed');
        const data = await response.json();
        if (request.signal.aborted) return;
        for (const bounds of data.cells) {
          overlay.addLayer(rectangle(map, bounds, {
            renderer, color: '#f87171', weight: 1, fill: false, interactive: false,
          }));
        }
        status.textContent = data.truncated ? 'Grid capped. Zoom in to see all boundaries.' : 'Address boundaries';
      } catch (error) {
        if (!request.signal.aborted) status.textContent = 'Address boundaries could not load.';
      }
    }

    function scheduleRender() {
      pending?.abort();
      clearTimeout(timer);
      overlay.clearLayers();
      status.textContent = '';
      if (enabled) timer = setTimeout(render, 100);
    }

    map.on('moveend resize', scheduleRender);
    return (show) => {
      enabled = show;
      scheduleRender();
    };
  }

  return { gridOverlay, rectangle, viewportValues, wrapLongitude };
})();
