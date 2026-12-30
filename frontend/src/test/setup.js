import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'

configure({ asyncUtilTimeout: 5000 })

// No test may reach the network. Tests that need answers use mockApi.
beforeEach(() => {
    vi.stubGlobal('fetch', (path) => {
        throw new Error(`Unexpected request to ${path}`)
    })
})

afterEach(cleanup)
