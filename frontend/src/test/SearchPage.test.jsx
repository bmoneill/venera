import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { PARIS, cellText, lastParams, mockApi, renderApp } from './helpers'

const MARS = {
    name: 'Mars',
    type: 'Planet',
    location: '48.8534, 2.3488',
    visible: true,
    ra_hours: 1,
    dec_degrees: 2,
    altitude_degrees: 30,
    azimuth_degrees: 40,
    distance_km: 1e8,
    apparent_magnitude: 0.5,
    sun_altitude_degrees: -20,
    cloud_cover_pct: 10,
    moon_separation_degrees: 12,
    moon_direction: 'NE',
}

const nameField = () => screen.getByLabelText('Celestial object name')
const locationField = () => screen.getByLabelText(/Observer location/)

async function search() {
    await userEvent.type(nameField(), 'Mars')
    await userEvent.type(locationField(), 'Paris')
    await userEvent.click(await screen.findByText(PARIS.label))
    await userEvent.click(screen.getByRole('button', { name: 'Search' }))
}

function mockSearch(answer) {
    return mockApi({
        '/api/search/suggestions': [{ name: 'Mars', type: 'Planet' }],
        '/api/municipalities': [PARIS],
        '/api/search': answer,
    })
}

describe('SearchPage', () => {
    it('shows the object, its equipment and the weather credit', async () => {
        const requests = mockSearch({ ...MARS, equipment: 'naked_eye' })
        renderApp('/search')
        await search()

        expect(await screen.findByText('Visible now')).toBeInTheDocument()
        expect(lastParams(requests, '/api/search')).toEqual({
            name: 'Mars',
            coordinates: '48.85341, 2.3488',
        })
        expect(
            screen.getByText(`Observed from ${PARIS.label}`)
        ).toBeInTheDocument()
        expect(cellText('Equipment')).toContain('Naked eye')
        expect(
            screen.getByRole('link', { name: 'Weather data by Open-Meteo.com' })
        ).toHaveAttribute('href', 'https://open-meteo.com/')
    })

    it('manages without equipment and weather', async () => {
        mockSearch({ ...MARS, cloud_cover_pct: null })
        renderApp('/search')
        await search()

        await screen.findByText('Visible now')
        expect(cellText('Equipment')).toBeUndefined()
        expect(screen.queryByText(/Open-Meteo/)).not.toBeInTheDocument()
    })

    it('keeps the suggestions closed after a submit', async () => {
        mockSearch(MARS)
        renderApp('/search')
        await userEvent.type(locationField(), '10, 20')
        await userEvent.type(nameField(), 'Mars{Enter}')
        await screen.findByText('Visible now')

        await new Promise((resolve) => setTimeout(resolve, 300))
        expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    })

    it('says when the object is unknown', async () => {
        mockSearch(new Error("Celestial object 'Mars' not found."))
        renderApp('/search')
        await search()
        expect(
            await screen.findByText('"Mars" was not found in the catalog')
        ).toBeInTheDocument()
    })
})
