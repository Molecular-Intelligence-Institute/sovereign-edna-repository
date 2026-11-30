import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { Eye, EyeOff, ShieldAlert } from 'lucide-react';
import { AuthState, apiFetch, TIER_LABELS } from '../api';

interface MapComparisonProps {
  auth: AuthState;
  datasets: Array<{ id: string; title: string; default_consent_tier: string }>;
}

export const SideBySideMap: React.FC<MapComparisonProps> = ({ auth, datasets }) => {
  const [selectedId, setSelectedId] = useState<string>(datasets[0]?.id || '');
  const [mapData, setMapData] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);

  const internalMapRef = useRef<HTMLDivElement | null>(null);
  const publicMapRef = useRef<HTMLDivElement | null>(null);
  const internalLeaflet = useRef<L.Map | null>(null);
  const publicLeaflet = useRef<L.Map | null>(null);

  useEffect(() => {
    if (!selectedId && datasets[0]?.id) {
      setSelectedId(datasets[0].id);
    }
  }, [datasets, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    setError(null);
    apiFetch(`/api/datasets/${selectedId}/map-comparison`, auth)
      .then(setMapData)
      .catch((err) => setError(err.message));
  }, [selectedId, auth]);

  useEffect(() => {
    if (!mapData || !internalMapRef.current || !publicMapRef.current) return;

    if (internalLeaflet.current) {
      internalLeaflet.current.remove();
      internalLeaflet.current = null;
    }
    if (publicLeaflet.current) {
      publicLeaflet.current.remove();
      publicLeaflet.current = null;
    }

    const firstValid = mapData.points.find((p: any) => p.community_view?.decimalLatitude != null);
    const centerLat = firstValid ? firstValid.community_view.decimalLatitude : 47.08;
    const centerLon = firstValid ? firstValid.community_view.decimalLongitude : -122.72;

    const mapLeft = L.map(internalMapRef.current).setView([centerLat, centerLon], 11);
    const mapRight = L.map(publicMapRef.current).setView([centerLat, centerLon], 10);

    L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png', {
      attribution: '&copy; OpenStreetMap & Carto',
      maxZoom: 18,
    }).addTo(mapLeft);

    L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png', {
      attribution: '&copy; OpenStreetMap & Carto',
      maxZoom: 18,
    }).addTo(mapRight);

    const boundsLeft: L.LatLngTuple[] = [];
    const boundsRight: L.LatLngTuple[] = [];

    mapData.points.forEach((pt: any) => {
      const cv = pt.community_view;
      if (cv.decimalLatitude != null && cv.decimalLongitude != null) {
        boundsLeft.push([cv.decimalLatitude, cv.decimalLongitude]);
        const marker = L.circleMarker([cv.decimalLatitude, cv.decimalLongitude], {
          radius: pt.culturally_sensitive ? 8 : 6,
          color: pt.culturally_sensitive ? '#8C521E' : '#1C3829',
          fillColor: pt.culturally_sensitive ? '#D97706' : '#244A37',
          fillOpacity: 0.85,
          weight: 2,
        }).addTo(mapLeft);
        marker.bindPopup(
          `<div style="font-size:12px;">
            <strong>${pt.samp_name}</strong> (${pt.habitat})<br/>
            <span>Exact: ${cv.decimalLatitude.toFixed(5)}, ${cv.decimalLongitude.toFixed(5)}</span>
            ${
              pt.culturally_sensitive
                ? `<br/><strong style="color:#8C521E;">Culturally Protected Site:</strong> ${pt.cultural_sensitivity_note || 'Withheld externally'}`
                : ''
            }
          </div>`
        );
      }

      const pv = pt.public_view;
      if (pv.decimalLatitude != null && pv.decimalLongitude != null) {
        boundsRight.push([pv.decimalLatitude, pv.decimalLongitude]);
        const uncRadius = pv.coordinateUncertaintyInMeters || 1000;
        L.circle([pv.decimalLatitude, pv.decimalLongitude], {
          radius: Math.min(uncRadius, 12000),
          color: '#2563EB',
          fillColor: '#60A5FA',
          fillOpacity: 0.08,
          weight: 1,
          dashArray: '4 4',
        }).addTo(mapRight);

        const pubMarker = L.circleMarker([pv.decimalLatitude, pv.decimalLongitude], {
          radius: 6,
          color: '#1D4ED8',
          fillColor: '#3B82F6',
          fillOpacity: 0.75,
          weight: 1.5,
        }).addTo(mapRight);
        pubMarker.bindPopup(
          `<div style="font-size:12px;">
            <strong>Coarsened Public Point (${pv.applied_precision})</strong><br/>
            <span>Shown at: ${pv.decimalLatitude}, ${pv.decimalLongitude} (±${pv.coordinateUncertaintyInMeters} m)</span><br/>
            <em>${pv.dataGeneralizations}</em>
          </div>`
        );
      }
    });

    if (boundsLeft.length > 1) {
      mapLeft.fitBounds(boundsLeft, { padding: [24, 24] });
    }
    if (boundsRight.length > 1) {
      mapRight.fitBounds(boundsRight, { padding: [32, 32] });
    }

    internalLeaflet.current = mapLeft;
    publicLeaflet.current = mapRight;

    return () => {
      mapLeft.remove();
      mapRight.remove();
      internalLeaflet.current = null;
      publicLeaflet.current = null;
    };
  }, [mapData]);

  const withheldCount =
    mapData?.points?.filter((p: any) => p.public_view?.decimalLatitude == null).length || 0;
  const visiblePublicCount = (mapData?.points?.length || 0) - withheldCount;

  return (
    <div className="space-y-6">
      <div className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h2 className="text-2xl font-serif font-medium text-cedar-900">
            Side-by-Side Location Privacy Map
          </h2>
          <p className="text-sm text-stone-600 mt-1">
            Compare exact sampling locations visible only to our community (left) against what outside
            biodiversity portals see under the current consent tier and cultural protection rules (right).
          </p>
        </div>
        <div className="min-w-[260px]">
          <label className="block text-xs font-medium uppercase tracking-wider text-stone-500 mb-1">
            Select Dataset
          </label>
          <select
            value={selectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="w-full border border-stone-300 rounded-md px-3 py-2 text-sm bg-stonebg focus:outline-none focus:ring-2 focus:ring-cedar-700"
          >
            {datasets.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title} ({TIER_LABELS[d.default_consent_tier]?.title || d.default_consent_tier})
              </option>
            ))}
          </select>
        </div>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-900 px-4 py-3 rounded-md text-sm">
          {error}
        </div>
      )}

      {mapData && (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Community Sovereign Internal View */}
            <div className="bg-white border border-stone-200 rounded-lg overflow-hidden shadow-sm">
              <div className="px-4 py-3 border-b border-stone-200 bg-cedar-50 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Eye className="w-4 h-4 text-cedar-800" />
                  <span className="font-medium text-sm text-cedar-900">
                    Community Internal View (Exact GPS)
                  </span>
                </div>
                <span className="font-mono text-xs bg-white px-2 py-0.5 rounded border border-stone-200">
                  {mapData.points.length} sites shown (±4–6 m)
                </span>
              </div>
              <div ref={internalMapRef} className="h-[390px] w-full" />
              <div className="px-4 py-2.5 bg-stone-50 border-t border-stone-200 text-xs text-stone-600 flex items-center gap-4">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-3 h-3 rounded-full bg-cedar-700 inline-block" /> Standard station
                </span>
                <span className="inline-flex items-center gap-1.5 text-ochre-800 font-medium">
                  <span className="w-3 h-3 rounded-full bg-amber-600 inline-block" /> Culturally sensitive / protected site
                </span>
              </div>
            </div>

            {/* Public / External Portal View */}
            <div className="bg-white border border-stone-200 rounded-lg overflow-hidden shadow-sm">
              <div className="px-4 py-3 border-b border-stone-200 bg-stone-100 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <EyeOff className="w-4 h-4 text-stone-700" />
                  <span className="font-medium text-sm text-stone-900">
                    External / Public Biodiversity View
                  </span>
                </div>
                <span className="font-mono text-xs bg-white px-2 py-0.5 rounded border border-stone-200">
                  {visiblePublicCount} coarsened · {withheldCount} hidden
                </span>
              </div>
              <div className="relative">
                <div ref={publicMapRef} className="h-[390px] w-full" />
                {visiblePublicCount === 0 && (
                  <div className="absolute inset-0 bg-stone-900/65 backdrop-blur-[2px] flex items-center justify-center p-6 z-[500]">
                    <div className="bg-white rounded-lg p-5 max-w-sm text-center shadow-lg border border-stone-200">
                      <ShieldAlert className="w-8 h-8 text-ochre-700 mx-auto mb-2" />
                      <p className="font-serif text-lg font-medium text-stone-900">
                        Zero Coordinates Shared Publicly
                      </p>
                      <p className="text-xs text-stone-600 mt-1">
                        Under the current consent tier (<strong>{mapData.default_consent_tier}</strong>) or
                        community mode (<strong>{mapData.community_participation_mode}</strong>), all{' '}
                        {mapData.points.length} sample coordinates are completely withheld from public view.
                      </p>
                    </div>
                  </div>
                )}
              </div>
              <div className="px-4 py-2.5 bg-stone-50 border-t border-stone-200 text-xs text-stone-600">
                Dashed circles illustrate the coarsened grid uncertainty (±11 km on 10 km grid). Culturally
                sensitive sites are never plotted externally.
              </div>
            </div>
          </div>

          {/* Station Comparison Table */}
          <div className="bg-white border border-stone-200 rounded-lg overflow-hidden shadow-sm">
            <div className="px-5 py-3 border-b border-stone-200 flex items-center justify-between">
              <h3 className="font-serif text-lg font-medium text-stone-900">
                Per-Sample Coordinate Transformation Preview
              </h3>
              <span className="text-xs text-stone-500">
                Policy evaluated live from database rules
              </span>
            </div>
            <div className="overflow-x-auto max-h-72">
              <table className="w-full text-left text-xs">
                <thead className="bg-stone-50 border-b border-stone-200 text-stone-600 sticky top-0">
                  <tr>
                    <th className="px-4 py-2.5">Sample</th>
                    <th className="px-4 py-2.5">Locality & Habitat</th>
                    <th className="px-4 py-2.5">Community Exact</th>
                    <th className="px-4 py-2.5">Workspace View</th>
                    <th className="px-4 py-2.5">Public / OBIS-GBIF View</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {mapData.points.map((pt: any) => (
                    <tr
                      key={pt.sample_id}
                      className={pt.culturally_sensitive ? 'bg-amber-50/60' : 'hover:bg-stone-50'}
                    >
                      <td className="px-4 py-2 font-mono font-medium text-stone-900">
                        {pt.samp_name}
                        {pt.culturally_sensitive && (
                          <span className="ml-2 inline-block px-1.5 py-0.5 text-[10px] rounded bg-amber-200/80 text-amber-950 font-sans">
                            Protected
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-2 text-stone-700">
                        <div>{pt.geo_loc_name}</div>
                        <div className="text-stone-500">{pt.habitat}</div>
                      </td>
                      <td className="px-4 py-2 font-mono text-cedar-800">
                        {pt.community_view.decimalLatitude}, {pt.community_view.decimalLongitude}
                      </td>
                      <td className="px-4 py-2 font-mono text-stone-700">
                        {pt.workspace_view.decimalLatitude != null
                          ? `${pt.workspace_view.decimalLatitude}, ${pt.workspace_view.decimalLongitude} (${pt.workspace_view.applied_precision})`
                          : 'WITHHELD'}
                      </td>
                      <td className="px-4 py-2 font-mono">
                        {pt.public_view.decimalLatitude != null ? (
                          <span className="text-blue-800">
                            {pt.public_view.decimalLatitude}, {pt.public_view.decimalLongitude} (
                            {pt.public_view.applied_precision})
                          </span>
                        ) : (
                          <span className="text-ochre-800 font-semibold">WITHHELD</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
