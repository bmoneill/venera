import { render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import EventTime from '../EventTime'

describe('EventTime', () => {
    afterEach(() => vi.unstubAllEnvs())

    it('shows UTC and the named time zone of the browser', () => {
        vi.stubEnv('TZ', 'America/New_York')
        const { container } = render(<EventTime iso="2026-12-30T03:00:00Z" />)
        expect(container).toHaveTextContent('Wed, 30 Dec 2026 03:00:00 GMT')
        expect(container).toHaveTextContent(
            /In your time zone: .*Dec 29.*10:00.*EST/
        )
    })
})
