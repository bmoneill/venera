import { useState } from 'react'
import { fetchWeather } from './api'
import LocationField from './LocationField'
import { EMPTY_LOCATION, locationQuery, placeName } from './observerLocation'
import WeatherCredit from './WeatherCredit'
import './WeatherPage.css'

/**
 * Measurement shows a number with its unit, or a dash if the weather
 * service has no value for it.
 */
function Measurement({ value, digits, unit }) {
    if (value == null) return '—'
    return (
        <>
            {value.toFixed(digits)}
            <span className="data-unit">{unit}</span>
        </>
    )
}

/**
 * WeatherPage lets users look up current weather conditions
 * (via Open-Meteo) for an observer location — a municipality name or raw
 * lat/long coordinates — to help judge whether the sky will be clear
 * enough for stargazing.
 */
export default function WeatherPage() {
    const [location, setLocation] = useState(EMPTY_LOCATION)
    const [result, setResult] = useState(null)
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState(null)

    async function handleSubmit(event) {
        event.preventDefault()
        const coordinates = locationQuery(location)
        if (!coordinates) return

        setLoading(true)
        setError(null)
        setResult(null)

        try {
            const data = await fetchWeather(coordinates)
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
        <div className="weather-container">
            <form className="weather-form" onSubmit={handleSubmit}>
                <LocationField
                    placeholder="Coordinates — e.g. Paris, France or 48.8566, 2.3522"
                    value={location}
                    onChange={setLocation}
                    autoFocus
                    required
                />
                <button
                    className="search-btn"
                    type="submit"
                    disabled={loading || !locationQuery(location)}
                >
                    {loading ? '…' : 'Check weather'}
                </button>
            </form>

            {loading && (
                <div className="state-card">
                    <div className="spinner" aria-label="Loading weather" />
                    <p className="state-text">Checking the sky…</p>
                </div>
            )}

            {error && !loading && (
                <div className="state-card error-card">
                    <span className="error-icon">⚠</span>
                    <p className="state-text">Could not fetch weather</p>
                    <p className="error-detail">{error}</p>
                </div>
            )}

            {result && !loading && !error && (
                <div className="result-card">
                    <div className="result-header">
                        <span className="result-icon" aria-hidden="true">
                            ☁
                        </span>
                        <div>
                            <h2 className="result-name">
                                {result.description}
                            </h2>
                            {result.is_day != null && (
                                <p className="result-type">
                                    {result.is_day ? 'Daytime' : 'Nighttime'}
                                </p>
                            )}
                            <p className="result-location">
                                Observed from {result.location}
                            </p>
                        </div>
                    </div>
                    <div className="data-grid">
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                🌡
                            </span>
                            <span className="data-label">Temperature</span>
                            <span className="data-value">
                                <Measurement
                                    value={result.temperature_c}
                                    digits={1}
                                    unit="°C"
                                />
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                🤔
                            </span>
                            <span className="data-label">Feels Like</span>
                            <span className="data-value">
                                <Measurement
                                    value={result.apparent_temperature_c}
                                    digits={1}
                                    unit="°C"
                                />
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                ☁
                            </span>
                            <span className="data-label">Cloud Cover</span>
                            <span className="data-value">
                                <Measurement
                                    value={result.cloud_cover_pct}
                                    digits={0}
                                    unit="%"
                                />
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                💧
                            </span>
                            <span className="data-label">Humidity</span>
                            <span className="data-value">
                                <Measurement
                                    value={result.humidity_pct}
                                    digits={0}
                                    unit="%"
                                />
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                🌧
                            </span>
                            <span className="data-label">Precipitation</span>
                            <span className="data-value">
                                <Measurement
                                    value={result.precipitation_mm}
                                    digits={1}
                                    unit="mm"
                                />
                            </span>
                        </div>
                        <div className="data-cell">
                            <span className="data-icon" aria-hidden="true">
                                🌬
                            </span>
                            <span className="data-label">Wind Speed</span>
                            <span className="data-value">
                                <Measurement
                                    value={result.wind_speed_kmh}
                                    digits={1}
                                    unit="km/h"
                                />
                            </span>
                        </div>
                    </div>
                    <WeatherCredit />
                </div>
            )}
        </div>
    )
}
