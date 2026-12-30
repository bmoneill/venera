import { useEffect, useRef, useState } from 'react'
import { suggestMunicipalities } from './api'
import Combobox from './Combobox'
import { locationFromDevice, locationFromSuggestion } from './observerLocation'
import './LocationField.css'

const MIN_QUERY_LENGTH = 3
const DEVICE_TIMEOUT_MS = 10000

/**
 * LocationField asks for an observer location, either typed (a municipality
 * name or "lat, lon") or taken from the device. The browser is only asked for
 * the device location when the button is pressed, and nothing is stored.
 *
 * `value` is an observer location (see observerLocation.js). `onChange`
 * receives every new value, and `onChoose`, if given, also receives those
 * picked from the list or the device.
 */
export default function LocationField({
    value,
    onChange,
    onChoose,
    ...inputProps
}) {
    const [locating, setLocating] = useState(false)
    const [error, setError] = useState(null)
    const requestRef = useRef(0)

    function cancelLocating() {
        requestRef.current += 1
        setLocating(false)
        setError(null)
    }

    useEffect(
        () => () => {
            requestRef.current += 1
        },
        []
    )

    function handleText(text) {
        cancelLocating()
        // Edited text no longer describes the place that was chosen.
        onChange({ text, coordinates: null })
    }

    function choose(location) {
        cancelLocating()
        onChange(location)
        onChoose?.(location)
    }

    function handleUseMyLocation() {
        if (!navigator.geolocation) {
            setError('This browser cannot share your location.')
            return
        }
        cancelLocating()
        setLocating(true)
        const request = requestRef.current
        navigator.geolocation.getCurrentPosition(
            ({ coords }) => {
                if (request === requestRef.current)
                    choose(locationFromDevice(coords))
            },
            (failure) => {
                if (request !== requestRef.current) return
                setLocating(false)
                setError(
                    failure.code === failure.PERMISSION_DENIED
                        ? 'Location access is blocked. Type a place instead.'
                        : 'Could not get your location. Type a place instead.'
                )
            },
            { timeout: DEVICE_TIMEOUT_MS }
        )
    }

    return (
        <div className="municipality-field">
            <Combobox
                placeholder="Your location — e.g. Paris, France"
                {...inputProps}
                label="Observer location (municipality or lat, long)"
                value={value.text}
                onChange={handleText}
                onSelect={(suggestion) =>
                    choose(locationFromSuggestion(suggestion))
                }
                suggest={suggestMunicipalities}
                minLength={MIN_QUERY_LENGTH}
                getText={(suggestion) => suggestion.label}
            />
            <button
                className="location-btn"
                type="button"
                onClick={handleUseMyLocation}
                disabled={locating}
            >
                {locating ? 'Locating…' : '⌖ Use my location'}
            </button>
            {error && (
                <p className="location-error" role="alert">
                    {error}
                </p>
            )}
        </div>
    )
}
