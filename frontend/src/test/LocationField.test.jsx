import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import LocationField from '../LocationField'
import { EMPTY_LOCATION, locationQuery } from '../observerLocation'
import { PARIS, mockApi, mockGeolocation } from './helpers'

function Harness() {
    const [location, setLocation] = useState(EMPTY_LOCATION)
    return (
        <>
            <LocationField value={location} onChange={setLocation} />
            <output>{locationQuery(location)}</output>
        </>
    )
}

const sent = () => screen.getByRole('status').textContent
const button = () => screen.getByRole('button')

describe('LocationField', () => {
    it('sends the coordinates of a suggestion and shows its label', async () => {
        mockApi({ '/api/municipalities': [PARIS] })
        render(<Harness />)

        await userEvent.type(screen.getByRole('combobox'), 'Paris')
        await userEvent.click(await screen.findByRole('option'))
        expect(screen.getByRole('combobox')).toHaveValue(PARIS.label)
        expect(sent()).toBe('48.85341, 2.3488')
    })

    it('drops the coordinates once the text is edited', async () => {
        mockApi({ '/api/municipalities': [PARIS] })
        render(<Harness />)

        await userEvent.type(screen.getByRole('combobox'), 'Paris')
        await userEvent.click(await screen.findByRole('option'))
        await userEvent.type(screen.getByRole('combobox'), '!')
        expect(sent()).toBe(`${PARIS.label}!`)
    })

    it('sends the label if a suggestion has no coordinates', async () => {
        const { name, territory, country, label } = PARIS
        mockApi({
            '/api/municipalities': [{ name, territory, country, label }],
        })
        render(<Harness />)

        await userEvent.type(screen.getByRole('combobox'), 'Paris')
        await userEvent.click(await screen.findByRole('option'))
        expect(sent()).toBe(PARIS.label)
    })

    it('asks for the device location only when pressed, and rounds it', async () => {
        const getCurrentPosition = vi.fn((succeed) =>
            succeed({ coords: { latitude: 48.8566123, longitude: -2.3522987 } })
        )
        mockGeolocation(getCurrentPosition)
        render(<Harness />)
        expect(getCurrentPosition).not.toHaveBeenCalled()

        await userEvent.click(button())
        expect(sent()).toBe('48.857, -2.352')
        expect(screen.getByRole('combobox')).toHaveValue(
            'My location (48.857, -2.352)'
        )
    })

    it.each([
        [1, /blocked/],
        [2, /Could not get/],
        [3, /Could not get/],
    ])('explains geolocation error %i', async (code, message) => {
        mockGeolocation((_, fail) => fail({ code, PERMISSION_DENIED: 1 }))
        render(<Harness />)
        await userEvent.click(button())
        expect(screen.getByRole('alert')).toHaveTextContent(message)
        expect(button()).toBeEnabled()
    })

    it('explains a browser without geolocation', async () => {
        mockGeolocation(undefined)
        render(<Harness />)
        await userEvent.click(button())
        expect(screen.getByRole('alert')).toHaveTextContent(/cannot share/)
    })

    it('ignores a device location that arrives after typing', async () => {
        let succeed
        mockGeolocation((callback) => (succeed = callback))
        render(<Harness />)
        await userEvent.click(button())
        expect(button()).toBeDisabled()

        await userEvent.type(screen.getByRole('combobox'), 'Ro')
        act(() => succeed({ coords: { latitude: 1, longitude: 2 } }))
        expect(sent()).toBe('Ro')
    })
})
