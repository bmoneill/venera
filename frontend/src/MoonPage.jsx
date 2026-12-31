import { useState, useEffect } from 'react'
import { fetchMoon } from './api'
import EventTime from './EventTime'
import LocationField from './LocationField'
import { EMPTY_LOCATION, locationQuery, placeName } from './observerLocation'
import './MoonPage.css'

// Altitude and azimuth only mean something for a particular place.
const LOCATION_FIELDS = ['altitude_degrees', 'azimuth_degrees']

const FIELDS = [
    { key: 'ra_hours', label: 'Right Ascension', unit: 'h', icon: '↔' },
    { key: 'dec_degrees', label: 'Declination', unit: '°', icon: '↕' },
    { key: 'altitude_degrees', label: 'Altitude', unit: '°', icon: '▲' },
    { key: 'azimuth_degrees', label: 'Azimuth', unit: '°', icon: '◎' },
    { key: 'distance_km', label: 'Distance', unit: 'km', icon: '⊙' },
    { key: 'phase_pct', label: 'Phase', unit: '%', icon: '◑' },
]

function formatValue(key, raw) {
    if (raw === undefined || raw === null) return '—'
    const n = parseFloat(raw)
    if (isNaN(n)) return String(raw)
    if (key === 'distance_km')
        return n.toLocaleString(undefined, { maximumFractionDigits: 0 })
    if (key === 'ra_hours') return n.toFixed(4)
    return n.toFixed(2)
}

/**
 * MoonPage displays the Moon's current position and phase, plus its altitude
 * and azimuth once the visitor chooses a location.
 */
export default function MoonPage() {
    const [location, setLocation] = useState(EMPTY_LOCATION)
    const [observer, setObserver] = useState(null)
    const [moon, setMoon] = useState(null)
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState(null)

    useEffect(() => {
        let cancelled = false
        setLoading(true)
        setError(null)

        fetchMoon(observer && locationQuery(observer))
            .then((data) => {
                if (!cancelled) {
                    setMoon(data)
                    setLoading(false)
                }
            })
            .catch((err) => {
                if (!cancelled) {
                    setError(err.message)
                    setLoading(false)
                }
            })

        return () => {
            cancelled = true
        }
    }, [observer])

    function handleSubmit(event) {
        event.preventDefault()
        // A copy, so that showing the same location again fetches again.
        if (locationQuery(location)) setObserver({ ...location })
    }

    // Without a location in the answer, any altitude and azimuth in it are
    // for some other place.
    const observed = Boolean(observer && moon?.location)
    const fields = observed
        ? FIELDS
        : FIELDS.filter(({ key }) => !LOCATION_FIELDS.includes(key))

    return (
        <div className="moon-container">
            <form className="moon-form" onSubmit={handleSubmit}>
                <LocationField
                    value={location}
                    onChange={setLocation}
                    onChoose={setObserver}
                />
                <button
                    className="search-btn"
                    type="submit"
                    disabled={loading || !locationQuery(location)}
                >
                    Show
                </button>
            </form>

            {loading && (
                <div className="state-card">
                    <div className="spinner" aria-label="Loading" />
                    <p className="state-text">Acquiring lunar position…</p>
                </div>
            )}

            {error && (
                <div className="state-card error-card">
                    <span className="error-icon">⚠</span>
                    <p className="state-text">Failed to fetch moon data</p>
                    <p className="error-detail">{error}</p>
                </div>
            )}

            {moon && !loading && !error && (
                <div className="moon-card">
                    <div className="moon-card-header">
                        <span className="moon-icon">🌕</span>
                        <div>
                            <h2 className="moon-title">The Moon</h2>
                            <p className="moon-timestamp">
                                {moon.time ? (
                                    <EventTime iso={moon.time} />
                                ) : (
                                    'Current position'
                                )}
                            </p>
                            <p className="moon-timestamp">
                                {observed
                                    ? `Observed from ${placeName(observer, moon.location)}`
                                    : observer
                                      ? 'Altitude and azimuth are not available'
                                      : 'Choose a location to see altitude and azimuth'}
                            </p>
                        </div>
                    </div>

                    <div className="data-grid">
                        {fields.map(({ key, label, unit, icon }) => (
                            <div className="data-cell" key={key}>
                                <span className="data-icon" aria-hidden="true">
                                    {icon}
                                </span>
                                <span className="data-label">{label}</span>
                                <span className="data-value">
                                    {formatValue(key, moon[key])}
                                    <span className="data-unit">{unit}</span>
                                </span>
                            </div>
                        ))}
                    </div>
                </div>
            )}
        </div>
    )
}
