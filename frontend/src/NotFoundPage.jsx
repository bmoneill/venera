import { Link } from 'react-router-dom'

/**
 * NotFoundPage is shown for any address that has no page.
 */
export default function NotFoundPage() {
    return (
        <div className="state-card">
            <h2 className="moon-title">Page not found</h2>
            <p className="state-text">There is nothing at this address.</p>
            <p className="state-text">
                <Link className="nav-link" to="/">
                    Back to the Moon
                </Link>
            </p>
        </div>
    )
}
