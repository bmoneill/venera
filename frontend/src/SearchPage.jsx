import { useState } from 'react'
import { searchObject } from './api'
import { equipmentLabel } from './equipment'
import LocationField from './LocationField'
import ObjectField from './ObjectField'
import { EMPTY_LOCATION, locationQuery, placeName } from './observerLocation'
import WeatherCredit from './WeatherCredit'
import './SearchPage.css'

/**
 * SearchPage lets users look up a celestial object by name,
 * from a given observer location (a municipality name or raw lat/long
 * coordinates), and displays its position: right ascension, declination,
 * altitude, azimuth, and distance.
 */
export default function SearchPage() {
    const [query, setQuery] = useState('')
    const [location, setLocation] = useState(EMPTY_LOCATION)
    const [result, setResult] = useState(null)
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState(null)
    const [lastQuery, setLastQuery] = useState('')

    async function handleSearch(e) {
        e.preventDefault()
        const trimmedName = query.trim()
        const coordinates = locationQuery(location)
        if (!trimmedName || !coordinates) return

        setLoading(true)
        setError(null)
        setResult(null)
        setLastQuery(trimmedName)

        try {
            const data = await searchObject(trimmedName, coordinates)
            setResult({
                ...data,
                location: placeName(location, data.location),
            })
        } catch (err) {
            setError(err.message)
        } finally {
            setLoading(false)
        }
    }

    return (
        <div className="search-container">
            <form className="search-form" onSubmit={handleSearch}>
                <ObjectField
                    placeholder="e.g. Sirius, Mars, Polaris…"
                    value={query}
                    onChange={setQuery}
                    autoFocus
                />
                <LocationField
                    placeholder="Coordinates — e.g. Paris, France or 48.8566, 2.3522"
                    value={location}
                    onChange={setLocation}
                    required
                />
                <button
                    className="search-btn"
                    type="submit"
                    disabled={
                        loading || !query.trim() || !locationQuery(location)
                    }
                >
                    {loading ? '…' : 'Search'}
                </button>
            </form>

            {loading && (
                <div className="state-card">
                    <div className="spinner" aria-label="Searching" />
                    <p className="state-text">Searching the sky…</p>
                </div>
            )}

            {error && !loading && (
                <div className="state-card error-card">
                    <span className="error-icon">⚠</span>
                    <p className="state-text">
                        {error.includes('not found')
                            ? `"${lastQuery}" was not found in the catalog`
                            : 'Search failed'}
                    </p>
                    <p className="error-detail">{error}</p>
                </div>
            )}

            {result && !loading && !error && (
                <div
                    className={
                        'result-card' + (result.visible ? '' : ' not-visible')
                    }
                >
                    <div className="result-header">
                        <span className="result-icon" aria-hidden="true">
                            {result.visible ? '✦' : '✖'}
                        </span>
                        <div>
                            <h2 className="result-name">{result.name}</h2>
                            <p className="result-type">{result.type}</p>
                            <p className="result-location">
                                Observed from {result.location}
                            </p>
                            <p className="visibility-message">
                                {result.visible
                                    ? 'Visible now'
                                    : 'Not currently visible'}
                            </p>
                        </div>
                    </div>
                    <div className="data-grid">
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                ↔
                            </span>
                            <span className="data-label">Right Ascension</span>
                            <span className="data-value">
                                {result.ra_hours.toFixed(4)}
                                <span className="data-unit">h</span>
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                ↕
                            </span>
                            <span className="data-label">Declination</span>
                            <span className="data-value">
                                {result.dec_degrees.toFixed(4)}
                                <span className="data-unit">°</span>
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                ▲
                            </span>
                            <span className="data-label">Altitude</span>
                            <span className="data-value">
                                {result.altitude_degrees.toFixed(2)}
                                <span className="data-unit">°</span>
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                ◎
                            </span>
                            <span className="data-label">Azimuth</span>
                            <span className="data-value">
                                {result.azimuth_degrees.toFixed(2)}
                                <span className="data-unit">°</span>
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                ⊙
                            </span>
                            <span className="data-label">Distance</span>
                            <span className="data-value">
                                {result.distance_km.toLocaleString(undefined, {
                                    maximumFractionDigits: 0,
                                })}
                                <span className="data-unit">km</span>
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                ✶
                            </span>
                            <span className="data-label">
                                Apparent Magnitude
                            </span>
                            <span className="data-value">
                                {result.apparent_magnitude.toFixed(2)}
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                ☀
                            </span>
                            <span className="data-label">Sun Altitude</span>
                            <span className="data-value">
                                {result.sun_altitude_degrees.toFixed(2)}
                                <span className="data-unit">°</span>
                            </span>
                        </div>
                        {equipmentLabel(result.equipment) && (
                            <div className="data-cell">
                                <span className="data-icon" aria-hidden="true">
                                    🔭
                                </span>
                                <span className="data-label">Equipment</span>
                                <span className="data-value">
                                    {equipmentLabel(result.equipment)}
                                </span>
                            </div>
                        )}
                        {result.cloud_cover_pct != null && (
                            <div className="data-cell">
                                <span className="data-icon" aria-hidden="true">
                                    ☁
                                </span>
                                <span className="data-label">Cloud Cover</span>
                                <span className="data-value">
                                    {result.cloud_cover_pct.toFixed(0)}
                                    <span className="data-unit">%</span>
                                </span>
                            </div>
                        )}
                        {result.moon_direction != null && (
                            <div className="data-cell">
                                <span className="data-icon" aria-hidden="true">
                                    ☽
                                </span>
                                <span className="data-label">
                                    Relative to the Moon
                                </span>
                                <span className="data-value">
                                    {result.moon_separation_degrees.toFixed(1)}
                                    <span className="data-unit">°</span>{' '}
                                    {result.moon_direction}
                                </span>
                            </div>
                        )}
                    </div>
                    {result.cloud_cover_pct != null && <WeatherCredit />}
                </div>
            )}
        </div>
    )
}
