import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { renderApp } from './helpers'

describe('App', () => {
    it('shows a page for unknown addresses', () => {
        renderApp('/nonsense')
        expect(screen.getByText('Page not found')).toBeInTheDocument()
    })

    it('credits the data sources in the footer', () => {
        renderApp('/nonsense')
        const footer = within(screen.getByRole('contentinfo'))
        expect(footer.getByText('GeoNames')).toHaveAttribute(
            'href',
            'https://www.geonames.org/'
        )
        expect(footer.getByText('CC BY 4.0')).toBeInTheDocument()
        expect(footer.getByText('NASA/JPL-Caltech')).toBeInTheDocument()
    })
})
