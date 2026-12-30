import './WeatherCredit.css'

/**
 * WeatherCredit links to Open-Meteo. Its licence (CC BY 4.0) asks for this
 * next to any place where the data is shown.
 */
export default function WeatherCredit() {
    return (
        <p className="weather-credit">
            <a href="https://open-meteo.com/">Weather data by Open-Meteo.com</a>{' '}
            (
            <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>
            )
        </p>
    )
}
