import { suggestObjects } from './api'
import Combobox from './Combobox'

/**
 * ObjectField asks for a celestial object by name, with suggestions from the
 * object catalog.
 */
export default function ObjectField({ value, onChange, ...inputProps }) {
    return (
        <div className="object-field">
            <Combobox
                {...inputProps}
                label="Celestial object name"
                value={value}
                onChange={onChange}
                onSelect={(object) => onChange(object.name)}
                suggest={suggestObjects}
                getText={(object) => object.name}
                renderOption={(object) => (
                    <>
                        <span className="suggestion-name">{object.name}</span>
                        <span className="suggestion-type">{object.type}</span>
                    </>
                )}
            />
        </div>
    )
}
