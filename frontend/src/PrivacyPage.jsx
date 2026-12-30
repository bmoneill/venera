import Markdown from 'markdown-to-jsx/react'
import policy from './privacy.md?raw'
import './PrivacyPage.css'

// The page title is the <h1> of the site, so headings move one level down.
const MARKDOWN_OPTIONS = {
    disableParsingRawHTML: true,
    forceBlock: true,
    wrapper: null,
    overrides: { h2: { component: 'h3' }, h3: { component: 'h4' } },
}

/** Use curly quotes and apostrophes, which the Markdown file leaves plain. */
function typographic(text) {
    return text.replace(/"([^"]+)"/g, '“$1”').replaceAll("'", '’')
}

/** Split the policy into its title, effective date, and "## " sections. */
function parsePolicy(markdown) {
    const [head, ...sections] = typographic(markdown).split(/\n(?=## )/)
    const [, title, effectiveDate, introduction] = head.match(
        /^# (.+)\n+\*\*(.+)\*\*\n+([^]*)$/
    )
    return { title, effectiveDate, introduction, sections }
}

const { title, effectiveDate, introduction, sections } = parsePolicy(policy)

/**
 * PrivacyPage renders Venera's Privacy Policy from privacy.md, a copy of
 * /PRIVACY.md at the repository root. The root file is the canonical source,
 * but it is outside the Docker build context of the frontend. A test checks
 * that both files are the same.
 */
export default function PrivacyPage() {
    return (
        <div className="policy-card">
            <div className="policy-header">
                <span className="policy-icon" aria-hidden="true">
                    🔒
                </span>
                <div>
                    <h2 className="policy-title">{title}</h2>
                    <p className="policy-effective-date">{effectiveDate}</p>
                </div>
            </div>

            <div className="policy-body">
                <Markdown options={MARKDOWN_OPTIONS}>{introduction}</Markdown>
                {sections.map((section) => (
                    <section className="policy-section" key={section}>
                        <Markdown options={MARKDOWN_OPTIONS}>
                            {section}
                        </Markdown>
                    </section>
                ))}
            </div>
        </div>
    )
}
