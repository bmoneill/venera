import { useCallback, useEffect, useId, useRef, useState } from 'react'
import './Combobox.css'

const DEBOUNCE_MS = 200
const NO_MATCHES = { query: '', items: [] }

/**
 * Combobox is a text field with a list of suggestions, following the ARIA
 * combobox pattern. It asks `suggest` for matches once the visitor stops
 * typing, and drops any answer that arrives after new input, a selection, a
 * submit or leaving the field, so an outdated list can never appear.
 *
 * `getText` returns the plain text of a suggestion and `renderOption`, if
 * given, its contents in the list. `onChange` receives typed text and
 * `onSelect` the chosen suggestion. Other props go to the input.
 */
export default function Combobox({
    label,
    value,
    onChange,
    onSelect,
    suggest,
    minLength = 1,
    getText,
    renderOption = getText,
    ...inputProps
}) {
    const [matches, setMatches] = useState(NO_MATCHES)
    const [open, setOpen] = useState(false)
    const [highlightedIndex, setHighlightedIndex] = useState(-1)

    const listId = useId()
    const inputRef = useRef(null)
    const listRef = useRef(null)
    const debounceRef = useRef(null)
    const requestRef = useRef(0)

    const cancelPending = useCallback(() => {
        clearTimeout(debounceRef.current)
        requestRef.current += 1
    }, [])

    const dismiss = useCallback(() => {
        cancelPending()
        setOpen(false)
        setHighlightedIndex(-1)
    }, [cancelPending])

    useEffect(() => {
        const form = inputRef.current.form
        form?.addEventListener('submit', dismiss)
        return () => {
            form?.removeEventListener('submit', dismiss)
            cancelPending()
        }
    }, [dismiss, cancelPending])

    useEffect(() => {
        if (highlightedIndex >= 0) {
            listRef.current?.children[highlightedIndex]?.scrollIntoView?.({
                block: 'nearest',
            })
        }
    }, [highlightedIndex])

    function handleChange(event) {
        const text = event.target.value
        onChange(text)
        cancelPending()
        setHighlightedIndex(-1)

        const query = text.trim()
        if (query.length < minLength) {
            setMatches(NO_MATCHES)
            setOpen(false)
            return
        }

        const request = requestRef.current
        debounceRef.current = setTimeout(async () => {
            let items = []
            try {
                items = await suggest(query)
            } catch {
                // Suggestions are optional, so a failure only hides the list.
            }
            if (request !== requestRef.current) return
            setMatches({ query, items })
            setOpen(items.length > 0)
            setHighlightedIndex(-1)
        }, DEBOUNCE_MS)
    }

    function select(item) {
        dismiss()
        setMatches(NO_MATCHES)
        onSelect(item)
    }

    /** Reopen a dismissed list, but only if it still fits the text. */
    function reopen() {
        if (matches.items.length === 0 || matches.query !== value.trim())
            return false
        setOpen(true)
        return true
    }

    function handleKeyDown(event) {
        // Input methods use these keys to compose characters.
        if (event.nativeEvent.isComposing) return

        const count = matches.items.length
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            if (!open && !reopen()) return
            event.preventDefault()
            setHighlightedIndex((i) => {
                if (event.key === 'ArrowDown') return (i + 1) % count
                return i <= 0 ? count - 1 : i - 1
            })
        } else if (event.key === 'Enter') {
            if (open && highlightedIndex >= 0) {
                event.preventDefault()
                select(matches.items[highlightedIndex])
            }
        } else if (event.key === 'Escape') {
            dismiss()
        }
    }

    return (
        <div className="combobox">
            <input
                {...inputProps}
                ref={inputRef}
                className="search-input"
                type="text"
                value={value}
                onChange={handleChange}
                onKeyDown={handleKeyDown}
                onFocus={reopen}
                onBlur={dismiss}
                aria-label={label}
                role="combobox"
                aria-expanded={open}
                aria-controls={open ? listId : undefined}
                aria-activedescendant={
                    open && highlightedIndex >= 0
                        ? `${listId}-${highlightedIndex}`
                        : undefined
                }
                aria-autocomplete="list"
                autoComplete="off"
            />
            {open && (
                <ul
                    className="suggestions-list"
                    id={listId}
                    ref={listRef}
                    role="listbox"
                    aria-label={`${label} suggestions`}
                    // Keep the focus in the input, so that a click or a drag
                    // of the scroll bar does not count as leaving the field.
                    onMouseDown={(event) => event.preventDefault()}
                >
                    {matches.items.map((item, index) => (
                        <li
                            key={`${getText(item)}-${index}`}
                            id={`${listId}-${index}`}
                            role="option"
                            aria-selected={index === highlightedIndex}
                            className={
                                'suggestion-item' +
                                (index === highlightedIndex
                                    ? ' highlighted'
                                    : '')
                            }
                            onClick={() => select(item)}
                            onMouseEnter={() => setHighlightedIndex(index)}
                        >
                            {renderOption(item)}
                        </li>
                    ))}
                </ul>
            )}
        </div>
    )
}
