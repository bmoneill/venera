import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { PARIS, lastParams, mockApi, renderApp } from './helpers'

const FULL_MOON = {
    time: '2027-01-05T12:00:00Z',
    name: 'Moon',
    category: 'moon_phase',
    title: 'Full Moon',
    description: 'The Moon is at its Full Moon phase.',
}
const JUPITER = {
    time: '2027-01-06T01:00:00Z',
    name: 'Jupiter',
    category: 'best_view',
    title: 'Best time to view Jupiter',
    description: 'Highest in a dark sky as seen from 48.8534, 2.3488.',
    altitude_degrees: 60,
    azimuth_degrees: 180,
}

async function showCalendar(events) {
    const requests = mockApi({
        '/api/municipalities': [PARIS],
        '/api/calendar': {
            location: '48.8534, 2.3488',
            window_days: 7,
            events,
        },
    })
    renderApp('/calendar')
    await userEvent.type(screen.getByRole('combobox', { name: /Obs/ }), 'Paris')
    await userEvent.click(await screen.findByText(PARIS.label))
    await userEvent.selectOptions(
        screen.getByLabelText('Calendar window, in days'),
        '7'
    )
    await userEvent.click(screen.getByRole('button', { name: /calendar/i }))
    await screen.findByText(/Notable events over the next 7 days/)
    return requests
}

describe('CalendarPage', () => {
    it('lists events with equipment, place name and weather credit', async () => {
        const requests = await showCalendar([
            FULL_MOON,
            { ...JUPITER, cloud_cover_pct: 10, equipment: 'binoculars' },
        ])

        expect(lastParams(requests, '/api/calendar')).toEqual({
            coordinates: '48.85341, 2.3488',
            days: '7',
        })
        expect(
            screen.getByText('Tue, 05 Jan 2027 12:00:00 GMT')
        ).toBeInTheDocument()
        expect(
            screen.getByText(
                `Highest in a dark sky as seen from ${PARIS.label}.`
            )
        ).toBeInTheDocument()
        expect(screen.getAllByText(/Equipment:/)).toHaveLength(1)
        expect(screen.getByText('Equipment: Binoculars')).toBeInTheDocument()
        expect(screen.getByText(/Open-Meteo/)).toBeInTheDocument()
    })

    it('has no weather credit when no weather was used', async () => {
        await showCalendar([FULL_MOON, JUPITER])
        expect(screen.queryByText(/Equipment:/)).not.toBeInTheDocument()
        expect(screen.queryByText(/Open-Meteo/)).not.toBeInTheDocument()
    })

    it('says when there are no events', async () => {
        await showCalendar([])
        expect(
            screen.getByText('No notable events found in this window.')
        ).toBeInTheDocument()
    })
})
