import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import {
    PARIS,
    cellText,
    lastParams,
    mockApi,
    mockGeolocation,
    renderApp,
} from './helpers'

const MOON = {
    ra_hours: 5.5,
    dec_degrees: 20,
    distance_km: 384400,
    phase_pct: 50,
}
const TIME = '2026-12-30T10:00:00Z'

/** Answer like the current API, which reports a position per location. */
function moonFor(params) {
    const coordinates = params.get('coordinates')
    return {
        ...MOON,
        time: TIME,
        location: coordinates,
        altitude_degrees: coordinates && 33.3,
        azimuth_degrees: coordinates && 120,
    }
}

describe('MoonPage', () => {
    it('has no altitude or azimuth until a location is chosen', async () => {
        const requests = mockApi({ '/api/moon': moonFor })
        renderApp('/')

        expect(
            await screen.findByText('Wed, 30 Dec 2026 10:00:00 GMT')
        ).toBeInTheDocument()
        expect(lastParams(requests, '/api/moon')).toEqual({})
        expect(cellText('Phase')).toContain('50.00')
        expect(cellText('Altitude')).toBeUndefined()
        expect(cellText('Azimuth')).toBeUndefined()
    })

    it('shows them as soon as a suggestion is chosen', async () => {
        const requests = mockApi({
            '/api/moon': moonFor,
            '/api/municipalities': [PARIS],
        })
        renderApp('/')

        await userEvent.type(screen.getByRole('combobox'), 'Paris')
        await userEvent.click(await screen.findByRole('option'))
        expect(
            await screen.findByText(`Observed from ${PARIS.label}`)
        ).toBeInTheDocument()
        expect(lastParams(requests, '/api/moon')).toEqual({
            coordinates: '48.85341, 2.3488',
        })
        expect(cellText('Altitude')).toContain('33.30')
    })

    it('uses the device location', async () => {
        mockApi({ '/api/moon': moonFor })
        mockGeolocation((succeed) =>
            succeed({ coords: { latitude: 10, longitude: 20 } })
        )
        renderApp('/')
        await userEvent.click(screen.getByText(/Use my location/))
        expect(
            await screen.findByText(
                'Observed from My location (10.000, 20.000)'
            )
        ).toBeInTheDocument()
    })

    it('hides the position of an API that ignores the location', async () => {
        mockApi({
            '/api/moon': { ...MOON, altitude_degrees: 1, azimuth_degrees: 2 },
        })
        renderApp('/')
        await screen.findByText('Current position')
        expect(cellText('Altitude')).toBeUndefined()

        await userEvent.type(screen.getByRole('combobox'), '10, 20{Enter}')
        await screen.findByText('Altitude and azimuth are not available')
        expect(cellText('Altitude')).toBeUndefined()
        expect(cellText('Azimuth')).toBeUndefined()
    })

    it('shows an error', async () => {
        mockApi({ '/api/moon': new Error('No ephemeris.') })
        renderApp('/')
        expect(await screen.findByText('No ephemeris.')).toBeInTheDocument()
    })

    it('tries again when the same location is shown again', async () => {
        let failing = true
        const requests = mockApi({
            '/api/moon': (params) =>
                params.get('coordinates') && failing
                    ? new Error('No ephemeris.')
                    : moonFor(params),
        })
        renderApp('/')
        await userEvent.type(screen.getByRole('combobox'), '10, 20{Enter}')
        expect(await screen.findByText('No ephemeris.')).toBeInTheDocument()

        failing = false
        const before = requests.length
        await userEvent.click(screen.getByRole('button', { name: 'Show' }))

        expect(
            await screen.findByText('Observed from 10, 20')
        ).toBeInTheDocument()
        expect(screen.queryByText('No ephemeris.')).not.toBeInTheDocument()
        expect(requests.length).toBe(before + 1)
        expect(lastParams(requests, '/api/moon')).toEqual({
            coordinates: '10, 20',
        })
    })
})
