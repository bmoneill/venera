import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { PARIS, cellText, lastParams, mockApi, renderApp } from './helpers'

const TITAN = {
    name: 'Titan',
    type: 'Moon',
    location: '48.8534, 2.3488',
    visible: true,
    time: '2026-12-30T18:00:00Z',
    altitude_degrees: 15,
    azimuth_degrees: 100,
    sun_altitude_degrees: -13,
    cloud_cover_pct: 20,
    weather_description: 'Mainly clear',
    search_window_days: 14,
    message: 'Best viewed from 48.8534, 2.3488 at 2026-12-30 18:00 UTC.',
}

async function recommend(answer) {
    const requests = mockApi({
        '/api/search/suggestions': [],
        '/api/municipalities': [PARIS],
        '/api/viewrec': answer,
    })
    renderApp('/viewrec')
    await userEvent.type(
        screen.getByLabelText('Celestial object name'),
        'Titan'
    )
    await userEvent.type(screen.getByLabelText(/Observer location/), 'Paris')
    await userEvent.click(await screen.findByText(PARIS.label))
    await userEvent.click(
        screen.getByRole('button', { name: 'Find viewing time' })
    )
    await screen.findByText(`Observed from ${PARIS.label}`)
    return requests
}

describe('ViewRecPage', () => {
    it('labels the soonest and the best time separately', async () => {
        const requests = await recommend({
            ...TITAN,
            best_time: '2026-12-30T22:30:00Z',
            best_altitude_degrees: 60,
            best_azimuth_degrees: 180,
            equipment: 'telescope',
        })

        expect(lastParams(requests, '/api/viewrec').coordinates).toBe(
            '48.85341, 2.3488'
        )
        expect(cellText('Next Viewing Time')).toContain('18:00:00 GMT')
        expect(cellText('Next Viewing Time')).toContain('In your time zone')
        const best = cellText('Best Time')
        expect(best).toContain('22:30:00 GMT')
        expect(best).toContain('Altitude 60.00° · Azimuth 180.00°')
        expect(cellText('Equipment')).toContain('Telescope')
        expect(screen.getByText(/Open-Meteo/)).toBeInTheDocument()
    })

    it('does not call the soonest time the best', async () => {
        await recommend(TITAN)
        expect(cellText('Next Viewing Time')).toContain('18:00:00 GMT')
        expect(screen.queryByText(/best/i)).not.toBeInTheDocument()
        expect(
            screen.getByText(/Next in clear view from Paris.*mainly clear/)
        ).toBeInTheDocument()
    })

    it('names the chosen place when there is no viewing time', async () => {
        await recommend({
            name: 'Titan',
            type: 'Moon',
            location: TITAN.location,
            visible: false,
            search_window_days: 14,
            message:
                'Titan will not be in clear view from 48.8534, 2.3488 within the next 14 days.',
        })
        expect(
            screen.getByText(
                `Titan will not be in clear view from ${PARIS.label} within the next 14 days.`
            )
        ).toBeInTheDocument()
        expect(screen.getByText(/Open-Meteo/)).toBeInTheDocument()
    })

    it('warns never to look at the Sun without a filter', async () => {
        await recommend({ ...TITAN, name: 'Sun', type: 'Star' })
        expect(screen.getByRole('alert')).toHaveTextContent(
            'Never look at the Sun without a certified solar filter.'
        )
        expect(cellText('Next Viewing Time')).toContain('18:00:00 GMT')
    })

    it('has no Sun warning for other objects', async () => {
        await recommend(TITAN)
        expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    })
})
