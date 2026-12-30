import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import App from '../App'

export const PARIS = {
    name: 'Paris',
    territory: 'Île-de-France',
    country: 'France',
    label: 'Paris, Île-de-France, France',
    latitude: 48.85341,
    longitude: 2.3488,
}

/**
 * Replace fetch with canned answers. `routes` maps a path to its JSON body, or
 * to a function that receives the query parameters and returns the body. An
 * Error becomes a failed response. Returns the list of requested URLs.
 */
export function mockApi(routes) {
    const requests = []
    vi.stubGlobal('fetch', async (path) => {
        const url = new URL(path, 'http://localhost')
        requests.push(url)
        const route = routes[url.pathname]
        if (route === undefined) throw new Error(`Unexpected request: ${url}`)
        const body = await (typeof route === 'function'
            ? route(url.searchParams)
            : route)
        if (body instanceof Error) {
            return Response.json({ detail: body.message }, { status: 404 })
        }
        return Response.json(body)
    })
    return requests
}

/** Return the parameters of the last request for `pathname`. */
export function lastParams(requests, pathname) {
    const url = requests.findLast((request) => request.pathname === pathname)
    return Object.fromEntries(url.searchParams)
}

/** Replace the browser's geolocation with a function, or undefined. */
export function mockGeolocation(getCurrentPosition) {
    vi.stubGlobal(
        'navigator',
        Object.create(navigator, {
            geolocation: {
                value: getCurrentPosition && { getCurrentPosition },
            },
        })
    )
}

export function renderApp(path) {
    return render(
        <MemoryRouter initialEntries={[path]}>
            <App />
        </MemoryRouter>
    )
}

/** Return the text of the data cell with the given label. */
export function cellText(label) {
    const cells = [...document.querySelectorAll('.data-cell')]
    const cell = cells.find(
        (element) => element.querySelector('.data-label').textContent === label
    )
    return cell?.textContent
}
