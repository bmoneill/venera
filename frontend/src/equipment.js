const EQUIPMENT_LABELS = {
    naked_eye: 'Naked eye',
    binoculars: 'Binoculars',
    telescope: 'Telescope',
}

/**
 * Return readable words for the API's `equipment` value, or null if it is
 * missing or unknown.
 */
export function equipmentLabel(equipment) {
    return EQUIPMENT_LABELS[equipment] ?? null
}
