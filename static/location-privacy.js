// Load before third-party resources. Legacy links remain inputs, never outputs.
const QuasiHexPrivacy = (() => {
  const url = new URL(window.location.href);
  const initial = Object.fromEntries(url.searchParams);
  const locationKeys = [
    'lat', 'lon', 'name', 'accuracy', 'south', 'west', 'north', 'east', 'zoom', 'buffer_km',
  ];
  const hasLocation = locationKeys.some(key => url.searchParams.has(key));
  locationKeys.forEach(key => url.searchParams.delete(key));
  if (hasLocation) window.history.replaceState(null, '', url.pathname + url.search + url.hash);

  function takeInitialLocation() {
    const values = { name: initial.name, lat: initial.lat, lon: initial.lon };
    Object.keys(initial).forEach(key => delete initial[key]);
    return values;
  }

  function api(path, values, options = {}) {
    return fetch(path, {
      ...options, method: 'POST', cache: 'no-store',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(values),
    });
  }

  function openMap(values) {
    const form = document.createElement('form');
    form.method = 'POST';
    form.action = '/hex-view';
    form.target = '_blank';
    form.rel = 'noopener';
    form.autocomplete = 'off';
    form.hidden = true;
    for (const [name, value] of Object.entries(values)) {
      const input = document.createElement('input');
      input.type = 'hidden';
      input.name = name;
      input.value = String(value);
      form.append(input);
    }
    document.body.append(form);
    try { form.submit(); } finally { form.remove(); }
  }

  async function download(path, values, filename) {
    const response = await api(path, values);
    if (!response.ok) throw new Error('Export failed (' + response.status + ')');
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.append(link);
    try { link.click(); } finally {
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  }

  return { takeInitialLocation, api, openMap, download };
})();
