import { useState } from 'react'
import { fetchViewingRecommendation } from './api'
import { equipmentLabel } from './equipment'
import EventTime from './EventTime'
import LocationField from './LocationField'
import ObjectField from './ObjectField'
import {
    EMPTY_LOCATION,
    locationQuery,
    placeName,
    withPlaceName,
} from './observerLocation'
import WeatherCredit from './WeatherCredit'
import './ViewRecPage.css'

/** Describe a recommendation. The times are shown separately, below it. */
function describe(result) {
    if (!result.visible) return result.message
    const sky = result.weather_description
        ? ` Expected sky: ${result.weather_description.toLowerCase()}.`
        : ''
    return `Next in clear view from ${result.location} at the time below.${sky}`
}

/**
 * ViewRecPage lets users find the soonest time a celestial
 * object will be in clear view from their location, and the best moment
 * to see it if the API reports one.
 */
export default function ViewRecPage() {
    const [objectName, setObjectName] = useState('')
    const [location, setLocation] = useState(EMPTY_LOCATION)
    const [result, setResult] = useState(null)
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState(null)

    async function handleSubmit(event) {
        event.preventDefault()
        const trimmedName = objectName.trim()
        const coordinates = locationQuery(location)
        if (!trimmedName || !coordinates) return

        setLoading(true)
        setError(null)
        setResult(null)

        try {
            const data = await fetchViewingRecommendation(
                trimmedName,
                coordinates
            )
            setResult({
                ...data,
                location: placeName(location, data.location),
                message: withPlaceName(data.message, location, data.location),
            })
        } catch (err) {
            setError(err.message)
        } finally {
            setLoading(false)
        }
    }

    return (
        <div className="viewrec-container">
            <form className="viewrec-form" onSubmit={handleSubmit}>
                <ObjectField
                    placeholder="e.g. Mars, Sirius, Moon…"
                    value={objectName}
                    onChange={setObjectName}
                    autoFocus
                />
                <LocationField value={location} onChange={setLocation} />

                <button
                    className="search-btn"
                    type="submit"
                    disabled={
                        loading ||
                        !objectName.trim() ||
                        !locationQuery(location)
                    }
                >
                    {loading ? '…' : 'Find viewing time'}
                </button>
            </form>

            {loading && (
                <div className="state-card">
                    <div className="spinner" aria-label="Calculating" />
                    <p className="state-text">Scanning the sky…</p>
                </div>
            )}

            {error && !loading && (
                <div className="state-card error-card">
                    <span className="error-icon">⚠</span>
                    <p className="state-text">
                        Could not compute a recommendation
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
                            {result.visible ? '🕐' : '✖'}
                        </span>
                        <div>
                            <h2 className="result-name">{result.name}</h2>
                            <p className="result-type">{result.type}</p>
                            <p className="result-location">
                                Observed from {result.location}
                            </p>
                        </div>
                    </div>

                    <p className="viewrec-message">{describe(result)}</p>

                    {/* The API's message says this too, but it is replaced. */}
                    {result.visible && result.name === 'Sun' && (
                        <p className="viewrec-warning" role="alert">
                            <span aria-hidden="true">⚠ </span>
                            Never look at the Sun without a certified solar
                            filter.
                        </p>
                    )}

                    {result.visible && (
                        <div className="data-grid">
                            <div className="data-cell viewrec-time-cell">
                                <span className="data-icon" aria-hidden="true">
                                    🕐
                                </span>
                                <span className="data-label">
                                    Next Viewing Time
                                </span>
                                <span className="data-value viewrec-time">
                                    <EventTime iso={result.time} />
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
                                    ☀
                                </span>
                                <span className="data-label">Sun Altitude</span>
                                <span className="data-value">
                                    {result.sun_altitude_degrees.toFixed(2)}
                                    <span className="data-unit">°</span>
                                </span>
                            </div>
                            {result.cloud_cover_pct != null && (
                                <div className="data-cell">
                                    <span
                                        className="data-icon"
                                        aria-hidden="true"
                                    >
                                        ☁
                                    </span>
                                    <span className="data-label">
                                        Cloud Cover
                                    </span>
                                    <span className="data-value">
                                        {result.cloud_cover_pct.toFixed(0)}
                                        <span className="data-unit">%</span>
                                    </span>
                                </div>
                            )}
                            {equipmentLabel(result.equipment) && (
                                <div className="data-cell">
                                    <span
                                        className="data-icon"
                                        aria-hidden="true"
                                    >
                                        🔭
                                    </span>
                                    <span className="data-label">
                                        Equipment
                                    </span>
                                    <span className="data-value">
                                        {equipmentLabel(result.equipment)}
                                    </span>
                                </div>
                            )}
                            {result.best_time != null && (
                                <div className="data-cell viewrec-time-cell">
                                    <span
                                        className="data-icon"
                                        aria-hidden="true"
                                    >
                                        ✦
                                    </span>
                                    <span className="data-label">
                                        Best Time
                                    </span>
                                    <span className="data-value viewrec-time">
                                        <EventTime iso={result.best_time} />
                                    </span>
                                    {result.best_altitude_degrees != null &&
                                        result.best_azimuth_degrees != null && (
                                            <span className="viewrec-best-altaz">
                                                Altitude{' '}
                                                {result.best_altitude_degrees.toFixed(
                                                    2
                                                )}
                                                ° · Azimuth{' '}
                                                {result.best_azimuth_degrees.toFixed(
                                                    2
                                                )}
                                                °
                                            </span>
                                        )}
                                </div>
                            )}
                        </div>
                    )}
                    {/* A "not visible" answer also takes clouds into account. */}
                    {(!result.visible || result.cloud_cover_pct != null) && (
                        <WeatherCredit />
                    )}
                </div>
            )}
        </div>
    )
}
