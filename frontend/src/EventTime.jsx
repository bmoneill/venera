import './EventTime.css'

const LOCAL_FORMAT = {
    weekday: 'short',
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
}

/**
 * EventTime shows a moment in UTC and in the time zone of the visitor's
 * browser, which may differ from the zone of the observing location.
 */
export default function EventTime({ iso }) {
    const date = new Date(iso)
    return (
        <>
            <time dateTime={iso}>{date.toUTCString()}</time>
            <span className="local-time">
                In your time zone:{' '}
                {date.toLocaleString(undefined, LOCAL_FORMAT)}
            </span>
        </>
    )
}
