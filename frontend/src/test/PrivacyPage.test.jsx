import { readFileSync } from 'node:fs'
import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import policy from '../privacy.md?raw'
import { renderApp } from './helpers'

describe('PrivacyPage', () => {
    it('uses an exact copy of the policy at the repository root', () => {
        // Vitest runs in frontend/. To fix a failure, copy ../PRIVACY.md to
        // src/privacy.md.
        expect(policy).toBe(readFileSync('../PRIVACY.md', 'utf8'))
    })

    it('renders every heading of the policy', () => {
        renderApp('/privacy')
        const headings = (prefix) =>
            policy
                .split('\n')
                .filter((line) => line.startsWith(`${prefix} `))
                .map((line) =>
                    line.slice(prefix.length + 1).replaceAll("'", '’')
                )
        const rendered = (level) =>
            screen
                .getAllByRole('heading', { level })
                .map((heading) => heading.textContent)

        expect(rendered(2)).toEqual(headings('#'))
        expect(rendered(3)).toEqual(headings('##'))
        expect(rendered(4)).toEqual(headings('###'))
    })

    it('leaves no Markdown syntax or inline styles behind', () => {
        renderApp('/privacy')
        const card = document.querySelector('.policy-card')
        expect(card.textContent).not.toMatch(/\*\*|\]\(|^#/m)
        expect(card.querySelector('[style], style, script')).toBeNull()
        expect(
            screen.getAllByRole('link', { name: 'ben@oneill.sh' })[0]
        ).toHaveAttribute('href', 'mailto:ben@oneill.sh')
    })
})
