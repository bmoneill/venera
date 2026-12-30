import { act, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Combobox from '../Combobox'

function deferred() {
    let resolve
    const promise = new Promise((done) => (resolve = done))
    return { promise, resolve }
}

function Harness({ suggest, onSelect = () => {} }) {
    const [value, setValue] = useState('')
    return (
        <form onSubmit={(event) => event.preventDefault()}>
            <Combobox
                label="Place"
                value={value}
                onChange={setValue}
                onSelect={(item) => {
                    setValue(item)
                    onSelect(item)
                }}
                suggest={suggest}
                minLength={2}
                getText={(item) => item}
            />
            <button>Go</button>
        </form>
    )
}

const input = () => screen.getByRole('combobox')
const type = (value) => fireEvent.change(input(), { target: { value } })
const press = (key) => fireEvent.keyDown(input(), { key })
const wait = (ms = 200) => act(() => vi.advanceTimersByTimeAsync(ms))
const options = () =>
    screen.queryAllByRole('option').map((option) => option.textContent)

describe('Combobox', () => {
    beforeEach(() => vi.useFakeTimers())
    afterEach(() => vi.useRealTimers())

    it('asks for suggestions once typing stops', async () => {
        const suggest = vi.fn(async () => ['Paris', 'Parma'])
        render(<Harness suggest={suggest} />)

        type('p')
        await wait()
        expect(suggest).not.toHaveBeenCalled()

        type('pa')
        await wait(100)
        type('par')
        await wait()
        expect(suggest.mock.calls).toEqual([['par']])
        expect(options()).toEqual(['Paris', 'Parma'])
    })

    it('exposes the list and the highlighted option', async () => {
        render(<Harness suggest={async () => ['Paris', 'Parma']} />)
        expect(input()).toHaveAttribute('aria-expanded', 'false')

        type('par')
        await wait()
        expect(input()).toHaveAttribute('aria-expanded', 'true')
        expect(input()).toHaveAttribute(
            'aria-controls',
            screen.getByRole('listbox').id
        )
        expect(input()).not.toHaveAttribute('aria-activedescendant')

        press('ArrowDown')
        const [first, second] = screen.getAllByRole('option')
        expect(input()).toHaveAttribute('aria-activedescendant', first.id)
        expect(first).toHaveAttribute('aria-selected', 'true')

        press('ArrowUp')
        expect(input()).toHaveAttribute('aria-activedescendant', second.id)
    })

    it('selects with the keyboard and with the mouse', async () => {
        const onSelect = vi.fn()
        render(
            <Harness
                suggest={async () => ['Paris', 'Parma']}
                onSelect={onSelect}
            />
        )

        type('par')
        await wait()
        press('ArrowDown')
        press('Enter')
        expect(onSelect).toHaveBeenLastCalledWith('Paris')
        expect(input()).toHaveValue('Paris')
        expect(options()).toEqual([])

        type('par')
        await wait()
        fireEvent.click(screen.getByText('Parma'))
        expect(onSelect).toHaveBeenLastCalledWith('Parma')
        expect(options()).toEqual([])
    })

    it('closes on Escape and reopens with the arrow keys', async () => {
        render(<Harness suggest={async () => ['Paris']} />)
        type('par')
        await wait()

        press('Escape')
        expect(options()).toEqual([])
        press('ArrowDown')
        expect(options()).toEqual(['Paris'])
    })

    it('ignores an answer that newer input has overtaken', async () => {
        const answers = { par: deferred(), rom: deferred() }
        render(<Harness suggest={(query) => answers[query].promise} />)

        type('par')
        await wait()
        type('rom')
        await wait()
        await act(async () => answers.rom.resolve(['Rome']))
        await act(async () => answers.par.resolve(['Paris']))
        expect(options()).toEqual(['Rome'])
    })

    it('does not ask after a submit', async () => {
        const suggest = vi.fn(async () => ['Paris'])
        render(<Harness suggest={suggest} />)

        type('par')
        fireEvent.click(screen.getByText('Go'))
        await wait()
        expect(suggest).not.toHaveBeenCalled()
        expect(options()).toEqual([])
    })

    it.each([
        ['a submit', () => fireEvent.click(screen.getByText('Go'))],
        ['leaving the field', () => fireEvent.blur(input())],
        ['Escape', () => press('Escape')],
    ])('ignores an answer that arrives after %s', async (_, action) => {
        const answer = deferred()
        render(<Harness suggest={() => answer.promise} />)

        type('par')
        await wait()
        action()
        await act(async () => answer.resolve(['Paris']))
        expect(options()).toEqual([])
    })

    it('does not reopen a list that no longer fits the text', async () => {
        render(<Harness suggest={async () => ['Paris']} />)
        type('par')
        await wait()
        type('rom')
        fireEvent.blur(input())
        fireEvent.focus(input())
        expect(options()).toEqual([])
    })

    it('hides the list when the request fails', async () => {
        render(
            <Harness
                suggest={async () => {
                    throw new Error('offline')
                }}
            />
        )
        type('par')
        await wait()
        expect(options()).toEqual([])
    })
})
