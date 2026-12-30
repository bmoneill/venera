import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { cellText, lastParams, mockApi, renderApp } from './helpers'

describe('WeatherPage', () => {
    it('shows the weather and its source for typed coordinates', async () => {
        const requests = mockApi({
            '/api/municipalities': [],
            '/api/weather': {
                location: '10.0000, 20.0000',
                time: '2026-12-30T10:00:00Z',
                temperature_c: 21.5,
                apparent_temperature_c: 20,
                humidity_pct: 40,
                cloud_cover_pct: 5,
                precipitation_mm: 0,
                wind_speed_kmh: 12,
                weather_code: 0,
                description: 'Clear sky',
                is_day: true,
            },
        })
        renderApp('/weather')
        await userEvent.type(screen.getByRole('combobox'), '10, 20{Enter}')

        expect(await screen.findByText('Clear sky')).toBeInTheDocument()
        expect(lastParams(requests, '/api/weather')).toEqual({
            coordinates: '10, 20',
        })
        expect(
            screen.getByText('Observed from 10.0000, 20.0000')
        ).toBeInTheDocument()
        expect(cellText('Temperature')).toContain('21.5')
        expect(
            screen.getByRole('link', { name: 'Weather data by Open-Meteo.com' })
        ).toBeInTheDocument()
    })

    it('shows an error', async () => {
        mockApi({
            '/api/municipalities': [],
            '/api/weather': new Error('No such place.'),
        })
        renderApp('/weather')
        await userEvent.type(screen.getByRole('combobox'), 'Nowhere{Enter}')
        expect(await screen.findByText('No such place.')).toBeInTheDocument()
    })
})
