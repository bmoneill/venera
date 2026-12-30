import { useState } from 'react'
import { fetchCalendar } from './api'
import { equipmentLabel } from './equipment'
import EventTime from './EventTime'
import LocationField from './LocationField'
import {
    EMPTY_LOCATION,
    locationQuery,
    placeName,
    withPlaceName,
} from './observerLocation'
import WeatherCredit from './WeatherCredit'
import './CalendarPage.css'

const CATEGORY_ICONS = {
    moon_phase: '🌕',
    best_view: '🔭',
}

/**
 * CalendarPage lets users view a calendar of notable celestial events
 * (Moon phases and the best night to view each visible planet) over the
 * next month for a given observer location.
 */
export default function CalendarPage() {
    const [location, setLocation] = useState(EMPTY_LOCATION)
    const [days, setDays] = useState(30)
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
            const data = await fetchCalendar(coordinates, days)
            setResult({
                ...data,
                location: placeName(location, data.location),
                events: data.events.map((event) => ({
                    ...event,
                    description: withPlaceName(
                        event.description,
                        location,
                        data.location
                    ),
                })),
            })
        } catch (err) {
            setError(err.message)
        } finally {
            setLoading(false)
        }
    }

    return (
        <div className="calendar-container">
            <form className="calendar-form" onSubmit={handleSubmit}>
                <LocationField
                    value={location}
                    onChange={setLocation}
                    autoFocus
                />

                <select
                    className="days-select"
                    value={days}
                    onChange={(e) => setDays(Number(e.target.value))}
                    aria-label="Calendar window, in days"
                >
                    <option value={7}>Next 7 days</option>
                    <option value={14}>Next 14 days</option>
                    <option value={30}>Next 30 days</option>
                    <option value={60}>Next 60 days</option>
                    <option value={90}>Next 90 days</option>
                </select>

                <button
                    className="search-btn"
                    type="submit"
                    disabled={loading || !locationQuery(location)}
                >
                    {loading ? '…' : 'Show calendar'}
                </button>
            </form>

            {loading && (
                <div className="state-card">
                    <div className="spinner" aria-label="Building calendar" />
                    <p className="state-text">Scanning the sky…</p>
                </div>
            )}

            {error && !loading && (
                <div className="state-card error-card">
                    <span className="error-icon">⚠</span>
                    <p className="state-text">Could not build the calendar</p>
                    <p className="error-detail">{error}</p>
                </div>
            )}

            {result && !loading && !error && (
                <div className="calendar-result">
                    <p className="calendar-summary">
                        Notable events over the next {result.window_days} days
                        near {result.location}
                    </p>

                    {result.events.length === 0 ? (
                        <div className="state-card">
                            <p className="state-text">
                                No notable events found in this window.
                            </p>
                        </div>
                    ) : (
                        <ul className="calendar-events">
                            {result.events.map((event, index) => (
                                <li
                                    key={`${event.time}-${index}`}
                                    className={`calendar-event calendar-event-${event.category}`}
                                >
                                    <span
                                        className="calendar-event-icon"
                                        aria-hidden="true"
                                    >
                                        {CATEGORY_ICONS[event.category] ?? '✦'}
                                    </span>
                                    <div className="calendar-event-body">
                                        <div className="calendar-event-header">
                                            <span className="calendar-event-title">
                                                {event.title}
                                            </span>
                                            <span className="calendar-event-date">
                                                <EventTime iso={event.time} />
                                            </span>
                                        </div>
                                        <p className="calendar-event-description">
                                            {event.description}
                                        </p>
                                        {event.altitude_degrees != null && (
                                            <p className="calendar-event-altaz">
                                                Altitude{' '}
                                                {event.altitude_degrees.toFixed(
                                                    1
                                                )}
                                                ° · Azimuth{' '}
                                                {event.azimuth_degrees.toFixed(
                                                    1
                                                )}
                                                °
                                            </p>
                                        )}
                                        {equipmentLabel(event.equipment) && (
                                            <p className="calendar-event-equipment">
                                                Equipment:{' '}
                                                {equipmentLabel(
                                                    event.equipment
                                                )}
                                            </p>
                                        )}
                                    </div>
                                </li>
                            ))}
                        </ul>
                    )}
                    {result.events.some(
                        (event) => event.cloud_cover_pct != null
                    ) && <WeatherCredit />}
                </div>
            )}
        </div>
    )
}
