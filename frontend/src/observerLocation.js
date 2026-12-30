/**
 * An observer location as entered on a page: the text in the field, and the
 * "lat, lon" pair behind it when a suggestion or the device supplied one.
 */
export const EMPTY_LOCATION = { text: '', coordinates: null }

// Three decimals is about 100 m, plenty for sky positions and weather.
const DEVICE_LOCATION_DECIMALS = 3

export function locationFromSuggestion({ label, latitude, longitude }) {
    const hasPosition = Number.isFinite(latitude) && Number.isFinite(longitude)
    return {
        text: label,
        coordinates: hasPosition ? `${latitude}, ${longitude}` : null,
    }
}

export function locationFromDevice({ latitude, longitude }) {
    const coordinates = [latitude, longitude]
        .map((degrees) => degrees.toFixed(DEVICE_LOCATION_DECIMALS))
        .join(', ')
    return { text: `My location (${coordinates})`, coordinates }
}

/** Return the `coordinates` value to send to the API, or '' if blank. */
export function locationQuery(location) {
    return location.coordinates ?? location.text.trim()
}

/**
 * Return the name to show for a location. The API only repeats the numbers
 * when it is sent coordinates, so the text of the field is the better name.
 */
export function placeName(location, apiName) {
    return location.coordinates ? location.text : apiName
}

/** Use the name from `placeName` in a sentence that the API wrote. */
export function withPlaceName(sentence, location, apiName) {
    return sentence.replaceAll(apiName, () => placeName(location, apiName))
}
